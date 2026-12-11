import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import argparse
from sqlalchemy import inspect, text
from src.database import ENGINE

TABLAS_PROTEGIDAS_SIEMPRE = {
    "cfg_parametros_modelo",
    "hist_parametros_anuales",
}


def clasificar_tablas():
    inspector = inspect(ENGINE)
    todas = sorted(inspector.get_table_names())
    historicas = [t for t in todas if t.startswith("hist_")]
    protegidas = [t for t in todas if t in TABLAS_PROTEGIDAS_SIEMPRE]
    operativas = [t for t in todas if t not in historicas and t not in protegidas]
    return operativas, historicas, protegidas


def main():
    parser = argparse.ArgumentParser(
        description="Limpieza controlada de PostgreSQL para cambio de ciclo presupuestal."
    )
    parser.add_argument(
        "--modo",
        choices=["ciclo", "inicial"],
        default="ciclo",
        help=(
            "'ciclo' (por defecto): limpia solo tablas operativas/base SIN tocar hist_* ni parámetros. "
            "'inicial': limpia operativas Y registros de prueba en hist_* (solo para arranque oficial 2027)."
        ),
    )
    parser.add_argument(
        "--confirmar",
        action="store_true",
        help="Ejecuta realmente el TRUNCATE. Sin esta bandera solo muestra vista previa (dry-run).",
    )
    args = parser.parse_args()

    operativas, historicas, protegidas = clasificar_tablas()
    a_limpiar = list(operativas)
    if args.modo == "inicial":
        a_limpiar.extend(historicas)

    print(f"\n=== LIMPIEZA CONTROLADA POSTGRESQL (modo: {args.modo.upper()}) ===")
    print(f"🔒 Protegidas (NO se tocan): {protegidas + ([] if args.modo == 'inicial' else historicas)}")
    print(f"🧹 Tablas a vaciar ({len(a_limpiar)}): {a_limpiar}\n")

    if not args.confirmar:
        print("ℹ️ Modo vista previa (dry-run). No se borró ningún dato.")
        print(f"👉 Para ejecutar realmente, corre:\n   python scripts/limpiar_ciclo_bd.py --modo {args.modo} --confirmar\n")
        return

    with ENGINE.begin() as conn:
        for tabla in a_limpiar:
            conn.execute(text(f'TRUNCATE TABLE "{tabla}" RESTART IDENTITY CASCADE'))
            print(f"  ✅ Vaciada: {tabla}")

    print("\n✅ Limpieza finalizada correctamente. Estructura y parámetros intactos.")


if __name__ == "__main__":
    main()
