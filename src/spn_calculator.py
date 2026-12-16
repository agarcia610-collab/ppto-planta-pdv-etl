from typing import Any
import numpy as np
import pandas as pd
from sqlalchemy import text

from src.calculator import leer_resultados_persistidos_bd
from src.database import ENGINE


def _round_half_up(series: pd.Series) -> pd.Series:
    return np.floor(series.astype(float) + 0.5)


def obtener_criterios_spn() -> dict[str, float]:
    """Lee los 4 criterios de días desde cfg_parametros_modelo y calcula el factor SPN."""
    criterios = {
        "spn_vacaciones": 20.0,
        "spn_compensatorios": 4.0,
        "spn_incapacidades": 3.0,
        "spn_dias_mes": 25.0,
    }
    try:
        with ENGINE.begin() as conn:
            row = conn.execute(
                text(
                    "SELECT spn_vacaciones, spn_compensatorios, spn_incapacidades, spn_dias_mes "
                    "FROM cfg_parametros_modelo WHERE id = 1"
                )
            ).mappings().first()
            if row:
                for k in criterios:
                    if row[k] is not None:
                        criterios[k] = float(row[k])
    except Exception:
        pass

    no_lab = criterios["spn_vacaciones"] + criterios["spn_compensatorios"] + criterios["spn_incapacidades"]
    habiles_anio = criterios["spn_dias_mes"] * 12.0
    habiles_spn = habiles_anio - no_lab
    factor = habiles_spn / no_lab if no_lab > 0 else 10.1111

    criterios["dias_no_laborados_anio"] = no_lab
    criterios["dias_habiles_anio"] = habiles_anio
    criterios["dias_habiles_spn_anio"] = habiles_spn
    criterios["factor_spn"] = round(factor, 4)
    return criterios


