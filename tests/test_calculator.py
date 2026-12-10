import numpy as np
import pandas as pd
import pytest
from sqlalchemy import create_engine, text

import src.calculator as calc
from src.calculator import _redondeo_auxiliar, _redondeo_planta, ejecutar_calculo_desde_bd


# =====================================================================
# 1. PRUEBAS UNITARIAS: REGLAS MATEMÁTICAS Y FRONTERAS DE REDONDEO
# =====================================================================

@pytest.mark.parametrize(
    "valor_entrada, esperado",
    [
        (np.nan, 2.0),   # Valores nulos -> piso mínimo operativo de 2.0
        (0.0, 2.0),      # Tienda sin ventas -> piso mínimo de 2.0
        (1.85, 2.0),     # Redondea a 2.0, respeta piso mínimo
        (2.19, 2.0),     # Fracción < 0.20 -> trunca al entero (2.0)
        (2.20, 2.5),     # Frontera exacta inferior medio tiempo (>= 0.20 -> +0.5)
        (2.59, 2.5),     # Límite superior medio tiempo (< 0.60 -> +0.5)
        (2.60, 3.0),     # Frontera exacta tiempo completo (>= 0.60 -> +1.0)
        (3.95, 4.0),     # Fracción alta -> sube al siguiente entero
    ],
)
def test_redondeo_planta_umbrales_y_piso_minimo(valor_entrada, esperado):
    assert _redondeo_planta(valor_entrada) == esperado


@pytest.mark.parametrize(
    "valor_entrada, esperado",
    [
        (0.0, 0.0),
        (0.60, 0.0),     # Regla estricta (> 0.60, no >=): 0.60 exacto se queda en 0
        (0.61, 1.0),     # Supera 0.60 -> sube a 1 auxiliar
        (1.59, 1.0),     # Trunca a 1 auxiliar
        (1.61, 2.0),     # Supera 0.60 -> sube a 2 auxiliares
    ],
)
def test_redondeo_auxiliar_regla_estricta_060(valor_entrada, esperado):
    assert _redondeo_auxiliar(valor_entrada) == esperado


# =====================================================================
# 2. PRUEBA DE INTEGRACIÓN: MOTOR COMPLETO CON BD SINTÉTICA AISLADA
# =====================================================================

