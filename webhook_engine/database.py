
import pyodbc
import uuid
from datetime import datetime

# Your connection string - using Windows Authentication (no username/password needed)
CONNECTION_STRING = (
    "DRIVER={ODBC Driver 17 for SQL Server};"
    "SERVER=ANIL\\ANIL;"           # double backslash needed in Python strings
    "DATABASE=webhook_engine;"
    "Trusted_Connection=yes;"      # this means Windows Authentication
)

def get_connection():
    conn = pyodbc.connect(CONNECTION_STRING)
    return conn

def init_db():
    """Creates both tables if they don't exist yet"""
    conn = get_connection()
    cursor = conn.cursor()

    # Events table
    cursor.execute("""
        IF NOT EXISTS (
            SELECT * FROM sysobjects 
            WHERE name='events' AND xtype='U'
        )
        CREATE TABLE events (
            id          VARCHAR(20) PRIMARY KEY,
            type        VARCHAR(100) NOT NULL,
            payload     TEXT NOT NULL,
            webhook_url VARCHAR(500) NOT NULL,
            status      VARCHAR(20) DEFAULT 'pending',
            created_at  VARCHAR(30) NOT NULL,
            next_retry_at VARCHAR(30) NOT NULL,
            attempt_count INT DEFAULT 0
        )
    """)

    # Attempts table
    cursor.execute("""
        IF NOT EXISTS (
            SELECT * FROM sysobjects 
            WHERE name='attempts' AND xtype='U'
        )
        CREATE TABLE attempts (
            id           VARCHAR(20) PRIMARY KEY,
            event_id     VARCHAR(20) NOT NULL,
            attempted_at VARCHAR(30) NOT NULL,
            http_status  INT,               -- NULL if timeout/network error
            outcome      VARCHAR(20) NOT NULL,
            FOREIGN KEY (event_id) REFERENCES events(id)
        )
    """)

    conn.commit()
    cursor.close()
    conn.close()
    print("✅ Database initialized successfully")

def create_event(type, payload, webhook_url):
    """Saves a new event to DB with status pending"""
    conn = get_connection()
    cursor = conn.cursor()

    event_id = "evt_" + str(uuid.uuid4())[:8]   # e.g. evt_a1b2c3d4
    now = datetime.utcnow().isoformat()

    cursor.execute("""
        INSERT INTO events 
            (id, type, payload, webhook_url, status, created_at, next_retry_at, attempt_count)
        VALUES (?, ?, ?, ?, 'pending', ?, ?, 0)
    """, (event_id, type, payload, webhook_url, now, now))
    # next_retry_at = now means "attempt delivery immediately"

    conn.commit()
    cursor.close()
    conn.close()
    return event_id

def get_all_events():
    """Returns all events, newest first"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM events ORDER BY created_at DESC")
    columns = [col[0] for col in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    cursor.close()
    conn.close()
    return rows

def get_event_by_id(event_id):
    """Returns one event with its full attempts history"""
    conn = get_connection()
    cursor = conn.cursor()

    # Fetch the event
    cursor.execute("SELECT * FROM events WHERE id = ?", (event_id,))
    columns = [col[0] for col in cursor.description]
    row = cursor.fetchone()

    if not row:
        cursor.close()
        conn.close()
        return None

    event = dict(zip(columns, row))

    # Fetch all attempts for this event
    cursor.execute(
        "SELECT * FROM attempts WHERE event_id = ? ORDER BY attempted_at",
        (event_id,)
    )
    att_columns = [col[0] for col in cursor.description]
    event["attempts"] = [dict(zip(att_columns, r)) for r in cursor.fetchall()]

    cursor.close()
    conn.close()
    return event

def get_pending_events():
    """Worker calls this every 5 seconds to find events due for delivery"""
    conn = get_connection()
    cursor = conn.cursor()

    now = datetime.utcnow().isoformat()

    cursor.execute("""
        SELECT * FROM events
        WHERE status IN ('pending', 'failed')
        AND next_retry_at <= ?
    """, (now,))

    columns = [col[0] for col in cursor.description]
    rows = [dict(zip(columns, row)) for row in cursor.fetchall()]

    cursor.close()
    conn.close()
    return rows

def log_attempt(event_id, http_status, outcome):
    """Saves one delivery attempt record"""
    conn = get_connection()
    cursor = conn.cursor()

    attempt_id = "att_" + str(uuid.uuid4())[:8]
    now = datetime.utcnow().isoformat()

    cursor.execute("""
        INSERT INTO attempts (id, event_id, attempted_at, http_status, outcome)
        VALUES (?, ?, ?, ?, ?)
    """, (attempt_id, event_id, now, http_status, outcome))

    conn.commit()
    cursor.close()
    conn.close()

def update_event_status(event_id, status, next_retry_at=None, attempt_count=None):
    """Updates event status after each delivery attempt"""
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        UPDATE events
        SET status = ?,
            next_retry_at = COALESCE(?, next_retry_at),
            attempt_count = COALESCE(?, attempt_count)
        WHERE id = ?
    """, (status, next_retry_at, attempt_count, event_id))

    conn.commit()
    cursor.close()
    conn.close()