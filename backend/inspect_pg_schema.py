import psycopg2

def inspect_db():
    conn = psycopg2.connect(
        host="127.0.0.1",
        port=5433,
        user="medivora",
        password="medivora_secure_pass",
        dbname="medivora_db"
    )
    c = conn.cursor()
    
    # 1. Tables
    c.execute("""
        SELECT table_name 
        FROM information_schema.tables 
        WHERE table_schema = 'public' AND table_type = 'BASE TABLE'
        ORDER BY table_name;
    """)
    tables = [r[0] for r in c.fetchall()]
    print(f"Total Tables in PostgreSQL ({len(tables)}):")
    for t in tables:
        print(f"  - {t}")
        
    # 2. Foreign Keys
    c.execute("""
        SELECT
            tc.table_name, 
            kcu.column_name, 
            ccu.table_name AS foreign_table_name,
            ccu.column_name AS foreign_column_name 
        FROM information_schema.table_constraints AS tc 
        JOIN information_schema.key_column_usage AS kcu
            ON tc.constraint_name = kcu.constraint_name
            AND tc.table_schema = kcu.table_schema
        JOIN information_schema.constraint_column_usage AS ccu
            ON ccu.constraint_name = tc.constraint_name
            AND ccu.table_schema = tc.table_schema
        WHERE tc.constraint_type = 'FOREIGN KEY'
        ORDER BY tc.table_name, kcu.column_name;
    """)
    fks = c.fetchall()
    print(f"\nTotal Foreign Key Constraints ({len(fks)}):")
    for fk in fks:
        print(f"  - {fk[0]}.{fk[1]} -> {fk[2]}.{fk[3]}")

    # 3. Indexes
    c.execute("""
        SELECT indexname, tablename, indexdef
        FROM pg_indexes
        WHERE schemaname = 'public'
        ORDER BY tablename, indexname;
    """)
    indexes = c.fetchall()
    print(f"\nTotal Indexes ({len(indexes)}):")
    for idx in indexes:
        print(f"  - {idx[0]} on {idx[1]}")

    conn.close()

if __name__ == "__main__":
    inspect_db()

