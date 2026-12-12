# Dashboard Ejecutivo BI — Gestión Estratégica de Planta PDV & SPN

## 1. Arquitectura Implementada
- **Base de Datos (PostgreSQL - 18 tablas):** `dim_pdv`, `out_resultado_ppto_pdv`, `fact_planta_activa` (`es_movil='NO'` Fija / `es_movil='SI'` SPN Real), `fact_casos_medicos`, `cfg_ajustes_manuales`, `cfg_parametros_modelo`, `cfg_spn_pdv_reglas`, `cfg_spn_bolsa_congelada` e históricos `hist_*`.
- **Motor SPN (`src/spn_calculator.py`):** cálculo por clúster/cargo con regla de respaldo (>= 8.0) y reconciliación de residuos decimales para sumas enteras exactas.
- **API (`src/api.py`):** `GET /api/dashboard/ejecutivo` con caché TTL (15 s), invalidación automática en escrituras HTTP, protección de denominadores en cero (`_safe_div`) y exportable consolidado de 7 hojas (`GET /api/spn/exportar/consolidado`).
- **Frontend (`src/static/index.html`):** Tailwind CSS + Chart.js, menú lateral colapsable con tooltips, filtros en cascada (`Zona -> Ciudad`), debounce (280 ms), drill-down/drill-through y exportación CSV del 100% (`exportar_todo=true`).

## 2. Diccionario de KPIs (Convención Oficial: `Desviación = Planta Real - Planta Presupuestada`)
- **Planta Presupuestada Total (Personas):** `Planta Fija_esc + SPN_esc`
- **Planta Real Operativa Total (Personas):** `Planta Fija Real (sin médicos) + SPN Real (sin médicos)`
- **Desviación Absoluta (Personas):** `Planta Real - Planta Presupuestada` (`+` Excedente, `-` Déficit, `0` Equilibrio)
- **Desviación %:** `(Desviación Absoluta / Planta Presupuestada) * 100` (`N/A` si denominador = 0)
- **Cumplimiento Presupuestal %:** `(Planta Real / Planta Presupuestada) * 100` (`N/A` si denominador = 0)
- **Participación SPN %:** `(SPN / Planta Total) * 100` (`N/A` si denominador = 0)
- **Planta Promedio por Tienda:** `Planta Total / Tiendas Activas` (`N/A` si tiendas = 0)
- **Venta Mensual ($ COP/mes):** métrica comercial independiente de la dotación de personas.

## 3. Módulos del Dashboard
1. **Módulo 1 · Resumen Ejecutivo Organizacional:** KPIs globales, estado de suficiencia, comparativo de 3 escenarios, composición Fija/SPN y Presupuesto vs. Real.
2. **Módulo 2 · Comparativo de 3 Escenarios:** puente Waterfall, matriz Esc.1 (PPTO Ventas) vs. Esc.2 (Ventas 12M) vs. Esc.3 (Definitivo) y Top variaciones.
3. **Módulo 3 · Presupuesto vs. Planta Real:** conteo de tiendas en Déficit/Equilibrio/Excedente y rankings Top excedentes y déficits.
4. **Módulo 4 · Supernumerarios (SPN):** contraste de SPN en los 3 escenarios frente a SPN Real operativo y tiendas con mayor asignación.
5. **Módulo 5 · Análisis Territorial:** navegación `Organización -> Zona -> Ciudad -> Tienda` con participación y cumplimiento.
6. **Módulo 6 · Tipo de Tienda e Inteligencia Analítica:** comparativa `Tradicional / Básica / Autoservicio`, hallazgos verificables con umbral configurable y ficha Drill-Through por tienda.

## 4. Cuadratura Oficial Verificada (921 Tiendas Activas)
- **Escenario 1 (PPTO Ventas):** `2,776.0` Fija + `257.0` SPN = `3,033.0`
- **Escenario 2 (Ventas 12M):** `2,787.0` Fija + `257.0` SPN = `3,044.0`
- **Escenario 3 (Definitivo):** `2,829.0` Fija + `265.0` SPN = `3,094.0`
- **Planta Real Operativa (excluidos 109 casos médicos = 78 fijos + 31 móviles de 3,363 activos):** `3,001.0` Fija + `253.0` SPN = `3,254.0` (Desviación neta: `+160.0` / `+5.17%`; Cumplimiento: `105.17%`).

## 5. Operación y Mantenimiento
- Ejecutar validación regresiva: `python tests/test_dashboard_ejecutivo.py`
- Verificar compilación backend: `python -m py_compile src/api.py src/spn_calculator.py`
- Regla de agregación: calcular porcentajes y promedios siempre desde sumas base (`_safe_div`), nunca promediando porcentajes.
