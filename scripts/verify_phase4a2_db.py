import sys
sys.path.insert(0, "medivora-ai/backend")

from sqlalchemy import create_engine, text
from alembic.migration import MigrationContext
from alembic.autogenerate import compare_metadata
from app.core.database import Base
import app.models  # load all models

engine = create_engine("postgresql://medivora:medivora_secure_pass@localhost:5433/medivora_db")
with engine.connect() as conn:
    ctx = MigrationContext.configure(conn)
    diffs = compare_metadata(ctx, Base.metadata)
    
    rev = conn.execute(text("SELECT version_num FROM alembic_version")).scalar()
    tbl_cnt = conn.execute(text("SELECT count(*) FROM information_schema.tables WHERE table_schema='public'")).scalar()
    p_cnt = conn.execute(text("SELECT count(*) FROM patients")).scalar()
    enc_cnt = conn.execute(text("SELECT count(*) FROM encounters")).scalar()
    rx_cnt = conn.execute(text("SELECT count(*) FROM prescriptions")).scalar()
    org_cnt = conn.execute(text("SELECT count(*) FROM organizations")).scalar()
    u_cnt = conn.execute(text("SELECT count(*) FROM users")).scalar()
    naive_cnt = conn.execute(text("SELECT count(*) FROM information_schema.columns WHERE table_schema='public' AND data_type LIKE '%timestamp%' AND data_type NOT LIKE '%with time zone%'")).scalar()
    
    fk_cnt = conn.execute(text("SELECT count(*) FROM information_schema.table_constraints WHERE constraint_type = 'FOREIGN KEY' AND table_schema = 'public'")).scalar()
    uq_cnt = conn.execute(text("SELECT count(*) FROM information_schema.table_constraints WHERE constraint_type = 'UNIQUE' AND table_schema = 'public'")).scalar()
    ck_cnt = conn.execute(text("SELECT count(*) FROM information_schema.table_constraints WHERE constraint_type = 'CHECK' AND table_schema = 'public'")).scalar()
    trg_cnt = conn.execute(text("SELECT count(*) FROM information_schema.triggers WHERE trigger_schema = 'public'")).scalar()

    print(f"ALEMBIC_REVISION: {rev}")
    print(f"METADATA_DIFFS_COUNT: {len(diffs)}")
    print(f"DIFFS: {diffs}")
    print(f"PUBLIC_TABLES: {tbl_cnt}")
    print(f"PATIENTS: {p_cnt}")
    print(f"ENCOUNTERS: {enc_cnt}")
    print(f"PRESCRIPTIONS: {rx_cnt}")
    print(f"ORGANIZATIONS: {org_cnt}")
    print(f"USERS: {u_cnt}")
    print(f"NAIVE_TIMESTAMPS: {naive_cnt}")
    print(f"FOREIGN_KEYS: {fk_cnt}")
    print(f"UNIQUE_CONSTRAINTS: {uq_cnt}")
    print(f"CHECK_CONSTRAINTS: {ck_cnt}")
    print(f"POSTGRES_TRIGGERS: {trg_cnt}")

