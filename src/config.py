from dataclasses import dataclass
from pathlib import Path
import yaml

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


@dataclass
class ModelConfig:
    anio_presupuesto: int = 2026
    meta_autoservicio: float = 45000.0
    meta_tradicional: float = 37000.0
    umbral_medio: float = 0.20
    umbral_entero: float = 0.60
    planta_minima: float = 2.0
    admon_fijo: float = 1.0
    subadmon_fijo: float = 1.0
    umbral_auxiliar: float = 0.60
    recargo_24h: float = 1.0

    @classmethod
    def from_yaml(cls, path: Path = DEFAULT_CONFIG_PATH) -> "ModelConfig":
        if not path.exists():
            return cls()
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}

        pm = raw.get("parametros_modelo", {})
        metas = pm.get("metas_productividad", {})
        red = pm.get("reglas_redondeo_planta", {})
        cargos = pm.get("reglas_distribucion_cargos", {})

        return cls(
            anio_presupuesto=int(pm.get("anio_presupuesto", 2026)),
            meta_autoservicio=float(metas.get("autoservicio", 45000.0)),
            meta_tradicional=float(metas.get("tradicional", 37000.0)),
            umbral_medio=float(red.get("umbral_medio_tiempo", 0.20)),
            umbral_entero=float(red.get("umbral_tiempo_completo", 0.60)),
            planta_minima=float(red.get("piso_minimo_operativo", 2.0)),
            admon_fijo=float(cargos.get("admon_fijo", 1.0)),
            subadmon_fijo=float(cargos.get("subadmon_fijo", 1.0)),
            umbral_auxiliar=float(cargos.get("umbral_redondeo_auxiliar", 0.60)),
            recargo_24h=float(cargos.get("recargo_turno_24h", 1.0)),
        )
