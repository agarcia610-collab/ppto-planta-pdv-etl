# Motor de Dimensionamiento y Presupuesto de Planta (Retail PDV)

![CI Tests](https://github.com/agarcia610-collab/ppto-planta-pdv-etl/actions/workflows/ci.yml/badge.svg)

Pipeline ETL y motor de reglas de negocio desarrollado en **Python**, **SQLAlchemy** y **SQL** para automatizar el cálculo de dotación óptima de personal por Punto de Venta (PDV), reemplazando modelos manuales en hojas de cálculo.

## Arquitectura del Proyecto
* **Ingesta (`src/ingest.py`):** Extracción, limpieza, normalización de llaves contables y carga automatizada desde fuentes planas hacia base de datos relacional.
* **Persistencia (`sql/schema.sql`, `src/database.py`):** Modelo relacional normalizado (dimensiones de PDV y tablas de hechos de ventas, presupuestos, tráfico de clientes y novedades de personal).
* **Configuración Dinámica (`config.yaml`, `src/config.py`):** Simulación de escenarios financieros por archivo YAML o banderas CLI (`--meta-auto`, `--meta-trad`, `--piso-minimo`).
* **Motor de Reglas (`src/calculator.py`):** Evaluación dual de escenarios (Presupuesto de Ventas vs. Promedio Histórico 12 meses), depuración de casos médicos, reglas de redondeo operativo, asignación de turnos 24 horas y distribución proporcional por cargos.
* **Calidad y CI (`tests/`, `.github/workflows/ci.yml`):** Suite unitaria y de integración con `pytest` ejecutada automáticamente en GitHub Actions.

## Stack Tecnológico
* Python 3.12 | Pandas | NumPy | SQLAlchemy | Pytest | PyYAML | SQLite / PostgreSQL | Linux (Ubuntu 24.04)
