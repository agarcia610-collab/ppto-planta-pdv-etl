import re
import shutil
from datetime import datetime
from pathlib import Path
from typing import List, Optional

import numpy as np
import pandas as pd
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import text

from src.calculator import (
    ejecutar_calculo_desde_bd,
    leer_resultados_persistidos_bd,
    materializar_resultados_en_bd,
)
from src.config import ModelConfig
from src.database import ENGINE, init_db
from src.ingest import BASE_DIR, cargar_csvs_a_bd
from src.validator import NOVEDADES_DIR, generar_plantilla_csv, validar_y_depurar_csv

def obtener_anio_ppto_activo() -> int:
    try:
        with ENGINE.begin() as conn:
            val = conn.execute(text("SELECT anio_presupuesto FROM cfg_parametros_modelo WHERE id = 1")).scalar()
            if val:
                return int(val)
    except Exception:
        pass
    return 2027

from src.spn_calculator import calcular_spn_completo, generar_excel_financiero, generar_excel_talento_humano, obtener_criterios_spn

app = FastAPI(
    title="COPSERVIR | Suite Presupuestal & Optimización Trimestral Planta PDV",
    version="3.0.0",
    description="Gobierno Dual de Planta: Presupuesto P&G vs. Dinámica Comercial (12M, 6M y Últimos 2 Meses).",
)

STATIC_DIR = Path(__file__).resolve().parent / "static"
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

