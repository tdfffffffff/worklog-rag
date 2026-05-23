"""MCP layer: structured intern activity data in Azure SQL Database."""
import pyodbc
import config


def _conn() -> pyodbc.Connection:
    import re, struct
    from azure.identity import DefaultAzureCredential
    conn_str = config.SQL_CONN
    # Normalise ADO.NET boolean values to ODBC-style values
    conn_str = conn_str.replace("Encrypt=True",  "Encrypt=yes")
    conn_str = conn_str.replace("Encrypt=False", "Encrypt=no")
    conn_str = conn_str.replace("TrustServerCertificate=False", "TrustServerCertificate=no")
    conn_str = conn_str.replace("TrustServerCertificate=True",  "TrustServerCertificate=yes")
    # Strip Authentication= — we pass the token directly via attrs_before instead
    conn_str = re.sub(r"Authentication=[^;]+;?", "", conn_str)
    if "Driver=" not in conn_str:
        conn_str = "Driver={ODBC Driver 18 for SQL Server};" + conn_str
    # Obtain AAD token and pass it as SQL_COPT_SS_ACCESS_TOKEN (more reliable on Linux)
    token = DefaultAzureCredential().get_token("https://database.windows.net/.default")
    token_bytes = token.token.encode("utf-16-le")
    token_struct = struct.pack(f"<I{len(token_bytes)}s", len(token_bytes), token_bytes)
    return pyodbc.connect(conn_str, attrs_before={1256: token_struct})


def init_schema() -> None:
    """Create InternActivities table if it does not exist. Run once."""
    with _conn() as cn:
        cn.execute("""
            IF NOT EXISTS (
                SELECT * FROM sysobjects WHERE name='InternActivities' AND xtype='U'
            )
            CREATE TABLE InternActivities (
                id             INT IDENTITY PRIMARY KEY,
                activity_date  DATE         NOT NULL,
                activity_type  NVARCHAR(64),
                description    NVARCHAR(1024),
                duration_min   INT          DEFAULT 0,
                created_at     DATETIME     DEFAULT GETUTCDATE()
            )
        """)
        cn.commit()
    print("[sql_mcp] Schema ready.")


def log_activity(date: str, activity_type: str, description: str, duration_min: int = 0) -> None:
    with _conn() as cn:
        cn.execute("""
            INSERT INTO InternActivities (activity_date, activity_type, description, duration_min)
            VALUES (?, ?, ?, ?)
        """, date, activity_type, description, duration_min)
        cn.commit()


def get_activities(start_date: str, end_date: str) -> list[dict]:
    with _conn() as cn:
        rows = cn.execute("""
            SELECT activity_date, activity_type, description, duration_min
            FROM   InternActivities
            WHERE  activity_date BETWEEN ? AND ?
            ORDER  BY activity_date
        """, start_date, end_date).fetchall()
    return [
        {"date": str(r[0]), "type": r[1], "description": r[2], "duration_min": r[3]}
        for r in rows
    ]


if __name__ == "__main__":
    init_schema()
