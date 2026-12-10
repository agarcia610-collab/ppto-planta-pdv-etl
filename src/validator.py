import io
from datetime import datetime
from pathlib import Path
from typing import Any

import pandas as pd

NOVEDADES_DIR = Path(__file__).resolve().parent.parent / "data" / "novedades"

# Esquema oficial de los 10 archivos base (encabezados, fila guía, llaves obligatorias y columnas numéricas)
ESQUEMAS_CSV: dict[str, dict[str, Any]] = {
    "ppto_ventas_totales.csv": {
        "columnas": ["CO CONTAB", "ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"],
        "ejemplo": ["297", "75000", "72000", "78000", "76000", "79000", "81000", "77000", "76500", "74000", "78500", "80000", "95000"],
        "requeridas": ["CO CONTAB"],
        "numericas": ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"],
    },
    "ppto_ventas_24h.csv": {
        "columnas": ["CO CONTAB", "ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"],
        "ejemplo": ["309", "45000", "44000", "46000", "47000", "48000", "49000", "48500", "47500", "46500", "48000", "50000", "55000"],
        "requeridas": ["CO CONTAB"],
        "numericas": ["ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC"],
    },
    "cierres_servicio_24h.csv": {
        "columnas": ["cod_contable", "motivo_cierre"],
        "ejemplo": ["737", "Cierre turno nocturno por baja demanda"],
        "requeridas": ["cod_contable"],
        "numericas": [],
    },
    "vtas_real_12m_qlik.csv": {
        "columnas": ["Mostrador", "Mes_01", "Mes_02", "Mes_03", "Mes_04", "Mes_05", "Mes_06", "Mes_07", "Mes_08", "Mes_09", "Mes_10", "Mes_11", "Mes_12"],
        "ejemplo": ["231 - 20 De Julio 1", "70000", "71000", "69500", "72000", "73000", "71500", "70500", "72500", "71000", "73500", "74000", "76000"],
        "requeridas": ["Mostrador"],
        "numericas": ["Mes_01", "Mes_02", "Mes_03", "Mes_04", "Mes_05", "Mes_06", "Mes_07", "Mes_08", "Mes_09", "Mes_10", "Mes_11", "Mes_12"],
    },
    "facturas_prom_mes_pdv.csv": {
        "columnas": ["cod_contable", "factura_prom_mes"],
        "ejemplo": ["297", "3450"],
        "requeridas": ["cod_contable"],
        "numericas": ["factura_prom_mes"],
    },
    "maestro_pdv.csv": {
        "columnas": ["Cod_Com", "PUNTO DE VENTA", "SECTOR", "CIUDAD", "ZONA", "Unidad de Negocio", "Codigo Contable", "Municipios que comparten SPN"],
        "ejemplo": ["231", "20 De Julio 1", "BOGOTA SUR", "Bogota", "ZONA VILLAVICENCIO", "TRADICIONAL", "297", "Bogota"],
        "requeridas": ["Cod_Com", "PUNTO DE VENTA", "CIUDAD", "ZONA", "Codigo Contable"],
        "numericas": [],
    },
    "detalle_planta_pdv.csv": {
        "columnas": ["cod_contable", "Descripcion del cargo", "MOVIL", "Empleado"],
        "ejemplo": ["297", "ASESOR COMERCIAL DE PUNTO DE VENTA", "NO", "1020304050"],
        "requeridas": ["cod_contable", "Descripcion del cargo", "Empleado"],
        "numericas": [],
    },
    "novedades_casos_medicos.csv": {
        "columnas": ["Empleado", "PDV", "COD", "FLUJO DE SEGUIMIENTO - ASANA", "CIUDAD", "ZONA"],
        "ejemplo": ["1020304050", "20 De Julio 1", "297", "EN SEGUIMIENTO", "Bogota", "ZONA VILLAVICENCIO"],
        "requeridas": ["Empleado"],
        "numericas": [],
    },
    "ppto_planta_base_anterior.csv": {
        "columnas": ["cod_com", "total_personas_ppto"],
        "ejemplo": ["231", "2.0"],
        "requeridas": ["cod_com"],
        "numericas": ["total_personas_ppto"],
    },
    "ajustes_manuales_pdv.csv": {
        "columnas": ["cod_contable", "planta_ajustada", "observacion"],
        "ejemplo": ["297", "3.0", "Refuerzo aprobado por gerencia"],
        "requeridas": ["cod_contable", "planta_ajustada"],
        "numericas": ["planta_ajustada"],
    },
}


def generar_plantilla_csv(filename: str) -> bytes:
    """Genera un archivo CSV UTF-8 con BOM listo para Excel con encabezados y 1 fila guía."""
    if filename not in ESQUEMAS_CSV:
        raise ValueError(f"No existe plantilla para '{filename}'.")
    esq = ESQUEMAS_CSV[filename]
    df = pd.DataFrame([esq["ejemplo"]], columns=esq["columnas"])
    return df.to_csv(index=False).encode("utf-8-sig")