CATALOGO_ARCHIVOS_BASE = {
    "ppto_ventas_totales.csv": {
        "titulo": "Presupuesto de Ventas Totales (Anual P&G)",
        "grupo": "Presupuesto Comercial (Carga Manual Anual)",
        "obligatorio": True,
    },
    "ppto_ventas_24h.csv": {
        "titulo": "Presupuesto Ventas Servicio 24 Horas",
        "grupo": "Presupuesto Comercial (Carga Manual Anual)",
        "obligatorio": True,
    },
    "cierres_servicio_24h.csv": {
        "titulo": "PDVs con Cierre de Servicio 24 Horas",
        "grupo": "Presupuesto Comercial (Carga Manual Anual)",
        "obligatorio": True,
    },
    "vtas_real_12m_qlik.csv": {
        "titulo": "Ventas Reales Móviles 12 Meses (Actualización Trimestral Qlik)",
        "grupo": "Seguimiento Trimestral Ventas & Facturas",
        "obligatorio": True,
    },
    "facturas_prom_mes_pdv.csv": {
        "titulo": "Facturas / Tráfico Mensual por PDV",
        "grupo": "Seguimiento Trimestral Ventas & Facturas",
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


class ParametrosModeloInput(BaseModel):
    anio_presupuesto: int = Field(2026, ge=2024, le=2040)
    meta_autoservicio: float = Field(..., gt=1000)
    meta_tradicional: float = Field(..., gt=1000)
    planta_minima: float = Field(2.0, ge=1.0)
    umbral_medio: float = Field(0.20, ge=0.05, le=0.95)
    umbral_entero: float = Field(0.60, ge=0.10, le=0.99)
    umbral_auxiliar: float = Field(0.60, ge=0.10, le=0.99)
    recargo_24h: float = Field(1.0, ge=0.0)
    consolidar_entero_ciudad: bool = True
    corte_ventas_12m: str = ""


class SimulacionInput(BaseModel):
    meta_autoservicio: float = Field(..., gt=1000)
    meta_tradicional: float = Field(..., gt=1000)
    planta_minima: float = Field(2.0, ge=1.0)


class AjusteCargoCRUDInput(BaseModel):
    cod_contable: str
    admon_ajustado: Optional[float] = Field(None, ge=0)
    subadmon_ajustado: Optional[float] = Field(None, ge=0)
    asesor_ajustado: Optional[float] = Field(None, ge=0)
    auxiliar_ajustado: Optional[float] = Field(None, ge=0)
    planta_ajustada: Optional[float] = Field(None, ge=0)
    observacion: str = ""


class CongelarHistoricoInput(BaseModel):
    anio_ppto: int = Field(..., ge=2024, le=2035)
    nombre_version: str = Field(..., min_length=3)
    escenario_base: str = Field("PPTO")
    comentario: str = ""


@app.on_event("startup")
def asegurar_esquema():
    init_db()


@app.get("/", include_in_schema=False)
def root_dashboard():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/api/parametros")
def obtener_parametros_activos():
    cfg = ModelConfig.from_db(ENGINE)
    fecha_calc = None
    try:
        with ENGINE.begin() as conn:
            row = conn.execute(
                text("SELECT fecha_ultimo_calculo FROM cfg_parametros_modelo WHERE id = 1")
            ).first()
            if row and row[0]:
                fecha_calc = str(row[0])
    except Exception:
        pass
    data = cfg.to_dict()
    data["fecha_ultimo_calculo"] = fecha_calc or "Configuración inicial"
    return data


class CorteVentasInput(BaseModel):
    corte_ventas_12m: str = ""


@app.post("/api/parametros/corte-ventas")
def actualizar_corte_ventas(payload: CorteVentasInput):
    corte = (payload.corte_ventas_12m or "").strip()
    cfg = ModelConfig.from_db(ENGINE)
    cfg.corte_ventas_12m = corte
    cfg.save_to_db(ENGINE)
    return {"status": "ok", "corte_ventas_12m": corte}


@app.post("/api/parametros/ejecutar")
def guardar_parametros_y_ejecutar_calculo(payload: ParametrosModeloInput):
    if payload.umbral_medio >= payload.umbral_entero:
        raise HTTPException(
            status_code=400,
            detail="El umbral de medio tiempo debe ser estrictamente menor que el umbral de tiempo completo.",
        )

    cfg = ModelConfig(
        anio_presupuesto=payload.anio_presupuesto,
        consolidar_entero_ciudad=payload.consolidar_entero_ciudad,
        meta_autoservicio=payload.meta_autoservicio,
        meta_tradicional=payload.meta_tradicional,
        umbral_medio=payload.umbral_medio,
        umbral_entero=payload.umbral_entero,
        planta_minima=payload.planta_minima,
        umbral_auxiliar=payload.umbral_auxiliar,
        recargo_24h=payload.recargo_24h,
        corte_ventas_12m=(payload.corte_ventas_12m or "").strip(),
    )
    cfg.save_to_db(ENGINE)
    df_det, _ = materializar_resultados_en_bd(config=cfg)

    return {
        "status": "ok",
        "parametros": cfg.to_dict(),
        "total_pdvs": int(len(df_det)),
        "planta_final_ppto": float(df_det["planta_final_base_ppto"].sum()),
        "planta_final_vtar": float(df_det["planta_final_base_vtar"].sum()),
    }


@app.get("/api/kpis")
def obtener_kpis():
    cfg = ModelConfig.from_db(ENGINE)
    df_det, _ = leer_resultados_persistidos_bd()
    real = float(df_det["planta_real_sin_medicos"].fillna(0).sum())
    sug_ppto = float(df_det["planta_calc_ppto"].fillna(0).sum())
    ppto = float(df_det["planta_final_base_ppto"].fillna(0).sum())
    vtar = float(df_det["planta_final_base_vtar"].fillna(0).sum())
    vta_ppto_mes = float(df_det["ppto_vta_total_mes"].fillna(0).sum())
    vta_real_mes = float(df_det["vta_real_prom_mes"].fillna(0).sum())

    return {
        "anio_activo": cfg.anio_presupuesto,
        "meta_autoservicio": cfg.meta_autoservicio,
        "meta_tradicional": cfg.meta_tradicional,
        "planta_minima": cfg.planta_minima,
        "total_pdvs": int(len(df_det)),
        "pdvs_24h": int((df_det["servicio_24h"] == "SI").sum()),
        "planta_real_depurada": real,
        "planta_ppto_anterior": float(df_det["ppto_planta_anterior"].fillna(0).sum()),
        "sugerido_ppto": sug_ppto,
        "variacion_sug_vs_real": sug_ppto - real,
        "diferencia_final_vs_sugerido": ppto - sug_ppto,
        "ppto_final_ventas_2026": ppto,
        "ppto_final_venta_real_12m": vtar,
        "pdvs_con_ajuste_manual": int(df_det["ajuste_manual"].notna().sum()),
        "variacion_ppto_vs_real": ppto - real,
        "variacion_vtar_vs_real": vtar - real,
        "venta_ppto_prom_mes": vta_ppto_mes,
        "venta_real_prom_mes": vta_real_mes,
    }


@app.get("/api/filtros-geograficos")
def obtener_filtros_geograficos():
    df_det, _ = leer_resultados_persistidos_bd()
    zonas = (
        df_det.groupby("zona", as_index=False)
        .agg(num_pdv=("cod_contable", "count"))
        .sort_values("zona")
        .to_dict(orient="records")
    )
    ciudades = (
        df_det.groupby(["zona", "ciudad"], as_index=False)
        .agg(num_pdv=("cod_contable", "count"))
        .sort_values(["ciudad", "zona"])
        .to_dict(orient="records")
    )
    return {"zonas": zonas, "ciudades": ciudades}


@app.get("/api/resumen-zonas")
def obtener_resumen_zonas():
    df_det, df_res = leer_resultados_persistidos_bd()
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
    sug_zona = (
        df_det.groupby("zona", as_index=False)["planta_calc_ppto"]
        .sum()
        .rename(columns={"planta_calc_ppto": "sugerido_ppto"})
    )
    res_zona = res_zona.merge(sug_zona, on="zona", how="left")
    res_zona["sugerido_ppto"] = res_zona["sugerido_ppto"].fillna(res_zona["ppto_final_base_ppto"])
    res_zona["variacion_sug_vs_real"] = res_zona["sugerido_ppto"] - res_zona["planta_real"]
    res_zona["variacion_vs_real"] = res_zona["ppto_final_base_ppto"] - res_zona["planta_real"]
    return res_zona.fillna(0).to_dict(orient="records")


@app.get("/api/pdvs")
def listar_pdvs(
    zona: Optional[str] = Query(None),
    ciudad: Optional[str] = Query(None),
    formato: Optional[str] = Query(None),
    estado: Optional[str] = Query(None),
    diagnostico: Optional[str] = Query(None),
    buscar: Optional[str] = Query(None),
    limit: int = Query(500, le=1500),
):
    df_det, _ = leer_resultados_persistidos_bd()
    for c_num in ["planta_real_sin_medicos", "real_admon", "real_subadmon", "real_asesor", "real_auxiliar"]:
        df_det[c_num] = df_det[c_num].fillna(0) if c_num in df_det.columns else 0

    df_det["ppto_vta_24h"] = df_det["ppto_vta_24h"].fillna(0.0) if "ppto_vta_24h" in df_det.columns else 0.0
    df_det["ppto_vta_sin_24h"] = (
        df_det["ppto_vta_sin_24h"].fillna(0.0)
        if "ppto_vta_sin_24h" in df_det.columns
        else (df_det["ppto_vta_total_mes"].fillna(0.0) - df_det["ppto_vta_24h"])
    )
    df_det["ppto_vta_total_mes"] = df_det["ppto_vta_sin_24h"] + df_det["ppto_vta_24h"]

    cfg_act = ModelConfig.from_db(ENGINE)
    recargo_24h = float(cfg_act.recargo_24h or 1.0)
    df_det["planta_24h"] = np.where(df_det["servicio_24h"].astype(str).str.upper() == "SI", recargo_24h, 0.0)
    df_det["planta_fija_sin_24h"] = (df_det["planta_final_base_ppto"].fillna(0.0) - df_det["planta_24h"]).clip(lower=0.0)

    df_det["variacion_ppto"] = df_det["planta_final_base_ppto"] - df_det["planta_real_sin_medicos"]
    df_det["variacion_vtar"] = df_det["planta_final_base_vtar"] - df_det["planta_real_sin_medicos"]
    df_det["variacion"] = df_det["variacion_ppto"]
    df_det["diferencia_escenarios"] = df_det["planta_calc_ppto"] - df_det["planta_calc_vtar"]

    if zona:
        df_det = df_det[df_det["zona"] == zona]
    if ciudad:
        df_det = df_det[df_det["ciudad"] == ciudad]
    if formato:
        df_det = df_det[df_det["unidad_negocio"] == formato]

    if estado == "AJUSTADOS":
        df_det = df_det[df_det["ajuste_manual"].notna()]
    elif estado == "24H":
        df_det = df_det[df_det["servicio_24h"] == "SI"]
    elif estado == "VARIACION_PPTO":
        df_det = df_det[df_det["variacion_ppto"] != 0]
    elif estado == "VARIACION_VTAR":
        df_det = df_det[df_det["variacion_vtar"] != 0]
    elif estado == "DIVERGENCIA_ESCENARIOS":
        df_det = df_det[df_det["diferencia_escenarios"] != 0]

    if diagnostico:
        df_det = df_det[df_det["diagnostico_comercial"] == diagnostico]

    if buscar:
        q = buscar.lower().strip()
        mask = (
            df_det["cod_contable"].astype(str).str.lower().str.contains(q)
            | df_det["cod_com"].astype(str).str.lower().str.contains(q)
            | df_det["punto_de_venta"].astype(str).str.lower().str.contains(q)
            | df_det["ciudad"].astype(str).str.lower().str.contains(q)
        )
        df_det = df_det[mask]

    partes_ctx = []
    if ciudad:
        partes_ctx.append(f"Ciudad: {ciudad}")
    if zona:
        partes_ctx.append(f"Zona: {zona}")
    if formato:
        partes_ctx.append(f"Formato: {formato}")
    if diagnostico:
        partes_ctx.append(f"Cuadrante: {diagnostico}")
    if estado:
        partes_ctx.append(f"Filtro: {estado}")
    if buscar:
        partes_ctx.append(f"Búsqueda: '{buscar}'")
    contexto_titulo = " · ".join(partes_ctx) if partes_ctx else "Consolidado Nacional (919 Droguerías)"

    totales = {
        "contexto": contexto_titulo,
        "num_pdvs": int(len(df_det)),
        "pdvs_ajustados": int(df_det["ajuste_manual"].notna().sum()),
        "pdvs_divergentes": int((df_det["diferencia_escenarios"] != 0).sum()),
        "vta_ppto_24h": float(df_det["ppto_vta_24h"].fillna(0).sum()),
        "vta_ppto_sin_24h": float(df_det["ppto_vta_sin_24h"].fillna(0).sum()),
        "vta_ppto_mes": float(df_det["ppto_vta_total_mes"].fillna(0).sum()),
        "planta_fija_sin_24h": float(df_det["planta_fija_sin_24h"].fillna(0).sum()),
        "planta_24h": float(df_det["planta_24h"].fillna(0).sum()),
        "vta_real_12m": float(df_det["vta_real_prom_mes"].fillna(0).sum()),
        "vta_ultimos_6m": float(df_det["vta_prom_ultimos_6m"].fillna(0).sum()),
        "vta_ultimos_2m": float(df_det["vta_prom_ultimos_2m"].fillna(0).sum()),
        "planta_real": float(df_det["planta_real_sin_medicos"].sum()),
        # Totales Escenario PPTO
        "planta_calc_ppto": float(df_det["planta_calc_ppto"].fillna(0).sum()),
        "planta_final_ppto": float(df_det["planta_final_base_ppto"].fillna(0).sum()),
        "variacion_ppto": float(df_det["variacion_ppto"].fillna(0).sum()),
        "ppto_admon": float(df_det["ppto_admon"].fillna(0).sum()),
        "ppto_subadmon": float(df_det["ppto_subadmon"].fillna(0).sum()),
        "ppto_asesor": float(df_det["ppto_asesor"].fillna(0).sum()),
        "ppto_auxiliar": float(df_det["ppto_auxiliar"].fillna(0).sum()),
        # Totales Escenario Venta Real
        "planta_calc_vtar": float(df_det["planta_calc_vtar"].fillna(0).sum()),
        "planta_final_vtar": float(df_det["planta_final_base_vtar"].fillna(0).sum()),
        "variacion_vtar": float(df_det["variacion_vtar"].fillna(0).sum()),
        "vtar_admon": float(df_det["vtar_admon"].fillna(0).sum()),
        "vtar_subadmon": float(df_det["vtar_subadmon"].fillna(0).sum()),
        "vtar_asesor": float(df_det["vtar_asesor"].fillna(0).sum()),
        "vtar_auxiliar": float(df_det["vtar_auxiliar"].fillna(0).sum()),
    }

    return {
        "total_filtrados": len(df_det),
        "totales": totales,
        "items": df_det.head(limit).fillna("").to_dict(orient="records"),
    }




@app.get("/api/pdvs/exportar-dual-xlsx")
def exportar_matriz_dual_xlsx(
    zona: Optional[str] = Query(None),
    ciudad: Optional[str] = Query(None),
    formato: Optional[str] = Query(None),
    estado: Optional[str] = Query(None),
    diagnostico: Optional[str] = Query(None),
    buscar: Optional[str] = Query(None),
):
    """Exporta la Matriz Comparativa Dual en .xlsx con tarjetas KPI arriba y tabla con Cód., Zona y Ciudad abajo."""
    from io import BytesIO
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

    res_pdvs = listar_pdvs(
        zona=zona,
        ciudad=ciudad,
        formato=formato,
        estado=estado,
        diagnostico=diagnostico,
        buscar=buscar,
        limit=1500,
    )
    items = res_pdvs["items"]
    tot = res_pdvs["totales"]
    anio_act = obtener_anio_ppto_activo()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "MATRIZ COMPARATIVA DUAL"

    fill_title = PatternFill(start_color="006837", end_color="006837", fill_type="solid")
    fill_card_lbl = PatternFill(start_color="E8F5E9", end_color="E8F5E9", fill_type="solid")
    fill_card_val = PatternFill(start_color="FFFFFF", end_color="FFFFFF", fill_type="solid")
    fill_card_final = PatternFill(start_color="FFF8E1", end_color="FFF8E1", fill_type="solid")
    fill_hdr = PatternFill(start_color="1F3864", end_color="1F3864", fill_type="solid")
    fill_hdr_green = PatternFill(start_color="2E7D32", end_color="2E7D32", fill_type="solid")
    fill_hdr_amber = PatternFill(start_color="BF9000", end_color="BF9000", fill_type="solid")
    fill_tot = PatternFill(start_color="D9E1F2", end_color="D9E1F2", fill_type="solid")
    fill_manual = PatternFill(start_color="FFFDE7", end_color="FFFDE7", fill_type="solid")

    font_title = Font(name="Calibri", size=12, bold=True, color="FFFFFF")
    font_sub = Font(name="Calibri", size=10, italic=True, color="334155")
    font_card_lbl = Font(name="Calibri", size=9, bold=True, color="1B5E20")
    font_card_val = Font(name="Calibri", size=11, bold=True, color="0F172A")
    font_hdr = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
    font_data = Font(name="Calibri", size=10, color="0F172A")
    font_bold = Font(name="Calibri", size=10, bold=True, color="0F172A")

    thin = Side(border_style="thin", color="CBD5E1")
    med = Side(border_style="medium", color="006837")
    bdr = Border(left=thin, right=thin, top=thin, bottom=thin)
    bdr_card = Border(left=thin, right=thin, top=med, bottom=thin)

    # Fila 1 y 2: Título institucional y contexto de filtros
    ws.merge_cells("A1:AB1")
    ws["A1"] = f"COPSERVIR · MATRIZ COMPARATIVA DUAL (PPTO VENTAS {anio_act} VS. VENTA REAL 12M) & AJUSTE INFORMADO"
    ws["A1"].font = font_title
    ws["A1"].fill = fill_title
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 26

    ws.merge_cells("A2:AB2")
    ws["A2"] = f"Selección: {tot['contexto']}  |  Con diferencia PPTO vs Venta: {tot['pdvs_divergentes']}  |  Con decisión manual: {tot['pdvs_ajustados']}"
    ws["A2"].font = font_sub
    ws.row_dimensions[2].height = 18

    start_row = 8
    last_row = max(start_row, start_row + len(items) - 1)

    # Filas 4 y 5: Tarjetas KPI superiores (enlazadas dinámicamente a la tabla inferior)
    cards = [
        (1, 2, "PDVs SELECCIÓN", f"=COUNTA(A{start_row}:A{last_row})", "#,##0", fill_card_val),
        (3, 4, "PPTO VTA 24H", f"=SUM(H{start_row}:H{last_row})", "$#,##0", fill_card_val),
        (5, 6, "PPTO VTS SIN 24H", f"=SUM(I{start_row}:I{last_row})", "$#,##0", fill_card_val),
        (7, 8, "PPTO VENTA MES", f"=SUM(J{start_row}:J{last_row})", "$#,##0", fill_card_val),
        (9, 10, "VENTA REAL 12M", f"=SUM(K{start_row}:K{last_row})", "$#,##0", fill_card_val),
        (11, 12, "PLANTA REAL ACTIVA", f"=SUM(P{start_row}:P{last_row})", "#,##0.0", fill_card_val),
        (13, 14, "SUGERIDO PPTO", f"=SUM(Q{start_row}:Q{last_row})", "#,##0.0", fill_card_val),
        (15, 16, "SUGERIDO VENTAS", f"=SUM(R{start_row}:R{last_row})", "#,##0.0", fill_card_val),
        (17, 18, "PLANTA FIJA SIN 24H", f"=SUM(T{start_row}:T{last_row})", "#,##0.0", fill_card_val),
        (19, 20, "PLANTA 24H", f"=SUM(U{start_row}:U{last_row})", "#,##0.0", fill_card_val),
        (21, 22, "DECISIÓN FINAL", f"=SUM(V{start_row}:V{last_row})", "#,##0.0", fill_card_final),
    ]
    ws.row_dimensions[4].height = 18
    ws.row_dimensions[5].height = 24
    for c_ini, c_fin, lbl, formula, fmt, f_val in cards:
        ws.merge_cells(start_row=4, start_column=c_ini, end_row=4, end_column=c_fin)
        ws.merge_cells(start_row=5, start_column=c_ini, end_row=5, end_column=c_fin)
        c_lbl = ws.cell(4, c_ini, lbl)
        c_lbl.font = font_card_lbl
        c_lbl.fill = fill_card_lbl
        c_lbl.alignment = Alignment(horizontal="center", vertical="center")
        c_val = ws.cell(5, c_ini, formula if items else 0)
        c_val.font = font_card_val
        c_val.fill = f_val
        c_val.number_format = fmt
        c_val.alignment = Alignment(horizontal="center", vertical="center")
        for c_k in range(c_ini, c_fin + 1):
            ws.cell(4, c_k).border = bdr_card
            ws.cell(5, c_k).border = bdr

    # Fila 7: Encabezados de la tabla (A..AB, incluye CÓD., ZONA y CIUDAD)
    headers = [
        (1, "CÓD.", fill_hdr),
        (2, "CÓD. COM.", fill_hdr),
        (3, "PUNTO DE VENTA", fill_hdr),
        (4, "ZONA", fill_hdr),
        (5, "CIUDAD", fill_hdr),
        (6, "FORMATO", fill_hdr),
        (7, "24H", fill_hdr),
        (8, "PPTO VTA 24H", fill_hdr_green),
        (9, "PPTO VTS SIN 24H", fill_hdr_green),
        (10, "PPTO VTA MES", fill_hdr_green),
        (11, "VENTA PROM 12M", fill_hdr),
        (12, "PULSO ÚLT. 6M", fill_hdr),
        (13, "TEND. 6M %", fill_hdr),
        (14, "PULSO ÚLT. 2M", fill_hdr),
        (15, "PULSO 2M %", fill_hdr),
        (16, "REAL", fill_hdr),
        (17, "SUG. PPTO", fill_hdr_green),
        (18, "SUG. VENTA", fill_hdr_green),
        (19, "BRECHA", fill_hdr),
        (20, "PLANTA FIJA SIN 24H", fill_hdr_amber),
        (21, "PLANTA 24H", fill_hdr_amber),
        (22, "DECISIÓN FINAL", fill_hdr_amber),
        (23, "ORIGEN", fill_hdr),
        (24, "ADMON", fill_hdr),
        (25, "SUB-ADMON", fill_hdr),
        (26, "ASESOR", fill_hdr),
        (27, "AUXILIAR", fill_hdr),
        (28, "OBSERVACIÓN", fill_hdr),
    ]
    ws.row_dimensions[7].height = 28
    for col_idx, title, fl in headers:
        cell = ws.cell(7, col_idx, title)
        cell.font = font_hdr
        cell.fill = fl
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = bdr

    # Fila 8+: Datos por PDV con fórmulas de suma horizontal
    for idx_i, p in enumerate(items):
        r = start_row + idx_i
        tiene_ajuste = p.get("ajuste_manual") not in ("", None)
        vals = [
            str(p.get("cod_contable", "")),
            str(p.get("cod_com", "")),
            str(p.get("punto_de_venta", "")),
            str(p.get("zona", "")),
            str(p.get("ciudad", "")),
            str(p.get("unidad_negocio", "")),
            str(p.get("servicio_24h", "NO")),
            round(float(p.get("ppto_vta_24h") or 0), 2),
            round(float(p.get("ppto_vta_sin_24h") or 0), 2),
            f"=H{r}+I{r}",
            round(float(p.get("vta_real_prom_mes") or 0), 2),
            round(float(p.get("vta_prom_ultimos_6m") or 0), 2),
            round(float(p.get("tendencia_6m_pct") or 0) / 100.0, 4),
            round(float(p.get("vta_prom_ultimos_2m") or 0), 2),
            round(float(p.get("impulso_2m_pct") or 0) / 100.0, 4),
            float(p.get("planta_real_sin_medicos") or 0),
            float(p.get("planta_calc_ppto") or 0),
            float(p.get("planta_calc_vtar") or 0),
            f"=Q{r}-R{r}",
            float(p.get("planta_fija_sin_24h") or 0),
            float(p.get("planta_24h") or 0),
            f"=T{r}+U{r}",
            "Manual" if tiene_ajuste else "Auto",
            float(p.get("ppto_admon") or 0),
            float(p.get("ppto_subadmon") or 0),
            float(p.get("ppto_asesor") or 0),
            float(p.get("ppto_auxiliar") or 0),
            str(p.get("observacion") or ""),
        ]
        for col_idx, val in enumerate(vals, start=1):
            c = ws.cell(r, col_idx, val)
            c.font = font_bold if col_idx in (10, 22) else font_data
            c.border = bdr
            if tiene_ajuste:
                c.fill = fill_manual
            if col_idx in (1, 2):
                c.number_format = "@"
            elif col_idx in (8, 9, 10, 11, 12, 14):
                c.number_format = "$#,##0"
            elif col_idx in (13, 15):
                c.number_format = "0.0%"
            elif col_idx in (16, 17, 18, 19, 20, 21, 22, 24, 25, 26, 27):
                c.number_format = "#,##0.0"

    # Fila de totales al final de la tabla
    if items:
        tot_r = last_row + 1
        ws.cell(tot_r, 3, "TOTAL SELECCIÓN").font = font_bold
        for col_idx in range(1, 29):
            c_t = ws.cell(tot_r, col_idx)
            c_t.fill = fill_tot
            c_t.border = bdr
            c_t.font = font_bold
        for col_idx in (8, 9, 10, 11, 12, 14, 16, 17, 18, 19, 20, 21, 22, 24, 25, 26, 27):
            let = openpyxl.utils.get_column_letter(col_idx)
            c_t = ws.cell(tot_r, col_idx, f"=SUM({let}{start_row}:{let}{last_row})")
            c_t.number_format = "$#,##0" if col_idx in (8, 9, 10, 11, 12, 14) else "#,##0.0"

    widths = {
        "A": 9, "B": 10, "C": 28, "D": 22, "E": 16, "F": 14, "G": 6,
        "H": 14, "I": 16, "J": 15, "K": 15, "L": 14, "M": 10,
        "N": 14, "O": 10, "P": 9, "Q": 11, "R": 11, "S": 10,
        "T": 16, "U": 12, "V": 14, "W": 10, "X": 9, "Y": 11,
        "Z": 9, "AA": 10, "AB": 30,
    }
    for col_l, w in widths.items():
        ws.column_dimensions[col_l].width = w

    ws.freeze_panes = "D8"
    buf = BytesIO()
    wb.save(buf)
    fname = f"Matriz_Comparativa_Dual_{anio_act}.xlsx"
    return Response(
        content=buf.getvalue(),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )

@app.get("/api/analisis-global")
def obtener_analisis_global_gerencial():
    """Entrega la síntesis ejecutiva P&G vs. Desarrollo Comercial (12M, 6M y Últimos 2 Meses)."""
    df, _ = leer_resultados_persistidos_bd()

    if "ppto_vta_total_mes" not in df.columns:
        df["ppto_vta_total_mes"] = df.get("ppto_vta_sin_24h", 0) + df.get("ppto_vta_24h", 0)
    for col_def, val_def in [
        ("vta_real_prom_mes", 0.0),
        ("vta_prom_primeros_6m", 0.0),
        ("vta_prom_ultimos_6m", 0.0),
        ("vta_prom_ultimos_2m", 0.0),
        ("tendencia_6m_pct", 0.0),
        ("impulso_2m_pct", 0.0),
        ("diagnostico_comercial", "ESTABLE_ALINEADO"),
    ]:
        if col_def not in df.columns:
            df[col_def] = val_def

    vta_ppto = float(df["ppto_vta_total_mes"].fillna(0).sum())
    vta_12m = float(df["vta_real_prom_mes"].fillna(0).sum())
    vta_6m = float(df["vta_prom_ultimos_6m"].fillna(0).sum())
    vta_2m = float(df["vta_prom_ultimos_2m"].fillna(0).sum())

    planta_real = float(df["planta_real_sin_medicos"].fillna(0).sum())
    planta_ppto = float(df["planta_calc_ppto"].fillna(0).sum()) if "planta_calc_ppto" in df.columns else float(df["planta_final_base_ppto"].fillna(0).sum())
    planta_decision_final = float(df["planta_final_base_ppto"].fillna(0).sum())
    planta_vtar = float(df["planta_final_base_vtar"].fillna(0).sum())

    cuadrantes = {
        "VENTA_SUPERA_PPTO": int((df["diagnostico_comercial"] == "VENTA_SUPERA_PPTO").sum()),
        "ACELERACION_COMERCIAL": int((df["diagnostico_comercial"] == "ACELERACION_COMERCIAL").sum()),
        "ENFRIAMIENTO_RIESGO_PYG": int((df["diagnostico_comercial"] == "ENFRIAMIENTO_RIESGO_PYG").sum()),
        "ESTABLE_ALINEADO": int((df["diagnostico_comercial"] == "ESTABLE_ALINEADO").sum()),
    }

    zonas_dual = (
        df.groupby("zona", as_index=False)
        .agg(
            num_pdv=("cod_contable", "count"),
            vta_ppto_mes=("ppto_vta_total_mes", "sum"),
            vta_real_12m=("vta_real_prom_mes", "sum"),
            vta_primeros_6m=("vta_prom_primeros_6m", "sum"),
            vta_ultimos_6m=("vta_prom_ultimos_6m", "sum"),
            vta_ultimos_2m=("vta_prom_ultimos_2m", "sum"),
            planta_real=("planta_real_sin_medicos", "sum"),
            planta_ppto=("planta_final_base_ppto", "sum"),
            planta_vtar=("planta_final_base_vtar", "sum"),
            pdvs_vta_supera_ppto=("diagnostico_comercial", lambda s: int((s == "VENTA_SUPERA_PPTO").sum())),
            pdvs_enfriamiento=("diagnostico_comercial", lambda s: int((s == "ENFRIAMIENTO_RIESGO_PYG").sum())),
        )
        .sort_values("planta_ppto", ascending=False)
    )
    zonas_dual["brecha_planta"] = zonas_dual["planta_ppto"] - zonas_dual["planta_vtar"]
    zonas_dual["tendencia_6m_zona_pct"] = zonas_dual.apply(
        lambda r: round(((r["vta_ultimos_6m"] - r["vta_primeros_6m"]) / r["vta_primeros_6m"]) * 100, 1)
        if r["vta_primeros_6m"] > 0 else 0.0,
        axis=1,
    )
    zonas_dual["impulso_2m_zona_pct"] = zonas_dual.apply(
        lambda r: round(((r["vta_ultimos_2m"] - r["vta_real_12m"]) / r["vta_real_12m"]) * 100, 1)
        if r["vta_real_12m"] > 0 else 0.0,
        axis=1,
    )

    # Top PDVs críticos donde Venta Real o Últimos 2M superan ampliamente al PPTO o viceversa
    alertas_subdotacion = (
        df[df["diagnostico_comercial"].isin(["VENTA_SUPERA_PPTO", "ACELERACION_COMERCIAL"])]
        .sort_values("vta_prom_ultimos_2m", ascending=False)
        .head(15)[
            [
                "cod_contable", "punto_de_venta", "ciudad", "zona",
                "ppto_vta_total_mes", "vta_real_prom_mes", "vta_prom_ultimos_2m",
                "planta_real_sin_medicos", "planta_calc_ppto", "planta_calc_vtar",
                "tendencia_6m_pct", "impulso_2m_pct",
            ]
        ]
        .fillna(0)
        .to_dict(orient="records")
    )

    return {
        "metricas_globales": {
            "vta_ppto_mes": vta_ppto,
            "vta_real_12m": vta_12m,
            "vta_ultimos_6m": vta_6m,
            "vta_ultimos_2m": vta_2m,
            "prod_por_persona_ppto": round(vta_ppto / planta_ppto, 1) if planta_ppto > 0 else 0,
            "prod_por_persona_vtar": round(vta_12m / planta_vtar, 1) if planta_vtar > 0 else 0,
            "planta_real": planta_real,
            "planta_ppto": planta_ppto,
            "planta_vtar": planta_vtar,
            "planta_decision_final": planta_decision_final,
            "variacion_decision_vs_real": round(planta_decision_final - planta_real, 1),
            "brecha_ppto_vs_vtar": planta_ppto - planta_vtar,
        },
        "cuadrantes": cuadrantes,
        "zonas_dual": zonas_dual.fillna(0).to_dict(orient="records"),
        "alertas_oportunidad": alertas_subdotacion,
    }


@app.post("/api/ajustes")
def guardar_ajuste_crud(payload: AjusteCargoCRUDInput):
    cod = payload.cod_contable.strip()
    if not cod:
        raise HTTPException(status_code=400, detail="cod_contable es requerido")

    for c_name in ["admon_ajustado", "subadmon_ajustado", "asesor_ajustado", "auxiliar_ajustado"]:
        try:
            with ENGINE.begin() as c_alt:
                c_alt.execute(text(f"ALTER TABLE cfg_ajustes_manuales ADD COLUMN {c_name} NUMERIC(10,2)"))
        except Exception:
            pass

    tiene_granular = all(
        v is not None
        for v in [
            payload.admon_ajustado,
            payload.subadmon_ajustado,
            payload.asesor_ajustado,
            payload.auxiliar_ajustado,
        ]
    )

    modo = "restaurado_automatico"
    planta_ret = None

    with ENGINE.begin() as conn:
        conn.execute(text("DELETE FROM cfg_ajustes_manuales WHERE cod_contable = :cod"), {"cod": cod})
        if tiene_granular:
            total_calc = (
                float(payload.admon_ajustado)
                + float(payload.subadmon_ajustado)
                + float(payload.asesor_ajustado)
                + float(payload.auxiliar_ajustado)
            )
            conn.execute(
                text(
                    """
                    INSERT INTO cfg_ajustes_manuales (
                        cod_contable, planta_ajustada, admon_ajustado, subadmon_ajustado,
                        asesor_ajustado, auxiliar_ajustado, observacion
                    ) VALUES (:cod, :tot, :adm, :sub, :ase, :aux, :obs)
                    """
                ),
                {
                    "cod": cod,
                    "tot": total_calc,
                    "adm": payload.admon_ajustado,
                    "sub": payload.subadmon_ajustado,
                    "ase": payload.asesor_ajustado,
                    "aux": payload.auxiliar_ajustado,
                    "obs": payload.observacion,
                },
            )
            modo = "granular_por_cargo"
            planta_ret = total_calc

        elif payload.planta_ajustada is not None and payload.planta_ajustada > 0:
            conn.execute(
                text(
                    "INSERT INTO cfg_ajustes_manuales (cod_contable, planta_ajustada, observacion) "
                    "VALUES (:cod, :planta, :obs)"
                ),
                {"cod": cod, "planta": payload.planta_ajustada, "obs": payload.observacion},
            )
            modo = "total_global"
            planta_ret = payload.planta_ajustada

    # Se materializa DESPUÉS del COMMIT de cfg_ajustes_manuales
    materializar_resultados_en_bd()
    return {"status": "ok", "modo": modo, "cod_contable": cod, "planta_ajustada": planta_ret}


@app.delete("/api/ajustes/{cod_contable}")
def eliminar_ajuste_crud(cod_contable: str):
    cod = cod_contable.strip()
    with ENGINE.begin() as conn:
        conn.execute(text("DELETE FROM cfg_ajustes_manuales WHERE cod_contable = :cod"), {"cod": cod})
    materializar_resultados_en_bd()
    return {"status": "ok", "eliminado": cod}


@app.post("/api/simular")
def simular_escenario(payload: SimulacionInput):
    df_base, _ = leer_resultados_persistidos_bd()

    cfg_sim = ModelConfig.from_db(ENGINE)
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


@app.get("/api/plantillas/{filename}")
def descargar_plantilla_csv(filename: str):
    if filename not in CATALOGO_ARCHIVOS_BASE:
        raise HTTPException(status_code=404, detail=f"Plantilla '{filename}' no encontrada.")
    contenido = generar_plantilla_csv(filename)
    return Response(
        content=contenido,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="plantilla_{filename}"'},
    )


@app.get("/api/novedades/{report_filename}")
def descargar_reporte_novedades(report_filename: str):
    safe_name = Path(report_filename).name
    fpath = NOVEDADES_DIR / safe_name
    if not fpath.exists():
        raise HTTPException(status_code=404, detail="Reporte de novedades no encontrado.")
    return FileResponse(path=fpath, media_type="text/csv; charset=utf-8", filename=safe_name)


@app.post("/api/upload-base")
async def subir_archivos_base(
    files: List[UploadFile] = File(...),
    target_filename: Optional[str] = Form(None),
    recalcular_bd: bool = Form(False),
):
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    guardados = []
    resultados_archivos = []

    for up in files:
        nombre_destino = target_filename if (target_filename and len(files) == 1) else up.filename
        raw_bytes = await up.read()
        val = validar_y_depurar_csv(nombre_destino, raw_bytes)

        # Solo sobrescribe data/base/ si el archivo es válido o tiene al menos 1 registro válido
        if val["estado"] in ("ok", "parcial") and val["df_validos"] is not None:
            dest_path = BASE_DIR / nombre_destino
            val["df_validos"].to_csv(dest_path, index=False, encoding="utf-8-sig")
            guardados.append(nombre_destino)

        resultados_archivos.append({
            "archivo": val["archivo"],
            "estado": val["estado"],
            "mensaje": val["mensaje"],
            "registros_cargados": val["registros_cargados"],
            "registros_rechazados": val["registros_rechazados"],
            "reporte_novedades_url": f"/api/novedades/{val['reporte_novedades']}" if val["reporte_novedades"] else None,
        })

    resumen_corrida = None
    alerta_etl = None
    if recalcular_bd and guardados:
        try:
            init_db()
            cargar_csvs_a_bd()
            df_det, _ = materializar_resultados_en_bd()
            resumen_corrida = {
                "pdvs_procesados": int(len(df_det)),
                "planta_total_ppto": float(df_det["planta_final_base_ppto"].sum()),
                "planta_total_vtar": float(df_det["planta_final_base_vtar"].sum()),
            }
        except Exception as exc:
            alerta_etl = f"Los registros válidos se guardaron, pero ocurrió una alerta en el recálculo: {exc}"

    return {
        "status": "ok" if guardados else "con_alertas",
        "archivos_actualizados": guardados,
        "resultados": resultados_archivos,
        "resumen_corrida": resumen_corrida,
        "alerta_etl": alerta_etl,
    }




@app.post("/api/ejecutar-etl-base")
def ejecutar_etl_y_calculo_base():
    """Verifica que los 9 CSV obligatorios estén en data/base/ y ejecuta el ETL + Motor Presupuestal."""
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    faltantes = [
        fname
        for fname, meta in CATALOGO_ARCHIVOS_BASE.items()
        if meta.get("obligatorio") and not (BASE_DIR / fname).exists()
    ]
    if faltantes:
        raise HTTPException(
            status_code=400,
            detail=f"Faltan {len(faltantes)} archivos obligatorios por cargar: {', '.join(faltantes)}",
        )

    init_db()
    cargar_csvs_a_bd()
    df_det, _ = materializar_resultados_en_bd()
    return {
        "status": "ok",
        "resumen_corrida": {
            "pdvs_procesados": int(len(df_det)),
            "planta_total_ppto": round(float(df_det["planta_final_base_ppto"].sum()), 2),
            "planta_total_vtar": round(float(df_det["planta_final_base_vtar"].sum()), 2),
        },
    }


@app.post("/api/historico/congelar")
def congelar_version_historica(payload: CongelarHistoricoInput):
    cfg = ModelConfig.from_db(ENGINE)
    df_det, _ = leer_resultados_persistidos_bd()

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
        "vta_ppto_total": df_det["ppto_vta_total_mes"].fillna(0),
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

    df_live, _ = leer_resultados_persistidos_bd()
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
        "etiqueta": "Escenario PPTO en Trabajo",
        "anio": 2027 if len(versiones) > 0 else 2026,
        "version_id": "live_ppto",
        "total_planta": float(df_live["planta_final_base_ppto"].fillna(0).sum()),
        "total_pdvs": int(len(df_live)),
        "es_congelado": False,
    })

    serie_anual.append({
        "etiqueta": "Óptimo Operativo (Venta Real 12M)",
        "anio": 2027 if len(versiones) > 0 else 2026,
        "version_id": "live_vtar",
        "total_planta": float(df_live["planta_final_base_vtar"].fillna(0).sum()),
        "total_pdvs": int(len(df_live)),
        "es_congelado": False,
    })

    if len(versiones) > 0:
        ult_vid = versiones.iloc[-1]["version_id"]
        ult_label = f"{versiones.iloc[-1]['anio_ppto']} ({versiones.iloc[-1]['nombre_version']})"
        df_hist_z = pd.read_sql(
            text(
                "SELECT zona, SUM(planta_final_aprobada) AS planta_hist "
                "FROM hist_presupuesto_pdv WHERE version_id = :vid GROUP BY zona"
            ),
            ENGINE,
            params={"vid": ult_vid},
        )
    else:
        ult_label = "PPTO Base 2025 (Referencia)"
        df_hist_z = df_live.groupby("zona", as_index=False).agg(planta_hist=("ppto_planta_anterior", "sum"))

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


