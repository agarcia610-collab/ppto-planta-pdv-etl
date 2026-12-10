import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text

from src.calculator import ejecutar_calculo_desde_bd
from src.config import ModelConfig
from src.database import ENGINE, init_db
from src.ingest import BASE_DIR, cargar_csvs_a_bd

app = FastAPI(
    title="COPSERVIR | Suite Presupuestal Planta PDV",
    version="2.0.0",
    description="Motor ETL, Simulador Financiero, Carga Drag & Drop y Repositorio Histórico Multi-Año.",
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# Catálogo oficial de archivos base admitidos por Drag & Drop
CATALOGO_ARCHIVOS_BASE = {
    "ppto_ventas_totales.csv": {
        "titulo": "Presupuesto de Ventas Totales (Nuevo Ciclo Ej. 2027)",
        "grupo": "Presupuesto Comercial (Carga Manual Anual)",
        "obligatorio": True,
    },
    "ppto_ventas_24h.csv": {
        "titulo": "Presupuesto Ventas Servicio 24 Horas (Ej. 2027)",
        "grupo": "Presupuesto Comercial (Carga Manual Anual)",
        "obligatorio": True,
    },
    "cierres_servicio_24h.csv": {
        "titulo": "PDVs con Cierre de Servicio 24 Horas",
        "grupo": "Presupuesto Comercial (Carga Manual Anual)",
        "obligatorio": True,
    },
    "vtas_real_12m_qlik.csv": {
        "titulo": "Ventas Reales Últimos 12 Meses (Ej. Ventas 2026 Qlik)",
        "grupo": "Transaccional Ventas & Facturas (Futuro conector BD)",
        "obligatorio": True,
    },
    "facturas_prom_mes_pdv.csv": {
        "titulo": "Facturas / Tráfico Mensual por PDV",
        "grupo": "Transaccional Ventas & Facturas (Futuro conector BD)",
        "obligatorio": True,
    },
    "maestro_pdv.csv": {
        "titulo": "Maestro de Puntos de Venta y Sectores SPN",
        "grupo": "Maestros y Nómina Activa",
        "obligatorio": True,
    },
    "detalle_planta_pdv.csv": {
        "titulo": "Detalle Planta Activa por Cargo y PDV",
        "grupo": "Maestros y Nómina Activa",
        "obligatorio": True,
    },
    "novedades_casos_medicos.csv": {
        "titulo": "Novedades Casos Médicos y Restricciones (ASANA)",
        "grupo": "Maestros y Nómina Activa",
        "obligatorio": True,
    },
    "ppto_planta_base_anterior.csv": {
        "titulo": "Planta Presupuestada Ciclo Anterior (Referencia)",
        "grupo": "Maestros y Nómina Activa",
        "obligatorio": True,
    },
    "ajustes_manuales_pdv.csv": {
        "titulo": "Ajustes Manuales Aprobados por PDV",
        "grupo": "Parametrización Opcional",
        "obligatorio": False,
    },
}


class SimulacionInput(BaseModel):
    meta_autoservicio: float = Field(45000.0, gt=1000)
    meta_tradicional: float = Field(37000.0, gt=1000)
    planta_minima: float = Field(2.0, ge=1.0)


class AjusteManualInput(BaseModel):
    cod_contable: str
    planta_ajustada: Optional[float] = Field(None)
    observacion: str = ""


class CongelarHistoricoInput(BaseModel):
    anio_ppto: int = Field(..., ge=2024, le=2035, description="Ej: 2026 para PPTO Inicial 2026, o 2027")
    nombre_version: str = Field(..., min_length=3, description="Ej: PPTO Inicial 2026 - Aprobado")
    escenario_base: str = Field("PPTO", description="'PPTO' (Base PPTO Ventas) o 'VTAR' (Base Venta Real 12M)")
    comentario: str = ""


@app.on_event("startup")
def asegurar_esquema():
    init_db()


@app.get("/", include_in_schema=False)
def root_dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/kpis")
def obtener_kpis():
    cfg = ModelConfig.from_yaml()
    df_det, _ = ejecutar_calculo_desde_bd(config=cfg)
    real = float(df_det["planta_real_sin_medicos"].fillna(0).sum())
    ppto = float(df_det["planta_final_base_ppto"].fillna(0).sum())
    vtar = float(df_det["planta_final_base_vtar"].fillna(0).sum())
    vta_ppto_mes = float((df_det["ppto_vta_sin_24h"].fillna(0) + df_det["ppto_vta_24h"].fillna(0)).sum())
    vta_real_mes = float(df_det["vta_real_prom_mes"].fillna(0).sum())

    return {
        "anio_activo": cfg.anio_presupuesto,
        "meta_autoservicio": cfg.meta_autoservicio,
        "meta_tradicional": cfg.meta_tradicional,
        "total_pdvs": int(len(df_det)),
        "pdvs_24h": int((df_det["servicio_24h"] == "SI").sum()),
        "planta_real_depurada": real,
        "planta_ppto_anterior": float(df_det["ppto_planta_anterior"].fillna(0).sum()),
        "ppto_final_ventas_2026": ppto,
        "ppto_final_venta_real_12m": vtar,
        "pdvs_con_ajuste_manual": int(df_det["ajuste_manual"].notna().sum()),
        "variacion_ppto_vs_real": ppto - real,
        "variacion_vtar_vs_real": vtar - real,
        "venta_ppto_prom_mes": vta_ppto_mes,
        "venta_real_prom_mes": vta_real_mes,
    }


@app.get("/api/resumen-zonas")
def obtener_resumen_zonas():
    _, df_res = ejecutar_calculo_desde_bd()
    res_zona = (
        df_res.groupby("zona", as_index=False)
        .agg(
            num_pdv=("num_pdv", "sum"),
            planta_real=("planta_real", "sum"),
            planta_ppto_anterior=("planta_ppto_anterior", "sum"),
            ppto_final_base_ppto=("ppto_final_base_ppto", "sum"),
            ppto_final_base_vtar=("ppto_final_base_vtar", "sum"),
            ppto_admon=("ppto_admon", "sum"),
            ppto_subadmon=("ppto_subadmon", "sum"),
            ppto_asesor=("ppto_asesor", "sum"),
            ppto_auxiliar=("ppto_auxiliar", "sum"),
        )
        .sort_values("ppto_final_base_ppto", ascending=False)
    )
    res_zona["variacion_vs_real"] = res_zona["ppto_final_base_ppto"] - res_zona["planta_real"]
    return res_zona.fillna(0).to_dict(orient="records")


@app.get("/api/pdvs")
def listar_pdvs(
    zona: Optional[str] = Query(None),
    formato: Optional[str] = Query(None),
    estado: Optional[str] = Query(None),
    buscar: Optional[str] = Query(None),
    limit: int = Query(300, le=1500),
):
    df_det, _ = ejecutar_calculo_desde_bd()
    df_det["planta_real_sin_medicos"] = df_det["planta_real_sin_medicos"].fillna(0)
    df_det["variacion"] = df_det["planta_final_base_ppto"] - df_det["planta_real_sin_medicos"]

    if zona:
        df_det = df_det[df_det["zona"] == zona]
    if formato:
        df_det = df_det[df_det["unidad_negocio"] == formato]
    if estado == "AJUSTADOS":
        df_det = df_det[df_det["ajuste_manual"].notna()]
    elif estado == "24H":
        df_det = df_det[df_det["servicio_24h"] == "SI"]
    elif estado == "VARIACION":
        df_det = df_det[df_det["variacion"] != 0]

    if buscar:
        q = buscar.lower().strip()
        mask = (
            df_det["cod_contable"].astype(str).str.lower().str.contains(q)
            | df_det["cod_com"].astype(str).str.lower().str.contains(q)
            | df_det["punto_de_venta"].astype(str).str.lower().str.contains(q)
            | df_det["ciudad"].astype(str).str.lower().str.contains(q)
        )
        df_det = df_det[mask]

    cols = [
        "cod_contable", "cod_com", "zona", "ciudad", "punto_de_venta",
        "unidad_negocio", "servicio_24h", "ppto_vta_sin_24h", "ppto_vta_24h",
        "planta_real_sin_medicos", "planta_calc_ppto", "planta_calc_vtar",
        "ajuste_manual", "planta_final_base_ppto", "planta_final_base_vtar",
        "variacion", "ppto_admon", "ppto_subadmon", "ppto_asesor", "ppto_auxiliar",
    ]
    return {
        "total_filtrados": len(df_det),
        "items": df_det[cols].head(limit).fillna("").to_dict(orient="records"),
    }


@app.post("/api/simular")
def simular_escenario(payload: SimulacionInput):
    cfg_base = ModelConfig.from_yaml()
    df_base, _ = ejecutar_calculo_desde_bd(config=cfg_base)

    cfg_sim = ModelConfig.from_yaml()
    cfg_sim.meta_autoservicio = payload.meta_autoservicio
    cfg_sim.meta_tradicional = payload.meta_tradicional
    cfg_sim.planta_minima = payload.planta_minima
    df_sim, _ = ejecutar_calculo_desde_bd(config=cfg_sim)

    base_ppto = float(df_base["planta_final_base_ppto"].sum())
    sim_ppto = float(df_sim["planta_final_base_ppto"].sum())
    base_vtar = float(df_base["planta_final_base_vtar"].sum())
    sim_vtar = float(df_sim["planta_final_base_vtar"].sum())

    return {
        "parametros_simulados": payload.model_dump(),
        "base_ppto_2026": base_ppto,
        "simulado_ppto_2026": sim_ppto,
        "diferencia_ppto_2026": sim_ppto - base_ppto,
        "base_vtar_12m": base_vtar,
        "simulado_vtar_12m": sim_vtar,
        "diferencia_vtar_12m": sim_vtar - base_vtar,
    }


@app.post("/api/ajustes")
def guardar_ajuste_manual(payload: AjusteManualInput):
    cod = payload.cod_contable.strip()
    if not cod:
        raise HTTPException(status_code=400, detail="cod_contable es requerido")

    with ENGINE.begin() as conn:
        conn.execute(text("DELETE FROM cfg_ajustes_manuales WHERE cod_contable = :cod"), {"cod": cod})
        if payload.planta_ajustada is not None and payload.planta_ajustada > 0:
            conn.execute(
                text(
                    "INSERT INTO cfg_ajustes_manuales (cod_contable, planta_ajustada, observacion) "
                    "VALUES (:cod, :planta, :obs)"
                ),
                {"cod": cod, "planta": payload.planta_ajustada, "obs": payload.observacion},
            )
    return {"status": "ok", "cod_contable": cod, "planta_ajustada": payload.planta_ajustada}


# =====================================================================
# GESTIÓN DE ARCHIVOS BASE (DRAG & DROP) Y REPROCESAMIENTO ETL
# =====================================================================

@app.get("/api/archivos-base")
def estado_archivos_base():
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    resultado = []
    for fname, meta in CATALOGO_ARCHIVOS_BASE.items():
        fpath = BASE_DIR / fname
        existe = fpath.exists()
        stat = fpath.stat() if existe else None
        resultado.append({
            "filename": fname,
            "titulo": meta["titulo"],
            "grupo": meta["grupo"],
            "obligatorio": meta["obligatorio"],
            "existe": existe,
            "tamano_kb": round(stat.st_size / 1024, 1) if stat else 0,
            "ultima_modificacion": datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M") if stat else "Pendiente",
        })
    return resultado


@app.post("/api/upload-base")
async def subir_archivos_base(
    files: List[UploadFile] = File(...),
    target_filename: Optional[str] = Form(None),
    recalcular_bd: bool = Form(True),
):
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    guardados = []

    for up in files:
        nombre_destino = target_filename if (target_filename and len(files) == 1) else up.filename
        if nombre_destino not in CATALOGO_ARCHIVOS_BASE:
            raise HTTPException(
                status_code=400,
                detail=f"El archivo '{nombre_destino}' no coincide con ningún nombre oficial del catálogo base.",
            )
        dest_path = BASE_DIR / nombre_destino
        with open(dest_path, "wb") as buffer:
            shutil.copyfileobj(up.file, buffer)
        guardados.append(nombre_destino)

    resumen_corrida = None
    if recalcular_bd:
        try:
            init_db()
            cargar_csvs_a_bd()
            df_det, _ = ejecutar_calculo_desde_bd()
            df_det.to_sql("out_resultado_ppto_pdv", ENGINE, if_exists="replace", index=False)
            resumen_corrida = {
                "pdvs_procesados": int(len(df_det)),
                "planta_total_ppto": float(df_det["planta_final_base_ppto"].sum()),
                "planta_total_vtar": float(df_det["planta_final_base_vtar"].sum()),
            }
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"Archivos guardados, pero falló la ingesta ETL: {exc}")

    return {"status": "ok", "archivos_actualizados": guardados, "resumen_corrida": resumen_corrida}