@pytest.fixture
def mock_db_engine(tmp_path, monkeypatch):
    """Crea una BD SQLite temporal con datos sintéticos (cero datos reales de la empresa)."""
    db_file = tmp_path / "test_synthetic.db"
    test_engine = create_engine(f"sqlite:///{db_file}", future=True)

    # Cargar el esquema oficial del proyecto
    with open("sql/schema.sql", "r", encoding="utf-8") as f:
        ddl = f.read()

    with test_engine.begin() as conn:
        for stmt in ddl.split(";"):
            if stmt.strip():
                conn.execute(text(stmt.strip()))

    # Poblar 3 PDVs sintéticos que cubren todos los escenarios críticos:
    # - PDV 001 (TRADICIONAL, sin 24h): Venta baja -> valida piso mínimo (2.0) y exclusión médica.
    # - PDV 002 (AUTOSERVICIO, con 24h): Venta alta + turno 24h + proporción histórica de auxiliares.
    # - PDV 003 (TRADICIONAL, sin 24h): Con ajuste manual que sobreescribe el cálculo matemático.
    pd.DataFrame([
        {
            "cod_contable": "001", "cod_com": "A01", "punto_de_venta": "PDV Centro",
            "sector": "S1", "ciudad": "Barranquilla", "zona": "ZONA NORTE",
            "municipios_comparten_spn": "Barranquilla", "centro_costos": "101",
            "unidad_negocio": "TRADICIONAL", "sede": "COSTA",
        },
        {
            "cod_contable": "002", "cod_com": "A02", "punto_de_venta": "Plus Norte 24H",
            "sector": "S1", "ciudad": "Barranquilla", "zona": "ZONA NORTE",
            "municipios_comparten_spn": "Barranquilla", "centro_costos": "102",
            "unidad_negocio": "AUTOSERVICIO", "sede": "COSTA",
        },
        {
            "cod_contable": "003", "cod_com": "A03", "punto_de_venta": "PDV Sur Ajustado",
            "sector": "S2", "ciudad": "Soledad", "zona": "ZONA NORTE",
            "municipios_comparten_spn": "Barranquilla - Soledad", "centro_costos": "103",
            "unidad_negocio": "TRADICIONAL", "sede": "COSTA",
        },
    ]).to_sql("dim_pdv", test_engine, if_exists="append", index=False)

    # Planta activa:
    # En 001 hay 3 personas, pero CC_MEDICO está en casos médicos -> planta real depurada = 2
    # En 002 hay 5 personas fijas (1 Admon, 1 Sub, 1 Asesor, 2 Auxiliares -> pct_auxiliar = 2/5 = 0.40)
    pd.DataFrame([
        {"cod_contable": "001", "descripcion_co": "PDV 1", "cargo": "ADMINISTRADOR DE PUNTO DE VENTA", "empleado_cc": "1001", "es_movil": "NO"},
        {"cod_contable": "001", "descripcion_co": "PDV 1", "cargo": "SUBADMINISTRADOR DE PUNTO DE VENTA", "empleado_cc": "1002", "es_movil": "NO"},
        {"cod_contable": "001", "descripcion_co": "PDV 1", "cargo": "ASESOR COMERCIAL DE PUNTO DE VENTA", "empleado_cc": "CC_MEDICO", "es_movil": "NO"},
        {"cod_contable": "002", "descripcion_co": "PDV 2", "cargo": "ADMINISTRADOR DE PUNTO DE VENTA", "empleado_cc": "2001", "es_movil": "NO"},
        {"cod_contable": "002", "descripcion_co": "PDV 2", "cargo": "SUBADMINISTRADOR DE PUNTO DE VENTA", "empleado_cc": "2002", "es_movil": "NO"},
        {"cod_contable": "002", "descripcion_co": "PDV 2", "cargo": "ASESOR COMERCIAL DE PUNTO DE VENTA", "empleado_cc": "2003", "es_movil": "NO"},
        {"cod_contable": "002", "descripcion_co": "PDV 2", "cargo": "AUXILIAR COMERCIAL DE PUNTO DE VENTA", "empleado_cc": "2004", "es_movil": "NO"},
        {"cod_contable": "002", "descripcion_co": "PDV 2", "cargo": "AUXILIAR COMERCIAL DE PUNTO DE VENTA", "empleado_cc": "2005", "es_movil": "NO"},
        {"cod_contable": "002", "descripcion_co": "PDV 2", "cargo": "ASESOR COMERCIAL DE PUNTO DE VENTA", "empleado_cc": "2006_MOVIL", "es_movil": "SI"},
    ]).to_sql("fact_planta_activa", test_engine, if_exists="append", index=False)

    pd.DataFrame([
        {"empleado_cc": "CC_MEDICO", "pdv": "PDV 1", "cod_pdv": "001", "flujo_seguimiento_asana": "Restriccion", "ciudad": "Barranquilla", "zona": "ZONA NORTE"}
    ]).to_sql("fact_casos_medicos", test_engine, if_exists="append", index=False)

    # Presupuesto de Ventas:
    # - 001 (Tradicional, meta 37,000): 40,000 / 37,000 = 1.081 -> piso mínimo = 2.0
    # - 002 (Autoservicio, meta 45,000): 180,000 sin 24h (180k/45k = 4.0) + 30,000 en 24h (+1.0) -> Total = 5.0
    # - 003 (Tradicional, meta 37,000): 111,000 / 37,000 = 3.0 -> pero tendrá ajuste manual a 4.5
    pd.DataFrame([
        {"cod_contable": "001", "cod_pos": "P1", "pdv_comercial": "PDV 1", "nombre_contable": "PDV 1", "zona": "ZN", "tiene_24_horas": "NO", "vta_prom_total": 40000.0, "vta_prom_24h": 0.0, "vta_prom_sin_24h": 40000.0},
        {"cod_contable": "002", "cod_pos": "P2", "pdv_comercial": "PDV 2", "nombre_contable": "PDV 2", "zona": "ZN", "tiene_24_horas": "SI", "vta_prom_total": 210000.0, "vta_prom_24h": 30000.0, "vta_prom_sin_24h": 180000.0},
        {"cod_contable": "003", "cod_pos": "P3", "pdv_comercial": "PDV 3", "nombre_contable": "PDV 3", "zona": "ZN", "tiene_24_horas": "NO", "vta_prom_total": 111000.0, "vta_prom_24h": 0.0, "vta_prom_sin_24h": 111000.0},
    ]).to_sql("fact_ppto_ventas_totales", test_engine, if_exists="append", index=False)

    pd.DataFrame([
        {"cod_com": "A01", "mostrador": "A01-PDV1", "vta_real_prom_mes": 38000.0},
        {"cod_com": "A02", "mostrador": "A02-PDV2", "vta_real_prom_mes": 210000.0},
        {"cod_com": "A03", "mostrador": "A03-PDV3", "vta_real_prom_mes": 100000.0},
    ]).to_sql("fact_ventas_reales_12m", test_engine, if_exists="append", index=False)

    pd.DataFrame([
        {"cod_com": "A01", "punto_de_venta": "PDV 1", "sector": "S1", "ciudad": "BAQ", "zona": "ZN", "ppto_admon": 1, "ppto_subadmon": 1, "ppto_asesor": 0, "ppto_auxiliar": 0, "total_personas_ppto": 2.0},
    ]).to_sql("fact_ppto_planta_anterior", test_engine, if_exists="append", index=False)

    pd.DataFrame([
        {"cod_contable": "001", "cod_pos": "P1", "pdv": "PDV 1", "tipo_negocio": "TRAD", "factura_prom_mes": 1500.0},
    ]).to_sql("fact_facturas_prom_mes", test_engine, if_exists="append", index=False)

    pd.DataFrame([
        {"cod_contable": "003", "planta_ajustada": 4.5, "observacion": "Refuerzo comercial aprobado"},
    ]).to_sql("cfg_ajustes_manuales", test_engine, if_exists="append", index=False)

    # Redirigir el motor de src.calculator hacia nuestra BD sintética temporal
    monkeypatch.setattr(calc, "ENGINE", test_engine)
    return test_engine