@app.get("/api/detalle-pdv-global")
def obtener_detalle_pdv_global(
    zona: Optional[str] = Query(None),
    ciudad: Optional[str] = Query(None),
    diagnostico: Optional[str] = Query(None),
    buscar: Optional[str] = Query(None),
    limit: int = Query(1000, le=1500),
):
    """Entrega la participación de los 4 conceptos (Nacional o por Zona) y el detalle por PDV."""
    df, _ = leer_resultados_persistidos_bd()

    if "ppto_vta_total_mes" not in df.columns:
        df["ppto_vta_total_mes"] = df.get("ppto_vta_sin_24h", 0) + df.get("ppto_vta_24h", 0)
    if "ppto_vta_24h" not in df.columns:
        df["ppto_vta_24h"] = 0.0
    if "ppto_vta_sin_24h" not in df.columns:
        df["ppto_vta_sin_24h"] = df["ppto_vta_total_mes"].fillna(0.0) - df["ppto_vta_24h"].fillna(0.0)

    for col_def, val_def in [
        ("vta_real_prom_mes", 0.0),
        ("vta_prom_ultimos_6m", 0.0),
        ("vta_prom_ultimos_2m", 0.0),
        ("tendencia_6m_pct", 0.0),
        ("impulso_2m_pct", 0.0),
        ("diagnostico_comercial", "ESTABLE_ALINEADO"),
        ("planta_real_sin_medicos", 0.0),
        ("dist_total_sug_ppto", 0.0),
        ("dist_total_vtar", 0.0),
        ("dist_total_ppto", 0.0),
        ("real_spn_operativo", 0.0),
    ]:
        if col_def not in df.columns:
            df[col_def] = val_def

    # 1. Contexto geográfico para la gráfica pastel (Nacional, Zona y/o Ciudad)
    df_ctx = df[df["zona"] == zona].copy() if zona else df.copy()
    if ciudad:
        df_ctx = df_ctx[df_ctx["ciudad"] == ciudad].copy()
    total_ctx = int(len(df_ctx))

    conceptos_orden = [
        "VENTA_SUPERA_PPTO",
        "ACELERACION_COMERCIAL",
        "ENFRIAMIENTO_RIESGO_PYG",
        "ESTABLE_ALINEADO",
    ]
    participacion = {}
    for c in conceptos_orden:
        cnt = int((df_ctx["diagnostico_comercial"] == c).sum())
        pct = round((cnt / total_ctx) * 100.0, 1) if total_ctx > 0 else 0.0
        participacion[c] = {"count": cnt, "pct": pct}

    # 2. Filtros para la tabla de PDVs
    df_filt = df_ctx.copy()
    if diagnostico:
        df_filt = df_filt[df_filt["diagnostico_comercial"] == diagnostico]
    if buscar:
        q = buscar.lower().strip()
        mask = (
            df_filt["cod_contable"].astype(str).str.lower().str.contains(q)
            | df_filt["punto_de_venta"].astype(str).str.lower().str.contains(q)
            | df_filt["ciudad"].astype(str).str.lower().str.contains(q)
        )
        df_filt = df_filt[mask]

    df_filt["brecha_planta"] = df_filt["planta_calc_ppto"].fillna(0) - df_filt["planta_calc_vtar"].fillna(0)
    if diagnostico == "ENFRIAMIENTO_RIESGO_PYG":
        df_filt = df_filt.sort_values("impulso_2m_pct", ascending=True)
    elif diagnostico == "ESTABLE_ALINEADO":
        df_filt = df_filt.sort_values("vta_prom_ultimos_2m", ascending=False)
    elif diagnostico == "VENTA_SUPERA_PPTO":
        df_filt = df_filt.sort_values("vta_real_prom_mes", ascending=False)
    elif diagnostico == "ACELERACION_COMERCIAL":
        df_filt = df_filt.sort_values("vta_prom_ultimos_2m", ascending=False)
    else:
        df_filt = df_filt.sort_values("ppto_vta_total_mes", ascending=False)

    cols = [
        "cod_contable", "cod_com", "punto_de_venta", "ciudad", "zona",
        "unidad_negocio", "servicio_24h", "ppto_vta_24h", "ppto_vta_sin_24h",
        "ppto_vta_total_mes", "vta_real_prom_mes",
        "vta_prom_ultimos_6m", "vta_prom_ultimos_2m", "tendencia_6m_pct", "impulso_2m_pct",
        "planta_real_sin_medicos", "planta_calc_ppto", "planta_calc_vtar", "planta_final_base_ppto", "planta_final_base_vtar",
        "dist_total_sug_ppto", "dist_total_vtar", "dist_total_ppto", "real_spn_operativo",
        "brecha_planta", "diagnostico_comercial",
    ]
    try:
        df_ej = _obtener_base_dashboard_ejecutivo()
        if df_ej is not None and not df_ej.empty:
            spn_map_cols = [c for c in ["dist_total_sug_ppto", "dist_total_vtar", "dist_total_ppto", "real_spn_operativo"] if c in df_ej.columns]
            if spn_map_cols and "cod_contable" in df_filt.columns and "cod_contable" in df_ej.columns:
                ej_idx = df_ej.drop_duplicates(subset=["cod_contable"]).set_index("cod_contable")
                for sc in spn_map_cols:
                    cur = pd.to_numeric(df_filt.get(sc, 0.0), errors="coerce").fillna(0.0)
                    if float(cur.abs().sum()) == 0.0:
                        mapped = df_filt["cod_contable"].map(ej_idx[sc])
                        df_filt[sc] = pd.to_numeric(mapped, errors="coerce").fillna(0.0)
    except Exception:
        pass

    cols_exist = [c for c in cols if c in df_filt.columns]

    totales_por_zona = {
        str(k).strip().upper(): int(v)
        for k, v in df_ctx["zona"].fillna("SIN ZONA").value_counts().items()
    }
    totales_por_ciudad = {
        str(k).strip().upper(): int(v)
        for k, v in df_ctx["ciudad"].fillna("SIN CIUDAD").value_counts().items()
    }

    return {
        "contexto": " · ".join([p for p in [f"Zona: {zona}" if zona else "", f"Ciudad: {ciudad}" if ciudad else ""] if p]) or "Consolidado Nacional",
        "total_pdvs_contexto": total_ctx,
        "total_filtrados": int(len(df_filt)),
        "participacion": participacion,
        "totales_por_zona": totales_por_zona,
        "totales_por_ciudad": totales_por_ciudad,
        "items": df_filt[cols_exist].head(limit).fillna(0).to_dict(orient="records"),
    }


