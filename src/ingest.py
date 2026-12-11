from pathlib import Path
import numpy as np
import pandas as pd
from src.database import ENGINE

BASE_DIR = Path(__file__).resolve().parent.parent / "data" / "base"


def clean_code(series: pd.Series) -> pd.Series:
    return (
        series.astype(str)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
        .replace({"nan": "", "None": "", "NaN": ""})
    )


def norm_cod_contable(series: pd.Series) -> pd.Series:
    s = clean_code(series)
    return s.map(lambda x: x.zfill(3) if x.isdigit() and len(x) < 3 else x)


def leer_csv_seguro(filename: str) -> pd.DataFrame:
    path = BASE_DIR / filename
    with open(path, "r", encoding="utf-8-sig") as f:
        muestra = f.read(4096)
    sep = ";" if muestra.count(";") > muestra.count(",") else ","
    df = pd.read_csv(path, sep=sep, dtype=str, encoding="utf-8-sig")
    df.columns = [" ".join(str(c).split()) for c in df.columns]
    return df


def to_num(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    for c in cols:
        if c in df.columns:
            s = (
                df[c]
                .astype(str)
                .str.strip()
                .str.replace("$", "", regex=False)
                .str.replace(" ", "", regex=False)
                .replace({"-": "0", "": "0", "nan": "0", "None": "0"})
            )
            df[c] = pd.to_numeric(s.str.replace(",", ".", regex=False), errors="coerce").fillna(0.0)
    return df


def cargar_csvs_a_bd():
    meses = ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"]

    # 1. Maestro PDV (maestro_pdv.csv: esquema oficial 8 cols + respaldo legacy 10 cols)
    df_pdv = leer_csv_seguro("maestro_pdv.csv")
    if "Codigo Contable" in df_pdv.columns and "Unidad de Negocio" in df_pdv.columns and df_pdv.shape[1] <= 9:
        col_spn = "Municipios que comparten SPN" if "Municipios que comparten SPN" in df_pdv.columns else None
        dim_pdv = pd.DataFrame({
            "cod_contable": norm_cod_contable(df_pdv["Codigo Contable"]),
            "cod_com": clean_code(df_pdv["Cod_Com"]),
            "punto_de_venta": df_pdv["PUNTO DE VENTA"].fillna("").str.strip(),
            "sector": df_pdv["SECTOR"].fillna("").str.strip() if "SECTOR" in df_pdv.columns else "",
            "ciudad": df_pdv["CIUDAD"].fillna("").str.strip(),
            "zona": df_pdv["ZONA"].fillna("").str.strip(),
            "municipios_comparten_spn": df_pdv[col_spn].fillna("").str.strip() if col_spn else df_pdv["CIUDAD"].fillna("").str.strip(),
            "centro_costos": norm_cod_contable(df_pdv["Codigo Contable"]),
            "unidad_negocio": df_pdv["Unidad de Negocio"].fillna("TRADICIONAL").str.strip().str.upper(),
            "sede": df_pdv["CIUDAD"].fillna("").str.strip(),
        })
    else:
        dim_pdv = pd.DataFrame({
            "cod_contable": norm_cod_contable(df_pdv.iloc[:, 6]),
            "cod_com": clean_code(df_pdv.iloc[:, 0]),
            "punto_de_venta": df_pdv.iloc[:, 1].str.strip(),
            "sector": df_pdv.iloc[:, 2].str.strip(),
            "ciudad": df_pdv.iloc[:, 3].str.strip(),
            "zona": df_pdv.iloc[:, 4].str.strip(),
            "municipios_comparten_spn": df_pdv.iloc[:, 5].str.strip(),
            "centro_costos": df_pdv.iloc[:, 7].str.strip(),
            "unidad_negocio": df_pdv.iloc[:, 8].str.strip().str.upper(),
            "sede": df_pdv.iloc[:, 9].str.strip(),
        })
    dim_pdv = dim_pdv.query("cod_contable != ''").drop_duplicates("cod_contable")
    dim_pdv.to_sql("dim_pdv", ENGINE, if_exists="replace", index=False)

    map_cont_to_com = dict(zip(dim_pdv["cod_contable"], dim_pdv["cod_com"]))
    map_cont_to_pdv = dict(zip(dim_pdv["cod_contable"], dim_pdv["punto_de_venta"]))
    map_cont_to_zona = dict(zip(dim_pdv["cod_contable"], dim_pdv["zona"]))
    map_cont_to_un = dict(zip(dim_pdv["cod_contable"], dim_pdv["unidad_negocio"]))

    # 2. Detalle Planta Activa (detalle_planta_pdv.csv: esquema oficial 4 cols + respaldo legacy)
    df_planta = leer_csv_seguro("detalle_planta_pdv.csv")
    if "cod_contable" in df_planta.columns and "Descripcion del cargo" in df_planta.columns:
        cods_p = norm_cod_contable(df_planta["cod_contable"])
        fact_planta = pd.DataFrame({
            "cod_contable": cods_p,
            "descripcion_co": cods_p.map(map_cont_to_pdv).fillna(""),
            "cargo": df_planta["Descripcion del cargo"].fillna("").str.strip().str.upper(),
            "empleado_cc": clean_code(df_planta["Empleado"]),
            "es_movil": df_planta["MOVIL"].fillna("NO").str.strip().str.upper() if "MOVIL" in df_planta.columns else "NO",
        }).query("cod_contable != ''")
    else:
        fact_planta = pd.DataFrame({
            "cod_contable": norm_cod_contable(df_planta.iloc[:, 8]),
            "descripcion_co": df_planta.iloc[:, 9].str.strip(),
            "cargo": df_planta.iloc[:, 11].str.strip().str.upper(),
            "empleado_cc": clean_code(df_planta.iloc[:, 0]),
            "es_movil": df_planta.iloc[:, 12].str.strip().str.upper(),
        }).query("cod_contable != ''")
    fact_planta.to_sql("fact_planta_activa", ENGINE, if_exists="replace", index=False)

    # 3. Casos Médicos (novedades_casos_medicos.csv)
    df_med = leer_csv_seguro("novedades_casos_medicos.csv")
    fact_med = pd.DataFrame({
        "empleado_cc": clean_code(df_med["Empleado"] if "Empleado" in df_med.columns else df_med.iloc[:, 0]),
        "pdv": df_med.iloc[:, 1].fillna("").str.strip() if df_med.shape[1] > 1 else "",
        "cod_pdv": norm_cod_contable(df_med.iloc[:, 2]) if df_med.shape[1] > 2 else "",
        "flujo_seguimiento_asana": df_med.iloc[:, 3].fillna("").str.strip() if df_med.shape[1] > 3 else "",
        "ciudad": df_med.iloc[:, 4].fillna("").str.strip() if df_med.shape[1] > 4 else "",
        "zona": df_med.iloc[:, 5].fillna("").str.strip() if df_med.shape[1] > 5 else "",
    }).query("empleado_cc != ''").drop_duplicates("empleado_cc")
    fact_med.to_sql("fact_casos_medicos", ENGINE, if_exists="replace", index=False)

    # 4. PPTO Planta Anterior (ppto_planta_base_anterior.csv: esquema oficial 2 cols + respaldo legacy)
    df_ant = leer_csv_seguro("ppto_planta_base_anterior.csv")
    if "total_personas_ppto" in df_ant.columns:
        df_ant = to_num(df_ant, ["total_personas_ppto"])
        base_ant = pd.DataFrame({
            "cod_com": clean_code(df_ant["cod_com"]),
            "total_personas_ppto": df_ant["total_personas_ppto"],
        }).query("cod_com != ''").drop_duplicates("cod_com")
        base_ant = base_ant.merge(
            dim_pdv[["cod_com", "punto_de_venta", "sector", "ciudad", "zona"]].drop_duplicates("cod_com"),
            on="cod_com",
            how="left",
        )
        fact_ant = pd.DataFrame({
            "cod_com": base_ant["cod_com"],
            "punto_de_venta": base_ant["punto_de_venta"].fillna(""),
            "sector": base_ant["sector"].fillna(""),
            "ciudad": base_ant["ciudad"].fillna(""),
            "zona": base_ant["zona"].fillna(""),
            "ppto_admon": 0.0,
            "ppto_subadmon": 0.0,
            "ppto_asesor": 0.0,
            "ppto_auxiliar": 0.0,
            "total_personas_ppto": base_ant["total_personas_ppto"],
        })
    else:
        df_ant = to_num(df_ant, list(df_ant.columns[6:10]))
        fact_ant = pd.DataFrame({
            "cod_com": clean_code(df_ant.iloc[:, 0]),
            "punto_de_venta": df_ant.iloc[:, 1].str.strip(),
            "sector": df_ant.iloc[:, 2].str.strip(),
            "ciudad": df_ant.iloc[:, 3].str.strip(),
            "zona": df_ant.iloc[:, 4].str.strip(),
            "ppto_admon": df_ant.iloc[:, 6],
            "ppto_subadmon": df_ant.iloc[:, 7],
            "ppto_asesor": df_ant.iloc[:, 8],
            "ppto_auxiliar": df_ant.iloc[:, 9],
        }).query("cod_com != ''").drop_duplicates("cod_com")
        fact_ant["total_personas_ppto"] = (
            fact_ant["ppto_admon"] + fact_ant["ppto_subadmon"] + fact_ant["ppto_asesor"] + fact_ant["ppto_auxiliar"]
        )
    fact_ant.to_sql("fact_ppto_planta_anterior", ENGINE, if_exists="replace", index=False)

    # 5. Ventas Reales QLIK 12M + Tendencias 6M, 3M y Últimos 2 Meses
    df_qlik = leer_csv_seguro("vtas_real_12m_qlik.csv")
    cols_m_qlik = list(df_qlik.columns[1:13])
    df_qlik = to_num(df_qlik, cols_m_qlik)
    mostrador_s = df_qlik.iloc[:, 0].astype(str).str.strip()
    cod_com_q = np.where(
        mostrador_s.str.contains("-"),
        mostrador_s.str.split("-", n=1).str[0].str.strip(),
        mostrador_s.str[:3].str.strip(),
    )
    fact_qlik = pd.DataFrame({
        "cod_com": cod_com_q,
        "mostrador": mostrador_s,
        "vta_real_prom_mes": df_qlik[cols_m_qlik].sum(axis=1) / 12.0,
        "vta_prom_primeros_6m": df_qlik[cols_m_qlik[:6]].sum(axis=1) / 6.0,
        "vta_prom_ultimos_6m": df_qlik[cols_m_qlik[6:]].sum(axis=1) / 6.0,
        "vta_prom_ultimos_3m": df_qlik[cols_m_qlik[9:]].sum(axis=1) / 3.0,
        "vta_prom_ultimos_2m": df_qlik[cols_m_qlik[10:]].sum(axis=1) / 2.0,
    }).query("cod_com != ''").drop_duplicates("cod_com")
    fact_qlik.to_sql("fact_ventas_reales_12m", ENGINE, if_exists="replace", index=False)

    # 6. Facturas Promedio Mes (facturas_prom_mes_pdv.csv: esquema oficial 2 cols + respaldo 12 meses)
    df_fact = leer_csv_seguro("facturas_prom_mes_pdv.csv")
    if "factura_prom_mes" in df_fact.columns:
        df_fact = to_num(df_fact, ["factura_prom_mes"])
        cods_f = norm_cod_contable(df_fact["cod_contable"])
        fact_f = pd.DataFrame({
            "cod_contable": cods_f,
            "cod_pos": cods_f.map(map_cont_to_com).fillna(""),
            "pdv": cods_f.map(map_cont_to_pdv).fillna(""),
            "tipo_negocio": cods_f.map(map_cont_to_un).fillna(""),
            "factura_prom_mes": df_fact["factura_prom_mes"],
        }).query("cod_contable != '' and cod_contable != '000'").drop_duplicates("cod_contable")
    else:
        df_fact = to_num(df_fact, meses)
        vals_f = df_fact[meses].replace(0, np.nan)
        fact_f = pd.DataFrame({
            "cod_contable": norm_cod_contable(df_fact["COD"]),
            "cod_pos": clean_code(df_fact["POS"]),
            "pdv": df_fact["P.D.V."].str.strip(),
            "tipo_negocio": df_fact["TIPO DE NEGOCIO"].str.strip(),
            "factura_prom_mes": vals_f.mean(axis=1).fillna(0.0),
        }).query("cod_contable != '000'").drop_duplicates("cod_contable")
    fact_f.to_sql("fact_facturas_prom_mes", ENGINE, if_exists="replace", index=False)

    # 7. Cierres 24H + PPTO Ventas 24H + PPTO Ventas Totales
    df_cierres = leer_csv_seguro("cierres_servicio_24h.csv")
    if "cod_contable" in df_cierres.columns:
        cerrados_cont_set = set(norm_cod_contable(df_cierres["cod_contable"])) - {""}
        cerrados_pos_set = set()
    else:
        cerrados_cont_set = set()
        cerrados_pos_set = set(clean_code(df_cierres["Codigo PDV"])) - {""}

    df_24 = leer_csv_seguro("ppto_ventas_24h.csv")
    df_24 = to_num(df_24, meses)
    df_24["cod_contable"] = norm_cod_contable(df_24["CO CONTAB"])
    df_24["cod_pos"] = (
        clean_code(df_24["CO POS"]) if "CO POS" in df_24.columns else df_24["cod_contable"].map(map_cont_to_com).fillna("")
    )
    df_24["pdv_comercial"] = (
        df_24["PDV COMERCIAL"].fillna("").str.strip()
        if "PDV COMERCIAL" in df_24.columns
        else df_24["cod_contable"].map(map_cont_to_pdv).fillna("")
    )
    df_24["cerrado_24h"] = df_24["cod_contable"].isin(cerrados_cont_set) | df_24["cod_pos"].isin(cerrados_pos_set)
    df_24["vta_prom_24h_bruta"] = np.where(
        df_24["cerrado_24h"], 0.0, df_24[meses].sum(axis=1) / 12.0
    )
    fact_24 = df_24[["cod_contable", "cod_pos", "pdv_comercial", "vta_prom_24h_bruta", "cerrado_24h"]].drop_duplicates("cod_contable")
    fact_24.to_sql("fact_ppto_ventas_24h", ENGINE, if_exists="replace", index=False)

    df_tot = leer_csv_seguro("ppto_ventas_totales.csv")
    df_tot = to_num(df_tot, meses)
    df_tot["cod_contable"] = norm_cod_contable(df_tot["CO CONTAB"])
    df_tot["vta_prom_total"] = df_tot[meses].sum(axis=1) / 12.0
    df_tot = df_tot.drop_duplicates("cod_contable").merge(
        fact_24[["cod_contable", "vta_prom_24h_bruta"]], on="cod_contable", how="left"
    )
    df_tot["vta_prom_24h"] = df_tot["vta_prom_24h_bruta"].fillna(0.0)
    df_tot["vta_prom_sin_24h"] = (df_tot["vta_prom_total"] - df_tot["vta_prom_24h"]).clip(lower=0.0)

    tiene_24h = (
        df_tot["24 HORAS"].fillna("NO").str.strip().str.upper()
        if "24 HORAS" in df_tot.columns
        else np.where(df_tot["vta_prom_24h"] > 0, "SI", "NO")
    )

    fact_tot = pd.DataFrame({
        "cod_contable": df_tot["cod_contable"],
        "cod_pos": clean_code(df_tot["CO POS"]) if "CO POS" in df_tot.columns else df_tot["cod_contable"].map(map_cont_to_com).fillna(""),
        "pdv_comercial": df_tot["PDV COMERCIAL"].str.strip() if "PDV COMERCIAL" in df_tot.columns else df_tot["cod_contable"].map(map_cont_to_pdv).fillna(""),
        "nombre_contable": df_tot["NOMBRE CONTABLE"].str.strip() if "NOMBRE CONTABLE" in df_tot.columns else df_tot["cod_contable"].map(map_cont_to_pdv).fillna(""),
        "zona": df_tot["ZONA"].str.strip() if "ZONA" in df_tot.columns else df_tot["cod_contable"].map(map_cont_to_zona).fillna(""),
        "tiene_24_horas": tiene_24h,
        "vta_prom_total": df_tot["vta_prom_total"],
        "vta_prom_24h": df_tot["vta_prom_24h"],
        "vta_prom_sin_24h": df_tot["vta_prom_sin_24h"],
    })
    fact_tot.to_sql("fact_ppto_ventas_totales", ENGINE, if_exists="replace", index=False)

    # 8. Ajustes Manuales (opcional)
    if (BASE_DIR / "ajustes_manuales_pdv.csv").exists():
        df_aj = leer_csv_seguro("ajustes_manuales_pdv.csv")
        df_aj = to_num(df_aj, ["planta_ajustada"])
        cfg_aj = pd.DataFrame({
            "cod_contable": norm_cod_contable(df_aj["cod_contable"]),
            "planta_ajustada": df_aj["planta_ajustada"],
            "admon_ajustado": np.nan,
            "subadmon_ajustado": np.nan,
            "asesor_ajustado": np.nan,
            "auxiliar_ajustado": np.nan,
            "observacion": df_aj["observacion"].fillna("") if "observacion" in df_aj.columns else "",
        }).query("cod_contable != '' and planta_ajustada > 0").drop_duplicates("cod_contable")
        cfg_aj.to_sql("cfg_ajustes_manuales", ENGINE, if_exists="replace", index=False)
