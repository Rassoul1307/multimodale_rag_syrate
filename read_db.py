import psycopg2

def read_top_10_alerts():
    conn = psycopg2.connect(
        host="141.145.214.172",
        port=5432,
        user="surveye",
        password="surveye@ecure6"
    )
    cursor = conn.cursor()
    if conn.closed == 0:
        print("Connection is open")
    else:
        print("Connection is closed")

    cursor.execute("""
        SELECT column_name, data_type
        FROM information_schema.columns
        WHERE table_name = 'alert'
        ORDER BY ordinal_position;
    """)
    
    
    
    

    tables = cursor.fetchall()
    
    # cursor.execute("""SELECT table_schema, 
    #                     table_name FROM information_schema.tables 
    #                     ORDER BY table_schema, table_name;
    #             """)
    # tables = cursor.fetchall()

    print("Tables:")
    for t in tables:
        print(" -", t)


    cursor.close()
    conn.close()


if __name__ == "__main__":
    read_top_10_alerts()
