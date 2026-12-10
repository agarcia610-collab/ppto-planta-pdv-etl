from pathlib import Path
import pandas as pd

EXCEL_SOURCE = Path("PPTO - PLANTA DE TRABAJADORES - PDV.xlsx")
BASE_DIR = Path("data/base")
BASE_DIR.mkdir(parents=True, exist_ok=True)


def clean_str(series: pd.Series) -> pd.Series:
    return (
        series.astype(str)
        .str.strip()
        .str.replace(r"\.0$", "", regex=True)
        .replace({"nan": "", "None": "", "NaN": ""})
    )


def extraer_csvs_iniciales():
    if not EXCEL_SOURCE.exists():
        raise FileNotFoundError(
            f"Coloca el archivo '{EXCEL_SOURCE}' temporalmente en la raíz del proyecto para extraer las bases."
        )

    print("1/10 Exportando maestro_pdv.csv...")
    df_pdv = pd.read_excel(EXCEL_SOURCE, sheet_name="Base-ImportarPDV-CompartenSecto", dtype=str)
    df_pdv = df_pdv.iloc[:, :10].dropna(how="all")
    df_pdv.to_csv(BASE_DIR / "maestro_pdv.csv", index=False, encoding="utf-8-sig")

    print("2/10 Exportando detalle_planta_pdv.csv...")
    # En PlantaReal los datos empiezan en fila 3 (header=2), cols A:E equivalen a Col9, Col10, Col12, Col1, Col13
    df_pr = pd.read_excel(EXCEL_SOURCE, sheet_name="PlantaReal", header=2, usecols="A:E", dtype=str)
    df_pr = df_pr[df_pr.iloc[:, 0].notna()].copy()
    # Reconstruimos las 13 posiciones (A:M) que espera ingest.py
    planta_13 = pd.DataFrame({
        "Empleado": clean_str(df_pr.iloc[:, 3]),
        "Col_2": "",
        "Col_3": "",
        "Col_4": "",
        "Col_5": "",
        "Col_6": "",
        "Col_7": "",
        "Col_8": "",
        "Id C.O.": clean_str(df_pr.iloc[:, 0]),
        "Descripcion C.O.": df_pr.iloc[:, 1].str.strip(),
        "Col_11": "",
        "Descripcion del cargo": df_pr.iloc[:, 2].str.strip(),
        "MOVIL": df_pr.iloc[:, 4].str.strip(),
    })
    planta_13.to_csv(BASE_DIR / "detalle_planta_pdv.csv", index=False, encoding="utf-8-sig")

    print("3/10 Exportando novedades_casos_medicos.csv...")
    df_med = pd.read_excel(EXCEL_SOURCE, sheet_name="CasósMédicos-y-Fijos-SPN", dtype=str)
    med_6 = pd.DataFrame({
        "Empleado": clean_str(df_med.iloc[:, 9]),  # Cédula cruzada en col J
        "PDV": df_med.iloc[:, 1].str.strip(),
        "COD": clean_str(df_med.iloc[:, 2]),
        "FLUJO DE SEGUIMIENTO - ASANA": df_med.iloc[:, 3].str.strip(),
        "CIUDAD": df_med.iloc[:, 7].str.strip(),
        "ZONA": df_med.iloc[:, 6].str.strip(),
    })
    med_6 = med_6[med_6["Empleado"] != ""].drop_duplicates("Empleado")
    med_6.to_csv(BASE_DIR / "novedades_casos_medicos.csv", index=False, encoding="utf-8-sig")

    print("4/10 Exportando ppto_planta_base_anterior.csv...")
    df_ant = pd.read_excel(EXCEL_SOURCE, sheet_name="PPTO PLANTA TRABAJADORES - BASE", dtype=str)
    df_ant = df_ant.iloc[:, :10].dropna(how="all")
    df_ant.to_csv(BASE_DIR / "ppto_planta_base_anterior.csv", index=False, encoding="utf-8-sig")

    print("5/10 Exportando vtas_real_12m_qlik.csv...")
    # Encabezados en fila 2 (header=1), columnas C:O (Mostrador + 12 meses)
    df_qlik = pd.read_excel(EXCEL_SOURCE, sheet_name="VTAS-PDV - Prom12Meses-QLIK", header=1, usecols="C:O", dtype=str)
    df_qlik = df_qlik[df_qlik["Mostrador"].notna()].copy()
    df_qlik.to_csv(BASE_DIR / "vtas_real_12m_qlik.csv", index=False, encoding="utf-8-sig")

    print("6/10 Exportando facturas_prom_mes_pdv.csv...")
    df_fact = pd.read_excel(EXCEL_SOURCE, sheet_name="FacturasPromedioMes-PDV", dtype=str)
    df_fact = df_fact[df_fact["COD"].notna()].copy()
    df_fact.to_csv(BASE_DIR / "facturas_prom_mes_pdv.csv", index=False, encoding="utf-8-sig")

    print("7/10 Exportando ppto_ventas_totales.csv...")
    df_tot = pd.read_excel(EXCEL_SOURCE, sheet_name="PPTO-VENTAS-TOTALES", header=1, dtype=str)
    df_tot = df_tot[df_tot["CO CONTAB"].notna()].copy()
    df_tot.to_csv(BASE_DIR / "ppto_ventas_totales.csv", index=False, encoding="utf-8-sig")

    print("8/10 Exportando ppto_ventas_24h.csv...")
    df_24h = pd.read_excel(EXCEL_SOURCE, sheet_name="PPTO VTA - SERVICIO 24 HORAS", header=0, dtype=str)
    df_24h = df_24h[df_24h["CO CONTAB"].notna()].copy()
    df_24h.to_csv(BASE_DIR / "ppto_ventas_24h.csv", index=False, encoding="utf-8-sig")

    print("9/10 Exportando cierres_servicio_24h.csv...")
    df_cie = pd.read_excel(EXCEL_SOURCE, sheet_name="Hoja 18", header=3, dtype=str)
    df_cie = df_cie[df_cie["Codigo PDV"].notna()].copy()
    df_cie.to_csv(BASE_DIR / "cierres_servicio_24h.csv", index=False, encoding="utf-8-sig")

    print("10/10 Exportando ajustes_manuales_pdv.csv...")
    df_rf = pd.read_excel(EXCEL_SOURCE, sheet_name="ResultadoFinal-PPTO-AnálisisAju", header=5, dtype=str)
    df_aj = df_rf[["Código Contable", "Analisis para ajuste Manual"]].dropna(
        subset=["Analisis para ajuste Manual"]
    ).copy()
    df_aj.columns = ["cod_contable", "planta_ajustada"]
    df_aj["cod_contable"] = clean_str(df_aj["cod_contable"])
    df_aj["observacion"] = "Importado desde hoja ResultadoFinal"
    df_aj = df_aj[df_aj["cod_contable"] != ""].drop_duplicates("cod_contable")
    df_aj.to_csv(BASE_DIR / "ajustes_manuales_pdv.csv", index=False, encoding="utf-8-sig")

    print("\nExtracción finalizada. Los 10 CSV están listos en data/base/.")


if __name__ == "__main__":
    extraer_csvs_iniciales()