import psycopg2

def main():
    conn = psycopg2.connect(
        host="127.0.0.1",
        port=5433,
        user="medivora",
        password="medivora_secure_pass",
        dbname="postgres"
    )
    conn.autocommit = True
    c = conn.cursor()
    c.execute("SELECT version()")
    print("PostgreSQL Version:", c.fetchone()[0])
    c.execute("SELECT 1 FROM pg_database WHERE datname = 'medivora_db'")
    if not c.fetchone():
        c.execute("CREATE DATABASE medivora_db")
        print("Created database medivora_db successfully!")
    else:
        print("medivora_db already exists!")
    conn.close()

if __name__ == "__main__":
    main()

