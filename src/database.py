from sqlalchemy import create_engine, text
from pathlib import Path

DB_PATH = Path(__file__).resolve().parent.parent / "data" / "ppto_pdv.db"
ENGINE = create_engine(f"sqlite:///{DB_PATH}", future=True)

def init_db():
    schema_file = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"
    ddl = schema_file.read_text(encoding="utf-8")
    with ENGINE.begin() as conn:
        for statement in ddl.split(";"):
            stmt = statement.strip()
            if stmt:
                conn.execute(text(stmt))