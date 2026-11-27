import psycopg2

def create_test_db():
    conn = psycopg2.connect(
        host="127.0.0.1",
        port=5433,
        user="medivora",
        password="medivora_secure_pass",
        dbname="postgres"
    )
    conn.autocommit = True
    c = conn.cursor()
    c.execute("SELECT 1 FROM pg_database WHERE datname = 'medivora_test_db'")
    if not c.fetchone():
        c.execute("CREATE DATABASE medivora_test_db")
        print("Created database medivora_test_db successfully!")
    else:
        print("medivora_test_db already exists!")
    conn.close()

if __name__ == "__main__":
    create_test_db()

