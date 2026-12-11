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

    clusters["total_spn_ppto"] = clusters["spn_admon_ppto"] + clusters["spn_asesor_ppto"] + clusters["spn_auxiliar_ppto"]
    clusters["total_spn_vtar"] = clusters["spn_admon_vtar"] + clusters["spn_asesor_vtar"] + clusters["spn_auxiliar_vtar"]

    # 4. Distribución equitativa solo entre PDVs activos y participantes (entra_distribucion == True)
    denom = np.where(clusters["pdvs_participantes"] > 0, clusters["pdvs_participantes"], 1)
    for pref in ("ppto", "vtar"):
        clusters[f"dist_admon_{pref}"] = np.where(clusters["pdvs_participantes"] > 0, np.round(clusters[f"spn_admon_{pref}"] / denom, 4), 0.0)
        clusters[f"dist_asesor_{pref}"] = np.where(clusters["pdvs_participantes"] > 0, np.round(clusters[f"spn_asesor_{pref}"] / denom, 4), 0.0)
        clusters[f"dist_auxiliar_{pref}"] = np.where(clusters["pdvs_participantes"] > 0, np.round(clusters[f"spn_auxiliar_{pref}"] / denom, 4), 0.0)
        clusters[f"dist_total_{pref}"] = np.where(clusters["pdvs_participantes"] > 0, np.round(clusters[f"total_spn_{pref}"] / denom, 4), 0.0)

    # 5. Unir distribución hacia el detalle de cada PDV
    cols_dist = [
        "cluster_id",
        "dist_admon_ppto", "dist_asesor_ppto", "dist_auxiliar_ppto", "dist_total_ppto",
        "dist_admon_vtar", "dist_asesor_vtar", "dist_auxiliar_vtar", "dist_total_vtar",
    ]
    df_pdv_spn = df.merge(clusters[cols_dist], on="cluster_id", how="left")
    for c in cols_dist[1:]:
        df_pdv_spn[c] = np.where(df_pdv_spn["entra_distribucion"], df_pdv_spn[c].fillna(0.0), 0.0)

    # Totales para Financiero (Planta Fija + Fracción SPN distribuida)
    df_pdv_spn["fin_total_ppto"] = np.round(df_pdv_spn["ppto_planta_act"] + df_pdv_spn["dist_total_ppto"], 4)
    df_pdv_spn["fin_total_vtar"] = np.round(df_pdv_spn["vtar_planta_act"] + df_pdv_spn["dist_total_vtar"], 4)

    kpis = {
        "criterios": criterios,
        "total_clusters": int(len(clusters)),
        "clusters_congelados": int(clusters["bolsa_congelada"].sum()),
        "pdvs_activos": int(df_pdv_spn["activo_operacion"].sum()),
        "pdvs_cerrados": int((~df_pdv_spn["activo_operacion"]).sum()),
        "pdvs_excluidos_dist": int((df_pdv_spn["activo_operacion"] & (~df_pdv_spn["participa_distribucion"])).sum()),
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
