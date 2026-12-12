import sys
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parents[1]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.api import _DASH_EJ_CACHE, get_dashboard_ejecutivo, invalidar_cache_dashboard_ejecutivo

def ejecutar_validaciones():
    invalidar_cache_dashboard_ejecutivo()
    assert _DASH_EJ_CACHE["df"] is None

    full = get_dashboard_ejecutivo(exportar_todo=True)
    assert _DASH_EJ_CACHE["df"] is not None
    k, zonas, ciudades, tiendas, formatos = full["kpis"], full["zonas"], full["ciudades"], full["tiendas"], full["formatos"]

    assert k["tiendas"] == sum(z["tiendas"] for z in zonas) == sum(c["tiendas"] for c in ciudades) == len(tiendas)
    assert abs(k["e3_total"] - sum(z["ppto_total"] for z in zonas)) < 0.05
    assert abs(k["real_total"] - sum(z["real_total"] for z in zonas)) < 0.05
    assert abs(sum(z["ppto_total"] for z in zonas) - sum(c["ppto_total"] for c in ciudades)) < 0.05
    assert abs(sum(c["ppto_total"] for c in ciudades) - sum(t["e3_total"] for t in tiendas)) < 0.1
    assert abs(k["e3_total"] - sum(f["e3_total"] for f in formatos)) < 0.05

    for pref in ("e1", "e2", "e3", "real"):
        assert abs((k[f"{pref}_fija"] + k[f"{pref}_spn"]) - k[f"{pref}_total"]) < 0.01

    assert abs(k["desviacion_abs"] - round(k["real_seleccionado"] - k["ppto_seleccionado"], 2)) < 0.01
    assert k["desviacion_pct"] == round((k["desviacion_abs"] / k["ppto_seleccionado"]) * 100.0, 2)
    assert k["cumplimiento_pct"] == round((k["real_seleccionado"] / k["ppto_seleccionado"]) * 100.0, 2)

    z0 = zonas[0]["zona"]
    sub = get_dashboard_ejecutivo(zona=z0, exportar_todo=True)
    assert sub["kpis"]["tiendas"] == zonas[0]["tiendas"]
    assert get_dashboard_ejecutivo()["kpis"]["e3_total"] == k["e3_total"]
    assert get_dashboard_ejecutivo(escenario="sug_ppto", componente="spn")["kpis"]["ppto_seleccionado"] == k["e1_spn"]
    assert len(tiendas) == len({t["cod"] for t in tiendas})

    vacio = get_dashboard_ejecutivo(tienda="__QA_NO_EXISTE_99999__")
    assert vacio["kpis"]["tiendas"] == 0 and vacio["kpis"]["desviacion_pct"] is None

    invalidar_cache_dashboard_ejecutivo()
    assert _DASH_EJ_CACHE["df"] is None
    print(f"✅ [2/3] Suite QA superada (11/11): {k['tiendas']} tiendas | Esc.3={k['e3_total']} | Real={k['real_total']}")

def test_dashboard_ejecutivo_integridad():
    ejecutar_validaciones()

if __name__ == "__main__":
    ejecutar_validaciones()
