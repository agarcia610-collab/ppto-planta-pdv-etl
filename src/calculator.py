from typing import Optional
import numpy as np
import pandas as pd
from src.config import ModelConfig
from src.database import ENGINE


def _redondeo_planta(valor: float, u_medio: float = 0.20, u_entero: float = 0.60, minimo: float = 2.0) -> float:
    if pd.isna(valor):
        return minimo
    entero = np.floor(valor)
    decimal = valor - entero
    if u_medio <= decimal < u_entero:
        res = entero + 0.5
    elif decimal >= u_entero:
        res = entero + 1.0
    else:
        res = entero
    return max(res, minimo)


def _redondeo_auxiliar(valor: float, umbral: float = 0.60) -> float:
    entero = np.floor(valor)
    decimal = valor - entero
    return entero + 1.0 if decimal > umbral else entero


def _consolidar_medios_por_zona_ciudad(
    zonas: pd.Series,
    ciudades: pd.Series,
    planta_redondeada: np.ndarray,
    raw_diurna: np.ndarray,
    planta_24h: np.ndarray,
    piso_minimo: float,
    tiene_ajuste_manual: pd.Series,
) -> np.ndarray:
    resultado = planta_redondeada.copy().astype(float)
    demanda_exacta_pdv = np.maximum(raw_diurna, piso_minimo) + planta_24h

    df_tmp = pd.DataFrame({
        "zona": zonas.values,
        "ciudad": ciudades.values,
        "planta": resultado,
        "raw_frac": raw_diurna - np.floor(raw_diurna),
        "exacta": demanda_exacta_pdv,
        "manual": tiene_ajuste_manual.values,
    })

    for (_, _), grp in df_tmp.groupby(["zona", "ciudad"]):
        suma_grupo = grp["planta"].sum()
        if np.isclose(suma_grupo % 1.0, 0.5):
            candidatos = grp[(np.isclose(grp["planta"] % 1.0, 0.5)) & (~grp["manual"])]
            if candidatos.empty:
                continue

            suma_exacta_grupo = grp["exacta"].sum()
            if suma_exacta_grupo >= suma_grupo:
                idx_elegido = candidatos["raw_frac"].idxmax()
                resultado[idx_elegido] += 0.5
            else:
                idx_elegido = candidatos["raw_frac"].idxmin()
                min_pdv = piso_minimo + planta_24h[idx_elegido]
                if candidatos.loc[idx_elegido, "raw_frac"] >= 0.40 or (resultado[idx_elegido] - 0.5) < min_pdv:
                    idx_max = candidatos["raw_frac"].idxmax()
                    resultado[idx_max] += 0.5
                else:
                    resultado[idx_elegido] -= 0.5

    return resultado


def _distribuir_cargos_automatico(
    totales: pd.Series,
    pct_aux_series: pd.Series,
    cfg: ModelConfig,
) -> tuple[list, list, list, list]:
    cargo_fijo_base = cfg.admon_fijo + cfg.subadmon_fijo
    adm_l, sub_l, ase_l, aux_l = [], [], [], []
    for total_p, pct_aux in zip(totales, pct_aux_series.fillna(0.0)):
        remanente = total_p - cargo_fijo_base
        if remanente <= 0:
            aux, ase = 0.0, 0.0
        elif pct_aux == 0:
            aux, ase = 0.0, remanente
        else:
            aux = _redondeo_auxiliar(pct_aux * total_p, cfg.umbral_auxiliar)
            ase = total_p - aux - cargo_fijo_base
        adm_l.append(cfg.admon_fijo)
        sub_l.append(cfg.subadmon_fijo)
        ase_l.append(ase)
        aux_l.append(aux)
    return adm_l, sub_l, ase_l, aux_l


