import numpy as np
import pandas as pd
from src.database import ENGINE


def _redondeo_planta(valor: float, u_medio: float = 0.20, u_entero: float = 0.60, minimo: float = 2.0) -> float:
    """Regla de redondeo operativo: [0.20, 0.60) -> +0.5; >=0.60 -> +1.0; piso mínimo = 2.0."""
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


def _redondeo_auxiliar(valor: float) -> float:
    """Regla de redondeo para auxiliares: sube al entero si la fracción es > 0.60."""
    entero = np.floor(valor)
    decimal = valor - entero
    return entero + 1.0 if decimal > 0.60 else entero


def ejecutar_calculo_desde_bd(
    meta_autoservicio: float = 45000.0,
    meta_tradicional: float = 37000.0,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Lee las tablas SQL, ejecuta ambos escenarios presupuestales y distribuye cargos."""
    # 1. Lectura desde tablas relacionales
    dim_pdv = pd.read_sql("SELECT * FROM dim_pdv", ENGINE)
    planta_raw = pd.read_sql("SELECT * FROM fact_planta_activa", ENGINE)
    casos_med = pd.read_sql("SELECT empleado_cc FROM fact_casos_medicos", ENGINE)
    ppto_vta = pd.read_sql("SELECT * FROM fact_ppto_ventas_totales", ENGINE)
    vtas_real = pd.read_sql("SELECT * FROM fact_ventas_reales_12m", ENGINE)
    ppto_ant = pd.read_sql("SELECT cod_com, total_personas_ppto AS ppto_planta_anterior FROM fact_ppto_planta_anterior", ENGINE)
    facturas = pd.read_sql("SELECT cod_contable, factura_prom_mes FROM fact_facturas_prom_mes", ENGINE)

    # Ajustes manuales (si la tabla existe y tiene registros)
    try:
        ajustes = pd.read_sql("SELECT cod_contable, planta_ajustada FROM cfg_ajustes_manuales", ENGINE)
    except Exception:
        ajustes = pd.DataFrame(columns=["cod_contable", "planta_ajustada"])

    # 2. Depuración de Planta Real (filtra móviles = NO y excluye casos médicos)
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
        ["cod_contable", "planta_real_sin_medicos", "real_admon", "real_subadmon", "real_asesor", "real_auxiliar", "pct_auxiliar"]
    ].merge(total_asignados, on="cod_contable", how="outer")

    # 3. Consolidación sobre Maestro PDV
    df = (
        dim_pdv.merge(
            ppto_vta[["cod_contable", "tiene_24_horas", "vta_prom_sin_24h", "vta_prom_24h"]],
            on="cod_contable",
            how="left",
        )
        .merge(ppto_ant, on="cod_com", how="left")
        .merge(facturas, on="cod_contable", how="left")
        .merge(planta_real, on="cod_contable", how="left")
        .merge(vtas_real[["cod_com", "vta_real_prom_mes"]], on="cod_com", how="left")
        .merge(ajustes, on="cod_contable", how="left")
    )

    df = df.rename(columns={"tiene_24_horas": "servicio_24h", "planta_ajustada": "ajuste_manual"})
    meta_unitaria = np.where(df["unidad_negocio"] == "AUTOSERVICIO", meta_autoservicio, meta_tradicional)

    # 4. Escenario 1: Base PPTO de Ventas
    df["ppto_vta_sin_24h"] = df["vta_prom_sin_24h"].fillna(0.0)
    df["ppto_vta_24h"] = df["vta_prom_24h"].fillna(0.0)
    planta_diurna_ppto = [_redondeo_planta(v) for v in (df["ppto_vta_sin_24h"] / meta_unitaria)]
    planta_24h_ppto = np.where(df["ppto_vta_24h"] == 0, 0.0, 1.0)
    df["planta_calc_ppto"] = np.array(planta_diurna_ppto) + planta_24h_ppto

    # 5. Escenario 2: Base Venta Real Promedio 12 Meses
    vta_real_tot = df["vta_real_prom_mes"].fillna(0.0)
    df["vta_real_24h"] = np.where(
        (df["servicio_24h"] == "NO") | (df["ppto_vta_sin_24h"] == 0),
        0.0,
        vta_real_tot * df["ppto_vta_24h"] / df["ppto_vta_sin_24h"],
    )
    df["vta_real_sin_24h"] = vta_real_tot - df["vta_real_24h"]
    planta_diurna_vtar = [_redondeo_planta(v) for v in (df["vta_real_sin_24h"] / meta_unitaria)]
    planta_24h_vtar = np.where(df["vta_real_24h"] == 0, 0.0, 1.0)
    df["planta_calc_vtar"] = np.array(planta_diurna_vtar) + planta_24h_vtar

    # 6. Aplicación de Ajustes Manuales
    df["planta_final_base_ppto"] = np.where(df["ajuste_manual"].notna(), df["ajuste_manual"], df["planta_calc_ppto"])
    df["planta_final_base_vtar"] = np.where(df["ajuste_manual"].notna(), df["ajuste_manual"], df["planta_calc_vtar"])

    # 7. Distribución de Cargos (ADMON, SUB-ADMON, ASESOR, AUXILIAR)
    for prefijo, col_total in [("ppto", "planta_final_base_ppto"), ("vtar", "planta_final_base_vtar")]:
        df[f"{prefijo}_admon"] = 1.0
        df[f"{prefijo}_subadmon"] = 1.0
        aux_list, ase_list = [], []

        for total_p, pct_aux in zip(df[col_total], df["pct_auxiliar"].fillna(0.0)):
            remanente = total_p - 2.0
            if remanente <= 0:
                aux, ase = 0.0, 0.0
            elif pct_aux == 0:
                aux, ase = 0.0, remanente
            else:
                aux = _redondeo_auxiliar(pct_aux * total_p)
                ase = total_p - aux - 2.0
            aux_list.append(aux)
            ase_list.append(ase)

        df[f"{prefijo}_auxiliar"] = aux_list
        df[f"{prefijo}_asesor"] = ase_list

    # 8. Resumen Agrupado por Zona / Ciudad / SPN
    df_resumen = (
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

    return df, df_resumen