# =====================================================================
# HISTÓRICO MULTI-AÑO (CONGELAMIENTO Y EVOLUCIÓN DE PLANTA)
# =====================================================================

@app.post("/api/historico/congelar")
def congelar_version_historica(payload: CongelarHistoricoInput):
    cfg = ModelConfig.from_yaml()
    df_det, _ = ejecutar_calculo_desde_bd(config=cfg)

    slug = re.sub(r"[^a-z0-9]+", "_", payload.nombre_version.lower()).strip("_")
    version_id = f"{payload.anio_ppto}_{slug}"

    usar_vtar = payload.escenario_base.upper() == "VTAR"
    col_final = "planta_final_base_vtar" if usar_vtar else "planta_final_base_ppto"
    pref = "vtar" if usar_vtar else "ppto"

    hist_rows = pd.DataFrame({
        "version_id": version_id,
        "anio_ppto": payload.anio_ppto,
        "cod_contable": df_det["cod_contable"],
        "cod_com": df_det["cod_com"],
        "zona": df_det["zona"],
        "ciudad": df_det["ciudad"],
        "punto_de_venta": df_det["punto_de_venta"],
        "unidad_negocio": df_det["unidad_negocio"],
        "servicio_24h": df_det["servicio_24h"].fillna("NO"),
        "vta_ppto_total": df_det["ppto_vta_sin_24h"].fillna(0) + df_det["ppto_vta_24h"].fillna(0),
        "vta_real_12m": df_det["vta_real_prom_mes"].fillna(0),
        "planta_real_sin_medicos": df_det["planta_real_sin_medicos"].fillna(0),
        "planta_calc_ppto": df_det["planta_calc_ppto"].fillna(0),
        "ajuste_manual": df_det["ajuste_manual"],
        "planta_final_aprobada": df_det[col_final].fillna(0),
        "admon": df_det[f"{pref}_admon"].fillna(0),
        "subadmon": df_det[f"{pref}_subadmon"].fillna(0),
        "asesor": df_det[f"{pref}_asesor"].fillna(0),
        "auxiliar": df_det[f"{pref}_auxiliar"].fillna(0),
    })

    with ENGINE.begin() as conn:
        conn.execute(text("DELETE FROM hist_presupuesto_pdv WHERE version_id = :vid"), {"vid": version_id})
        conn.execute(text("DELETE FROM hist_versiones_ppto WHERE version_id = :vid"), {"vid": version_id})
        conn.execute(
            text(
                """
                INSERT INTO hist_versiones_ppto (
                    version_id, anio_ppto, nombre_version, meta_autoservicio, meta_tradicional,
                    total_pdvs, planta_real_momento, planta_aprobada_ppto, planta_aprobada_vtar, comentario
                ) VALUES (
                    :vid, :anio, :nom, :mauto, :mtrad, :pdvs, :preal, :pppto, :pvtar, :com
                )
                """
            ),
            {
                "vid": version_id,
                "anio": payload.anio_ppto,
                "nom": payload.nombre_version,
                "mauto": cfg.meta_autoservicio,
                "mtrad": cfg.meta_tradicional,
                "pdvs": int(len(df_det)),
                "preal": float(df_det["planta_real_sin_medicos"].fillna(0).sum()),
                "pppto": float(df_det["planta_final_base_ppto"].fillna(0).sum()),
                "pvtar": float(df_det["planta_final_base_vtar"].fillna(0).sum()),
                "com": payload.comentario,
            },
        )

    hist_rows.to_sql("hist_presupuesto_pdv", ENGINE, if_exists="append", index=False)
    return {
        "status": "ok",
        "version_id": version_id,
        "anio_ppto": payload.anio_ppto,
        "planta_congelada": float(hist_rows["planta_final_aprobada"].sum()),
        "total_pdvs": int(len(hist_rows)),
    }


