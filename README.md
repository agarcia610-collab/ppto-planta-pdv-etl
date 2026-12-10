# Suite de Gobierno Presupuestal y Optimización de Planta (Retail PDV)

![CI Tests](https://github.com/agarcia610-collab/ppto-planta-pdv-etl/actions/workflows/ci.yml/badge.svg)

Plataforma Full-Stack de **Decision Intelligence** desarrollada en **Python, FastAPI, SQLAlchemy y PostgreSQL** para la planeación anual de dotación (P&G) y el seguimiento trimestral de planta óptima según dinámica comercial en puntos de venta farmacéuticos.

## Capacidades Principales (v3.0)
* **Gobierno Dual de Escenarios:** Evaluación simultánea por **Presupuesto de Ventas (Ancla P&G)** y por **Desempeño Comercial Real (12M, tendencia semestral 6M y pulso últimos 2 meses)**.
* **Consolidación Geográfica Exacta:** Algoritmo de cierre a enteros por dupla `(Zona, Ciudad)` que elimina medios tiempos huérfanos en ciudades y zonas administrativas.
* **Gestión CRUD Granular por Cargo:** Edición auditada por punto de venta (`Administrador`, `Subadministrador`, `Asesor Comercial`, `Auxiliar Comercial`) con adopción rápida de escenarios en 1 clic.
* **Repositorio Histórico Multi-Año & Carga Drag & Drop:** Congelamiento de instantáneas presupuestales (2025 → 2026 → cortes trimestrales / 2027+) e ingesta validada de archivos CSV desde interfaz web.
* **Parametrización Persistente en BD:** Control anual de metas de productividad por formato de tienda con ejecución bajo demanda.

## Stack Tecnológico
* **Backend & Datos:** Python 3.12 | FastAPI | Pandas | NumPy | SQLAlchemy | PostgreSQL / SQLite
* **Frontend:** HTML5 | Tailwind CSS | Chart.js | Vanilla JS SPA
* **Calidad & DevOps:** Pytest (Unit & Integration Tests) | GitHub Actions CI | Linux (Ubuntu 24.04)
