import sqlite3
from pathlib import Path

DB_PATH = Path(__file__).parent / "academy.db"


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db() -> None:
    with get_connection() as conn:
        conn.executescript(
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

        # Seed sample data only if database is completely empty
        course_count = conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0]
        if course_count == 0:
            _seed_sample_data(conn)


def _seed_sample_data(conn: sqlite3.Connection) -> None:
    courses = [
        ("Full-Stack Web Development", "FSWD-101", "Dr. Sarah Jenkins", "Mon/Wed/Fri 10:00 AM", 150.0, 50.0, 25.0, "Monthly"),
        ("Data Science & AI", "DSAI-201", "Prof. Rajesh Kumar", "Tue/Thu 2:00 PM", 200.0, 75.0, 40.0, "Monthly"),
        ("Mathematics & Olympiad Prep", "MATH-105", "Elena Rostova", "Mon-Fri 4:00 PM", 120.0, 30.0, 15.0, "Monthly"),
    ]
    conn.executemany(
        """
        INSERT INTO courses (name, code, instructor, schedule, tuition_fee, admission_fee, material_fee, billing_cycle)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        courses,
    )

    students = [
        ("ACA-001", "Aarav Patel", "aarav.patel@example.com", "+1-555-0101", "Vikram Patel", "+1-555-0102", 1, "2026-09-01", "Active", "Strong in JavaScript"),
        ("ACA-002", "Maya Lin", "maya.lin@example.com", "+1-555-0103", "David Lin", "+1-555-0104", 1, "2026-09-05", "Active", ""),
        ("ACA-003", "Liam O'Connor", "liam.oc@example.com", "+1-555-0105", "Claire O'Connor", "+1-555-0106", 2, "2026-09-10", "Active", "Interested in ML"),
        ("ACA-004", "Sophia Martinez", "sophia.m@example.com", "+1-555-0107", "Carlos Martinez", "+1-555-0108", 2, "2026-10-01", "Active", ""),
        ("ACA-005", "Noah Kim", "noah.kim@example.com", "+1-555-0109", "Min-Ji Kim", "+1-555-0110", 3, "2026-10-12", "Active", "Preparing for AMC"),
    ]
    conn.executemany(
        """
        INSERT INTO students (roll_no, full_name, email, phone, guardian_name, guardian_phone, course_id, join_date, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        students,
    )

    fee_records = [
        (1, 1, "December Tuition + Material", 175.0, "2026-12-10", 175.0, "2026-12-08", "Bank Transfer", "Paid", "Receipt #1001"),
        (2, 1, "December Tuition + Material", 175.0, "2026-12-10", 100.0, "2026-12-09", "Cash", "Partial", "Balance $75 remaining"),
        (3, 2, "December Tuition", 200.0, "2026-12-15", 200.0, "2026-12-14", "Card", "Paid", "Receipt #1002"),
        (4, 2, "December Tuition", 200.0, "2026-12-15", 0.0, None, "", "Overdue", "Reminder sent"),
        (5, 3, "December Tuition", 120.0, "2026-12-28", 0.0, None, "", "Pending", ""),
    ]
    conn.executemany(
        """
        INSERT INTO fee_records (student_id, course_id, title, amount, due_date, paid_amount, paid_date, payment_method, status, notes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        fee_records,
    )

    attendance_rows = [
        (1, 1, "2026-12-26", "Present", ""),
        (2, 1, "2026-12-26", "Late", "Arrived 10m late"),
        (3, 2, "2026-12-26", "Present", ""),
        (4, 2, "2026-12-26", "Absent", "Informed via phone"),
        (5, 3, "2026-12-26", "Present", ""),
    ]
    conn.executemany(
        """
        INSERT INTO attendance (student_id, course_id, date, status, remarks)
        VALUES (?, ?, ?, ?, ?)
        """,
        attendance_rows,
    )
