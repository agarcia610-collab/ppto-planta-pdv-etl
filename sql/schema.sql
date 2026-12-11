CREATE TABLE IF NOT EXISTS dim_pdv (
    cod_contable VARCHAR(15) PRIMARY KEY,
    cod_com VARCHAR(15) NOT NULL,
    punto_de_venta VARCHAR(150),
    sector VARCHAR(100),
    ciudad VARCHAR(100),
    zona VARCHAR(100),
    municipios_comparten_spn VARCHAR(255),
    centro_costos VARCHAR(30),
    unidad_negocio VARCHAR(50),
    sede VARCHAR(80)
);

CREATE TABLE IF NOT EXISTS fact_planta_activa (
    cod_contable VARCHAR(15),
    descripcion_co VARCHAR(150),
    cargo VARCHAR(120),
    empleado_cc VARCHAR(30),
    es_movil VARCHAR(5)
);

CREATE TABLE IF NOT EXISTS fact_casos_medicos (
    empleado_cc VARCHAR(30) PRIMARY KEY,
    pdv VARCHAR(150),
    cod_pdv VARCHAR(15),
    flujo_seguimiento_asana TEXT,
    ciudad VARCHAR(100),
    zona VARCHAR(100)
);

CREATE TABLE IF NOT EXISTS fact_ppto_planta_anterior (
    cod_com VARCHAR(15) PRIMARY KEY,
    punto_de_venta VARCHAR(150),
    sector VARCHAR(100),
    ciudad VARCHAR(100),
    zona VARCHAR(100),
    ppto_admon NUMERIC(10,2),
    ppto_subadmon NUMERIC(10,2),
    ppto_asesor NUMERIC(10,2),
    ppto_auxiliar NUMERIC(10,2),
    total_personas_ppto NUMERIC(10,2)
);

CREATE TABLE IF NOT EXISTS fact_ventas_reales_12m (
    cod_com VARCHAR(15) PRIMARY KEY,
    mostrador VARCHAR(200),
    vta_real_prom_mes NUMERIC(18,4),
    vta_prom_primeros_6m NUMERIC(18,4),
    vta_prom_ultimos_6m NUMERIC(18,4),
    vta_prom_ultimos_3m NUMERIC(18,4),
    vta_prom_ultimos_2m NUMERIC(18,4)
);

CREATE TABLE IF NOT EXISTS fact_facturas_prom_mes (
    cod_contable VARCHAR(15) PRIMARY KEY,
    cod_pos VARCHAR(15),
    pdv VARCHAR(150),
    tipo_negocio VARCHAR(80),
    factura_prom_mes NUMERIC(14,4)
);

CREATE TABLE IF NOT EXISTS fact_ppto_ventas_totales (
    cod_contable VARCHAR(15) PRIMARY KEY,
    cod_pos VARCHAR(15),
    pdv_comercial VARCHAR(200),
    nombre_contable VARCHAR(150),
    zona VARCHAR(100),
    tiene_24_horas VARCHAR(5),
    vta_prom_total NUMERIC(18,4),
    vta_prom_24h NUMERIC(18,4),
    vta_prom_sin_24h NUMERIC(18,4)
);