def test_motor_completo_reglas_negocio(mock_db_engine):
    df_det, df_res = ejecutar_calculo_desde_bd(meta_autoservicio=45000.0, meta_tradicional=37000.0)
    df_det = df_det.set_index("cod_contable")

    # 1. Validación PDV 001: Exclusión médica y piso mínimo operativo (2.0)
    assert df_det.loc["001", "total_asignados_pdv"] == 3
    assert df_det.loc["001", "planta_real_sin_medicos"] == 2
    assert df_det.loc["001", "planta_final_base_ppto"] == 2.0
    assert df_det.loc["001", "ppto_admon"] == 1.0
    assert df_det.loc["001", "ppto_subadmon"] == 1.0
    assert df_det.loc["001", "ppto_asesor"] == 0.0
    assert df_det.loc["001", "ppto_auxiliar"] == 0.0

    # 2. Validación PDV 002: Autoservicio + recargo 24H (+1.0) + exclusión móvil + reparto de auxiliares
    # Planta real sin móviles ni médicos = 5 (2 auxiliares -> pct_auxiliar = 0.40)
    # Planta calculada = (180,000 / 45,000) + 1.0 (24h) = 5.0
    # Auxiliares = redondeo_060(0.40 * 5.0 = 2.0) -> 2.0; Asesores = 5.0 - 2.0 (aux) - 2.0 (admon/sub) = 1.0
    assert df_det.loc["002", "planta_real_sin_medicos"] == 5
    assert df_det.loc["002", "planta_calc_ppto"] == 5.0
    assert df_det.loc["002", "ppto_auxiliar"] == 2.0
    assert df_det.loc["002", "ppto_asesor"] == 1.0

    # 3. Validación PDV 003: Sobreescritura por Ajuste Manual (de 3.0 calculado pasa a 4.5 ajustado)
    assert df_det.loc["003", "planta_calc_ppto"] == 3.0
    assert df_det.loc["003", "planta_final_base_ppto"] == 4.5
    assert df_det.loc["003", "ppto_asesor"] == 2.5  # Sin auxiliares históricos, todo el remanente (4.5 - 2) va a asesor

    # 4. Validación Resumen Agrupado (Barranquilla tiene 2 PDVs, Soledad tiene 1 PDV)
    assert len(df_res) == 2
    assert df_res["ppto_final_base_ppto"].sum() == 11.5  # 2.0 + 5.0 + 4.5