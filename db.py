import os
import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "academy.db"
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

if DATABASE_URL:
    import psycopg2
    import psycopg2.extras


def is_postgres() -> bool:
    return bool(DATABASE_URL)


class DBWrapper:
    """Thin wrapper providing a unified execute/commit/close API for SQLite and PostgreSQL."""

    def __init__(self):
        if is_postgres():
            self.pg = True
            self.conn = psycopg2.connect(DATABASE_URL)
        else:
            self.pg = False
            self.conn = sqlite3.connect(DB_PATH)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys = ON;")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if exc_type:
            self.conn.rollback()
        else:
            self.conn.commit()
        self.conn.close()

    def _adapt_sql(self, sql: str) -> str:
        if not self.pg:
            return sql
        return sql.replace("?", "%s")

    def execute(self, sql: str, params=()):
        adapted = self._adapt_sql(sql)
        if self.pg:
            cur = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(adapted, params)
            return cur
        return self.conn.execute(adapted, params)

    def insert_returning_id(self, sql: str, params=()) -> int:
        if self.pg:
            adapted = self._adapt_sql(sql).rstrip().rstrip(";") + " RETURNING id"
            cur = self.conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)
            cur.execute(adapted, params)
            return cur.fetchone()["id"]
        cur = self.conn.execute(sql, params)
        return cur.lastrowid


def get_connection() -> DBWrapper:
    return DBWrapper()


def init_db() -> None:
    if is_postgres():
        _init_postgres()
    else:
        _init_sqlite()


def _init_sqlite() -> None:
    with get_connection() as conn:
        conn.conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS courses (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL,
                code TEXT NOT NULL UNIQUE,
                instructor TEXT NOT NULL DEFAULT '',
                schedule TEXT NOT NULL DEFAULT '',
                tuition_fee REAL NOT NULL DEFAULT 0,
                admission_fee REAL NOT NULL DEFAULT 0,
                material_fee REAL NOT NULL DEFAULT 0,
                billing_cycle TEXT NOT NULL DEFAULT 'Monthly',
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS students (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                roll_no TEXT NOT NULL UNIQUE,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL DEFAULT '',
                phone TEXT NOT NULL DEFAULT '',
                guardian_name TEXT NOT NULL DEFAULT '',
                guardian_phone TEXT NOT NULL DEFAULT '',
                course_id INTEGER,
                join_date TEXT NOT NULL DEFAULT (date('now')),
                status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Inactive', 'Graduated')),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS fee_records (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                course_id INTEGER,
                title TEXT NOT NULL,
                amount REAL NOT NULL,
                due_date TEXT NOT NULL,
                paid_amount REAL NOT NULL DEFAULT 0,
                paid_date TEXT DEFAULT NULL,
                payment_method TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Paid', 'Partial', 'Pending', 'Overdue')),
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS fee_payments (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                fee_id INTEGER NOT NULL,
                amount REAL NOT NULL,
                payment_date TEXT NOT NULL DEFAULT (date('now')),
                payment_method TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                FOREIGN KEY (fee_id) REFERENCES fee_records(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS attendance (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                course_id INTEGER NOT NULL,
                date TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('Present', 'Absent', 'Late', 'Excused')),
                remarks TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE (student_id, course_id, date),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE CASCADE,
                FOREIGN KEY (course_id) REFERENCES courses(id) ON DELETE CASCADE
            );
            """
        )


def _init_postgres() -> None:
    statements = [
        """
        CREATE TABLE IF NOT EXISTS courses (
            id SERIAL PRIMARY KEY,
            name TEXT NOT NULL,
            code TEXT NOT NULL UNIQUE,
            instructor TEXT NOT NULL DEFAULT '',
            schedule TEXT NOT NULL DEFAULT '',
            tuition_fee DOUBLE PRECISION NOT NULL DEFAULT 0,
            admission_fee DOUBLE PRECISION NOT NULL DEFAULT 0,
            material_fee DOUBLE PRECISION NOT NULL DEFAULT 0,
            billing_cycle TEXT NOT NULL DEFAULT 'Monthly',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS students (
            id SERIAL PRIMARY KEY,
            roll_no TEXT NOT NULL UNIQUE,
            full_name TEXT NOT NULL,
            email TEXT NOT NULL DEFAULT '',
            phone TEXT NOT NULL DEFAULT '',
            guardian_name TEXT NOT NULL DEFAULT '',
            guardian_phone TEXT NOT NULL DEFAULT '',
            course_id INTEGER REFERENCES courses(id) ON DELETE SET NULL,
            join_date TEXT NOT NULL DEFAULT CURRENT_DATE::text,
            status TEXT NOT NULL DEFAULT 'Active' CHECK (status IN ('Active', 'Inactive', 'Graduated')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS fee_records (
            id SERIAL PRIMARY KEY,
            student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
            course_id INTEGER REFERENCES courses(id) ON DELETE SET NULL,
            title TEXT NOT NULL,
            amount DOUBLE PRECISION NOT NULL,
            due_date TEXT NOT NULL,
            paid_amount DOUBLE PRECISION NOT NULL DEFAULT 0,
            paid_date TEXT DEFAULT NULL,
            payment_method TEXT NOT NULL DEFAULT '',
            status TEXT NOT NULL DEFAULT 'Pending' CHECK (status IN ('Paid', 'Partial', 'Pending', 'Overdue')),
            notes TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS fee_payments (
            id SERIAL PRIMARY KEY,
            fee_id INTEGER NOT NULL REFERENCES fee_records(id) ON DELETE CASCADE,
            amount DOUBLE PRECISION NOT NULL,
            payment_date TEXT NOT NULL DEFAULT CURRENT_DATE::text,
            payment_method TEXT NOT NULL DEFAULT '',
            notes TEXT NOT NULL DEFAULT '',
            created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS attendance (
            id SERIAL PRIMARY KEY,
            student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
            course_id INTEGER NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
            date TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('Present', 'Absent', 'Late', 'Excused')),
            remarks TEXT NOT NULL DEFAULT '',
            updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE (student_id, course_id, date)
        );
        """,
    ]
    with get_connection() as conn:
        for stmt in statements:
            conn.execute(stmt)
