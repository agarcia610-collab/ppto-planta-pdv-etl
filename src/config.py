from dataclasses import asdict, dataclass
from pathlib import Path
import yaml
from sqlalchemy import text

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent.parent / "config.yaml"


@dataclass
class ModelConfig:
    anio_presupuesto: int = 2026
    consolidar_entero_ciudad: bool = True
    meta_autoservicio: float = 45000.0
    meta_tradicional: float = 37000.0
    umbral_medio: float = 0.20
    umbral_entero: float = 0.60
    planta_minima: float = 2.0
    admon_fijo: float = 1.0
    subadmon_fijo: float = 1.0
    umbral_auxiliar: float = 0.60
    recargo_24h: float = 1.0
    corte_ventas_12m: str = ""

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
            consolidar_entero_ciudad=bool(pm.get("consolidar_entero_ciudad", True)),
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

    @classmethod
    def from_db(cls, engine) -> "ModelConfig":
        """Obtiene los parámetros activos en BD; si aún no existen, inicializa desde config.yaml."""
        base_cfg = cls.from_yaml()
        try:
            with engine.begin() as conn:
                row = conn.execute(
                    text("SELECT * FROM cfg_parametros_modelo WHERE id = 1")
                ).mappings().first()
                if row:
                    return cls(
                        anio_presupuesto=int(row["anio_presupuesto"]),
                        consolidar_entero_ciudad=bool(row["consolidar_entero_ciudad"]),
                        meta_autoservicio=float(row["meta_autoservicio"]),
                        meta_tradicional=float(row["meta_tradicional"]),
                        umbral_medio=float(row["umbral_medio"]),
                        umbral_entero=float(row["umbral_entero"]),
                        planta_minima=float(row["planta_minima"]),
                        umbral_auxiliar=float(row["umbral_auxiliar"]),
                        recargo_24h=float(row["recargo_24h"]),
                        corte_ventas_12m=str(row.get("corte_ventas_12m") or "").strip(),
                    )
        except Exception:
            pass
        return base_cfg

    def save_to_db(self, engine) -> None:
        """Guarda los parámetros oficiales en PostgreSQL/SQLite y sincroniza config.yaml."""
        with engine.begin() as conn:
            try:
                conn.execute(text("ALTER TABLE cfg_parametros_modelo ADD COLUMN corte_ventas_12m VARCHAR(10) DEFAULT ''"))
            except Exception:
                pass
            conn.execute(text("DELETE FROM cfg_parametros_modelo WHERE id = 1"))
            conn.execute(
                text(
                    """
                    INSERT INTO cfg_parametros_modelo (
                        id, anio_presupuesto, meta_autoservicio, meta_tradicional,
                        planta_minima, umbral_medio, umbral_entero, umbral_auxiliar,
                        recargo_24h, consolidar_entero_ciudad, corte_ventas_12m
                    ) VALUES (
                        1, :anio, :mauto, :mtrad, :pmin, :umed, :uent, :uaux, :r24, :cons, :corte
                    )
                    """
                ),
                {
                    "anio": self.anio_presupuesto,
                    "mauto": self.meta_autoservicio,
                    "mtrad": self.meta_tradicional,
                    "pmin": self.planta_minima,
                    "umed": self.umbral_medio,
                    "uent": self.umbral_entero,
                    "uaux": self.umbral_auxiliar,
                    "r24": self.recargo_24h,
                    "cons": self.consolidar_entero_ciudad,
                    "corte": (self.corte_ventas_12m or "").strip(),
                },
            )

    def to_dict(self) -> dict:
        return asdict(self)