# =====================================================================
# MÓDULO SUPERNUMERARIOS (SPN): CÁLCULO, GOBIERNO, HISTÓRICO Y ENTREGABLES
# =====================================================================

class ReglaSpnPdvInput(BaseModel):
    cod_contable: str
    municipios_comparten_spn: str
    activo_operacion: bool = True
    participa_distribucion: bool = True
    observacion: str = ""


class ReglaSpnMunicipioInput(BaseModel):
    zona: str
    ciudad_base: str
    municipios_comparten_spn: str
    observacion: str = "Actualizado por Municipio (Zona + Ciudad)"


class CriteriosSpnInput(BaseModel):
    spn_vacaciones: float = Field(20.0, ge=0)
    spn_compensatorios: float = Field(4.0, ge=0)
    spn_incapacidades: float = Field(3.0, ge=0)
    spn_dias_mes: float = Field(25.0, ge=15, le=31)


class HistoricoSpnInput(BaseModel):
    anio_ppto: int = Field(..., ge=2024, le=2040)
    nombre_version: str = Field(..., min_length=3)
    comentario: str = ""


@app.get("/api/spn/resumen")
def obtener_resumen_spn(
    zona: Optional[str] = Query(None),
    buscar: Optional[str] = Query(None),
):
    res = calcular_spn_completo()
    df_c = res["clusters_df"].copy()
    if zona:
        df_c = df_c[df_c["zona"] == zona]
    if buscar:
        q = buscar.lower().strip()
        df_c = df_c[
            df_c["municipios_comparten_spn"].astype(str).str.lower().str.contains(q)
            | df_c["zona"].astype(str).str.lower().str.contains(q)
        ]
    return {
        "kpis": res["kpis"],
        "clusters": df_c.fillna(0).to_dict(orient="records"),
    }


@app.post("/api/spn/criterios")
def guardar_criterios_spn(payload: CriteriosSpnInput):
    with ENGINE.begin() as conn:
        exists = conn.execute(text("SELECT 1 FROM cfg_parametros_modelo WHERE id = 1")).first()
        if not exists:
            ModelConfig.from_yaml().save_to_db(ENGINE)
        conn.execute(
            text(
                "UPDATE cfg_parametros_modelo SET spn_vacaciones=:v, spn_compensatorios=:c, "
                "spn_incapacidades=:i, spn_dias_mes=:d WHERE id = 1"
            ),
            {
                "v": payload.spn_vacaciones,
                "c": payload.spn_compensatorios,
                "i": payload.spn_incapacidades,
                "d": payload.spn_dias_mes,
            },
        )
    return {"status": "ok", "criterios": obtener_criterios_spn()}


@app.post("/api/spn/bolsa-congelada")
def gestionar_bolsa_congelada(activar: bool = Query(True)):
    """Congela la bolsa actual de SPN por cluster (conserva total anual ante cierres de PDV) o la libera."""
    if not activar:
        with ENGINE.begin() as conn:
            conn.execute(text("DELETE FROM cfg_spn_bolsa_congelada"))
        return {"status": "ok", "bolsa_congelada": False, "mensaje": "Bolsa anual liberada: cálculo 100% dinámico."}

    # Calcular sobre la planta actual sin bolsa previa para fijar el total anual inicial
    with ENGINE.begin() as conn:
        conn.execute(text("DELETE FROM cfg_spn_bolsa_congelada"))
    res = calcular_spn_completo()
    df_c = res["clusters_df"]

    bolsa_df = pd.DataFrame({
        "cluster_id": df_c["cluster_id"],
        "zona": df_c["zona"],
        "municipios_comparten_spn": df_c["municipios_comparten_spn"],
        "spn_admon_ppto": df_c["spn_admon_ppto"],
        "spn_asesor_ppto": df_c["spn_asesor_ppto"],
        "spn_auxiliar_ppto": df_c["spn_auxiliar_ppto"],
        "spn_admon_vtar": df_c["spn_admon_vtar"],
        "spn_asesor_vtar": df_c["spn_asesor_vtar"],
        "spn_auxiliar_vtar": df_c["spn_auxiliar_vtar"],
        "usar_bolsa_congelada": True,
    })
    bolsa_df.to_sql("cfg_spn_bolsa_congelada", ENGINE, if_exists="append", index=False)
    return {
        "status": "ok",
        "bolsa_congelada": True,
        "clusters_congelados": int(len(bolsa_df)),
        "total_spn_ppto": float(df_c["total_spn_ppto"].sum()),
    }


@app.get("/api/spn/reglas-pdv")
def listar_reglas_spn_pdv(
    zona: Optional[str] = Query(None),
    clusters: Optional[List[str]] = Query(None),
    estado: Optional[str] = Query(None),
    buscar: Optional[str] = Query(None),
):
    res = calcular_spn_completo()
    df_all = res["pdvs_df"].copy()

    # Catálogo oficial de municipios por zona (para el selector por checkboxes)
    ciudades_por_zona = {
        z: sorted(grp["ciudad"].dropna().astype(str).str.strip().unique().tolist())
        for z, grp in df_all.groupby("zona")
    }

    df = df_all[df_all["zona"] == zona].copy() if zona else df_all.copy()
    clusters_disponibles = sorted(df["municipios_comparten_spn"].dropna().astype(str).unique().tolist())

    if clusters:
        df = df[df["municipios_comparten_spn"].isin(clusters)]
    if estado == "CERRADOS":
        df = df[~df["activo_operacion"]]
    elif estado == "EXCLUIDOS_DIST":
        df = df[df["activo_operacion"] & (~df["participa_distribucion"])]
    elif estado == "ACTIVOS":
        df = df[df["activo_operacion"]]
    if buscar:
        q = buscar.lower().strip()
        df = df[
            df["cod_contable"].astype(str).str.lower().str.contains(q)
            | df["punto_de_venta"].astype(str).str.lower().str.contains(q)
            | df["ciudad"].astype(str).str.lower().str.contains(q)
            | df["municipios_comparten_spn"].astype(str).str.lower().str.contains(q)
        ]

    cols = [
        "cod_contable", "cod_com", "punto_de_venta", "ciudad", "zona",
        "municipios_comparten_spn", "activo_operacion", "participa_distribucion",
        "obs_spn", "ppto_planta_act", "dist_total_ppto", "fin_total_ppto",
    ]
    return {
        "total": int(len(df)),
        "clusters_disponibles": clusters_disponibles,
        "ciudades_por_zona": ciudades_por_zona,
        "items": df[cols].fillna("").to_dict(orient="records"),
    }


@app.post("/api/spn/reglas-pdv")
def guardar_regla_spn_pdv(payload: ReglaSpnPdvInput):
    cod = payload.cod_contable.strip()
    # Normalización canónica: elimina espacios extras, duplicados y ordena alfabéticamente
    partes = sorted({p.strip() for p in payload.municipios_comparten_spn.split("-") if p.strip()})
    if not partes:
        raise HTTPException(status_code=400, detail="Debe seleccionar al menos un municipio para el cluster.")
    cluster_canonico = " - ".join(partes)

    with ENGINE.begin() as conn:
        conn.execute(text("DELETE FROM cfg_spn_pdv_reglas WHERE cod_contable = :cod"), {"cod": cod})
        conn.execute(
            text(
                """
                INSERT INTO cfg_spn_pdv_reglas (
                    cod_contable, municipios_comparten_spn, activo_operacion,
                    participa_distribucion, observacion
                ) VALUES (:cod, :mun, :act, :part, :obs)
                """
            ),
            {
                "cod": cod,
                "mun": cluster_canonico,
                "act": payload.activo_operacion,
                "part": payload.participa_distribucion,
                "obs": payload.observacion.strip(),
            },
        )
    return {"status": "ok", "cod_contable": cod, "municipios_comparten_spn": cluster_canonico}


@app.post("/api/spn/reglas-municipio")
def guardar_regla_spn_municipio(payload: ReglaSpnMunicipioInput):
    zona = payload.zona.strip()
    ciudad_base = payload.ciudad_base.strip()
    if not zona or not ciudad_base:
        raise HTTPException(status_code=400, detail="Zona y ciudad_base son obligatorias.")

    res_actual = calcular_spn_completo()
    df_all = res_actual["pdvs"].copy()
    df_zona = df_all[df_all["zona"].astype(str).str.strip() == zona].copy()
    if df_zona.empty:
        raise HTTPException(status_code=404, detail=f"No se encontraron PDVs para la zona '{zona}'.")

    ciudades_validas = {str(c).strip() for c in df_zona["ciudad"].dropna() if str(c).strip()}
    if ciudad_base not in ciudades_validas:
        raise HTTPException(status_code=400, detail=f"El municipio '{ciudad_base}' no pertenece a '{zona}'.")

    seleccionados = sorted({p.strip() for p in payload.municipios_comparten_spn.split("-") if p.strip() in ciudades_validas} | {ciudad_base})
    cluster_nuevo = " - ".join(seleccionados)

    # Identificar municipios que antes compartían cluster con los municipios seleccionados en esta zona
    clusters_previos = set(
        df_zona[df_zona["ciudad"].astype(str).str.strip().isin(seleccionados)]["municipios_comparten_spn"]
        .dropna()
        .astype(str)
        .str.strip()
        .tolist()
    )

    plan_cluster_por_ciudad: dict[str, str] = {c: cluster_nuevo for c in seleccionados}
    for cl_prev in clusters_previos:
        miembros_prev = [p.strip() for p in cl_prev.split("-") if p.strip() in ciudades_validas]
        restantes = sorted([m for m in miembros_prev if m not in seleccionados])
        if restantes:
            cl_restante = " - ".join(restantes)
            for m in restantes:
                plan_cluster_por_ciudad[m] = cl_restante

    try:
        reglas_exist = pd.read_sql("SELECT * FROM cfg_spn_pdv_reglas", ENGINE)
    except Exception:
        reglas_exist = pd.DataFrame(columns=["cod_contable", "municipios_comparten_spn", "activo_operacion", "participa_distribucion", "observacion"])

    mapa_reglas = {
        str(r["cod_contable"]).strip(): {
            "act": bool(r.get("activo_operacion", True)) if pd.notna(r.get("activo_operacion", True)) else True,
            "part": bool(r.get("participa_distribucion", True)) if pd.notna(r.get("participa_distribucion", True)) else True,
        }
        for _, r in reglas_exist.iterrows()
    }

    df_afectados = df_zona[df_zona["ciudad"].astype(str).str.strip().isin(plan_cluster_por_ciudad.keys())].copy()
    obs_clean = payload.observacion.strip() or "Actualizado por Municipio (Zona + Ciudad)"

    with ENGINE.begin() as conn:
        for _, row in df_afectados.iterrows():
            cod = str(row["cod_contable"]).strip()
            ciu = str(row["ciudad"]).strip()
            nuevo_mun = plan_cluster_por_ciudad[ciu]
            prev_flags = mapa_reglas.get(
                cod,
                {
                    "act": bool(row.get("activo_operacion", True)),
                    "part": bool(row.get("participa_distribucion", True)),
                },
            )
            conn.execute(text("DELETE FROM cfg_spn_pdv_reglas WHERE cod_contable = :cod"), {"cod": cod})
            conn.execute(
                text(
                    """
                    INSERT INTO cfg_spn_pdv_reglas (
                        cod_contable, municipios_comparten_spn, activo_operacion,
                        participa_distribucion, observacion
                    ) VALUES (:cod, :mun, :act, :part, :obs)
                    """
                ),
                {
                    "cod": cod,
                    "mun": nuevo_mun,
                    "act": prev_flags["act"],
                    "part": prev_flags["part"],
                    "obs": obs_clean,
                },
            )

    return {
        "status": "ok",
        "zona": zona,
        "ciudad_base": ciudad_base,
        "municipios_comparten_spn": cluster_nuevo,
        "municipios_actualizados": len(plan_cluster_por_ciudad),
        "pdvs_actualizados": int(len(df_afectados)),
    }


