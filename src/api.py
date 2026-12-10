from pathlib import Path
from typing import Optional
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text

from src.calculator import ejecutar_calculo_desde_bd
from src.config import ModelConfig
from src.database import ENGINE

app = FastAPI(
    title="API Presupuesto Planta PDV - Decision Intelligence",
    version="1.0.0",
    description="Motor de dimensionamiento, simulación financiera y gestión de ajustes de planta PDV.",
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


class SimulacionInput(BaseModel):
    meta_autoservicio: float = Field(45000.0, gt=1000)
    meta_tradicional: float = Field(37000.0, gt=1000)
    planta_minima: float = Field(2.0, ge=1.0)


class AjusteManualInput(BaseModel):
    cod_contable: str
    planta_ajustada: Optional[float] = Field(None, description="Enviar null o 0 para eliminar ajuste")
    observacion: str = ""


@app.get("/", include_in_schema=False)
def root_dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/kpis")
def obtener_kpis():
    df_det, _ = ejecutar_calculo_desde_bd()
    return {
        "total_pdvs": int(len(df_det)),
        "planta_real_depurada": float(df_det["planta_real_sin_medicos"].fillna(0).sum()),
        "planta_ppto_anterior": float(df_det["ppto_planta_anterior"].fillna(0).sum()),
        "ppto_final_ventas_2026": float(df_det["planta_final_base_ppto"].fillna(0).sum()),
        "ppto_final_venta_real_12m": float(df_det["planta_final_base_vtar"].fillna(0).sum()),
        "pdvs_con_ajuste_manual": int(df_det["ajuste_manual"].notna().sum()),
        "variacion_vs_real": float(
            df_det["planta_final_base_ppto"].fillna(0).sum()
            - df_det["planta_real_sin_medicos"].fillna(0).sum()
        ),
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
        )
        .sort_values("ppto_final_base_ppto", ascending=False)
    )
    return res_zona.fillna(0).to_dict(orient="records")


@app.get("/api/pdvs")
def listar_pdvs(
    zona: Optional[str] = Query(None),
    buscar: Optional[str] = Query(None),
    limit: int = Query(100, le=1000),
):
    df_det, _ = ejecutar_calculo_desde_bd()
    if zona:
        df_det = df_det[df_det["zona"] == zona]
    if buscar:
        q = buscar.lower().strip()
        mask = (
            df_det["cod_contable"].astype(str).str.lower().str.contains(q)
            | df_det["punto_de_venta"].astype(str).str.lower().str.contains(q)
            | df_det["ciudad"].astype(str).str.lower().str.contains(q)
        )
        df_det = df_det[mask]

    cols = [
        "cod_contable", "cod_com", "zona", "ciudad", "punto_de_venta",
        "unidad_negocio", "servicio_24h", "planta_real_sin_medicos",
        "planta_calc_ppto", "planta_calc_vtar", "ajuste_manual",
        "planta_final_base_ppto", "ppto_admon", "ppto_subadmon", "ppto_asesor", "ppto_auxiliar",
    ]
    return df_det[cols].head(limit).fillna("").to_dict(orient="records")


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