@app.get("/api/historico/evolucion")
def obtener_evolucion_historica():
    init_db()
    versiones = pd.read_sql(
        "SELECT * FROM hist_versiones_ppto ORDER BY anio_ppto ASC, fecha_congelamiento ASC", ENGINE
    )

    # Construir serie de tiempo combinando Referencia 2025 + Snapshots guardados + Corrida Viva en Trabajo
    df_live, _ = ejecutar_calculo_desde_bd()
    ppto_2025_ref = float(df_live["ppto_planta_anterior"].fillna(0).sum())
    planta_real_actual = float(df_live["planta_real_sin_medicos"].fillna(0).sum())

    serie_anual = [
        {
            "etiqueta": "PPTO Base 2025 (Ref)",
            "anio": 2025,
            "version_id": "ref_2025",
            "total_planta": ppto_2025_ref,
            "total_pdvs": int(df_live["ppto_planta_anterior"].notna().sum()),
            "es_congelado": True,
        }
    ]

    for _, row in versiones.iterrows():
        serie_anual.append({
            "etiqueta": f"{row['anio_ppto']} · {row['nombre_version']}",
            "anio": int(row["anio_ppto"]),
            "version_id": row["version_id"],
            "total_planta": float(row["planta_aprobada_ppto"]),
            "total_pdvs": int(row["total_pdvs"]),
            "es_congelado": True,
        })

    serie_anual.append({
        "etiqueta": "Planta Real Activa (Depurada)",
        "anio": 2026,
        "version_id": "real_activa",
        "total_planta": planta_real_actual,
        "total_pdvs": int(len(df_live)),
        "es_congelado": False,
    })

    serie_anual.append({
        "etiqueta": "Escenario en Trabajo (Actual)",
        "anio": 2027 if len(versiones) > 0 else 2026,
        "version_id": "live_actual",
        "total_planta": float(df_live["planta_final_base_ppto"].fillna(0).sum()),
        "total_pdvs": int(len(df_live)),
        "es_congelado": False,
    })

    # Comparativo por Zona: Último Histórico Congelado (o PPTO 2025 si aún no han congelado 2026) vs Escenario en Trabajo
    if len(versiones) > 0:
        ult_vid = versiones.iloc[-1]["version_id"]
        ult_label = f"{versiones.iloc[-1]['anio_ppto']} ({versiones.iloc[-1]['nombre_version']})"
        df_hist_z = pd.read_sql(
            text(
                "SELECT zona, SUM(planta_final_aprobada) AS planta_hist, "
                "SUM(admon) AS h_admon, SUM(subadmon) AS h_sub, SUM(asesor) AS h_ase, SUM(auxiliar) AS h_aux "
                "FROM hist_presupuesto_pdv WHERE version_id = :vid GROUP BY zona"
            ),
            ENGINE,
            params={"vid": ult_vid},
        )
    else:
        ult_label = "PPTO Base 2025 (Referencia)"
        df_hist_z = (
            df_live.groupby("zona", as_index=False)
            .agg(planta_hist=("ppto_planta_anterior", "sum"))
        )

    df_live_z = (
        df_live.groupby("zona", as_index=False)
        .agg(
            num_pdv=("cod_contable", "count"),
            planta_real=("planta_real_sin_medicos", "sum"),
            planta_actual=("planta_final_base_ppto", "sum"),
            admon=("ppto_admon", "sum"),
            subadmon=("ppto_subadmon", "sum"),
            asesor=("ppto_asesor", "sum"),
            auxiliar=("ppto_auxiliar", "sum"),
        )
    )

    comp_zonas = df_live_z.merge(df_hist_z, on="zona", how="left").fillna(0)
    comp_zonas["variacion_interanual"] = comp_zonas["planta_actual"] - comp_zonas["planta_hist"]
    comp_zonas["variacion_pct"] = comp_zonas.apply(
        lambda r: round(((r["planta_actual"] - r["planta_hist"]) / r["planta_hist"]) * 100, 2)
        if r["planta_hist"] > 0 else 0.0,
        axis=1,
    )
    comp_zonas = comp_zonas.sort_values("planta_actual", ascending=False)

    return {
        "referencia_comparativa": ult_label,
        "versiones_guardadas": versiones.fillna("").to_dict(orient="records"),
        "serie_evolucion": serie_anual,
        "comparativo_zonas": comp_zonas.to_dict(orient="records"),
    }


@app.delete("/api/historico/{version_id}")
def eliminar_version_historica(version_id: str):
    with ENGINE.begin() as conn:
        conn.execute(text("DELETE FROM hist_presupuesto_pdv WHERE version_id = :vid"), {"vid": version_id})
        conn.execute(text("DELETE FROM hist_versiones_ppto WHERE version_id = :vid"), {"vid": version_id})
    return {"status": "ok", "eliminado": version_id}
