import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine, text

load_dotenv()

DEFAULT_SQLITE = Path(__file__).resolve().parent.parent / "data" / "ppto_pdv.db"
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{DEFAULT_SQLITE}")

ENGINE = create_engine(DATABASE_URL, future=True, pool_pre_ping=True)


def init_db():
    schema_file = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"
    ddl = schema_file.read_text(encoding="utf-8")
    with ENGINE.begin() as conn:
        for statement in ddl.split(";"):
            stmt = statement.strip()
            if stmt:
                conn.execute(text(stmt))