CREATE TABLE IF NOT EXISTS fact_ppto_ventas_24h (
    cod_contable VARCHAR(15) PRIMARY KEY,
    cod_pos VARCHAR(15),
    pdv_comercial VARCHAR(200),
    vta_prom_24h_bruta NUMERIC(18,4),
    cerrado_24h BOOLEAN DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS cfg_ajustes_manuales (
    cod_contable VARCHAR(15) PRIMARY KEY,
    planta_ajustada NUMERIC(10,2),
    observacion TEXT,
    fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS out_resultado_ppto_pdv (
    cod_contable VARCHAR(15) PRIMARY KEY,
    cod_com VARCHAR(15),
    zona VARCHAR(100),
    ciudad VARCHAR(100),
    municipios_comparten_spn VARCHAR(255),
    punto_de_venta VARCHAR(150),
    unidad_negocio VARCHAR(50),
    servicio_24h VARCHAR(5),
    ppto_planta_anterior NUMERIC(10,2),
    factura_prom_mes NUMERIC(14,4),
    total_asignados_pdv INTEGER,
    planta_real_sin_medicos INTEGER,
    ppto_vta_sin_24h NUMERIC(18,4),
    ppto_vta_24h NUMERIC(18,4),
    planta_calc_ppto NUMERIC(10,2),
    vta_real_sin_24h NUMERIC(18,4),
    vta_real_24h NUMERIC(18,4),
    planta_calc_vtar NUMERIC(10,2),
    ajuste_manual NUMERIC(10,2),
    planta_final_base_ppto NUMERIC(10,2),
    ppto_admon NUMERIC(10,2),
    ppto_subadmon NUMERIC(10,2),
    ppto_asesor NUMERIC(10,2),
    ppto_auxiliar NUMERIC(10,2),
    planta_final_base_vtar NUMERIC(10,2),
    vtar_admon NUMERIC(10,2),
    vtar_subadmon NUMERIC(10,2),
    vtar_asesor NUMERIC(10,2),
    vtar_auxiliar NUMERIC(10,2),
    fecha_corrida TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS hist_versiones_ppto (
    version_id VARCHAR(60) PRIMARY KEY,
    anio_ppto INTEGER NOT NULL,
    nombre_version VARCHAR(120) NOT NULL,
    meta_autoservicio NUMERIC(14,2),
    meta_tradicional NUMERIC(14,2),
    total_pdvs INTEGER,
    planta_real_momento NUMERIC(12,2),
    planta_aprobada_ppto NUMERIC(12,2),
    planta_aprobada_vtar NUMERIC(12,2),
    comentario TEXT,
    fecha_congelamiento TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS hist_presupuesto_pdv (
    version_id VARCHAR(60) NOT NULL,
    anio_ppto INTEGER NOT NULL,
    cod_contable VARCHAR(15) NOT NULL,
    cod_com VARCHAR(15),
    zona VARCHAR(100),
    ciudad VARCHAR(100),
    punto_de_venta VARCHAR(150),
    unidad_negocio VARCHAR(50),
    servicio_24h VARCHAR(5),
    vta_ppto_total NUMERIC(18,4),
    vta_real_12m NUMERIC(18,4),
    planta_real_sin_medicos NUMERIC(10,2),
    planta_calc_ppto NUMERIC(10,2),
    ajuste_manual NUMERIC(10,2),
    planta_final_aprobada NUMERIC(10,2),
    admon NUMERIC(10,2),
    subadmon NUMERIC(10,2),
    asesor NUMERIC(10,2),
    auxiliar NUMERIC(10,2),
    PRIMARY KEY (version_id, cod_contable)
);

CREATE TABLE IF NOT EXISTS cfg_ajustes_manuales (
    cod_contable VARCHAR(15) PRIMARY KEY,
    planta_ajustada NUMERIC(10,2),
    admon_ajustado NUMERIC(10,2),
    subadmon_ajustado NUMERIC(10,2),
    asesor_ajustado NUMERIC(10,2),
    auxiliar_ajustado NUMERIC(10,2),
    observacion TEXT,
    fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS cfg_parametros_modelo (
    id INTEGER PRIMARY KEY,
    anio_presupuesto INTEGER NOT NULL DEFAULT 2026,
    meta_autoservicio NUMERIC(14,2) NOT NULL DEFAULT 45000.0,
    meta_tradicional NUMERIC(14,2) NOT NULL DEFAULT 37000.0,
    planta_minima NUMERIC(10,2) NOT NULL DEFAULT 2.0,
    umbral_medio NUMERIC(6,2) NOT NULL DEFAULT 0.20,
    umbral_entero NUMERIC(6,2) NOT NULL DEFAULT 0.60,
    umbral_auxiliar NUMERIC(6,2) NOT NULL DEFAULT 0.60,
    recargo_24h NUMERIC(10,2) NOT NULL DEFAULT 1.0,
    consolidar_entero_ciudad BOOLEAN DEFAULT TRUE,
    fecha_ultimo_calculo TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);


-- ============================================================================
-- MÓDULO SUPERNUMERARIOS (SPN): REGLAS POR PDV, BOLSA CONGELADA E HISTÓRICO
-- ============================================================================

CREATE TABLE IF NOT EXISTS cfg_spn_pdv_reglas (
    cod_contable VARCHAR(15) PRIMARY KEY,
    municipios_comparten_spn VARCHAR(250),
    activo_operacion BOOLEAN DEFAULT TRUE,
    participa_distribucion BOOLEAN DEFAULT TRUE,
    observacion TEXT,
    fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS cfg_spn_bolsa_congelada (
    cluster_id VARCHAR(300) PRIMARY KEY,
    zona VARCHAR(100),
    municipios_comparten_spn VARCHAR(250),
    spn_admon_ppto NUMERIC(10,2) DEFAULT 0,
    spn_asesor_ppto NUMERIC(10,2) DEFAULT 0,
    spn_auxiliar_ppto NUMERIC(10,2) DEFAULT 0,
    spn_admon_vtar NUMERIC(10,2) DEFAULT 0,
    spn_asesor_vtar NUMERIC(10,2) DEFAULT 0,
    spn_auxiliar_vtar NUMERIC(10,2) DEFAULT 0,
    usar_bolsa_congelada BOOLEAN DEFAULT TRUE,
    fecha_congelamiento TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS hist_spn_versiones (
    version_id VARCHAR(60) PRIMARY KEY,
    anio_ppto INTEGER NOT NULL,
    nombre_version VARCHAR(120) NOT NULL,
    factor_spn NUMERIC(10,4),
    total_spn_ppto NUMERIC(10,2),
    total_spn_vtar NUMERIC(10,2),
    pdvs_activos INTEGER,
    pdvs_excluidos_dist INTEGER,
    comentario TEXT,
    fecha_congelamiento TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS hist_spn_detalle (
    version_id VARCHAR(60),
    zona VARCHAR(100),
    municipios_comparten_spn VARCHAR(250),
    pdvs_totales INTEGER,
    pdvs_participantes INTEGER,
    spn_ppto_total NUMERIC(10,2),
    spn_vtar_total NUMERIC(10,2),
    PRIMARY KEY (version_id, zona, municipios_comparten_spn)
);
