-- 1. Maestro de Puntos de Venta (reemplaza IMPORTRANGE 09!A3:J)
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

-- 2. Detalle Planta Activa (reemplaza IMPORTRANGE detalle planta pdv!A1:M)
CREATE TABLE IF NOT EXISTS fact_planta_activa (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    cod_contable VARCHAR(15),
    descripcion_co VARCHAR(150),
    cargo VARCHAR(120),
    empleado_cc VARCHAR(30),
    es_movil VARCHAR(5)
);

-- 3. Casos Médicos y Restricciones (reemplaza IMPORTRANGE Novedades Aceptadas)
CREATE TABLE IF NOT EXISTS fact_casos_medicos (
    empleado_cc VARCHAR(30) PRIMARY KEY,
    pdv VARCHAR(150),
    cod_pdv VARCHAR(15),
    flujo_seguimiento_asana TEXT,
    ciudad VARCHAR(100),
    zona VARCHAR(100)
);

-- 4. Presupuesto Planta Año Anterior (PPTO PLANTA TRABAJADORES - BASE)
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

-- 5. Ventas Reales Promedio 12 Meses QLIK (VTAS-PDV - Prom12Meses-QLIK)
CREATE TABLE IF NOT EXISTS fact_ventas_reales_12m (
    cod_com VARCHAR(15) PRIMARY KEY,
    mostrador VARCHAR(200),
    vta_real_prom_mes NUMERIC(18,4)
);

-- 6. Facturas Promedio Mes por PDV (FacturasPromedioMes-PDV)
CREATE TABLE IF NOT EXISTS fact_facturas_prom_mes (
    cod_contable VARCHAR(15) PRIMARY KEY,
    cod_pos VARCHAR(15),
    pdv VARCHAR(150),
    tipo_negocio VARCHAR(80),
    factura_prom_mes NUMERIC(14,4)
);

-- 7. Presupuesto de Ventas Totales (PPTO-VENTAS-TOTALES)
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

-- 8. Presupuesto Ventas Servicio 24 Horas + Cierres (PPTO VTA - SERVICIO 24 HORAS)
CREATE TABLE IF NOT EXISTS fact_ppto_ventas_24h (
    cod_contable VARCHAR(15) PRIMARY KEY,
    cod_pos VARCHAR(15),
    pdv_comercial VARCHAR(200),
    vta_prom_24h_bruta NUMERIC(18,4),
    cerrado_24h BOOLEAN DEFAULT 0
);

-- 9. Ajustes Manuales por PDV (Permite editar decisiones sin tocar fórmulas)
CREATE TABLE IF NOT EXISTS cfg_ajustes_manuales (
    cod_contable VARCHAR(15) PRIMARY KEY,
    planta_ajustada NUMERIC(10,2),
    observacion TEXT,
    fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- 10. Tabla de Resultados Consolidados (Salida del Motor)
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