def calcular_spn_completo() -> dict[str, Any]:
    """
    Calcula SPN por cluster (Zona + Municipios que comparten SPN) y su distribución por PDV
    para ambos escenarios (PPTO y Venta Real 12M), respetando:
      - Reasignación de clusters en cfg_spn_pdv_reglas
      - PDVs cerrados durante el año (activo_operacion = False)
      - PDVs excluidos de distribución para favorecer su gasto (participa_distribucion = False)
      - Bolsa anual congelada (cfg_spn_bolsa_congelada) para conservar el total SPN si cierran PDVs
    """
    criterios = obtener_criterios_spn()
    factor = (criterios["dias_habiles_spn_anio"] / criterios["dias_no_laborados_anio"]) if criterios["dias_no_laborados_anio"] > 0 else 10.1111

    df_pdv, _ = leer_resultados_persistidos_bd()
    df = df_pdv.copy()

    # 1. Aplicar reglas personalizadas por PDV (cluster, activo/cerrado, participa en distribución)
    try:
        reglas = pd.read_sql("SELECT * FROM cfg_spn_pdv_reglas", ENGINE)
    except Exception:
        reglas = pd.DataFrame(columns=["cod_contable", "municipios_comparten_spn", "activo_operacion", "participa_distribucion", "observacion"])

    if not reglas.empty:
        reglas = reglas.rename(columns={
            "municipios_comparten_spn": "cluster_custom",
            "observacion": "obs_spn",
        })
        df = df.merge(
            reglas[["cod_contable", "cluster_custom", "activo_operacion", "participa_distribucion", "obs_spn"]],
            on="cod_contable",
            how="left",
        )
        df["municipios_comparten_spn"] = np.where(
            df["cluster_custom"].notna() & (df["cluster_custom"].astype(str).str.strip() != ""),
            df["cluster_custom"],
            df["municipios_comparten_spn"],
        )
        df["activo_operacion"] = df["activo_operacion"].fillna(True).astype(bool)
        df["participa_distribucion"] = df["participa_distribucion"].fillna(True).astype(bool)
        df["obs_spn"] = df["obs_spn"].fillna("")
    else:
        df["activo_operacion"] = True
        df["participa_distribucion"] = True
        df["obs_spn"] = ""

    df["municipios_comparten_spn"] = df["municipios_comparten_spn"].fillna(df["ciudad"]).astype(str).str.strip()

    # Blindaje ante redistribución comercial en Maestro: garantizar que un cluster personalizado
    # solo agrupe municipios existentes dentro de la misma Zona actual del PDV.
    ciudades_por_zona = {
        str(z).strip(): {str(c).strip() for c in grp["ciudad"].dropna() if str(c).strip()}
        for z, grp in df.groupby("zona")
    }

    def _normalizar_cluster_en_zona(row) -> str:
        z = str(row["zona"]).strip()
        ciudad_propia = str(row["ciudad"]).strip()
        raw_cl = str(row["municipios_comparten_spn"] or ciudad_propia).strip()
        validos_zona = ciudades_por_zona.get(z, {ciudad_propia})
        partes = [p.strip() for p in raw_cl.split("-") if p.strip()]
        filtradas = sorted({p for p in partes if p in validos_zona})
        if not filtradas:
            return ciudad_propia
        if ciudad_propia and ciudad_propia in validos_zona and ciudad_propia not in filtradas:
            filtradas = sorted(set(filtradas) | {ciudad_propia})
        return " - ".join(filtradas)

    df["municipios_comparten_spn"] = df.apply(_normalizar_cluster_en_zona, axis=1)
    df["cluster_id"] = df["zona"].astype(str).str.strip() + "||" + df["municipios_comparten_spn"]

    # Un PDV cerrado no aporta planta fija ni recibe distribución SPN
    df["entra_distribucion"] = df["activo_operacion"] & df["participa_distribucion"]

    for pref in ("ppto", "vtar"):
        df[f"{pref}_admon_sub"] = np.where(
            df["activo_operacion"],
            df[f"{pref}_admon"].fillna(0) + df[f"{pref}_subadmon"].fillna(0),
            0.0,
        )
        df[f"{pref}_asesor_act"] = np.where(df["activo_operacion"], df[f"{pref}_asesor"].fillna(0), 0.0)
        df[f"{pref}_auxiliar_act"] = np.where(df["activo_operacion"], df[f"{pref}_auxiliar"].fillna(0), 0.0)
        df[f"{pref}_planta_act"] = np.where(df["activo_operacion"], df[f"planta_final_base_{pref}"].fillna(0), 0.0)

    # 2. Agrupación por Cluster (Zona + Municipios que comparten SPN)
    clusters = (
        df.groupby(["cluster_id", "zona", "municipios_comparten_spn"], as_index=False)
        .agg(
            pdvs_totales=("cod_contable", "count"),
            pdvs_activos=("activo_operacion", "sum"),
            pdvs_participantes=("entra_distribucion", "sum"),
            ppto_planta=("ppto_planta_act", "sum"),
            ppto_admon_sub=("ppto_admon_sub", "sum"),
            ppto_asesor=("ppto_asesor_act", "sum"),
            ppto_auxiliar=("ppto_auxiliar_act", "sum"),
            vtar_planta=("vtar_planta_act", "sum"),
            vtar_admon_sub=("vtar_admon_sub", "sum"),
            vtar_asesor=("vtar_asesor_act", "sum"),
            vtar_auxiliar=("vtar_auxiliar_act", "sum"),
        )
        .sort_values(["zona", "municipios_comparten_spn"])
    )

    # Cálculo matemático base (ROUND(planta / factor))
    clusters["spn_admon_ppto"] = _round_half_up(clusters["ppto_admon_sub"] / factor)
    clusters["spn_asesor_ppto"] = _round_half_up(clusters["ppto_asesor"] / factor)
    clusters["spn_auxiliar_ppto"] = _round_half_up(clusters["ppto_auxiliar"] / factor)

    clusters["spn_admon_vtar"] = _round_half_up(clusters["vtar_admon_sub"] / factor)
    clusters["spn_asesor_vtar"] = _round_half_up(clusters["vtar_asesor"] / factor)
    clusters["spn_auxiliar_vtar"] = _round_half_up(clusters["vtar_auxiliar"] / factor)

    # Regla de respaldo: si un cluster queda con 0 SPN pero su planta fija total es >= 8, asignar +1 SPN a Ad/Sub
    planta_fija_ppto_c = clusters["ppto_admon_sub"] + clusters["ppto_asesor"] + clusters["ppto_auxiliar"]
    sin_spn_ppto = (clusters["spn_admon_ppto"] + clusters["spn_asesor_ppto"] + clusters["spn_auxiliar_ppto"]) == 0
    clusters["spn_admon_ppto"] = np.where(sin_spn_ppto & (planta_fija_ppto_c >= 8.0), 1.0, clusters["spn_admon_ppto"])

    planta_fija_vtar_c = clusters["vtar_admon_sub"] + clusters["vtar_asesor"] + clusters["vtar_auxiliar"]
    sin_spn_vtar = (clusters["spn_admon_vtar"] + clusters["spn_asesor_vtar"] + clusters["spn_auxiliar_vtar"]) == 0
    clusters["spn_admon_vtar"] = np.where(sin_spn_vtar & (planta_fija_vtar_c >= 8.0), 1.0, clusters["spn_admon_vtar"])

    # 3. Aplicar Bolsa Anual Congelada si existe (conserva SPN inicial aunque se cierren PDVs)
    try:
        bolsa = pd.read_sql("SELECT * FROM cfg_spn_bolsa_congelada WHERE usar_bolsa_congelada = TRUE", ENGINE)
    except Exception:
        bolsa = pd.DataFrame()

    clusters["bolsa_congelada"] = False
    if not bolsa.empty:
        bolsa_map = bolsa.set_index("cluster_id")
        for idx, row in clusters.iterrows():
            cid = row["cluster_id"]
            if cid in bolsa_map.index:
                b = bolsa_map.loc[cid]
                clusters.at[idx, "spn_admon_ppto"] = float(b["spn_admon_ppto"])
                clusters.at[idx, "spn_asesor_ppto"] = float(b["spn_asesor_ppto"])
                clusters.at[idx, "spn_auxiliar_ppto"] = float(b["spn_auxiliar_ppto"])
                clusters.at[idx, "spn_admon_vtar"] = float(b["spn_admon_vtar"])
                clusters.at[idx, "spn_asesor_vtar"] = float(b["spn_asesor_vtar"])
                clusters.at[idx, "spn_auxiliar_vtar"] = float(b["spn_auxiliar_vtar"])
                clusters.at[idx, "bolsa_congelada"] = True

    # Escenario automático PPTO Venta (sin ajustes manuales), con las mismas reglas de redondeo y respaldo >= 8
    _df_act_sug = df[df["activo_operacion"]].copy()
    for _c in ("sug_ppto_admon", "sug_ppto_subadmon", "sug_ppto_asesor", "sug_ppto_auxiliar", "planta_calc_ppto"):
        _df_act_sug[_c] = _df_act_sug[_c].fillna(0.0) if _c in _df_act_sug.columns else 0.0
    _df_act_sug["_sug_admon_sub"] = _df_act_sug["sug_ppto_admon"] + _df_act_sug["sug_ppto_subadmon"]
    _sug_c = _df_act_sug.groupby("cluster_id", as_index=False).agg(
        sug_admon_sub=("_sug_admon_sub", "sum"),
        sug_asesor=("sug_ppto_asesor", "sum"),
        sug_auxiliar=("sug_ppto_auxiliar", "sum"),
    )
    _sug_c["spn_admon_sug"] = _round_half_up(_sug_c["sug_admon_sub"] / factor)
    _sug_c["spn_asesor_sug"] = _round_half_up(_sug_c["sug_asesor"] / factor)
    _sug_c["spn_auxiliar_sug"] = _round_half_up(_sug_c["sug_auxiliar"] / factor)
    _pf_sug = _sug_c["sug_admon_sub"] + _sug_c["sug_asesor"] + _sug_c["sug_auxiliar"]
    _sin_spn_sug = (_sug_c["spn_admon_sug"] + _sug_c["spn_asesor_sug"] + _sug_c["spn_auxiliar_sug"]) == 0
    _sug_c["spn_admon_sug"] = np.where(_sin_spn_sug & (_pf_sug >= 8.0), 1.0, _sug_c["spn_admon_sug"])
    _sug_c["total_spn_sug"] = _sug_c["spn_admon_sug"] + _sug_c["spn_asesor_sug"] + _sug_c["spn_auxiliar_sug"]

    clusters["total_spn_ppto"] = clusters["spn_admon_ppto"] + clusters["spn_asesor_ppto"] + clusters["spn_auxiliar_ppto"]
    clusters["total_spn_vtar"] = clusters["spn_admon_vtar"] + clusters["spn_asesor_vtar"] + clusters["spn_auxiliar_vtar"]

    # Unir SPN automático (PPTO Venta) al DataFrame de clusters para distribuir por PDV
    _sug_merge = _sug_c[["cluster_id", "spn_admon_sug", "spn_asesor_sug", "spn_auxiliar_sug", "total_spn_sug"]].rename(
        columns={
            "spn_admon_sug": "spn_admon_sug_ppto",
            "spn_asesor_sug": "spn_asesor_sug_ppto",
            "spn_auxiliar_sug": "spn_auxiliar_sug_ppto",
            "total_spn_sug": "total_spn_sug_ppto",
        }
    )
    clusters = clusters.merge(_sug_merge, on="cluster_id", how="left")
    for _c in ("spn_admon_sug_ppto", "spn_asesor_sug_ppto", "spn_auxiliar_sug_ppto", "total_spn_sug_ppto"):
        clusters[_c] = clusters[_c].fillna(0.0)

    # 4. Distribución equitativa solo entre PDVs activos y participantes (entra_distribucion == True)
    denom = np.where(clusters["pdvs_participantes"] > 0, clusters["pdvs_participantes"], 1)
    for pref in ("ppto", "vtar", "sug_ppto"):
        clusters[f"dist_admon_{pref}"] = np.where(clusters["pdvs_participantes"] > 0, np.round(clusters[f"spn_admon_{pref}"] / denom, 4), 0.0)
        clusters[f"dist_asesor_{pref}"] = np.where(clusters["pdvs_participantes"] > 0, np.round(clusters[f"spn_asesor_{pref}"] / denom, 4), 0.0)
        clusters[f"dist_auxiliar_{pref}"] = np.where(clusters["pdvs_participantes"] > 0, np.round(clusters[f"spn_auxiliar_{pref}"] / denom, 4), 0.0)
        clusters[f"dist_total_{pref}"] = np.where(clusters["pdvs_participantes"] > 0, np.round(clusters[f"total_spn_{pref}"] / denom, 4), 0.0)

    # 5. Unir distribución hacia el detalle de cada PDV
    cols_dist = [
        "cluster_id",
        "dist_admon_ppto", "dist_asesor_ppto", "dist_auxiliar_ppto", "dist_total_ppto",
        "dist_admon_vtar", "dist_asesor_vtar", "dist_auxiliar_vtar", "dist_total_vtar",
        "dist_admon_sug_ppto", "dist_asesor_sug_ppto", "dist_auxiliar_sug_ppto", "dist_total_sug_ppto",
    ]
    df_pdv_spn = df.merge(clusters[cols_dist], on="cluster_id", how="left")
    for c in cols_dist[1:]:
        df_pdv_spn[c] = np.where(df_pdv_spn["entra_distribucion"], df_pdv_spn[c].fillna(0.0), 0.0)

    # Reconciliación exacta de residuo de redondeo por cluster y cargo (garantiza sumas enteras exactas)
    _cl_targets = clusters.set_index("cluster_id")
    for _pref in ("ppto", "vtar", "sug_ppto"):
        for _cargo in ("admon", "asesor", "auxiliar"):
            _col_dist = f"dist_{_cargo}_{_pref}"
            _col_spn = f"spn_{_cargo}_{_pref}"
            for _cid, _grp in df_pdv_spn[df_pdv_spn["entra_distribucion"]].groupby("cluster_id", sort=False):
                if _cid not in _cl_targets.index:
                    continue
                _objetivo = float(_cl_targets.at[_cid, _col_spn])
                _actual = float(_grp[_col_dist].sum())
                _diff = round(_objetivo - _actual, 4)
                if abs(_diff) >= 1e-6:
                    _first_idx = _grp.index[0]
                    df_pdv_spn.at[_first_idx, _col_dist] = round(float(df_pdv_spn.at[_first_idx, _col_dist]) + _diff, 4)
        df_pdv_spn[f"dist_total_{_pref}"] = np.round(
            df_pdv_spn[f"dist_admon_{_pref}"]
            + df_pdv_spn[f"dist_asesor_{_pref}"]
            + df_pdv_spn[f"dist_auxiliar_{_pref}"],
            4,
        )

    # Totales para Financiero (Planta Fija + Fracción SPN distribuida)
    df_pdv_spn["sug_ppto_planta_act"] = np.where(df_pdv_spn["activo_operacion"], df_pdv_spn["planta_calc_ppto"].fillna(0.0), 0.0)
    df_pdv_spn["fin_total_ppto"] = np.round(df_pdv_spn["ppto_planta_act"] + df_pdv_spn["dist_total_ppto"], 4)
    df_pdv_spn["fin_total_vtar"] = np.round(df_pdv_spn["vtar_planta_act"] + df_pdv_spn["dist_total_vtar"], 4)
    df_pdv_spn["fin_total_sug_ppto"] = np.round(df_pdv_spn["sug_ppto_planta_act"] + df_pdv_spn["dist_total_sug_ppto"], 4)

    kpis = {
        "criterios": criterios,
        "total_clusters": int(len(clusters)),
        "clusters_congelados": int(clusters["bolsa_congelada"].sum()),
        "pdvs_activos": int(df_pdv_spn["activo_operacion"].sum()),
        "pdvs_cerrados": int((~df_pdv_spn["activo_operacion"]).sum()),
        "pdvs_excluidos_dist": int((df_pdv_spn["activo_operacion"] & (~df_pdv_spn["participa_distribucion"])).sum()),
        "planta_fija_sug_ppto": float(df_pdv_spn.loc[df_pdv_spn["activo_operacion"], "planta_calc_ppto"].fillna(0).sum()),
        "total_spn_sug_ppto": float(_sug_c["total_spn_sug"].sum()),
        "spn_admon_sug_ppto": float(_sug_c["spn_admon_sug"].sum()),
        "spn_asesor_sug_ppto": float(_sug_c["spn_asesor_sug"].sum()),
        "spn_auxiliar_sug_ppto": float(_sug_c["spn_auxiliar_sug"].sum()),
        "planta_fija_ppto": float(df_pdv_spn.loc[df_pdv_spn["activo_operacion"], "planta_final_base_ppto"].fillna(0).sum()),
        "planta_fija_vtar": float(df_pdv_spn.loc[df_pdv_spn["activo_operacion"], "planta_final_base_vtar"].fillna(0).sum()),
        "total_spn_ppto": float(clusters["total_spn_ppto"].sum()),
        "spn_admon_ppto": float(clusters["spn_admon_ppto"].sum()),
        "spn_asesor_ppto": float(clusters["spn_asesor_ppto"].sum()),
        "spn_auxiliar_ppto": float(clusters["spn_auxiliar_ppto"].sum()),
        "total_spn_vtar": float(clusters["total_spn_vtar"].sum()),
        "spn_admon_vtar": float(clusters["spn_admon_vtar"].sum()),
        "spn_asesor_vtar": float(clusters["spn_asesor_vtar"].sum()),
        "spn_auxiliar_vtar": float(clusters["spn_auxiliar_vtar"].sum()),
    }

    return {
        "kpis": kpis,
        "clusters_df": clusters,
        "pdvs_df": df_pdv_spn,
    }


