import hashlib
import hmac
import json
import mimetypes
import os
import secrets
import sqlite3
import time
from datetime import date
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from db import get_connection, init_db

STATIC_DIR = Path(__file__).parent / "static"
ADMIN_USER = os.environ.get("ADMIN_USER", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASS", "pioneer123")
SESSION_SECRET = os.environ.get("SESSION_SECRET") or secrets.token_hex(32)
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days


def _compute_fee_status(amount: float, paid_amount: float, due_date: str) -> str:
    if paid_amount >= amount and amount > 0:
        return "Paid"
    if paid_amount > 0:
        return "Partial"
    if due_date and due_date < date.today().isoformat():
        return "Overdue"
    return "Pending"


class AcademyHandler(BaseHTTPRequestHandler):
    server_version = "AcademyPortal/1.0"

    def log_message(self, format: str, *args) -> None:
        # Clean concise server logging
        print(f"[{self.address_string()}] {format % args}")

    def _send_json(self, data, status: int = 200) -> None:
        payload = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _send_error(self, status: int, message: str) -> None:
        self._send_json({"error": message}, status=status)

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0:
            return {}
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def _make_session_token(self, username: str) -> str:
        exp = str(int(time.time()) + SESSION_TTL_SECONDS)
        payload = f"{username}:{exp}"
        sig = hmac.new(SESSION_SECRET.encode("utf-8"), payload.encode("utf-8"), hashlib.sha256).hexdigest()
        return f"{payload}:{sig}"

    def _get_authenticated_user(self):
        raw_cookie = self.headers.get("Cookie", "")
        if not raw_cookie:
            return None
        cookie = SimpleCookie()
        cookie.load(raw_cookie)
        morsel = cookie.get("pa_session")
        if not morsel:
            return None
        parts = morsel.value.split(":")
        if len(parts) != 3:
            return None
        username, exp_str, sig = parts
        try:
            if int(exp_str) < int(time.time()):
                return None
        except ValueError:
            return None
        expected_sig = hmac.new(
            SESSION_SECRET.encode("utf-8"),
            f"{username}:{exp_str}".encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        if not hmac.compare_digest(sig, expected_sig):
            return None
        return username

    def _require_auth(self) -> bool:
        if not self._get_authenticated_user():
            self._send_error(401, "Authentication required")
            return False
        return True

    def _send_json_with_cookie(self, data, cookie_header: str, status: int = 200) -> None:
        payload = json.dumps(data, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Set-Cookie", cookie_header)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _serve_static(self, rel_path: str) -> None:
        safe_path = (STATIC_DIR / rel_path).resolve()
        if not str(safe_path).startswith(str(STATIC_DIR.resolve())) or not safe_path.is_file():
            self.send_error(404, "File not found")
            return
        mime, _ = mimetypes.guess_type(str(safe_path))
        content = safe_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
        self.send_header("Content-Length", str(len(content)))
        self.end_headers()
        self.wfile.write(content)

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/" or path == "/index.html":
            self._serve_static("index.html")
            return
        if path.startswith("/static/"):
            self._serve_static(path[len("/static/"):])
            return

        if path == "/api/auth/me":
            user = self._get_authenticated_user()
            if not user:
                self._send_error(401, "Not authenticated")
            else:
                self._send_json({"authenticated": True, "user": user})
            return

        if path.startswith("/api/") and not self._require_auth():
            return

        try:
            if path == "/api/dashboard":
                self._handle_dashboard()
            elif path == "/api/courses":
                self._handle_list_courses()
            elif path == "/api/students":
                self._handle_list_students(qs)
            elif path == "/api/fees":
                self._handle_list_fees(qs)
            elif path == "/api/attendance":
                self._handle_get_attendance(qs)
            elif path == "/api/attendance/report":
                self._handle_attendance_report(qs)
            else:
                self._send_error(404, "Endpoint not found")
        except Exception as exc:
            self._send_error(500, str(exc))

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            body = self._read_json()
            if path == "/api/auth/login":
                user = (body.get("username") or "").strip()
                pw = body.get("password") or ""
                if hmac.compare_digest(user, ADMIN_USER) and hmac.compare_digest(pw, ADMIN_PASS):
                    token = self._make_session_token(user)
                    cookie = f"pa_session={token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={SESSION_TTL_SECONDS}"
                    self._send_json_with_cookie({"authenticated": True, "user": user}, cookie)
                else:
                    self._send_error(401, "Invalid username or password")
                return
            if path == "/api/auth/logout":
                self._send_json_with_cookie(
                    {"authenticated": False},
                    "pa_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0",
                )
                return

            if path.startswith("/api/") and not self._require_auth():
                return

            if path == "/api/courses":
                self._handle_create_course(body)
            elif path == "/api/students":
                self._handle_create_student(body)
            elif path == "/api/fees":
                self._handle_create_fee(body)
            elif path == "/api/fees/generate":
                self._handle_generate_fees(body)
            elif path == "/api/attendance/bulk":
                self._handle_bulk_attendance(body)
            else:
                self._send_error(404, "Endpoint not found")
        except json.JSONDecodeError:
            self._send_error(400, "Invalid JSON payload")
        except sqlite3.IntegrityError as exc:
            self._send_error(409, f"Constraint error: {exc}")
        except ValueError as exc:
            self._send_error(400, str(exc))
        except Exception as exc:
            self._send_error(500, str(exc))

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        try:
            if not self._require_auth():
                return
            body = self._read_json()
            if len(parts) == 3 and parts[0] == "api" and parts[2].isdigit():
                item_id = int(parts[2])
                if parts[1] == "courses":
                    self._handle_update_course(item_id, body)
                elif parts[1] == "students":
                    self._handle_update_student(item_id, body)
                elif parts[1] == "fees":
                    self._handle_update_fee(item_id, body)
                else:
                    self._send_error(404, "Endpoint not found")
            else:
                self._send_error(404, "Endpoint not found")
        except json.JSONDecodeError:
            self._send_error(400, "Invalid JSON payload")
        except sqlite3.IntegrityError as exc:
            self._send_error(409, f"Constraint error: {exc}")
        except ValueError as exc:
            self._send_error(400, str(exc))
        except Exception as exc:
            self._send_error(500, str(exc))

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.split("/") if p]
        try:
            if not self._require_auth():
                return
            if len(parts) == 3 and parts[0] == "api" and parts[2].isdigit():
                item_id = int(parts[2])
                if parts[1] == "courses":
                    self._handle_delete_row("courses", item_id)
                elif parts[1] == "students":
                    self._handle_delete_row("students", item_id)
                elif parts[1] == "fees":
                    self._handle_delete_row("fee_records", item_id)
                else:
                    self._send_error(404, "Endpoint not found")
            else:
                self._send_error(404, "Endpoint not found")
        except Exception as exc:
            self._send_error(500, str(exc))

    # --- Handlers ---

    def _handle_dashboard(self) -> None:
        today = date.today().isoformat()
        with get_connection() as conn:
            total_students = conn.execute("SELECT COUNT(*) FROM students").fetchone()[0]
            active_students = conn.execute("SELECT COUNT(*) FROM students WHERE status = 'Active'").fetchone()[0]
            total_courses = conn.execute("SELECT COUNT(*) FROM courses").fetchone()[0]

            fee_totals = conn.execute(
                """
                SELECT
                    COALESCE(SUM(paid_amount), 0) AS total_collected,
                    COALESCE(SUM(CASE WHEN amount > paid_amount THEN amount - paid_amount ELSE 0 END), 0) AS total_pending
                FROM fee_records
                """
            ).fetchone()

            att_today = conn.execute(
                """
                SELECT
                    COUNT(*) AS marked,
                    SUM(CASE WHEN status IN ('Present', 'Late') THEN 1 ELSE 0 END) AS present_count
                FROM attendance
                WHERE date = ?
                """,
                (today,),
            ).fetchone()

            # Fallback to latest attendance date if today has none yet
            att_date = today
            if att_today["marked"] == 0:
                latest = conn.execute("SELECT MAX(date) FROM attendance").fetchone()[0]
                if latest:
                    att_date = latest
                    att_today = conn.execute(
                        """
                        SELECT
                            COUNT(*) AS marked,
                            SUM(CASE WHEN status IN ('Present', 'Late') THEN 1 ELSE 0 END) AS present_count
                        FROM attendance
                        WHERE date = ?
                        """,
                        (latest,),
                    ).fetchone()

            att_rate = (
                round((att_today["present_count"] / att_today["marked"]) * 100, 1)
                if att_today["marked"] > 0
                else 0.0
            )

            recent_payments = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT f.id, f.title, f.paid_amount, f.amount, f.paid_date, f.payment_method, f.status,
                           s.full_name AS student_name, s.roll_no
                    FROM fee_records f
                    JOIN students s ON s.id = f.student_id
                    WHERE f.paid_amount > 0
                    ORDER BY COALESCE(f.paid_date, f.created_at) DESC, f.id DESC
                    LIMIT 5
                    """
                ).fetchall()
            ]

            overdue_fees = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT f.id, f.title, f.amount, f.paid_amount, f.due_date, f.status,
                           s.full_name AS student_name, s.roll_no, c.name AS course_name
                    FROM fee_records f
                    JOIN students s ON s.id = f.student_id
                    LEFT JOIN courses c ON c.id = f.course_id
                    WHERE f.status IN ('Overdue', 'Pending', 'Partial')
                    ORDER BY f.due_date ASC
                    LIMIT 6
                    """
                ).fetchall()
            ]

            course_breakdown = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT c.id, c.name, c.code, c.tuition_fee, c.billing_cycle,
                           COUNT(s.id) AS student_count
                    FROM courses c
                    LEFT JOIN students s ON s.course_id = c.id AND s.status = 'Active'
                    GROUP BY c.id
                    ORDER BY student_count DESC, c.name ASC
                    """
                ).fetchall()
            ]

        self._send_json(
            {
                "total_students": total_students,
                "active_students": active_students,
                "total_courses": total_courses,
                "total_collected": round(fee_totals["total_collected"], 2),
                "total_pending": round(fee_totals["total_pending"], 2),
                "attendance_rate": att_rate,
                "attendance_marked": att_today["marked"],
                "attendance_date": att_date,
                "recent_payments": recent_payments,
                "overdue_fees": overdue_fees,
                "course_breakdown": course_breakdown,
            }
        )

    def _handle_list_courses(self) -> None:
        with get_connection() as conn:
            rows = conn.execute(
                """
                SELECT c.*, COUNT(s.id) AS enrolled_count
                FROM courses c
                LEFT JOIN students s ON s.course_id = c.id AND s.status = 'Active'
                GROUP BY c.id
                ORDER BY c.name ASC
                """
            ).fetchall()
        self._send_json([dict(r) for r in rows])

    def _handle_create_course(self, body: dict) -> None:
        name = (body.get("name") or "").strip()
        code = (body.get("code") or "").strip().upper()
        if not name or not code:
            raise ValueError("Course name and code are required")
        with get_connection() as conn:
            cur = conn.execute(
                """
                INSERT INTO courses (name, code, instructor, schedule, tuition_fee, admission_fee, material_fee, billing_cycle)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    name,
                    code,
                    (body.get("instructor") or "").strip(),
                    (body.get("schedule") or "").strip(),
                    float(body.get("tuition_fee") or 0),
                    float(body.get("admission_fee") or 0),
                    float(body.get("material_fee") or 0),
                    (body.get("billing_cycle") or "Monthly").strip(),
                ),
            )
            row = conn.execute("SELECT * FROM courses WHERE id = ?", (cur.lastrowid,)).fetchone()
        self._send_json(dict(row), status=201)

    def _handle_update_course(self, course_id: int, body: dict) -> None:
        name = (body.get("name") or "").strip()
        code = (body.get("code") or "").strip().upper()
        if not name or not code:
            raise ValueError("Course name and code are required")
        with get_connection() as conn:
            cur = conn.execute(
                """
                UPDATE courses
                SET name = ?, code = ?, instructor = ?, schedule = ?,
                    tuition_fee = ?, admission_fee = ?, material_fee = ?, billing_cycle = ?
                WHERE id = ?
                """,
                (
                    name,
                    code,
                    (body.get("instructor") or "").strip(),
                    (body.get("schedule") or "").strip(),
                    float(body.get("tuition_fee") or 0),
                    float(body.get("admission_fee") or 0),
                    float(body.get("material_fee") or 0),
                    (body.get("billing_cycle") or "Monthly").strip(),
                    course_id,
                ),
            )
            if cur.rowcount == 0:
                self._send_error(404, "Course not found")
                return
            row = conn.execute("SELECT * FROM courses WHERE id = ?", (course_id,)).fetchone()
        self._send_json(dict(row))

    def _handle_list_students(self, qs: dict) -> None:
        q = (qs.get("q", [""])[0] or "").strip().lower()
        course_id = (qs.get("course_id", [""])[0] or "").strip()
        status = (qs.get("status", [""])[0] or "").strip()

        where = []
        params = []
        if q:
            where.append("(LOWER(s.full_name) LIKE ? OR LOWER(s.roll_no) LIKE ? OR LOWER(s.email) LIKE ? OR LOWER(s.phone) LIKE ?)")
            like = f"%{q}%"
            params.extend([like, like, like, like])
        if course_id:
            where.append("s.course_id = ?")
            params.append(int(course_id))
        if status:
            where.append("s.status = ?")
            params.append(status)

        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        sql = f"""
            SELECT s.*, c.name AS course_name, c.code AS course_code,
                   COALESCE((SELECT SUM(amount - paid_amount) FROM fee_records f WHERE f.student_id = s.id AND f.amount > f.paid_amount), 0) AS pending_fees,
                   COALESCE((SELECT ROUND(100.0 * SUM(CASE WHEN a.status IN ('Present', 'Late') THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1)
                             FROM attendance a WHERE a.student_id = s.id), 0) AS attendance_pct
            FROM students s
            LEFT JOIN courses c ON c.id = s.course_id
            {where_sql}
            ORDER BY s.id DESC
        """
        with get_connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        self._send_json([dict(r) for r in rows])

    def _resolve_course_id(self, conn: sqlite3.Connection, body: dict):
        custom_name = (body.get("custom_course_name") or "").strip()
        if custom_name:
            existing = conn.execute(
                "SELECT id FROM courses WHERE LOWER(name) = LOWER(?)", (custom_name,)
            ).fetchone()
            if existing:
                return existing["id"]
            base_code = "".join(ch for ch in custom_name.upper() if ch.isalnum())[:6] or "CLS"
            code = base_code
            suffix = 1
            while conn.execute("SELECT 1 FROM courses WHERE code = ?", (code,)).fetchone():
                suffix += 1
                code = f"{base_code}{suffix}"
            cur = conn.execute(
                "INSERT INTO courses (name, code, billing_cycle) VALUES (?, ?, 'Monthly')",
                (custom_name, code),
            )
            return cur.lastrowid

        course_id = body.get("course_id") or None
        if course_id == "":
            return None
        return int(course_id) if course_id is not None else None

    def _handle_create_student(self, body: dict) -> None:
        full_name = (body.get("full_name") or "").strip()
        if not full_name:
            raise ValueError("Student full name is required")

        roll_no = (body.get("roll_no") or "").strip().upper()

        with get_connection() as conn:
            course_id = self._resolve_course_id(conn, body)
            if not roll_no:
                next_id = (conn.execute("SELECT COALESCE(MAX(id), 0) + 1 FROM students").fetchone()[0])
                roll_no = f"ACA-{next_id:03d}"

            cur = conn.execute(
                """
                INSERT INTO students (roll_no, full_name, email, phone, guardian_name, guardian_phone, course_id, join_date, status, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    roll_no,
                    full_name,
                    (body.get("email") or "").strip(),
                    (body.get("phone") or "").strip(),
                    (body.get("guardian_name") or "").strip(),
                    (body.get("guardian_phone") or "").strip(),
                    course_id,
                    (body.get("join_date") or date.today().isoformat()).strip(),
                    (body.get("status") or "Active").strip(),
                    (body.get("notes") or "").strip(),
                ),
            )
            student_id = cur.lastrowid

            # Auto-create initial fee record if initial_fee > 0 or course has fees
            initial_fee = float(body.get("initial_fee") or 0)
            if initial_fee <= 0 and course_id is not None:
                c_row = conn.execute(
                    "SELECT tuition_fee, admission_fee, material_fee FROM courses WHERE id = ?",
                    (course_id,),
                ).fetchone()
                if c_row:
                    initial_fee = float(c_row["tuition_fee"]) + float(c_row["admission_fee"]) + float(c_row["material_fee"])

            if initial_fee > 0:
                due_dt = (body.get("join_date") or date.today().isoformat()).strip()
                conn.execute(
                    """
                    INSERT INTO fee_records (student_id, course_id, title, amount, due_date, paid_amount, status, notes)
                    VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (
                        student_id,
                        course_id,
                        "Initial Admission & Tuition Fee",
                        initial_fee,
                        due_dt,
                        _compute_fee_status(initial_fee, 0.0, due_dt),
                        "Auto-created on student enrollment",
                    ),
                )

            row = conn.execute(
                """
                SELECT s.*, c.name AS course_name
                FROM students s LEFT JOIN courses c ON c.id = s.course_id
                WHERE s.id = ?
                """,
                (student_id,),
            ).fetchone()
        self._send_json(dict(row), status=201)

    def _handle_update_student(self, student_id: int, body: dict) -> None:
        full_name = (body.get("full_name") or "").strip()
        roll_no = (body.get("roll_no") or "").strip().upper()
        if not full_name or not roll_no:
            raise ValueError("Full name and roll number are required")

        with get_connection() as conn:
            course_id = self._resolve_course_id(conn, body)
            cur = conn.execute(
                """
                UPDATE students
                SET roll_no = ?, full_name = ?, email = ?, phone = ?,
                    guardian_name = ?, guardian_phone = ?, course_id = ?,
                    join_date = ?, status = ?, notes = ?
                WHERE id = ?
                """,
                (
                    roll_no,
                    full_name,
                    (body.get("email") or "").strip(),
                    (body.get("phone") or "").strip(),
                    (body.get("guardian_name") or "").strip(),
                    (body.get("guardian_phone") or "").strip(),
                    course_id,
                    (body.get("join_date") or date.today().isoformat()).strip(),
                    (body.get("status") or "Active").strip(),
                    (body.get("notes") or "").strip(),
                    student_id,
                ),
            )
            if cur.rowcount == 0:
                self._send_error(404, "Student not found")
                return
            row = conn.execute(
                """
                SELECT s.*, c.name AS course_name
                FROM students s LEFT JOIN courses c ON c.id = s.course_id
                WHERE s.id = ?
                """,
                (student_id,),
            ).fetchone()
        self._send_json(dict(row))

    def _handle_list_fees(self, qs: dict) -> None:
        status = (qs.get("status", [""])[0] or "").strip()
        student_id = (qs.get("student_id", [""])[0] or "").strip()
        course_id = (qs.get("course_id", [""])[0] or "").strip()
        q = (qs.get("q", [""])[0] or "").strip().lower()

        where = []
        params = []
        if status:
            where.append("f.status = ?")
            params.append(status)
        if student_id:
            where.append("f.student_id = ?")
            params.append(int(student_id))
        if course_id:
            where.append("f.course_id = ?")
            params.append(int(course_id))
        if q:
            where.append("(LOWER(s.full_name) LIKE ? OR LOWER(s.roll_no) LIKE ? OR LOWER(f.title) LIKE ?)")
            like = f"%{q}%"
            params.extend([like, like, like])

        where_sql = ("WHERE " + " AND ".join(where)) if where else ""
        sql = f"""
            SELECT f.*, s.full_name AS student_name, s.roll_no, s.phone AS student_phone,
                   s.guardian_name, s.guardian_phone, c.name AS course_name, c.code AS course_code
            FROM fee_records f
            JOIN students s ON s.id = f.student_id
            LEFT JOIN courses c ON c.id = f.course_id
            {where_sql}
            ORDER BY f.due_date DESC, f.id DESC
        """
        with get_connection() as conn:
            rows = conn.execute(sql, params).fetchall()
        self._send_json([dict(r) for r in rows])

    def _handle_create_fee(self, body: dict) -> None:
        student_id = body.get("student_id")
        title = (body.get("title") or "").strip()
        amount = float(body.get("amount") or 0)
        due_date = (body.get("due_date") or date.today().isoformat()).strip()
        if not student_id or not title or amount <= 0:
            raise ValueError("Student, title, and positive amount are required")

        paid_amount = float(body.get("paid_amount") or 0)
        paid_date = (body.get("paid_date") or None)
        if paid_amount > 0 and not paid_date:
            paid_date = date.today().isoformat()
        status = _compute_fee_status(amount, paid_amount, due_date)

        with get_connection() as conn:
            student = conn.execute("SELECT course_id FROM students WHERE id = ?", (int(student_id),)).fetchone()
            if not student:
                raise ValueError("Student not found")
            course_id = body.get("course_id") or student["course_id"]

            cur = conn.execute(
                """
                INSERT INTO fee_records (student_id, course_id, title, amount, due_date, paid_amount, paid_date, payment_method, status, notes)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    int(student_id),
                    int(course_id) if course_id else None,
                    title,
                    amount,
                    due_date,
                    paid_amount,
                    paid_date,
                    (body.get("payment_method") or "").strip(),
                    status,
                    (body.get("notes") or "").strip(),
                ),
            )
            row = conn.execute("SELECT * FROM fee_records WHERE id = ?", (cur.lastrowid,)).fetchone()
        self._send_json(dict(row), status=201)

    def _handle_generate_fees(self, body: dict) -> None:
        course_id = body.get("course_id")
        title = (body.get("title") or "").strip()
        due_date = (body.get("due_date") or date.today().isoformat()).strip()
        include_material = bool(body.get("include_material", False))
        if not course_id or not title:
            raise ValueError("Course and fee title are required")

        with get_connection() as conn:
            course = conn.execute("SELECT * FROM courses WHERE id = ?", (int(course_id),)).fetchone()
            if not course:
                raise ValueError("Course not found")
            amount = float(course["tuition_fee"]) + (float(course["material_fee"]) if include_material else 0.0)
            if amount <= 0:
                raise ValueError("Course fee amount is 0; update the course fee structure first")

            students = conn.execute(
                "SELECT id FROM students WHERE course_id = ? AND status = 'Active'",
                (int(course_id),),
            ).fetchall()
            status = _compute_fee_status(amount, 0.0, due_date)

            created = 0
            for s in students:
                conn.execute(
                    """
                    INSERT INTO fee_records (student_id, course_id, title, amount, due_date, paid_amount, status, notes)
                    VALUES (?, ?, ?, ?, ?, 0, ?, ?)
                    """,
                    (s["id"], int(course_id), title, amount, due_date, status, "Auto-generated from course fee structure"),
                )
                created += 1

        self._send_json({"created": created, "amount_per_student": amount}, status=201)

    def _handle_update_fee(self, fee_id: int, body: dict) -> None:
        with get_connection() as conn:
            existing = conn.execute("SELECT * FROM fee_records WHERE id = ?", (fee_id,)).fetchone()
            if not existing:
                self._send_error(404, "Fee record not found")
                return

            title = (body.get("title") or existing["title"]).strip()
            amount = float(body.get("amount") if body.get("amount") is not None else existing["amount"])
            due_date = (body.get("due_date") or existing["due_date"]).strip()
            paid_amount = float(body.get("paid_amount") if body.get("paid_amount") is not None else existing["paid_amount"])
            paid_date = body.get("paid_date") if "paid_date" in body else existing["paid_date"]
            if paid_amount > 0 and not paid_date:
                paid_date = date.today().isoformat()
            if paid_amount == 0:
                paid_date = None

            status = _compute_fee_status(amount, paid_amount, due_date)
            conn.execute(
                """
                UPDATE fee_records
                SET title = ?, amount = ?, due_date = ?, paid_amount = ?,
                    paid_date = ?, payment_method = ?, status = ?, notes = ?
                WHERE id = ?
                """,
                (
                    title,
                    amount,
                    due_date,
                    paid_amount,
                    paid_date,
                    (body.get("payment_method") if "payment_method" in body else existing["payment_method"]).strip(),
                    status,
                    (body.get("notes") if "notes" in body else existing["notes"]).strip(),
                    fee_id,
                ),
            )
            row = conn.execute("SELECT * FROM fee_records WHERE id = ?", (fee_id,)).fetchone()
        self._send_json(dict(row))

    def _handle_get_attendance(self, qs: dict) -> None:
        course_id = (qs.get("course_id", [""])[0] or "").strip()
        att_date = (qs.get("date", [date.today().isoformat()])[0] or date.today().isoformat()).strip()

        with get_connection() as conn:
            if not course_id or course_id == "all":
                rows = conn.execute(
                    """
                    SELECT s.id AS student_id, s.roll_no, s.full_name, s.course_id,
                           COALESCE(c.name, 'Unassigned') AS course_name,
                           COALESCE(a.status, 'Unmarked') AS status,
                           COALESCE(a.remarks, '') AS remarks
                    FROM students s
                    LEFT JOIN courses c ON c.id = s.course_id
                    LEFT JOIN attendance a
                        ON a.student_id = s.id AND a.date = ?
                    WHERE s.status = 'Active'
                    ORDER BY s.roll_no ASC
                    """,
                    (att_date,),
                ).fetchall()
                self._send_json({"course_id": "all", "date": att_date, "students": [dict(r) for r in rows]})
                return

            rows = conn.execute(
                """
                SELECT s.id AS student_id, s.roll_no, s.full_name, s.course_id,
                       COALESCE(c.name, 'Unassigned') AS course_name,
                       COALESCE(a.status, 'Unmarked') AS status,
                       COALESCE(a.remarks, '') AS remarks
                FROM students s
                LEFT JOIN courses c ON c.id = s.course_id
                LEFT JOIN attendance a
                    ON a.student_id = s.id AND a.course_id = ? AND a.date = ?
                WHERE s.course_id = ? AND s.status = 'Active'
                ORDER BY s.roll_no ASC
                """,
                (int(course_id), att_date, int(course_id)),
            ).fetchall()
        self._send_json({"course_id": int(course_id), "date": att_date, "students": [dict(r) for r in rows]})

    def _handle_bulk_attendance(self, body: dict) -> None:
        course_id = body.get("course_id")
        att_date = (body.get("date") or date.today().isoformat()).strip()
        records = body.get("records") or []
        if not isinstance(records, list):
            raise ValueError("records list is required")

        valid_statuses = {"Present", "Absent", "Late", "Excused"}
        with get_connection() as conn:
            saved = 0
            for rec in records:
                student_id = rec.get("student_id")
                status = rec.get("status")
                remarks = (rec.get("remarks") or "").strip()
                if not student_id or status not in valid_statuses:
                    continue

                rec_course_id = rec.get("course_id") or (None if course_id in (None, "", "all") else course_id)
                if not rec_course_id:
                    s_row = conn.execute("SELECT course_id FROM students WHERE id = ?", (int(student_id),)).fetchone()
                    rec_course_id = s_row["course_id"] if s_row else None
                if not rec_course_id:
                    # Fallback to first available course or create General Batch if none exist
                    first_c = conn.execute("SELECT id FROM courses ORDER BY id ASC LIMIT 1").fetchone()
                    if first_c:
                        rec_course_id = first_c["id"]
                    else:
                        cur = conn.execute("INSERT INTO courses (name, code) VALUES ('General Batch', 'GEN-01')")
                        rec_course_id = cur.lastrowid

                conn.execute(
                    """
                    INSERT INTO attendance (student_id, course_id, date, status, remarks, updated_at)
                    VALUES (?, ?, ?, ?, ?, datetime('now'))
                    ON CONFLICT(student_id, course_id, date)
                    DO UPDATE SET status = excluded.status, remarks = excluded.remarks, updated_at = datetime('now')
                    """,
                    (int(student_id), int(rec_course_id), att_date, status, remarks),
                )
                saved += 1

        self._send_json({"saved": saved, "date": att_date})

    def _handle_attendance_report(self, qs: dict) -> None:
        course_id = (qs.get("course_id", [""])[0] or "").strip()
        where = "WHERE s.status = 'Active'"
        params = []
        if course_id:
            where += " AND s.course_id = ?"
            params.append(int(course_id))

        with get_connection() as conn:
            rows = conn.execute(
                f"""
                SELECT s.id AS student_id, s.roll_no, s.full_name, c.name AS course_name,
                       COUNT(a.id) AS total_days,
                       SUM(CASE WHEN a.status = 'Present' THEN 1 ELSE 0 END) AS present_days,
                       SUM(CASE WHEN a.status = 'Late' THEN 1 ELSE 0 END) AS late_days,
                       SUM(CASE WHEN a.status = 'Absent' THEN 1 ELSE 0 END) AS absent_days,
                       SUM(CASE WHEN a.status = 'Excused' THEN 1 ELSE 0 END) AS excused_days,
                       COALESCE(ROUND(100.0 * SUM(CASE WHEN a.status IN ('Present', 'Late') THEN 1 ELSE 0 END) / NULLIF(COUNT(a.id), 0), 1), 0) AS attendance_pct
                FROM students s
                LEFT JOIN courses c ON c.id = s.course_id
                LEFT JOIN attendance a ON a.student_id = s.id
                {where}
                GROUP BY s.id
                ORDER BY s.roll_no ASC
                """,
                params,
            ).fetchall()
        self._send_json([dict(r) for r in rows])

    def _handle_delete_row(self, table: str, item_id: int) -> None:
        with get_connection() as conn:
            cur = conn.execute(f"DELETE FROM {table} WHERE id = ?", (item_id,))
            if cur.rowcount == 0:
                self._send_error(404, "Record not found")
                return
        self._send_json({"deleted": True, "id": item_id})


def run_server(host: str = "127.0.0.1", port: int = 8080) -> None:
    init_db()
    server = ThreadingHTTPServer((host, port), AcademyHandler)
    print(f"Academy Portal running at http://{host}:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
        server.server_close()


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    default_host = "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"
    host = os.environ.get("HOST", default_host)
    run_server(host=host, port=port)