@app.get("/api/spn/historico")
def listar_historico_spn():
    try:
        df_h = pd.read_sql("SELECT * FROM hist_spn_versiones ORDER BY anio_ppto DESC, fecha_congelamiento DESC", ENGINE)
        return df_h.fillna("").to_dict(orient="records")
    except Exception:
        return []


@app.post("/api/spn/historico/congelar")
def congelar_historico_spn(payload: HistoricoSpnInput):
    res = calcular_spn_completo()
    k = res["kpis"]
    df_c = res["clusters_df"]

    slug = re.sub(r"[^a-z0-9]+", "_", payload.nombre_version.lower()).strip("_")
    vid = f"spn_{payload.anio_ppto}_{slug}"

    with ENGINE.begin() as conn:
        conn.execute(text("DELETE FROM hist_spn_detalle WHERE version_id = :vid"), {"vid": vid})
        conn.execute(text("DELETE FROM hist_spn_versiones WHERE version_id = :vid"), {"vid": vid})
        conn.execute(
            text(
                """
                INSERT INTO hist_spn_versiones (
                    version_id, anio_ppto, nombre_version, factor_spn,
                    total_spn_ppto, total_spn_vtar, pdvs_activos, pdvs_excluidos_dist, comentario
                ) VALUES (:vid, :anio, :nom, :fac, :sp_p, :sp_v, :act, :exc, :com)
                """
            ),
            {
                "vid": vid,
                "anio": payload.anio_ppto,
                "nom": payload.nombre_version,
                "fac": k["criterios"]["factor_spn"],
                "sp_p": k["total_spn_ppto"],
                "sp_v": k["total_spn_vtar"],
                "act": k["pdvs_activos"],
                "exc": k["pdvs_excluidos_dist"],
                "com": payload.comentario,
            },
        )

    det = pd.DataFrame({
        "version_id": vid,
        "zona": df_c["zona"],
        "municipios_comparten_spn": df_c["municipios_comparten_spn"],
        "pdvs_totales": df_c["pdvs_totales"],
        "pdvs_participantes": df_c["pdvs_participantes"],
        "spn_ppto_total": df_c["total_spn_ppto"],
        "spn_vtar_total": df_c["total_spn_vtar"],
    })
    det.to_sql("hist_spn_detalle", ENGINE, if_exists="append", index=False)
    return {"status": "ok", "version_id": vid, "total_spn_ppto": k["total_spn_ppto"]}



def _copiar_hoja_excel(ws_src, ws_dst):
    """Copia una hoja de openpyxl preservando valores, fórmulas, estilos, merges y dimensiones."""
    from copy import copy as _copy

    for row in ws_src.iter_rows():
        for cell in row:
            dst = ws_dst.cell(row=cell.row, column=cell.column, value=cell.value)
            if cell.has_style:
                dst.font = _copy(cell.font)
                dst.fill = _copy(cell.fill)
                dst.border = _copy(cell.border)
                dst.alignment = _copy(cell.alignment)
                dst.number_format = cell.number_format
                dst.protection = _copy(cell.protection)

    for rng in ws_src.merged_cells.ranges:
        ws_dst.merge_cells(str(rng))

    for col_letter, dim in ws_src.column_dimensions.items():
        if dim.width is not None:
            ws_dst.column_dimensions[col_letter].width = dim.width

    for row_idx, dim in ws_src.row_dimensions.items():
        if dim.height is not None:
            ws_dst.row_dimensions[row_idx].height = dim.height

    ws_dst.freeze_panes = ws_src.freeze_panes
    if ws_src.auto_filter and ws_src.auto_filter.ref:
        ws_dst.auto_filter.ref = ws_src.auto_filter.ref


def _extraer_bytes_respuesta(resp) -> bytes:
    if hasattr(resp, "body") and isinstance(resp.body, (bytes, bytearray)):
        return bytes(resp.body)
    if hasattr(resp, "body_iterator"):
        return b"".join(chunk for chunk in resp.body_iterator)
    raise ValueError("No se pudieron extraer bytes de la respuesta Excel.")