def construir_resumen_desde_detalle(df: pd.DataFrame) -> pd.DataFrame:
    return (
        df.groupby(["zona", "ciudad", "municipios_comparten_spn"], as_index=False)
        .agg(
            num_pdv=("punto_de_venta", "count"),
            planta_real=("planta_real_sin_medicos", "sum"),
            planta_ppto_anterior=("ppto_planta_anterior", "sum"),
            ppto_final_base_ppto=("planta_final_base_ppto", "sum"),
            ppto_admon=("ppto_admon", "sum"),
            ppto_subadmon=("ppto_subadmon", "sum"),
            ppto_asesor=("ppto_asesor", "sum"),
            ppto_auxiliar=("ppto_auxiliar", "sum"),
            ppto_final_base_vtar=("planta_final_base_vtar", "sum"),
            vtar_admon=("vtar_admon", "sum"),
            vtar_subadmon=("vtar_subadmon", "sum"),
            vtar_asesor=("vtar_asesor", "sum"),
            vtar_auxiliar=("vtar_auxiliar", "sum"),
        )
        .sort_values(["zona", "ciudad"])
    )


def ejecutar_calculo_desde_bd(
    meta_autoservicio: Optional[float] = None,
    meta_tradicional: Optional[float] = None,
    config: Optional[ModelConfig] = None,
    consolidar_ciudad: Optional[bool] = None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    cfg = config or ModelConfig.from_db(ENGINE)
    if meta_autoservicio is not None:
        cfg.meta_autoservicio = meta_autoservicio
    if meta_tradicional is not None:
        cfg.meta_tradicional = meta_tradicional
    if consolidar_ciudad is not None:
        cfg.consolidar_entero_ciudad = consolidar_ciudad

    dim_pdv = pd.read_sql("SELECT * FROM dim_pdv", ENGINE)
    planta_raw = pd.read_sql("SELECT * FROM fact_planta_activa", ENGINE)
    casos_med = pd.read_sql("SELECT empleado_cc FROM fact_casos_medicos", ENGINE)
    ppto_vta = pd.read_sql("SELECT * FROM fact_ppto_ventas_totales", ENGINE)
    vtas_real = pd.read_sql("SELECT * FROM fact_ventas_reales_12m", ENGINE)
    ppto_ant = pd.read_sql(
        "SELECT cod_com, total_personas_ppto AS ppto_planta_anterior FROM fact_ppto_planta_anterior", ENGINE
    )
    facturas = pd.read_sql("SELECT cod_contable, factura_prom_mes FROM fact_facturas_prom_mes", ENGINE)

    # Garantizar columnas de tendencia incluso si la BD viene de un test sintético mínimo
    for c_t in ["vta_prom_primeros_6m", "vta_prom_ultimos_6m", "vta_prom_ultimos_3m", "vta_prom_ultimos_2m"]:
        if c_t not in vtas_real.columns:
            vtas_real[c_t] = vtas_real["vta_real_prom_mes"]

    cols_aj = [
        "cod_contable", "planta_ajustada", "admon_ajustado",
        "subadmon_ajustado", "asesor_ajustado", "auxiliar_ajustado", "observacion",
    ]
    try:
        ajustes = pd.read_sql("SELECT * FROM cfg_ajustes_manuales", ENGINE)
        for c in cols_aj:
            if c not in ajustes.columns:
                ajustes[c] = "" if c == "observacion" else np.nan
        ajustes = ajustes[cols_aj]
    except Exception:
        ajustes = pd.DataFrame(columns=cols_aj)

    cedulas_medicas = set(casos_med["empleado_cc"].dropna())
    planta_raw["es_caso_medico"] = planta_raw["empleado_cc"].isin(cedulas_medicas)

    total_asignados = (
        planta_raw.groupby("cod_contable", as_index=False)
        .size()
        .rename(columns={"size": "total_asignados_pdv"})
    )

    depurada = planta_raw[(planta_raw["es_movil"] == "NO") & (~planta_raw["es_caso_medico"])]
    piv = (
        depurada.pivot_table(
            index="cod_contable", columns="cargo", values="empleado_cc", aggfunc="count", fill_value=0
        )
        .reset_index()
    )

    cargos_map = {
        "ADMINISTRADOR DE PUNTO DE VENTA": "real_admon",
        "SUBADMINISTRADOR DE PUNTO DE VENTA": "real_subadmon",
        "ASESOR COMERCIAL DE PUNTO DE VENTA": "real_asesor",
        "AUXILIAR COMERCIAL DE PUNTO DE VENTA": "real_auxiliar",
    }
    for col_orig, col_new in cargos_map.items():
        piv[col_new] = piv[col_orig] if col_orig in piv.columns else 0

    piv["planta_real_sin_medicos"] = (
        piv["real_admon"] + piv["real_subadmon"] + piv["real_asesor"] + piv["real_auxiliar"]
    )
    piv["pct_auxiliar"] = np.where(
        piv["planta_real_sin_medicos"] > 0,
        piv["real_auxiliar"] / piv["planta_real_sin_medicos"],
        0.0,
    )

    planta_real = piv[
        [
            "cod_contable", "planta_real_sin_medicos", "real_admon",
            "real_subadmon", "real_asesor", "real_auxiliar", "pct_auxiliar",
        ]
    ].merge(total_asignados, on="cod_contable", how="outer")

    cols_vtas_merge = [
        "cod_com", "vta_real_prom_mes", "vta_prom_primeros_6m",
        "vta_prom_ultimos_6m", "vta_prom_ultimos_3m", "vta_prom_ultimos_2m",
    ]
    df = (
        dim_pdv.merge(
            ppto_vta[["cod_contable", "tiene_24_horas", "vta_prom_sin_24h", "vta_prom_24h"]],
            on="cod_contable",
            how="left",
        )
        .merge(ppto_ant, on="cod_com", how="left")
        .merge(facturas, on="cod_contable", how="left")
        .merge(planta_real, on="cod_contable", how="left")
        .merge(vtas_real[cols_vtas_merge], on="cod_com", how="left")
        .merge(ajustes, on="cod_contable", how="left")
    )

    df = df.rename(columns={"tiene_24_horas": "servicio_24h", "planta_ajustada": "ajuste_manual"})
    meta_unitaria = np.where(df["unidad_negocio"] == "AUTOSERVICIO", cfg.meta_autoservicio, cfg.meta_tradicional)

    tiene_cargos_custom = (
        df["admon_ajustado"].notna()
        & df["subadmon_ajustado"].notna()
        & df["asesor_ajustado"].notna()
        & df["auxiliar_ajustado"].notna()
    )
    suma_cargos_custom = (
        df["admon_ajustado"].fillna(0)
        + df["subadmon_ajustado"].fillna(0)
        + df["asesor_ajustado"].fillna(0)
        + df["auxiliar_ajustado"].fillna(0)
    )
    df["ajuste_manual"] = np.where(tiene_cargos_custom, suma_cargos_custom, df["ajuste_manual"])
    es_manual = df["ajuste_manual"].notna()

    # Escenario 1: Base PPTO de Ventas
    df["ppto_vta_sin_24h"] = df["vta_prom_sin_24h"].fillna(0.0)
    df["ppto_vta_24h"] = df["vta_prom_24h"].fillna(0.0)
    df["ppto_vta_total_mes"] = df["ppto_vta_sin_24h"] + df["ppto_vta_24h"]
    raw_ppto = (df["ppto_vta_sin_24h"] / meta_unitaria).to_numpy()
    planta_diurna_ppto = np.array([
        _redondeo_planta(v, cfg.umbral_medio, cfg.umbral_entero, cfg.planta_minima) for v in raw_ppto
    ])
    planta_24h_ppto = np.where(df["ppto_vta_24h"] == 0, 0.0, cfg.recargo_24h)
    calc_ppto_inicial = planta_diurna_ppto + planta_24h_ppto

    # Escenario 2: Base Venta Real Promedio 12 Meses
    vta_real_tot = df["vta_real_prom_mes"].fillna(0.0)
    df["vta_real_prom_mes"] = vta_real_tot
    df["vta_prom_primeros_6m"] = df["vta_prom_primeros_6m"].fillna(vta_real_tot)
    df["vta_prom_ultimos_6m"] = df["vta_prom_ultimos_6m"].fillna(vta_real_tot)
    df["vta_prom_ultimos_3m"] = df["vta_prom_ultimos_3m"].fillna(vta_real_tot)
    df["vta_prom_ultimos_2m"] = df["vta_prom_ultimos_2m"].fillna(vta_real_tot)

    df["vta_real_24h"] = np.where(
        (df["servicio_24h"] == "NO") | (df["ppto_vta_sin_24h"] == 0),
        0.0,
        vta_real_tot * df["ppto_vta_24h"] / df["ppto_vta_sin_24h"],
    )
    df["vta_real_sin_24h"] = vta_real_tot - df["vta_real_24h"]
    raw_vtar = (df["vta_real_sin_24h"] / meta_unitaria).to_numpy()
    planta_diurna_vtar = np.array([
        _redondeo_planta(v, cfg.umbral_medio, cfg.umbral_entero, cfg.planta_minima) for v in raw_vtar
    ])
    planta_24h_vtar = np.where(df["vta_real_24h"] == 0, 0.0, cfg.recargo_24h)
    calc_vtar_inicial = planta_diurna_vtar + planta_24h_vtar

    # Sugeridos automáticos consolidados por Zona-Ciudad (sin intervención manual, para referencia limpia en UI)
    sin_manual = pd.Series(False, index=df.index)
    if cfg.consolidar_entero_ciudad:
        sug_ppto_auto = _consolidar_medios_por_zona_ciudad(
            df["zona"], df["ciudad"], calc_ppto_inicial, raw_ppto, planta_24h_ppto, cfg.planta_minima, sin_manual
        )
        sug_vtar_auto = _consolidar_medios_por_zona_ciudad(
            df["zona"], df["ciudad"], calc_vtar_inicial, raw_vtar, planta_24h_vtar, cfg.planta_minima, sin_manual
        )

        ppto_pre = np.where(es_manual, df["ajuste_manual"].fillna(0), calc_ppto_inicial)
        vtar_pre = np.where(es_manual, df["ajuste_manual"].fillna(0), calc_vtar_inicial)
        ppto_consolidado = _consolidar_medios_por_zona_ciudad(
            df["zona"], df["ciudad"], ppto_pre, raw_ppto, planta_24h_ppto, cfg.planta_minima, es_manual
        )
        vtar_consolidado = _consolidar_medios_por_zona_ciudad(
            df["zona"], df["ciudad"], vtar_pre, raw_vtar, planta_24h_vtar, cfg.planta_minima, es_manual
        )

        df["planta_calc_ppto"] = sug_ppto_auto
        df["planta_calc_vtar"] = sug_vtar_auto
        df["planta_final_base_ppto"] = ppto_consolidado
        df["planta_final_base_vtar"] = vtar_consolidado
    else:
        df["planta_calc_ppto"] = calc_ppto_inicial
        df["planta_calc_vtar"] = calc_vtar_inicial
        df["planta_final_base_ppto"] = np.where(es_manual, df["ajuste_manual"], calc_ppto_inicial)
        df["planta_final_base_vtar"] = np.where(es_manual, df["ajuste_manual"], calc_vtar_inicial)

    # Cargos automáticos puros por escenario (sirven para botones rápidos en el Modal Dual)
    s_p_adm, s_p_sub, s_p_ase, s_p_aux = _distribuir_cargos_automatico(df["planta_calc_ppto"], df["pct_auxiliar"], cfg)
    df["sug_ppto_admon"], df["sug_ppto_subadmon"], df["sug_ppto_asesor"], df["sug_ppto_auxiliar"] = s_p_adm, s_p_sub, s_p_ase, s_p_aux

    s_v_adm, s_v_sub, s_v_ase, s_v_aux = _distribuir_cargos_automatico(df["planta_calc_vtar"], df["pct_auxiliar"], cfg)
    df["sug_vtar_admon"], df["sug_vtar_subadmon"], df["sug_vtar_asesor"], df["sug_vtar_auxiliar"] = s_v_adm, s_v_sub, s_v_ase, s_v_aux

    # Distribución de Cargos Finales (Aprobados)
    cargo_fijo_base = cfg.admon_fijo + cfg.subadmon_fijo
    for prefijo, col_total in [("ppto", "planta_final_base_ppto"), ("vtar", "planta_final_base_vtar")]:
        adm_list, sub_list, ase_list, aux_list = [], [], [], []
        for idx, (total_p, pct_aux) in enumerate(zip(df[col_total], df["pct_auxiliar"].fillna(0.0))):
            if tiene_cargos_custom.iloc[idx]:
                adm = float(df["admon_ajustado"].iloc[idx])
                sub = float(df["subadmon_ajustado"].iloc[idx])
                ase = float(df["asesor_ajustado"].iloc[idx])
                aux = float(df["auxiliar_ajustado"].iloc[idx])
            else:
                adm = cfg.admon_fijo
                sub = cfg.subadmon_fijo
                remanente = total_p - cargo_fijo_base
                if remanente <= 0:
                    aux, ase = 0.0, 0.0
                elif pct_aux == 0:
                    aux, ase = 0.0, remanente
                else:
                    aux = _redondeo_auxiliar(pct_aux * total_p, cfg.umbral_auxiliar)
                    ase = total_p - aux - cargo_fijo_base

            adm_list.append(adm)
            sub_list.append(sub)
            ase_list.append(ase)
            aux_list.append(aux)

        df[f"{prefijo}_admon"] = adm_list
        df[f"{prefijo}_subadmon"] = sub_list
        df[f"{prefijo}_asesor"] = ase_list
        df[f"{prefijo}_auxiliar"] = aux_list

    # Indicadores Analíticos de Dinámica Comercial (12M, 6M, 2M y Brecha vs PPTO)
    df["tendencia_6m_pct"] = np.where(
        df["vta_prom_primeros_6m"] > 0,
        np.round(((df["vta_prom_ultimos_6m"] - df["vta_prom_primeros_6m"]) / df["vta_prom_primeros_6m"]) * 100.0, 1),
        0.0,
    )
    df["impulso_2m_pct"] = np.where(
        df["vta_real_prom_mes"] > 0,
        np.round(((df["vta_prom_ultimos_2m"] - df["vta_real_prom_mes"]) / df["vta_real_prom_mes"]) * 100.0, 1),
        0.0,
    )
    df["brecha_vta_vs_ppto_pct"] = np.where(
        df["ppto_vta_total_mes"] > 0,
        np.round(((df["vta_real_prom_mes"] - df["ppto_vta_total_mes"]) / df["ppto_vta_total_mes"]) * 100.0, 1),
        0.0,
    )
    df["brecha_planta_ppto_vs_vtar"] = df["planta_calc_ppto"] - df["planta_calc_vtar"]

    # Clasificación Gerencial de Cuadrante Comercial
    cond_vta_supera_ppto = (df["vta_real_prom_mes"] > df["ppto_vta_total_mes"] * 1.02) & (df["ppto_vta_total_mes"] > 0)
    cond_aceleracion_reciente = (df["impulso_2m_pct"] >= 6.0) | (df["tendencia_6m_pct"] >= 6.0)
    cond_enfriamiento = (df["tendencia_6m_pct"] <= -6.0) | (df["impulso_2m_pct"] <= -8.0)

    df["diagnostico_comercial"] = np.select(
        [cond_vta_supera_ppto, cond_aceleracion_reciente, cond_enfriamiento],
        ["VENTA_SUPERA_PPTO", "ACELERACION_COMERCIAL", "ENFRIAMIENTO_RIESGO_PYG"],
        default="ESTABLE_ALINEADO",
    )

    df_resumen = construir_resumen_desde_detalle(df)
    return df, df_resumen


def materializar_resultados_en_bd(config: Optional[ModelConfig] = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    df_det, df_res = ejecutar_calculo_desde_bd(config=config)
    df_det.to_sql("out_resultado_ppto_pdv", ENGINE, if_exists="replace", index=False)
    return df_det, df_res


def leer_resultados_persistidos_bd() -> tuple[pd.DataFrame, pd.DataFrame]:
    try:
        df_det = pd.read_sql("SELECT * FROM out_resultado_ppto_pdv", ENGINE)
        if not df_det.empty and "diagnostico_comercial" in df_det.columns:
            return df_det, construir_resumen_desde_detalle(df_det)
    except Exception:
        pass
    return materializar_resultados_en_bd()
