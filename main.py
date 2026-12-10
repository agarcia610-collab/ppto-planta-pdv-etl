from pathlib import Path
import pandas as pd
from src.database import init_db, ENGINE
from src.ingest import cargar_csvs_a_bd
from src.calculator import ejecutar_calculo_desde_bd

OUTPUT_DIR = Path(__file__).resolve().parent / "data" / "output"

if __name__ == "__main__":
    print("1. Inicializando esquema de base de datos...")
    init_db()

    print("2. Cargando archivos CSV desde data/base/ a la base de datos...")
    cargar_csvs_a_bd()

    print("3. Ejecutando motor de presupuesto de planta...")
    df_detalle, df_resumen = ejecutar_calculo_desde_bd()

    # Guardar resultados en la BD y exportar a Excel para entrega gerencial
    df_detalle.to_sql("out_resultado_ppto_pdv", ENGINE, if_exists="replace", index=False)
    df_detalle.to_excel(OUTPUT_DIR / "ResultadoFinal_PPTO_PDV.xlsx", index=False)
    df_resumen.to_excel(OUTPUT_DIR / "Resumen_Zona_Ciudad.xlsx", index=False)
    print(f"Proceso completado: {len(df_detalle)} PDVs procesados.")