@app.get("/api/spn/exportar/{tipo}")
def exportar_entregable_spn(tipo: str):
    """Genera los archivos CSV oficiales para Contabilidad (Financiero) y Talento Humano."""
    if tipo == "consolidado":
        from io import BytesIO
        import inspect
        import openpyxl

        anio_act = obtener_anio_ppto_activo()
        # Llamar al exportador de Matriz Comparativa Dual con filtros vacíos (Consolidado Nacional)
        sig = inspect.signature(exportar_matriz_dual_xlsx)
        kwargs_dual = {name: None for name in sig.parameters}
        resp_dual = exportar_matriz_dual_xlsx(**kwargs_dual)
        bytes_dual = _extraer_bytes_respuesta(resp_dual)

        hojas_spec = [
            ("MATRIZ COMPARATIVA", bytes_dual),
            ("FINANCIERO DECISIÓN FINAL", exportar_entregable_spn("financiero_ppto").body),
            ("FINANCIERO VTA PPTO", exportar_entregable_spn("financiero_sug_ppto").body),
            ("FINANCIERO VTA PROM 12M", exportar_entregable_spn("financiero_vtar").body),
            ("TTHH DECISIÓN FINAL", exportar_entregable_spn("th_ppto").body),
            ("TTHH VTA PPTO", exportar_entregable_spn("th_sug_ppto").body),
            ("TTHH VTA PROM 12M", exportar_entregable_spn("th_vtar").body),
        ]

        wb_out = openpyxl.Workbook()
        wb_out.remove(wb_out.active)
        for sheet_name, raw_bytes in hojas_spec:
            wb_in = openpyxl.load_workbook(BytesIO(raw_bytes), data_only=False)
            ws_src = wb_in.active
            ws_dst = wb_out.create_sheet(title=sheet_name)
            _copiar_hoja_excel(ws_src, ws_dst)

        buf = BytesIO()
        wb_out.save(buf)
        fname = f"Analisis_Planta_PPTO_{anio_act}.xlsx"
        return Response(
            content=buf.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    res = calcular_spn_completo()
    df = res["pdvs_df"].copy()

    if tipo in ("financiero_sug_ppto", "th_sug_ppto"):
        for _dst, _src in [
            ("ppto_admon", "sug_ppto_admon"),
            ("ppto_subadmon", "sug_ppto_subadmon"),
            ("ppto_asesor", "sug_ppto_asesor"),
            ("ppto_auxiliar", "sug_ppto_auxiliar"),
            ("planta_final_base_ppto", "planta_calc_ppto"),
            ("ppto_planta_act", "sug_ppto_planta_act"),
            ("dist_admon_ppto", "dist_admon_sug_ppto"),
            ("dist_asesor_ppto", "dist_asesor_sug_ppto"),
            ("dist_auxiliar_ppto", "dist_auxiliar_sug_ppto"),
            ("dist_total_ppto", "dist_total_sug_ppto"),
            ("fin_total_ppto", "fin_total_sug_ppto"),
        ]:
            if _src in df.columns:
                df[_dst] = df[_src]

    if tipo in ("financiero_ppto", "financiero_vtar", "financiero_sug_ppto"):
        pref = "vtar" if tipo == "financiero_vtar" else "ppto"
        anio_act = obtener_anio_ppto_activo()
        xlsx_bytes = generar_excel_financiero(df, prefijo=pref, anio=anio_act)
        etiqueta = "PPTO_VENTA" if tipo == "financiero_sug_ppto" else ("VENTAS" if tipo == "financiero_vtar" else "DECISION_FINAL")
        fname = f"ExportableParaFinanciero_{anio_act}_{etiqueta}.xlsx"
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    elif tipo in ("th_ppto", "th_vtar", "th_sug_ppto"):
        pref = "vtar" if tipo == "th_vtar" else "ppto"
        xlsx_bytes = generar_excel_talento_humano(df, prefijo=pref)
        etiqueta = "PPTO_VENTA" if tipo == "th_sug_ppto" else ("VENTAS" if tipo == "th_vtar" else "DECISION_FINAL")
        fname = f"ExportableParaTalentoHumano_{etiqueta}.xlsx"
        return Response(
            content=xlsx_bytes,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
    else:
        raise HTTPException(status_code=400, detail="Tipo de entregable no válido.")


class AnioPptoInput(BaseModel):
    anio_ppto: int = Field(..., ge=2025, le=2040)


@app.get("/api/parametros/anio-ppto")
def get_anio_ppto():
    return {"anio_ppto": obtener_anio_ppto_activo()}


@app.post("/api/parametros/anio-ppto")
def set_anio_ppto(payload: AnioPptoInput):
    with ENGINE.begin() as conn:
        exists = conn.execute(text("SELECT 1 FROM cfg_parametros_modelo WHERE id = 1")).first()
        if not exists:
            ModelConfig.from_yaml().save_to_db(ENGINE)
        conn.execute(
            text("UPDATE cfg_parametros_modelo SET anio_presupuesto = :anio, anio_ppto = :anio WHERE id = 1"),
            {"anio": payload.anio_ppto},
        )
    return {"status": "ok", "anio_ppto": payload.anio_ppto}


class HistParamAnualInput(BaseModel):
    anio: int = Field(..., ge=2020, le=2050)
    meta_plus: float = Field(..., gt=0)
    meta_tradicional: float = Field(..., gt=0)


@app.get("/api/parametros/historico-anual")
def get_historico_parametros_anuales():
    """Devuelve el año a procesar + los 5 años inmediatamente anteriores (ventana móvil de 6 años)."""
    anio_base = obtener_anio_ppto_activo()
    with ENGINE.begin() as conn:
        max_hist = conn.execute(text("SELECT MAX(anio) FROM hist_parametros_anuales")).scalar()
        anio_ref = max(anio_base, int(max_hist)) if max_hist else anio_base
        anio_min = anio_ref - 5  # Año a procesar + 5 años precedentes (año -6 ya no es visible)
        rows = conn.execute(
            text("""
                SELECT anio, meta_plus, meta_tradicional
                FROM hist_parametros_anuales
                WHERE anio <= :anio_ref AND anio >= :anio_min
                ORDER BY anio DESC
            """),
            {"anio_ref": anio_ref, "anio_min": anio_min},
        ).mappings().all()
    return {
        "anio_referencia": anio_ref,
        "ventana": [anio_ref, anio_min],
        "items": [
            {
                "anio": int(r["anio"]),
                "meta_plus": float(r["meta_plus"]),
                "meta_tradicional": float(r["meta_tradicional"]),
            }
            for r in rows
        ],
    }


@app.post("/api/parametros/historico-anual")
def upsert_historico_parametro_anual(payload: HistParamAnualInput):
    with ENGINE.begin() as conn:
        conn.execute(
            text("""
                INSERT INTO hist_parametros_anuales (anio, meta_plus, meta_tradicional, fecha_actualizacion)
                VALUES (:anio, :meta_plus, :meta_tradicional, CURRENT_TIMESTAMP)
                ON CONFLICT (anio) DO UPDATE SET
                    meta_plus = EXCLUDED.meta_plus,
                    meta_tradicional = EXCLUDED.meta_tradicional,
                    fecha_actualizacion = CURRENT_TIMESTAMP
            """),
            {
                "anio": payload.anio,
                "meta_plus": payload.meta_plus,
                "meta_tradicional": payload.meta_tradicional,
            },
        )
    return {"status": "ok", "anio": payload.anio}


class ClasificarCorteInput(BaseModel):
    tabla: str = Field(..., pattern="^(ppto|spn)$")
    version_id: str
    tipo_corte: str = Field(..., pattern="^(PPTO_INICIAL|AJUSTE_TRIMESTRAL)$")
    periodo_corte: str = Field(..., pattern="^(INICIO_ANIO|Q1|Q2|Q3|Q4)$")


@app.post("/api/historico/clasificar-version")
def clasificar_version_historica(payload: ClasificarCorteInput):
    tbl = "hist_versiones_ppto" if payload.tabla == "ppto" else "hist_spn_versiones"
    with ENGINE.begin() as conn:
        res = conn.execute(
            text(f"""
                UPDATE {tbl}
                SET tipo_corte = :tipo_corte, periodo_corte = :periodo_corte
                WHERE version_id = :vid
            """),
            {
                "tipo_corte": payload.tipo_corte,
                "periodo_corte": payload.periodo_corte,
                "vid": payload.version_id,
            },
        )
        if res.rowcount == 0:
            raise HTTPException(status_code=404, detail="Versión histórica no encontrada.")
    return {"status": "ok", "version_id": payload.version_id, "tipo_corte": payload.tipo_corte, "periodo_corte": payload.periodo_corte}


@app.get("/api/historico/linea-tiempo")
def get_linea_tiempo_5_anios():
    """
    Línea de tiempo móvil de los últimos 5 años (incluyendo el año en curso).
    Diferencia PPTO_INICIAL (ancla de año) vs AJUSTE_TRIMESTRAL (Q1-Q4) y calcula
    la variación de cada trimestre frente al inicio de su mismo año.
    """
    anio_actual = obtener_anio_ppto_activo()
    anio_min = anio_actual - 4  # Ventana de 5 años incluido el año en curso

    with ENGINE.begin() as conn:
        rows = conn.execute(
            text("""
                SELECT version_id, anio_ppto, nombre_version, tipo_corte, periodo_corte,
                       total_pdvs, planta_real_momento, planta_aprobada_ppto, planta_aprobada_vtar,
                       fecha_congelamiento
                FROM hist_versiones_ppto
                WHERE anio_ppto BETWEEN :anio_min AND :anio_max
                ORDER BY
                    anio_ppto ASC,
                    CASE periodo_corte
                        WHEN 'INICIO_ANIO' THEN 0
                        WHEN 'Q1' THEN 1
                        WHEN 'Q2' THEN 2
                        WHEN 'Q3' THEN 3
                        WHEN 'Q4' THEN 4
                        ELSE 5
                    END ASC,
                    version_id ASC
            """),
            {"anio_min": anio_min, "anio_max": anio_actual},
        ).mappings().all()

    # Mapear el PPTO_INICIAL de cada año para medir la evolución intra-anual
    base_por_anio = {}
    for r in rows:
        if r["tipo_corte"] == "PPTO_INICIAL" and r["anio_ppto"] not in base_por_anio:
            base_por_anio[r["anio_ppto"]] = {
                "ppto": float(r["planta_aprobada_ppto"] or 0),
                "vtar": float(r["planta_aprobada_vtar"] or 0),
            }

    eventos = []
    for r in rows:
        anio = int(r["anio_ppto"])
        ppto = float(r["planta_aprobada_ppto"] or 0)
        vtar = float(r["planta_aprobada_vtar"] or 0)
        base = base_por_anio.get(anio)
        var_vs_inicio_ppto = round(ppto - base["ppto"], 2) if base else 0.0
        var_vs_inicio_vtar = round(vtar - base["vtar"], 2) if base else 0.0
        eventos.append({
            "version_id": str(r["version_id"]),
            "anio_ppto": anio,
            "etiqueta_eje": f"{anio} · {r['periodo_corte'].replace('INICIO_ANIO', 'Inicio')}",
            "nombre_version": r["nombre_version"],
            "tipo_corte": r["tipo_corte"],
            "periodo_corte": r["periodo_corte"],
            "total_pdvs": int(r["total_pdvs"] or 0),
            "planta_real_momento": float(r["planta_real_momento"] or 0),
            "planta_aprobada_ppto": ppto,
            "planta_aprobada_vtar": vtar,
            "var_vs_inicio_ppto": var_vs_inicio_ppto,
            "var_vs_inicio_vtar": var_vs_inicio_vtar,
            "fecha_congelamiento": str(r["fecha_congelamiento"] or ""),
        })

    return {
        "anio_en_curso": anio_actual,
        "ventana": [anio_min, anio_actual],
        "eventos": eventos,
    }


_DASH_EJ_CACHE = {"ts": 0.0, "df": None}

def invalidar_cache_dashboard_ejecutivo():
    """Invalida el cache del Dashboard Ejecutivo tras escrituras."""
    _DASH_EJ_CACHE["ts"] = 0.0
    _DASH_EJ_CACHE["df"] = None

@app.middleware("http")
async def _invalidar_cache_ejecutivo_en_escritura(request, call_next):
    response = await call_next(request)
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and response.status_code < 400:
        invalidar_cache_dashboard_ejecutivo()
    return response

def _obtener_novedades_medicas_resumen():
    """Consulta novedades médicas activas en fact_planta_activa x fact_casos_medicos discriminadas por es_movil."""
    try:
        q_med = """
            SELECT
                UPPER(TRIM(CAST(pa.es_movil AS TEXT))) AS es_movil,
                COUNT(DISTINCT pa.empleado_cc) AS casos_medicos
            FROM fact_planta_activa pa
            INNER JOIN (
                SELECT DISTINCT TRIM(CAST(empleado_cc AS TEXT)) AS cc
                FROM fact_casos_medicos
                WHERE empleado_cc IS NOT NULL
            ) cm
                ON TRIM(CAST(pa.empleado_cc AS TEXT)) = cm.cc
            GROUP BY UPPER(TRIM(CAST(pa.es_movil AS TEXT)))
        """
        df_m = pd.read_sql(q_med, ENGINE)
        m_map = {str(r["es_movil"] or ""): int(r["casos_medicos"] or 0) for _, r in df_m.iterrows()}
        fija_med = m_map.get("NO", 0)
        spn_med = m_map.get("SI", 0)
        return {"fija": fija_med, "spn": spn_med, "total": fija_med + spn_med}
    except Exception:
        return {"fija": 0, "spn": 0, "total": 0}


def _obtener_base_dashboard_ejecutivo(ttl_sec: float = 15.0):
    """Obtiene el DataFrame base de PDVs activos enriquecido con SPN real operativo (sin casos médicos) y caché TTL corto."""
    import time as _time
    now = _time.time()
    if _DASH_EJ_CACHE["df"] is not None and (now - _DASH_EJ_CACHE["ts"]) < ttl_sec:
        return _DASH_EJ_CACHE["df"].copy()

    res = calcular_spn_completo()
    df_b = res["pdvs_df"].copy()
    if "activo_operacion" in df_b.columns:
        df_b = df_b[df_b["activo_operacion"] == True].copy()

    def _norm_c(v):
        s = str(v or "").strip()
        if s.endswith(".0"):
            s = s[:-2]
        return s.lstrip("0") or "0"

    q_real_spn = """
        SELECT
            TRIM(CAST(pa.cod_contable AS TEXT)) AS cod_contable,
            COUNT(*) AS real_spn_sin_medicos
        FROM fact_planta_activa pa
        LEFT JOIN (
            SELECT DISTINCT empleado_cc
            FROM fact_casos_medicos
            WHERE empleado_cc IS NOT NULL
        ) cm
            ON TRIM(CAST(pa.empleado_cc AS TEXT)) = TRIM(CAST(cm.empleado_cc AS TEXT))
        WHERE UPPER(TRIM(CAST(pa.es_movil AS TEXT))) = 'SI'
          AND cm.empleado_cc IS NULL
        GROUP BY TRIM(CAST(pa.cod_contable AS TEXT))
    """
    try:
        df_rs = pd.read_sql(q_real_spn, ENGINE)
        df_rs["_k"] = df_rs["cod_contable"].map(_norm_c)
        spn_map = df_rs.groupby("_k")["real_spn_sin_medicos"].sum().to_dict()
    except Exception:
        spn_map = {}

    df_b["_k_cod"] = df_b["cod_contable"].map(_norm_c)
    df_b["real_spn_operativo"] = df_b["_k_cod"].map(lambda k: float(spn_map.get(k, 0.0)))

    _DASH_EJ_CACHE["ts"] = now
    _DASH_EJ_CACHE["df"] = df_b
    return df_b.copy()


@app.get("/api/dashboard/ejecutivo")
def get_dashboard_ejecutivo(
    zona: str = None,
    ciudad: str = None,
    tienda: str = None,
    formato: str = None,
    escenario: str = "ppto",
    componente: str = "total",
    estado_desviacion: str = "todos",
    umbral_desv_pct: float = 10.0,
    umbral_spn_pct: float = 12.0,
    exportar_todo: bool = False,
):
    """Endpoint analítico integral (Módulos 1 a 6) para el Dashboard Ejecutivo."""
    df_base = _obtener_base_dashboard_ejecutivo()

    def _limpio(s):
        return str(s or "").strip()

    def _safe_div(num, den):
        if den is None or abs(float(den)) < 1e-9:
            return None
        return round(float(num) / float(den), 2)

    df_base["_zona"] = df_base["zona"].map(_limpio) if "zona" in df_base.columns else ""
    df_base["_ciudad"] = df_base["ciudad"].map(_limpio) if "ciudad" in df_base.columns else ""
    df_base["_pdv"] = df_base["punto_de_venta"].map(_limpio) if "punto_de_venta" in df_base.columns else ""
    df_base["_cod"] = df_base["cod_contable"].map(_limpio) if "cod_contable" in df_base.columns else ""
    df_base["_formato"] = df_base["unidad_negocio"].map(_limpio) if "unidad_negocio" in df_base.columns else "Sin clasificar"

    filtros_disp = {
        "zonas": sorted([z for z in df_base["_zona"].unique() if z]),
        "ciudades": sorted([c for c in df_base["_ciudad"].unique() if c]),
        "formatos": sorted([f for f in df_base["_formato"].unique() if f]),
    }

    num_cols = [
        "planta_real_sin_medicos",
        "planta_calc_ppto", "sug_ppto_admon", "sug_ppto_subadmon", "sug_ppto_asesor", "sug_ppto_auxiliar",
        "dist_total_sug_ppto", "dist_admon_sug_ppto", "dist_asesor_sug_ppto", "dist_auxiliar_sug_ppto",
        "planta_final_base_vtar", "vtar_admon", "vtar_subadmon", "vtar_asesor", "vtar_auxiliar",
        "dist_total_vtar", "dist_admon_vtar", "dist_asesor_vtar", "dist_auxiliar_vtar",
        "planta_final_base_ppto", "ppto_admon", "ppto_subadmon", "ppto_asesor", "ppto_auxiliar",
        "dist_total_ppto", "dist_admon_ppto", "dist_asesor_ppto", "dist_auxiliar_ppto",
        "ppto_vta_total_mes", "vta_real_prom_mes",
    ]
    for col in num_cols:
        df_base[col] = pd.to_numeric(df_base[col], errors="coerce").fillna(0.0) if col in df_base.columns else 0.0

    # Escenarios de dotación: Esc 1 = sug_ppto (PPTO Venta), Esc 2 = vtar (12M), Esc 3 = ppto (Definitivo)
    df_base["_e1_fija"] = df_base["planta_calc_ppto"]
    df_base["_e1_spn"] = df_base["dist_total_sug_ppto"]
    df_base["_e1_tot"] = df_base["_e1_fija"] + df_base["_e1_spn"]

    df_base["_e2_fija"] = df_base["planta_final_base_vtar"]
    df_base["_e2_spn"] = df_base["dist_total_vtar"]
    df_base["_e2_tot"] = df_base["_e2_fija"] + df_base["_e2_spn"]

    df_base["_e3_fija"] = df_base["planta_final_base_ppto"]
    df_base["_e3_spn"] = df_base["dist_total_ppto"]
    df_base["_e3_tot"] = df_base["_e3_fija"] + df_base["_e3_spn"]

    df_base["_real_fija"] = df_base["planta_real_sin_medicos"]
    df_base["_real_spn"] = pd.to_numeric(df_base.get("real_spn_operativo", 0.0), errors="coerce").fillna(0.0)
    df_base["_real_tot"] = df_base["_real_fija"] + df_base["_real_spn"]

    esc_map = {
        "sug_ppto": ("_e1_fija", "_e1_spn", "_e1_tot", "Escenario 1 · PPTO Venta"),
        "vtar": ("_e2_fija", "_e2_spn", "_e2_tot", "Escenario 2 · Ventas 12M"),
        "ppto": ("_e3_fija", "_e3_spn", "_e3_tot", "Escenario 3 · Presupuesto Sugerido"),
    }
    col_f, col_s, col_t, esc_label = esc_map.get(escenario, esc_map["ppto"])
    comp_col = {"fija": col_f, "spn": col_s, "total": col_t}.get(componente, col_t)
    real_comp_col = {"fija": "_real_fija", "spn": "_real_spn", "total": "_real_tot"}.get(componente, "_real_tot")

    # Convención analítica unificada (paridad con Análisis Planta PDV): Diferencia = Presupuesto - Real
    df_base["_desv_abs"] = df_base[comp_col] - df_base[real_comp_col]
    df_base["_estado_desv"] = np.where(
        df_base["_desv_abs"] < -1e-6, "excedente",
        np.where(df_base["_desv_abs"] > 1e-6, "deficit", "equilibrio")
    )

    df = df_base.copy()
    if zona and zona != "TODAS":
        df = df[df["_zona"] == zona]
    if ciudad and ciudad != "TODAS":
        df = df[df["_ciudad"] == ciudad]
    if formato and formato != "TODOS":
        df = df[df["_formato"] == formato]
    if tienda and _limpio(tienda):
        q = _limpio(tienda).lower()
        df = df[df["_pdv"].str.lower().str.contains(q, na=False) | df["_cod"].str.lower().str.contains(q, na=False)]
    if estado_desviacion and estado_desviacion != "todos":
        df = df[df["_estado_desv"] == estado_desviacion]

    n_tiendas = int(len(df))
    e1_f, e1_s, e1_t = float(df["_e1_fija"].sum()), float(df["_e1_spn"].sum()), float(df["_e1_tot"].sum())
    e2_f, e2_s, e2_t = float(df["_e2_fija"].sum()), float(df["_e2_spn"].sum()), float(df["_e2_tot"].sum())
    e3_f, e3_s, e3_t = float(df["_e3_fija"].sum()), float(df["_e3_spn"].sum()), float(df["_e3_tot"].sum())
    r_f, r_s, r_t = float(df["_real_fija"].sum()), float(df["_real_spn"].sum()), float(df["_real_tot"].sum())

    ppto_sel = float(df[comp_col].sum())
    real_sel = float(df[real_comp_col].sum())
    desv_abs = round(ppto_sel - real_sel, 2)
    desv_pct = _safe_div(desv_abs * 100.0, ppto_sel)
    cumpl_pct = _safe_div(real_sel * 100.0, ppto_sel)
    vta_ppto_mes = round(float(df["ppto_vta_total_mes"].sum()), 2)
    vta_real_mes = round(float(df["vta_real_prom_mes"].sum()), 2)
    _es_auto = df["_formato"].astype(str).str.upper().str.contains("AUTO|PLUS", regex=True) if "_formato" in df.columns else (df.index < 0)
    _df_auto = df[_es_auto]
    _df_trad = df[~_es_auto]
    prod_ppto_auto = round(_safe_div(float(_df_auto["ppto_vta_total_mes"].sum()), float(_df_auto["_e1_fija"].sum())) or 0.0, 1)
    prod_ppto_trad = round(_safe_div(float(_df_trad["ppto_vta_total_mes"].sum()), float(_df_trad["_e1_fija"].sum())) or 0.0, 1)
    prod_vta12_auto = round(_safe_div(float(_df_auto["vta_real_prom_mes"].sum()), float(_df_auto["_e2_fija"].sum())) or 0.0, 1)
    prod_vta12_trad = round(_safe_div(float(_df_trad["vta_real_prom_mes"].sum()), float(_df_trad["_e2_fija"].sum())) or 0.0, 1)
    prod_sug_ppto_auto = round(_safe_div(float(_df_auto["ppto_vta_total_mes"].sum()), float(_df_auto["_e3_fija"].sum())) or 0.0, 1)
    prod_sug_ppto_trad = round(_safe_div(float(_df_trad["ppto_vta_total_mes"].sum()), float(_df_trad["_e3_fija"].sum())) or 0.0, 1)
    prod_sug_vta12_auto = round(_safe_div(float(_df_auto["vta_real_prom_mes"].sum()), float(_df_auto["_e3_fija"].sum())) or 0.0, 1)
    prod_sug_vta12_trad = round(_safe_div(float(_df_trad["vta_real_prom_mes"].sum()), float(_df_trad["_e3_fija"].sum())) or 0.0, 1)
    vta_6m_mes = round(float(df["vta_prom_ultimos_6m"].fillna(0).sum()), 2) if "vta_prom_ultimos_6m" in df.columns else 0.0
    vta_2m_mes = round(float(df["vta_prom_ultimos_2m"].fillna(0).sum()), 2) if "vta_prom_ultimos_2m" in df.columns else 0.0

    # Módulo 1 & 2: Escenarios y Cascada
    escenarios_out = [
        {
            "id": "sug_ppto", "nombre": "Esc. 1 · PPTO Ventas",
            "fija": round(e1_f, 2), "spn": round(e1_s, 2), "total": round(e1_t, 2),
            "pct_spn": _safe_div(e1_s * 100.0, e1_t),
            "diff_vs_e3_abs": round(e1_t - e3_t, 2),
            "diff_vs_e3_pct": _safe_div((e1_t - e3_t) * 100.0, e3_t),
        },
        {
            "id": "vtar", "nombre": "Esc. 2 · Ventas 12M",
            "fija": round(e2_f, 2), "spn": round(e2_s, 2), "total": round(e2_t, 2),
            "pct_spn": _safe_div(e2_s * 100.0, e2_t),
            "diff_vs_e3_abs": round(e2_t - e3_t, 2),
            "diff_vs_e3_pct": _safe_div((e2_t - e3_t) * 100.0, e3_t),
        },
        {
            "id": "ppto", "nombre": "Esc. 3 · Análisis Sugerido",
            "fija": round(e3_f, 2), "spn": round(e3_s, 2), "total": round(e3_t, 2),
            "pct_spn": _safe_div(e3_s * 100.0, e3_t),
            "diff_vs_e3_abs": 0.0,
            "diff_vs_e3_pct": 0.0 if e3_t != 0 else None,
        },
    ]

    waterfall = [
        {"etiqueta": "Esc. 1 PPTO", "inicio": 0.0, "fin": round(e1_t, 2), "delta": round(e1_t, 2)},
        {"etiqueta": "Δ Esc. 2 vs 1", "inicio": round(e1_t, 2), "fin": round(e2_t, 2), "delta": round(e2_t - e1_t, 2)},
        {"etiqueta": "Δ Fija a Def.", "inicio": round(e2_t, 2), "fin": round(e2_t + (e3_f - e2_f), 2), "delta": round(e3_f - e2_f, 2)},
        {"etiqueta": "Δ SPN a Def.", "inicio": round(e2_t + (e3_f - e2_f), 2), "fin": round(e3_t, 2), "delta": round(e3_s - e2_s, 2)},
        {"etiqueta": "Esc. 3 Análisis Sugerido", "inicio": 0.0, "fin": round(e3_t, 2), "delta": round(e3_t, 2)},
    ]

    # Módulo 3 & 4: Desviaciones Real - Presupuestado y Supernumerarios
    conteo_desv = {
        "deficit": int((df["_estado_desv"] == "deficit").sum()),
        "equilibrio": int((df["_estado_desv"] == "equilibrio").sum()),
        "excedente": int((df["_estado_desv"] == "excedente").sum()),
    }

    tiendas_rows = []
    for _, r in df.iterrows():
        t_e1 = float(r["_e1_tot"])
        t_e2 = float(r["_e2_tot"])
        t_e3 = float(r["_e3_tot"])
        t_real = float(r["_real_tot"])
        t_spn3 = float(r["_e3_spn"])
        t_ppto_comp = float(r[comp_col])
        t_real_comp = float(r[real_comp_col])
        t_diff_comp = round(t_ppto_comp - t_real_comp, 2)
        t_diff = round(t_e3 - t_real, 2)
        tiendas_rows.append({
            "cod": r["_cod"],
            "pdv": r["_pdv"],
            "zona": r["_zona"],
            "ciudad": r["_ciudad"],
            "formato": r["_formato"],
            "e1_fija": round(float(r["_e1_fija"]), 2),
            "e1_spn": round(float(r["_e1_spn"]), 2),
            "e1_total": round(t_e1, 2),
            "e2_fija": round(float(r["_e2_fija"]), 2),
            "e2_spn": round(float(r["_e2_spn"]), 2),
            "e2_total": round(t_e2, 2),
            "e3_fija": round(float(r["_e3_fija"]), 2),
            "e3_spn": round(t_spn3, 2),
            "e3_total": round(t_e3, 2),
            "real_fija": round(float(r["_real_fija"]), 2),
            "real_spn": round(float(r["_real_spn"]), 2),
            "real_total": round(t_real, 2),
            "ppto_comp": round(t_ppto_comp, 2),
            "real_comp": round(t_real_comp, 2),
            "diff_comp": t_diff_comp,
            "diff_real_vs_e3": t_diff,
            "diff_pct": _safe_div(t_diff * 100.0, t_e3),
            "pct_spn": _safe_div(t_spn3 * 100.0, t_e3),
            "vta_ppto_mes": round(float(r["ppto_vta_total_mes"]), 2),
            "vta_real_mes": round(float(r["vta_real_prom_mes"]), 2),
            "ajuste_manual": bool(r.get("ajuste_manual", False)),
        })

    mayores_excedentes = sorted([x for x in tiendas_rows if x["diff_comp"] < 0], key=lambda x: x["diff_comp"])[:10]
    mayores_deficits = sorted([x for x in tiendas_rows if x["diff_comp"] > 0], key=lambda x: -x["diff_comp"])[:10]
    top_spn_tiendas = sorted(tiendas_rows, key=lambda x: -x["e3_spn"])[:10]
    top_diff_escenarios = sorted(tiendas_rows, key=lambda x: -abs(x["e3_total"] - x["e1_total"]))[:10]

    # Módulo 5: Jerarquía Zona -> Ciudad
    esc_tot = float(df[col_t].sum()) if n_tiendas > 0 else 0.0
    esc_corto_lbl = esc_label.split("·")[0].strip()

    zonas_out = []
    ciudades_out = []
    if n_tiendas > 0:
        for zn, g in df.groupby("_zona", sort=False):
            zf = float(g[col_f].sum())
            zs = float(g[col_s].sum())
            zt = float(g[col_t].sum())
            zr = float(g["_real_tot"].sum())
            zp_c = float(g[comp_col].sum())
            zr_c = float(g[real_comp_col].sum())
            zd = round(zp_c - zr_c, 2)
            zonas_out.append({
                "zona": zn, "tiendas": int(len(g)),
                "e1_total": round(float(g["_e1_tot"].sum()), 2),
                "e2_total": round(float(g["_e2_tot"].sum()), 2),
                "ppto_fija": round(zf, 2), "ppto_spn": round(zs, 2), "ppto_total": round(zt, 2),
                "real_total": round(zr, 2), "ppto_comp": round(zp_c, 2), "real_comp": round(zr_c, 2), "diff_abs": zd,
                "diff_pct": _safe_div(zd * 100.0, zt),
                "cumpl_pct": _safe_div(zr * 100.0, zt),
                "pct_spn": _safe_div(zs * 100.0, zt),
                "participacion_pct": _safe_div(zt * 100.0, esc_tot),
                "prom_tienda": _safe_div(zt, len(g)),
            })
        zonas_out.sort(key=lambda x: -x["ppto_total"])

        for (zn, cd), g in df.groupby(["_zona", "_ciudad"], sort=False):
            cf = float(g[col_f].sum())
            cs = float(g[col_s].sum())
            ct = float(g[col_t].sum())
            cr = float(g["_real_tot"].sum())
            cp_c = float(g[comp_col].sum())
            cr_c = float(g[real_comp_col].sum())
            cd_abs = round(cp_c - cr_c, 2)
            ciudades_out.append({
                "zona": zn, "ciudad": cd, "tiendas": int(len(g)),
                "ppto_fija": round(cf, 2), "ppto_spn": round(cs, 2), "ppto_total": round(ct, 2),
                "real_total": round(cr, 2), "ppto_comp": round(cp_c, 2), "real_comp": round(cr_c, 2), "diff_abs": cd_abs,
                "cumpl_pct": _safe_div(cr * 100.0, ct),
                "pct_spn": _safe_div(cs * 100.0, ct),
                "participacion_pct": _safe_div(ct * 100.0, esc_tot),
                "prom_tienda": _safe_div(ct, len(g)),
            })
        ciudades_out.sort(key=lambda x: -x["ppto_total"])

    # Módulo 6: Tipo de tienda (formato)
    formatos_out = []
    if n_tiendas > 0:
        for fmt, g in df.groupby("_formato", sort=False):
            nt = int(len(g))
            ff = float(g[col_f].sum())
            fs = float(g[col_s].sum())
            ft = float(g[col_t].sum())
            fr = float(g["_real_tot"].sum())
            fp_c = float(g[comp_col].sum())
            fr_c = float(g[real_comp_col].sum())
            fd = round(fp_c - fr_c, 2)
            formatos_out.append({
                "formato": fmt, "tiendas": nt,
                "e1_total": round(float(g["_e1_tot"].sum()), 2),
                "e2_total": round(float(g["_e2_tot"].sum()), 2),
                "e3_total": round(float(g["_e3_tot"].sum()), 2),
                "ppto_fija": round(ff, 2), "ppto_spn": round(fs, 2),
                "real_total": round(fr, 2), "ppto_comp": round(fp_c, 2), "real_comp": round(fr_c, 2), "diff_abs": fd,
                "diff_pct": _safe_div(fd * 100.0, ft),
                "participacion_pct": _safe_div(ft * 100.0, esc_tot),
                "pct_spn": _safe_div(fs * 100.0, ft),
                "prom_tienda": _safe_div(ft, nt),
                "prom_fija": _safe_div(ff, nt),
                "prom_spn": _safe_div(fs, nt),
            })
        formatos_out.sort(key=lambda x: -x["e3_total"])

    # Capa de Inteligencia Analítica (hallazgos descriptivos con evidencia y umbrales configurables)
    hallazgos = []
    if zonas_out:
        z_max_abs = max(zonas_out, key=lambda x: abs(x["diff_abs"]))
        hallazgos.append({
            "tipo": "Desviación Zonal",
            "hallazgo": f"La zona {z_max_abs['zona']} concentra la mayor desviación absoluta ({esc_corto_lbl} - Real).",
            "evidencia": f"Diferencia: {z_max_abs['diff_abs']:+.2f} personas ({esc_corto_lbl}: {z_max_abs['ppto_comp']:.2f} vs. Real: {z_max_abs['real_comp']:.2f}).",
            "causa": f"Diferencia entre la dotación registrada en planta real y el dimensionamiento de {esc_corto_lbl} en la zona.",
            "impacto": f"Representa el {z_max_abs['participacion_pct'] or 0:.1f}% de la planta presupuestada ({esc_corto_lbl}) filtrada.",
            "accion": "Revisar en detalle las tiendas de mayor brecha en la zona y validar si responde a cobertura o exceso.",
        })
    if formatos_out:
        f_max_abs = max(formatos_out, key=lambda x: abs(x["diff_abs"]))
        hallazgos.append({
            "tipo": "Formato de Tienda",
            "hallazgo": f"El formato {f_max_abs['formato']} registra la mayor diferencia absoluta frente a {esc_corto_lbl}.",
            "evidencia": f"Diferencia: {f_max_abs['diff_abs']:+.2f} personas en {f_max_abs['tiendas']} tiendas (Promedio: {f_max_abs['prom_tienda'] or 0:.2f} pers/tienda).",
            "causa": "Estructura operativa propia del formato y su participación en el total de tiendas.",
            "impacto": f"Participación del {f_max_abs['participacion_pct'] or 0:.1f}% en la planta presupuestada ({esc_corto_lbl}) del alcance.",
            "accion": "Comparar los tres escenarios en este formato para verificar si la brecha es estructural o puntual.",
        })
    if ciudades_out:
        c_max_exc = max(ciudades_out, key=lambda x: x["diff_abs"])
        if c_max_exc["diff_abs"] > 0:
            hallazgos.append({
                "tipo": "Excedente por Ciudad",
                "hallazgo": f"{c_max_exc['ciudad']} ({c_max_exc['zona']}) presenta el mayor saldo positivo (Real > Sugerido).",
                "evidencia": f"Excedente bruto de {c_max_exc['diff_abs']:+.2f} personas ({c_max_exc['tiendas']} tiendas).",
                "causa": "Dotación real activa superior a la planta sugerida asignada en el municipio.",
                "impacto": "Requiere verificación operativa antes de asumir ineficiencia (revisar vacantes, transiciones o 24H).",
                "accion": "Auditar el listado de tiendas de la ciudad en el análisis territorial.",
            })
    pct_spn_global = _safe_div(e3_s * 100.0, e3_t) or 0.0
    if pct_spn_global >= umbral_spn_pct:
        hallazgos.append({
            "tipo": "Alerta SPN (Umbral Configurable)",
            "hallazgo": f"La participación de supernumerarios ({pct_spn_global:.1f}%) supera el umbral configurado ({umbral_spn_pct:.1f}%).",
            "evidencia": f"SPN Sugerido: {e3_s:.2f} de {e3_t:.2f} personas totales (Esc. 1: {e1_s:.2f} · Esc. 2: {e2_s:.2f}).",
            "causa": "Acumulación de cobertura por clústeres, respaldo >= 8 personas o ajustes en escenarios.",
            "impacto": "Sensibilidad de la cobertura operativa a la distribución entre tiendas del clúster.",
            "accion": "Validar la asignación por clúster y ajustar el umbral en el panel según criterio del negocio.",
        })

    def _calcular_periodos_ventas(corte_ym: str) -> dict:
        meses_es = ["Ene", "Feb", "Mar", "Abr", "May", "Jun", "Jul", "Ago", "Sep", "Oct", "Nov", "Dic"]
        corte = (corte_ym or "").strip()
        if len(corte) == 7 and corte[4] == "-":
            try:
                y_fin, m_fin = int(corte[:4]), int(corte[5:7])
                if 1 <= m_fin <= 12:
                    def _retro(y: int, m: int, n: int) -> str:
                        tot = (y * 12 + (m - 1)) - n
                        yy, mm = divmod(tot, 12)
                        return f"{meses_es[mm]} {yy}"
                    fin_lbl = _retro(y_fin, m_fin, 0)
                    return {
                        "corte_ventas_12m": corte,
                        "periodo_12m": f"{_retro(y_fin, m_fin, 11)} – {fin_lbl}",
                        "periodo_6m": f"{_retro(y_fin, m_fin, 5)} – {fin_lbl}",
                        "periodo_2m": f"{_retro(y_fin, m_fin, 1)} – {fin_lbl}",
                    }
            except Exception:
                pass
        return {"corte_ventas_12m": "", "periodo_12m": "", "periodo_6m": "", "periodo_2m": ""}

    cfg_activa = ModelConfig.from_db(ENGINE)
    periodos_vta = _calcular_periodos_ventas(cfg_activa.corte_ventas_12m)

    return {
        "meta": {
            "escenario_activo": escenario,
            "escenario_label": esc_label,
            "componente_activo": componente,
            "anio_presupuesto": cfg_activa.anio_presupuesto,
            "periodos_ventas": periodos_vta,
            "convencion_desviacion": "Real - Presupuestado",
            "umbrales_configurables": {"umbral_desv_pct": umbral_desv_pct, "umbral_spn_pct": umbral_spn_pct},
            "filtros_disponibles": filtros_disp,
        },
        "kpis": {
            "tiendas": n_tiendas,
            "e1_fija": round(e1_f, 2), "e1_spn": round(e1_s, 2), "e1_total": round(e1_t, 2),
            "e2_fija": round(e2_f, 2), "e2_spn": round(e2_s, 2), "e2_total": round(e2_t, 2),
            "e3_fija": round(e3_f, 2), "e3_spn": round(e3_s, 2), "e3_total": round(e3_t, 2),
            "real_fija": round(r_f, 2), "real_spn": round(r_s, 2), "real_total": round(r_t, 2),
            "desv_fija_e3": round(r_f - e3_f, 2), "desv_spn_e3": round(r_s - e3_s, 2), "desv_total_e3": round(r_t - e3_t, 2),
            "ppto_seleccionado": round(ppto_sel, 2),
            "real_seleccionado": round(real_sel, 2),
            "desviacion_abs": desv_abs,
            "desviacion_pct": desv_pct,
            "cumplimiento_pct": cumpl_pct,
            "participacion_spn_pct": _safe_div(e3_s * 100.0, e3_t),
            "promedio_por_tienda": _safe_div(e3_t, n_tiendas),
            "venta_ppto_mes": vta_ppto_mes,
            "venta_real_mes": vta_real_mes,
            "venta_ultimos_6m": vta_6m_mes,
            "venta_ultimos_2m": vta_2m_mes,
            "prod_ppto_auto": prod_ppto_auto,
            "prod_ppto_trad": prod_ppto_trad,
            "prod_vta12_auto": prod_vta12_auto,
            "prod_vta12_trad": prod_vta12_trad,
            "prod_sug_ppto_auto": prod_sug_ppto_auto,
            "prod_sug_ppto_trad": prod_sug_ppto_trad,
            "prod_sug_vta12_auto": prod_sug_vta12_auto,
            "prod_sug_vta12_trad": prod_sug_vta12_trad,
        },
        "escenarios": escenarios_out,
        "waterfall": waterfall,
        "conteo_desviacion": conteo_desv,
        "zonas": zonas_out,
        "ciudades": ciudades_out,
        "formatos": formatos_out,
        "tiendas": tiendas_rows if exportar_todo else (
            tiendas_rows[:250] + [
                x for x in (mayores_excedentes + mayores_deficits + top_spn_tiendas + top_diff_escenarios)
                if x["cod"] not in {r["cod"] for r in tiendas_rows[:250]}
            ]
        ),
        "rankings": {
            "excedentes": mayores_excedentes,
            "deficits": mayores_deficits,
            "top_spn": top_spn_tiendas,
            "top_diff_escenarios": top_diff_escenarios,
        },
        "novedades_medicas": _obtener_novedades_medicas_resumen(),
        "hallazgos": hallazgos,
    }


# ============================================================================
# LÍNEA BASE OFICIAL DE INICIO DE AÑO (Puente hacia Revisión Trimestral y Mensual)
# ============================================================================

class GuardarLineaBaseInput(BaseModel):
    anio_vigencia: int
    nombre_version: str
    escenario_aprobado: str = "PENDIENTE_APROBACION"  # PENDIENTE_APROBACION | ESC_1 | ESC_2 | ESC_3
    observacion_aprobacion: str = ""


class AprobarLineaBaseInput(BaseModel):
    escenario_aprobado: str  # PENDIENTE_APROBACION | ESC_1 | ESC_2 | ESC_3
    observacion_aprobacion: str = ""


def _asegurar_tablas_linea_base():
    with ENGINE.begin() as conn:
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS base_planta_aprobada_cab (
                id_linea_base TEXT PRIMARY KEY,
                anio_vigencia INTEGER NOT NULL,
                nombre_version TEXT NOT NULL,
                escenario_aprobado TEXT NOT NULL DEFAULT 'PENDIENTE_APROBACION',
                estado TEXT NOT NULL DEFAULT 'PENDIENTE_APROBACION',
                observacion_aprobacion TEXT DEFAULT '',
                corte_ventas_12m TEXT DEFAULT '',
                meta_autoservicio DOUBLE PRECISION DEFAULT 0,
                meta_tradicional DOUBLE PRECISION DEFAULT 0,
                total_pdvs INTEGER DEFAULT 0,
                planta_fija_e1 DOUBLE PRECISION DEFAULT 0,
                planta_fija_e2 DOUBLE PRECISION DEFAULT 0,
                planta_fija_e3 DOUBLE PRECISION DEFAULT 0,
                planta_fija_aprobada DOUBLE PRECISION DEFAULT 0,
                venta_ppto_mes_total DOUBLE PRECISION DEFAULT 0,
                venta_real_12m_total DOUBLE PRECISION DEFAULT 0,
                fecha_registro TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                fecha_actualizacion TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """))
        conn.execute(text("""
            CREATE TABLE IF NOT EXISTS base_planta_aprobada_det (
                id_linea_base TEXT NOT NULL,
                anio_vigencia INTEGER NOT NULL,
                cod_contable TEXT,
                cod_com TEXT,
                zona TEXT,
                ciudad TEXT,
                punto_de_venta TEXT,
                unidad_negocio TEXT,
                servicio_24h TEXT,
                vta_ppto_mes DOUBLE PRECISION DEFAULT 0,
                vta_real_12m DOUBLE PRECISION DEFAULT 0,
                planta_real_sin_medicos DOUBLE PRECISION DEFAULT 0,
                planta_fija_e1 DOUBLE PRECISION DEFAULT 0,
                planta_fija_e2 DOUBLE PRECISION DEFAULT 0,
                planta_fija_e3 DOUBLE PRECISION DEFAULT 0,
                planta_fija_aprobada DOUBLE PRECISION DEFAULT 0,
                planta_spn_aprobada DOUBLE PRECISION DEFAULT 0,
                spn_sub_admon DOUBLE PRECISION DEFAULT 0,
                spn_as DOUBLE PRECISION DEFAULT 0,
                spn_aux_c DOUBLE PRECISION DEFAULT 0,
                aumento_condicionado DOUBLE PRECISION DEFAULT 0
            )
        """))


@app.get("/api/linea-base")
def listar_lineas_base():
    _asegurar_tablas_linea_base()
    df_lb = pd.read_sql(
        "SELECT * FROM base_planta_aprobada_cab ORDER BY anio_vigencia DESC, fecha_actualizacion DESC",
        ENGINE,
    )
    items = []
    for _, r in df_lb.iterrows():
        items.append({
            "id_linea_base": r["id_linea_base"],
            "anio_vigencia": int(r["anio_vigencia"]),
            "nombre_version": r["nombre_version"],
            "escenario_aprobado": r["escenario_aprobado"],
            "estado": r["estado"],
            "observacion_aprobacion": r["observacion_aprobacion"] or "",
            "corte_ventas_12m": r["corte_ventas_12m"] or "",
            "total_pdvs": int(r["total_pdvs"] or 0),
            "planta_fija_e1": round(float(r["planta_fija_e1"] or 0), 2),
            "planta_fija_e2": round(float(r["planta_fija_e2"] or 0), 2),
            "planta_fija_e3": round(float(r["planta_fija_e3"] or 0), 2),
            "planta_fija_aprobada": round(float(r["planta_fija_aprobada"] or 0), 2),
            "fecha_actualizacion": str(r["fecha_actualizacion"])[:19] if pd.notna(r["fecha_actualizacion"]) else "",
        })
    return {"items": items}


@app.post("/api/linea-base/guardar")
def guardar_linea_base_inicio_anio(payload: GuardarLineaBaseInput):
    _asegurar_tablas_linea_base()
    esc = (payload.escenario_aprobado or "PENDIENTE_APROBACION").strip().upper()
    if esc not in {"PENDIENTE_APROBACION", "ESC_1", "ESC_2", "ESC_3"}:
        raise HTTPException(status_code=400, detail="Escenario inválido. Use PENDIENTE_APROBACION, ESC_1, ESC_2 o ESC_3.")

    cfg = ModelConfig.from_db(ENGINE)
    df_det, _ = leer_resultados_persistidos_bd()

    slug = re.sub(r"[^a-z0-9]+", "_", payload.nombre_version.lower()).strip("_") or "inicio_anio"
    id_lb = f"lb_{payload.anio_vigencia}_{slug}"
    estado = "PENDIENTE_APROBACION" if esc == "PENDIENTE_APROBACION" else "APROBADO_INICIO_ANIO"

    col_map = {
        "ESC_1": "planta_calc_ppto",
        "ESC_2": "planta_final_base_vtar",
        "ESC_3": "planta_final_base_ppto",
        "PENDIENTE_APROBACION": "planta_final_base_ppto",
    }
    col_aprob = col_map[esc]

    e1_series = df_det["planta_calc_ppto"].fillna(0)
    e2_series = df_det["planta_final_base_vtar"].fillna(0)
    e3_series = df_det["planta_final_base_ppto"].fillna(0)
    aprob_series = df_det[col_aprob].fillna(0)

    det_rows = pd.DataFrame({
        "id_linea_base": id_lb,
        "anio_vigencia": payload.anio_vigencia,
        "cod_contable": df_det["cod_contable"].astype(str),
        "cod_com": df_det["cod_com"].astype(str),
        "zona": df_det["zona"].astype(str),
        "ciudad": df_det["ciudad"].astype(str),
        "punto_de_venta": df_det["punto_de_venta"].astype(str),
        "unidad_negocio": df_det["unidad_negocio"].astype(str),
        "servicio_24h": df_det["servicio_24h"].fillna("NO").astype(str),
        "vta_ppto_mes": df_det["ppto_vta_total_mes"].fillna(0).astype(float),
        "vta_real_12m": df_det["vta_real_prom_mes"].fillna(0).astype(float),
        "planta_real_sin_medicos": df_det["planta_real_sin_medicos"].fillna(0).astype(float),
        "planta_fija_e1": e1_series.astype(float),
        "planta_fija_e2": e2_series.astype(float),
        "planta_fija_e3": e3_series.astype(float),
        "planta_fija_aprobada": aprob_series.astype(float),
        "planta_spn_aprobada": 0.0,
        "spn_sub_admon": 0.0,
        "spn_as": 0.0,
        "spn_aux_c": 0.0,
        "aumento_condicionado": 0.0,
    })

    with ENGINE.begin() as conn:
        conn.execute(text("DELETE FROM base_planta_aprobada_det WHERE id_linea_base = :id"), {"id": id_lb})
        conn.execute(text("DELETE FROM base_planta_aprobada_cab WHERE id_linea_base = :id"), {"id": id_lb})
        conn.execute(
            text("""
                INSERT INTO base_planta_aprobada_cab (
                    id_linea_base, anio_vigencia, nombre_version, escenario_aprobado, estado,
                    observacion_aprobacion, corte_ventas_12m, meta_autoservicio, meta_tradicional,
                    total_pdvs, planta_fija_e1, planta_fija_e2, planta_fija_e3, planta_fija_aprobada,
                    venta_ppto_mes_total, venta_real_12m_total
                ) VALUES (
                    :id, :anio, :nom, :esc, :est, :obs, :corte, :mauto, :mtrad,
                    :pdvs, :e1, :e2, :e3, :aprob, :vppto, :vreal
                )
            """),
            {
                "id": id_lb,
                "anio": payload.anio_vigencia,
                "nom": payload.nombre_version.strip(),
                "esc": esc,
                "est": estado,
                "obs": (payload.observacion_aprobacion or "").strip(),
                "corte": cfg.corte_ventas_12m or "",
                "mauto": cfg.meta_autoservicio,
                "mtrad": cfg.meta_tradicional,
                "pdvs": int(len(df_det)),
                "e1": float(e1_series.sum()),
                "e2": float(e2_series.sum()),
                "e3": float(e3_series.sum()),
                "aprob": float(aprob_series.sum()),
                "vppto": float(df_det["ppto_vta_total_mes"].fillna(0).sum()),
                "vreal": float(df_det["vta_real_prom_mes"].fillna(0).sum()),
            },
        )

    det_rows.to_sql("base_planta_aprobada_det", ENGINE, if_exists="append", index=False)

    pref_obs = f"[Línea Base · {esc}] {(payload.observacion_aprobacion or '').strip()}".strip()
    congelar_version_historica(CongelarHistoricoInput(
        anio_ppto=payload.anio_vigencia,
        nombre_version=payload.nombre_version.strip(),
        escenario_base="VTAR" if esc == "ESC_2" else "PPTO",
        comentario=pref_obs,
    ))

    return {
        "status": "ok",
        "id_linea_base": id_lb,
        "estado": estado,
        "escenario_aprobado": esc,
        "planta_fija_aprobada": round(float(aprob_series.sum()), 2),
        "total_pdvs": int(len(det_rows)),
    }


@app.patch("/api/linea-base/{id_linea_base}/aprobar")
def aprobar_linea_base_existente(id_linea_base: str, payload: AprobarLineaBaseInput):
    _asegurar_tablas_linea_base()
    esc = (payload.escenario_aprobado or "").strip().upper()
    if esc not in {"PENDIENTE_APROBACION", "ESC_1", "ESC_2", "ESC_3"}:
        raise HTTPException(status_code=400, detail="Escenario inválido.")

    col_det = {
        "ESC_1": "planta_fija_e1",
        "ESC_2": "planta_fija_e2",
        "ESC_3": "planta_fija_e3",
        "PENDIENTE_APROBACION": "planta_fija_e3",
    }[esc]
    estado = "PENDIENTE_APROBACION" if esc == "PENDIENTE_APROBACION" else "APROBADO_INICIO_ANIO"

    with ENGINE.begin() as conn:
        conn.execute(
            text(f"UPDATE base_planta_aprobada_det SET planta_fija_aprobada = {col_det} WHERE id_linea_base = :id"),
            {"id": id_linea_base},
        )
        conn.execute(
            text(f"""
                UPDATE base_planta_aprobada_cab
                SET escenario_aprobado = :esc,
                    estado = :est,
                    observacion_aprobacion = :obs,
                    planta_fija_aprobada = {col_det},
                    fecha_actualizacion = CURRENT_TIMESTAMP
                WHERE id_linea_base = :id
            """),
            {"esc": esc, "est": estado, "obs": (payload.observacion_aprobacion or "").strip(), "id": id_linea_base},
        )
    return {"status": "ok", "id_linea_base": id_linea_base, "escenario_aprobado": esc, "estado": estado}