def _leer_bytes_csv(raw_bytes: bytes) -> pd.DataFrame:
    """Intenta leer el CSV detectando codificación (UTF-8 / Latin-1) y separador (, o ;)."""
    texto = None
    for enc in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            texto = raw_bytes.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if texto is None:
        raise ValueError("No se pudo decodificar el archivo. Guárdalo como CSV UTF-8.")

    primera_linea = texto.splitlines()[0] if texto.splitlines() else ""
    sep = ";" if primera_linea.count(";") > primera_linea.count(",") else ","
    return pd.read_csv(io.StringIO(texto), sep=sep, dtype=str)


def _es_numero_valido(val: Any) -> bool:
    if pd.isna(val):
        return True
    s = str(val).strip()
    if s in ("", "-", "nan", "None"):
        return True
    s_clean = s.replace("$", "").replace(" ", "").replace(",", "")
    try:
        float(s_clean)
        return True
    except ValueError:
        return False


def validar_y_depurar_csv(filename: str, raw_bytes: bytes) -> dict[str, Any]:
    """
    Valida estructura y fila por fila un CSV cargado.
    Retorna df_validos, df_rechazados (con columna novedad_error) y ruta del reporte CSV si hubo rechazos.
    """
    if filename not in ESQUEMAS_CSV:
        return {
            "archivo": filename,
            "estado": "rechazado",
            "mensaje": f"El archivo '{filename}' no pertenece al catálogo oficial.",
            "df_validos": None,
            "registros_cargados": 0,
            "registros_rechazados": 0,
            "reporte_novedades": None,
        }

    try:
        df = _leer_bytes_csv(raw_bytes)
    except Exception as exc:
        return {
            "archivo": filename,
            "estado": "rechazado",
            "mensaje": f"Error al leer el archivo CSV: {exc}",
            "df_validos": None,
            "registros_cargados": 0,
            "registros_rechazados": 0,
            "reporte_novedades": None,
        }

    df.columns = [str(c).strip() for c in df.columns]
    esq = ESQUEMAS_CSV[filename]

    # 1. Validación estructural mínima
    if filename == "vtas_real_12m_qlik.csv":
        if df.shape[1] < 13:
            return {
                "archivo": filename,
                "estado": "rechazado",
                "mensaje": f"Estructura inválida: se requieren mínimo 13 columnas (Mostrador + 12 meses), encontradas {df.shape[1]}.",
                "df_validos": None,
                "registros_cargados": 0,
                "registros_rechazados": len(df),
                "reporte_novedades": None,
            }
        cols_req = [df.columns[0]]
        cols_num = list(df.columns[1:13])
    else:
        faltantes = [c for c in esq["requeridas"] if c not in df.columns]
        # Si usa nombres de columnas diferentes pero cumple mínimo de columnas requeridas por posición
        if faltantes:
            return {
                "archivo": filename,
                "estado": "rechazado",
                "mensaje": f"Faltan columnas obligatorias: {', '.join(faltantes)}. Descarga la plantilla guía para verificar los encabezados.",
                "df_validos": None,
                "registros_cargados": 0,
                "registros_rechazados": len(df),
                "reporte_novedades": None,
            }
        cols_req = esq["requeridas"]
        cols_num = [c for c in esq["numericas"] if c in df.columns]

    # 2. Validación fila por fila (Cuarentena)
    valid_mask = []
    novedades = []

    for idx, row in df.iterrows():
        errores_fila = []
        for col in cols_req:
            val = "" if pd.isna(row[col]) else str(row[col]).strip()
            if val in ("", "nan", "None"):
                errores_fila.append(f"Campo obligatorio vacío: '{col}'")

        for col in cols_num:
            if not _es_numero_valido(row[col]):
                errores_fila.append(f"Valor no numérico en '{col}': '{row[col]}'")

        if errores_fila:
            valid_mask.append(False)
            novedades.append((idx + 2, " | ".join(errores_fila)))  # +2 por encabezado en fila 1
        else:
            valid_mask.append(True)

    df_validos = df[valid_mask].copy()
    df_rechazados = df[[not v for v in valid_mask]].copy()

    reporte_nombre = None
    if not df_rechazados.empty:
        NOVEDADES_DIR.mkdir(parents=True, exist_ok=True)
        df_rechazados.insert(0, "novedad_error", [n[1] for n in novedades])
        df_rechazados.insert(0, "fila_archivo", [n[0] for n in novedades])
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        stem = Path(filename).stem
        reporte_nombre = f"novedades_{stem}_{ts}.csv"
        df_rechazados.to_csv(NOVEDADES_DIR / reporte_nombre, index=False, encoding="utf-8-sig")

    if len(df_validos) == 0 and len(df_rechazados) > 0:
        estado = "rechazado"
        msg = f"Ningún registro superó la validación ({len(df_rechazados)} rechazados). No se sobrescribió la base anterior."
    elif len(df_rechazados) > 0:
        estado = "parcial"
        msg = f"Cargue parcial: {len(df_validos)} registros cargados y {len(df_rechazados)} con novedades (descarga el reporte CSV)."
    else:
        estado = "ok"
        msg = f"Validación exitosa: {len(df_validos)} registros cargados sin novedades."

    return {
        "archivo": filename,
        "estado": estado,
        "mensaje": msg,
        "df_validos": df_validos,
        "registros_cargados": int(len(df_validos)),
        "registros_rechazados": int(len(df_rechazados)),
        "reporte_novedades": reporte_nombre,
    }
