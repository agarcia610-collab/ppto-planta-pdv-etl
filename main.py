import argparse
from pathlib import Path
from src.config import ModelConfig
from src.database import ENGINE, init_db
from src.ingest import cargar_csvs_a_bd
from src.calculator import ejecutar_calculo_desde_bd

OUTPUT_DIR = Path(__file__).resolve().parent / "data" / "output"


def parse_args():
    parser = argparse.ArgumentParser(
        description="Pipeline ETL y Simulador Presupuestal de Planta PDV"
    )
    parser.add_argument("--config", type=Path, default=Path("config.yaml"), help="Ruta al archivo YAML de configuración")
    parser.add_argument("--meta-auto", type=float, default=None, help="Sobreescribir meta de ventas para AUTOSERVICIO")
    parser.add_argument("--meta-trad", type=float, default=None, help="Sobreescribir meta de ventas para TRADICIONAL")
    parser.add_argument("--piso-minimo", type=float, default=None, help="Sobreescribir planta mínima por PDV")
    parser.add_argument("--skip-ingest", action="store_true", help="Omitir recarga de CSVs y calcular directo desde BD")
    parser.add_argument("--tag", type=str, default="", help="Sufijo para diferenciar archivos de simulación (ej. sim_48k)")
    return parser.parse_args()


if __name__ == "__main__":
    args = parse_args()
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    cfg = ModelConfig.from_yaml(args.config)
    if args.meta_auto is not None:
        cfg.meta_autoservicio = args.meta_auto
    if args.meta_trad is not None:
        cfg.meta_tradicional = args.meta_trad
    if args.piso_minimo is not None:
        cfg.planta_minima = args.piso_minimo

    if not args.skip_ingest:
        print("1. Inicializando esquema y cargando archivos CSV a la base de datos...")
        init_db()
        cargar_csvs_a_bd()
    else:
        print("1. Omitiendo ingesta (--skip-ingest activo). Usando datos existentes en BD...")

    print(
        f"2. Ejecutando cálculo [Meta Auto: {cfg.meta_autoservicio:,.0f} | "
        f"Meta Trad: {cfg.meta_tradicional:,.0f} | Piso: {cfg.planta_minima}]..."
    )
    df_detalle, df_resumen = ejecutar_calculo_desde_bd(config=cfg)

    sufijo = f"_{args.tag}" if args.tag else ""
    archivo_det = OUTPUT_DIR / f"ResultadoFinal_PPTO_PDV{sufijo}.xlsx"
    archivo_res = OUTPUT_DIR / f"Resumen_Zona_Ciudad{sufijo}.xlsx"

    if not args.tag:
        df_detalle.to_sql("out_resultado_ppto_pdv", ENGINE, if_exists="replace", index=False)

    df_detalle.to_excel(archivo_det, index=False)
    df_resumen.to_excel(archivo_res, index=False)

    print(f"3. Resumen Ejecutivo ({len(df_detalle)} PDVs):")
    print(f"   • Total Planta Base PPTO Ventas : {df_detalle['planta_final_base_ppto'].sum():,.1f} personas")
    print(f"   • Total Planta Base Venta Real  : {df_detalle['planta_final_base_vtar'].sum():,.1f} personas")
    print(f"   • Archivos exportados en        : {archivo_det.name} y {archivo_res.name}")