def generar_excel_financiero(df_pdv_spn: pd.DataFrame, prefijo: str = "ppto", anio: int = 2026) -> bytes:
    """
    Genera el archivo .xlsx con la estructura estricta requerida por Financiero (Hoja 'PLANTA PDV'):
      - Encabezado institucional en filas 1-4
      - Fila 6: SUBTOTAL(9, ...) dinámico sobre los PDVs activos
      - Fila 7: Columnas exactas A..J + cuadro de control L..N
      - Fila 8 en adelante: únicamente PDVs activos (Planta Fija + Distribución SPN)
    """
    from io import BytesIO
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    df_act = df_pdv_spn[df_pdv_spn["activo_operacion"]].copy()

    # Ordenar por código numérico/texto igual que el plantillero contable
    def _sort_key(val):
        s = str(val).strip()
        return (0, int(s), s) if s.isdigit() else (1, 0, s)

    df_act["_ord"] = df_act["cod_contable"].map(_sort_key)
    df_act = df_act.sort_values("_ord").drop(columns=["_ord"]).reset_index(drop=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "PLANTA PDV"

    # Estilos corporativos fieles a ExportableParaFinanciero.xlsx
    fill_header = PatternFill(start_color="1F3864", end_color="1F3864", fill_type="solid")
    fill_total = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    font_title = Font(name="Calibri", size=11, bold=True, color="1F3864")
    font_note = Font(name="Calibri", size=10, italic=True, color="C00000")
    font_hdr = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_bold = Font(name="Calibri", size=10, bold=True, color="000000")
    font_data = Font(name="Calibri", size=10, bold=False, color="000000")
    thin_side = Side(border_style="thin", color="D9D9D9")
    border_cell = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # Filas 1-4: Encabezado institucional
    ws["D1"] = "COPSERVIR"
    ws["D1"].font = font_title
    ws["D2"] = f"PRESUPUESTO {anio}"
    ws["D2"].font = font_title
    ws["E2"] = "NO INCLUIR NI QUITAR LOS PDV AQUI DETALLADOS"
    ws["E2"].font = font_note
    ws["D3"] = "PLANTA OPERATIVA PDV"
    ws["D3"].font = font_title
    ws["E3"] = "Los empleados supernumerarios deben ser distribuidos en los PDV donde ejecutaran su trabajo"
    ws["E3"].font = font_note
    ws["D4"] = "cerrado temporalmente incluir"
    ws["D4"].font = Font(name="Calibri", size=9, italic=True, color="595959")

    start_row = 8
    last_row = max(start_row, start_row + len(df_act) - 1)

    # Fila 6: Totales dinámicos con SUBTOTAL
    ws["C6"] = "TOTAL PPTO PLANTA"
    ws["C6"].font = font_bold
    for col_idx, col_l in enumerate(["E", "F", "G", "H", "I", "J"], start=5):
        c6 = ws.cell(6, col_idx, f"=SUBTOTAL(9,{col_l}{start_row}:{col_l}{last_row})")
        c6.font = font_bold
        c6.fill = fill_total
        c6.number_format = "#,##0.00"
        c6.alignment = Alignment(horizontal="right")

    # Fila 7: Encabezados estrictos A..J y L..N
    headers_main = [
        (1, "CO NUMERICO"), (2, "CO TEXTO"), (3, "CO PDV"), (4, "PDV"),
        (5, "ADMON"), (6, "SUBADMON"), (7, "ASESOR CCIAL"),
        (8, "AUX CCIAL PDV"), (9, "ENFERMERO SAD"), (10, "TOTAL PLANTA"),
    ]
    headers_ctrl = [(12, "CARGO CR"), (13, "TOTAL"), (14, "cod pdv")]

    for col_idx, title in headers_main + headers_ctrl:
        cell = ws.cell(7, col_idx, title)
        cell.font = font_hdr
        cell.fill = fill_header
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_cell
    ws.row_dimensions[7].height = 24

    # Fila 8 en adelante: PDVs activos con Planta Fija + Distribución SPN
    for i, row in df_act.iterrows():
        r = start_row + i
        cod_raw = str(row["cod_contable"]).strip()
        co_num = int(cod_raw) if cod_raw.isdigit() else cod_raw
        co_txt = cod_raw.zfill(3) if cod_raw.isdigit() else cod_raw

        cod_com_raw = str(row.get("cod_com", "")).strip()
        co_pdv = int(cod_com_raw) if cod_com_raw.isdigit() else cod_com_raw

        admon = round(float(row.get(f"{prefijo}_admon", 0) or 0), 4)
        subadmon = round(float(row.get(f"{prefijo}_subadmon", 0) or 0) + float(row.get(f"dist_admon_{prefijo}", 0) or 0), 4)
        asesor = round(float(row.get(f"{prefijo}_asesor", 0) or 0) + float(row.get(f"dist_asesor_{prefijo}", 0) or 0), 4)
        auxiliar = round(float(row.get(f"{prefijo}_auxiliar", 0) or 0) + float(row.get(f"dist_auxiliar_{prefijo}", 0) or 0), 4)
        enfermero = 0.0

        vals = [co_num, co_txt, co_pdv, str(row.get("punto_de_venta", "")).strip(), admon, subadmon, asesor, auxiliar, enfermero, f"=SUM(E{r}:I{r})"]
        for col_idx, val in enumerate(vals, start=1):
            cell = ws.cell(r, col_idx, val)
            cell.font = font_bold if col_idx == 10 else font_data
            cell.border = border_cell
            if col_idx == 2:
                cell.number_format = "@"
            elif col_idx >= 5:
                cell.number_format = "#,##0.00"
                cell.alignment = Alignment(horizontal="right")

    # Cuadro de control lateral L8:N13
    cargos_ctrl = [
        (8, "=E7", "=E6", f'=COUNTIF($E${start_row}:$E${last_row},">0")'),
        (9, "=F7", "=F6", f'=COUNTIF($F${start_row}:$F${last_row},">0")'),
        (10, "=G7", "=G6", f'=COUNTIF($G${start_row}:$G${last_row},">0")'),
        (11, "=H7", "=H6", f'=COUNTIF($H${start_row}:$H${last_row},">0")'),
        (12, "ENFERMERO SAD", "=I6", f'=COUNTIF($I${start_row}:$I${last_row},">0")'),
    ]
    for r_c, f_lbl, f_tot, f_cnt in cargos_ctrl:
        c_l = ws.cell(r_c, 12, f_lbl)
        c_m = ws.cell(r_c, 13, f_tot)
        c_n = ws.cell(r_c, 14, f_cnt)
        for cell in (c_l, c_m, c_n):
            cell.font = font_data
            cell.border = border_cell
        c_m.number_format = "#,##0.00"
        c_n.number_format = "#,##0"

    c_l13 = ws.cell(13, 12, "TOTAL CR")
    c_m13 = ws.cell(13, 13, "=SUM(M8:M12)")
    c_n13 = ws.cell(13, 14, "")
    for cell in (c_l13, c_m13, c_n13):
        cell.font = font_bold
        cell.fill = fill_total
        cell.border = border_cell
    c_m13.number_format = "#,##0.00"

    # Anchos de columna fieles al archivo oficial
    widths = {
        "A": 13, "B": 11, "C": 10, "D": 42, "E": 11, "F": 12,
        "G": 13, "H": 14, "I": 15, "J": 13, "K": 4, "L": 16, "M": 12, "N": 11,
    }
    for col_l, w in widths.items():
        ws.column_dimensions[col_l].width = w

    ws.freeze_panes = "E8"

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def generar_excel_talento_humano(df_pdv_spn: pd.DataFrame, prefijo: str = "ppto") -> bytes:
    """
    Genera el archivo .xlsx oficial para Talento Humano con la estructura de
    ExportableParaTalentoHumano_BASE_PPTO.xlsx (Hoja 'PLANTA PDV - TH - ENTREGA').
    """
    from io import BytesIO
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    df_act = df_pdv_spn[df_pdv_spn["activo_operacion"]].copy()

    # Cruzar casos médicos activos por código contable y cargo si existen en BD
    med_by_cod = {}
    try:
        df_med = pd.read_sql("SELECT empleado_cc, cod_pdv FROM fact_casos_medicos", ENGINE)
        df_pla = pd.read_sql("SELECT empleado_cc, cod_contable, cargo FROM fact_planta_activa", ENGINE)
        if not df_med.empty and not df_pla.empty:
            m_df = df_med[["empleado_cc"]].drop_duplicates().merge(
                df_pla[["empleado_cc", "cod_contable", "cargo"]].drop_duplicates("empleado_cc"),
                on="empleado_cc",
                how="inner",
            )
            for _, r_m in m_df.iterrows():
                c_cod = str(r_m["cod_contable"] or "").strip()
                if c_cod.isdigit():
                    c_cod = c_cod.zfill(3)
                if not c_cod:
                    continue
                med_by_cod.setdefault(c_cod, {"admon": 0.0, "sub": 0.0, "ase": 0.0, "aux": 0.0})
                c_cargo = str(r_m["cargo"] or "").upper()
                if "SUBADMINISTRADOR" in c_cargo or "SUB-ADMINISTRADOR" in c_cargo:
                    med_by_cod[c_cod]["sub"] += 1.0
                elif "ADMINISTRADOR" in c_cargo:
                    med_by_cod[c_cod]["admon"] += 1.0
                elif "ASESOR" in c_cargo:
                    med_by_cod[c_cod]["ase"] += 1.0
                elif "AUXILIAR" in c_cargo:
                    med_by_cod[c_cod]["aux"] += 1.0
    except Exception:
        med_by_cod = {}

    def _norm_cod(v):
        s = str(v or "").strip()
        if s.endswith(".0"):
            s = s[:-2]
        return s.zfill(3) if s.isdigit() and len(s) < 3 else s

    df_act["_cod_norm"] = df_act["cod_contable"].map(_norm_cod)
    df_act = df_act.sort_values(
        ["zona", "municipios_comparten_spn", "ciudad", "punto_de_venta", "_cod_norm"]
    ).reset_index(drop=True)

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "PLANTA PDV - TH - ENTREGA"

    fill_azul = PatternFill(start_color="1F3864", end_color="1F3864", fill_type="solid")
    fill_verde = PatternFill(start_color="6AA84F", end_color="6AA84F", fill_type="solid")
    fill_ciruela = PatternFill(start_color="A64D79", end_color="A64D79", fill_type="solid")
    fill_mostaza = PatternFill(start_color="BF9000", end_color="BF9000", fill_type="solid")

    font_r1 = Font(name="Calibri", size=11, bold=True, color="000000")
    font_r2 = Font(name="Calibri", size=11, bold=True, color="000000")
    font_hdr = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    font_data = Font(name="Arial", size=11, bold=False, color="000000")

    thin = Side(border_style="thin", color="D9D9D9")
    med_b = Side(border_style="medium", color="000000")
    dot_s = Side(border_style="dotted", color="000000")

    border_hdr_azul = Border(bottom=med_b)
    border_hdr_p = Border(left=dot_s, right=dot_s, top=dot_s, bottom=dot_s)
    border_data = Border(left=thin, right=thin, top=thin, bottom=thin)

    # Fila 2: Agrupadores combinados
    ws["E2"] = "PLANTA FIJA + SPN"
    ws.merge_cells("E2:J2")
    ws["K2"] = "PLANTA SPN"
    ws.merge_cells("K2:P2")
    ws["Q2"] = "PLANTA FIJA"
    ws.merge_cells("Q2:U2")
    for col_idx in range(1, 22):
        c2 = ws.cell(2, col_idx)
        c2.font = font_r2
        c2.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    # Fila 3: Encabezados A..U
    headers_a_u = [
        (1, "CO NUMERICO", fill_azul),
        (2, "Código Contable", fill_azul),
        (3, "Cod_Com\nFormato\nAlfa Numérico", fill_azul),
        (4, "PUNTO DE VENTA", fill_azul),
        (5, "ADMON", fill_azul),
        (6, "SUB-ADMON", fill_azul),
        (7, "ASESOR", fill_azul),
        (8, "AUXILIAR", fill_azul),
        (9, "ENFERMERO SAD", fill_azul),
        (10, "TOTAL PLANTA", fill_azul),
        (11, "ADMON", fill_verde),
        (12, "SUB-ADMON", fill_verde),
        (13, "ASESOR", fill_verde),
        (14, "AUXILIAR", fill_verde),
        (15, "ENFERMERO SAD", fill_verde),
        (16, "TOTAL SPN", fill_ciruela),
        (17, "ADMON", fill_mostaza),
        (18, "SUB-ADMON", fill_mostaza),
        (19, "ASESOR", fill_mostaza),
        (20, "AUXILIAR", fill_mostaza),
        (21, "TOTAL", fill_mostaza),
    ]
    for col_idx, title, fl in headers_a_u:
        cell = ws.cell(3, col_idx, title)
        cell.font = font_hdr
        cell.fill = fl
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border_hdr_p if col_idx == 16 else (border_hdr_azul if col_idx <= 7 else Border())
    ws.row_dimensions[3].height = 38

    start_row = 4
    tot_e = tot_f = tot_g = tot_h = tot_i = tot_j = 0.0
    tot_k = tot_l = tot_m = tot_n = tot_o = tot_p = 0.0
    tot_q = tot_r = tot_s = tot_t = tot_u = 0.0

    for idx_row, row in df_act.iterrows():
        r = start_row + idx_row
        cod_norm = row["_cod_norm"]
        co_num = int(cod_norm) if cod_norm.isdigit() else cod_norm
        co_txt = str(cod_norm)
        cod_com = str(row.get("cod_com") or "").strip()
        if cod_com.endswith(".0"):
            cod_com = cod_com[:-2]
        pdv_nom = str(row.get("punto_de_venta") or "").strip()

        e_val = float(row.get(f"{prefijo}_admon", 0) or 0)
        f_val = float(row.get(f"{prefijo}_subadmon", 0) or 0) + float(row.get(f"dist_admon_{prefijo}", 0) or 0)
        g_val = float(row.get(f"{prefijo}_asesor", 0) or 0) + float(row.get(f"dist_asesor_{prefijo}", 0) or 0)
        h_val = float(row.get(f"{prefijo}_auxiliar", 0) or 0) + float(row.get(f"dist_auxiliar_{prefijo}", 0) or 0)
        i_val = 0.0
        j_val = e_val + f_val + g_val + h_val + i_val

        # Bloque K..P: Distribución de Supernumerarios (SPN) por cargo
        k_val = 0.0
        l_val = float(row.get(f"dist_admon_{prefijo}", 0) or 0)
        m_val = float(row.get(f"dist_asesor_{prefijo}", 0) or 0)
        n_val = float(row.get(f"dist_auxiliar_{prefijo}", 0) or 0)
        o_val = 0.0
        p_val = k_val + l_val + m_val + n_val + o_val

        # Bloque Q..U: Planta Fija pura por cargo
        q_val = float(row.get(f"{prefijo}_admon", 0) or 0)
        r_val = float(row.get(f"{prefijo}_subadmon", 0) or 0)
        s_val = float(row.get(f"{prefijo}_asesor", 0) or 0)
        t_val = float(row.get(f"{prefijo}_auxiliar", 0) or 0)
        u_val = q_val + r_val + s_val + t_val

        tot_e += e_val
        tot_f += f_val
        tot_g += g_val
        tot_h += h_val
        tot_i += i_val
        tot_j += j_val
        tot_k += k_val
        tot_l += l_val
        tot_m += m_val
        tot_n += n_val
        tot_o += o_val
        tot_p += p_val
        tot_q += q_val
        tot_r += r_val
        tot_s += s_val
        tot_t += t_val
        tot_u += u_val

        fila_vals = [
            co_num, co_txt, cod_com, pdv_nom,
            e_val, f_val, g_val, h_val, i_val, j_val,
            k_val, l_val, m_val, n_val, o_val,
            p_val,
            q_val, r_val, s_val, t_val, u_val,
        ]
        for col_idx, val in enumerate(fila_vals, start=1):
            c = ws.cell(r, col_idx, val)
            c.font = font_data
            c.border = border_data
            if col_idx == 2:
                c.number_format = "@"
            elif col_idx >= 5:
                c.number_format = "0.000"

    # Fila 1: Totales generales de columnas E..U
    fila1_vals = {
        5: round(tot_e, 4), 6: round(tot_f, 4), 7: round(tot_g, 4), 8: round(tot_h, 4), 9: round(tot_i, 4), 10: round(tot_j, 4),
        11: round(tot_k, 4), 12: round(tot_l, 4), 13: round(tot_m, 4), 14: round(tot_n, 4), 15: round(tot_o, 4), 16: round(tot_p, 4),
        17: round(tot_q, 4), 18: round(tot_r, 4), 19: round(tot_s, 4), 20: round(tot_t, 4), 21: round(tot_u, 4),
    }
    for col_idx in range(1, 22):
        c1 = ws.cell(1, col_idx, fila1_vals.get(col_idx))
        c1.font = font_r1
        c1.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        if col_idx in fila1_vals:
            c1.number_format = "0.000"

    for col_idx in range(1, 22):
        let = openpyxl.utils.get_column_letter(col_idx)
        ws.column_dimensions[let].width = 28 if col_idx == 4 else 14

    ws.freeze_panes = "A4"

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
