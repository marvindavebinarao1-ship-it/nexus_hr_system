import os
from functools import wraps
from flask import Flask, jsonify, redirect, render_template, request, session, url_for
import pymysql
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.secret_key = os.environ.get("SECRET_KEY", "mdb-hr-secret-key-change-me")

UPLOAD_ROOT = os.path.join(app.root_path, "static", "uploads", "messages")
PROFILE_UPLOAD_ROOT = os.path.join(app.root_path, "static", "uploads", "profiles")
os.makedirs(UPLOAD_ROOT, exist_ok=True)
os.makedirs(PROFILE_UPLOAD_ROOT, exist_ok=True)

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp"}
FILE_EXTENSIONS = {
    ".pdf", ".doc", ".docx", ".xls", ".xlsx", ".csv", ".txt", ".zip", ".ppt", ".pptx"
}
ALLOWED_EXTENSIONS = IMAGE_EXTENSIONS | FILE_EXTENSIONS
MAX_ATTACHMENT_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_PROFILE_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB


def get_db():
    return pymysql.connect(
        host=os.environ.get("DB_HOST", "localhost"),
        user=os.environ.get("DB_USER", "root"),
        password=os.environ.get("DB_PASSWORD", ""),
        database=os.environ.get("DB_NAME", "hr_management"),
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )


def normalize_role(email: str, raw_role: str | None) -> str:
    clean_email = (email or "").strip().lower()
    clean_role = (raw_role or "").strip().upper()
    if clean_email == "admin@gmail.com" or clean_role in ("HR_ADMIN", "ADMIN"):
        return "HR_ADMIN"
    return clean_role or "EMPLOYEE"


def resolve_access_level(
    email: str,
    job_title: str | None,
    dept: str | None,
    explicit_access: str | None = None,
) -> str:
    clean_email = (email or "").strip().lower()
    clean_explicit = (explicit_access or "").strip().upper()
    clean_title = (job_title or "").strip().lower()
    clean_dept = (dept or "").strip().lower()

    if clean_email == "admin@gmail.com" or clean_explicit in ("HR_ADMIN", "ADMIN"):
        return "HR_ADMIN"
    if any(
        k in clean_title
        for k in ("hr director", "hr admin", "hr administrator", "human resources director")
    ):
        return "HR_ADMIN"
    if clean_dept == "hr_command" and "director" in clean_title:
        return "HR_ADMIN"
    return clean_explicit or "EMPLOYEE"


def is_admin_request() -> bool:
    sess_email = (session.get("mdb_user") or session.get("nexus_user") or "").strip().lower()
    sess_role = (session.get("mdb_role") or session.get("nexus_role") or "").strip().upper()
    hdr_email = (request.headers.get("X-User-Email") or "").strip().lower()
    hdr_role = (request.headers.get("X-User-Role") or "").strip().upper()
    body_data = request.get_json(silent=True) or {}
    body_email = (body_data.get("requester_username") or body_data.get("username") or "").strip().lower()
    body_role = (body_data.get("requester_role") or "").strip().upper()

    return (
        any(v == "HR_ADMIN" for v in (sess_role, hdr_role, body_role))
        or any(v == "admin@gmail.com" for v in (sess_email, hdr_email, body_email))
    )


def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if not is_admin_request():
            if request.path.startswith("/api/"):
                return jsonify({"success": False, "message": "HR_ADMIN access required."}), 403
            return redirect(url_for("login_page"))
        return fn(*args, **kwargs)
    return wrapper


def log_auth_event(email: str, role: str, event_type: str, details: str = ""):
    clean_email = (email or "").strip().lower()
    if not clean_email:
        return
    clean_role = normalize_role(clean_email, role)
    ip_addr = (request.headers.get("X-Forwarded-For") or request.remote_addr or "").split(",")[0].strip()

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO auth_audit_logs (user_email, user_role, event_type, ip_address, details)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (clean_email, clean_role, event_type.upper(), ip_addr, details),
            )
    finally:
        conn.close()


def ensure_tables():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS employees (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    code VARCHAR(32) DEFAULT NULL,
                    name VARCHAR(120) NOT NULL,
                    username VARCHAR(150) NOT NULL UNIQUE,
                    password VARCHAR(255) NOT NULL,
                    dept VARCHAR(64) DEFAULT 'CyberSec',
                    role VARCHAR(100) DEFAULT 'Operative',
                    user_role VARCHAR(32) DEFAULT 'EMPLOYEE',
                    status VARCHAR(32) DEFAULT 'ACTIVE',
                    salary DECIMAL(12, 2) DEFAULT 25000.00,
                    photo_url VARCHAR(255) DEFAULT NULL,
                    id_type VARCHAR(64) DEFAULT 'Company ID',
                    id_number VARCHAR(100) DEFAULT NULL,
                    emergency_contact VARCHAR(160) DEFAULT NULL,
                    bio TEXT DEFAULT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cur.execute("SHOW COLUMNS FROM employees")
            emp_cols = {col["Field"] for col in cur.fetchall()}
            for col_name, col_def in (
                ("photo_url", "VARCHAR(255) DEFAULT NULL"),
                ("id_type", "VARCHAR(64) DEFAULT 'Company ID'"),
                ("id_number", "VARCHAR(100) DEFAULT NULL"),
                ("emergency_contact", "VARCHAR(160) DEFAULT NULL"),
                ("bio", "TEXT DEFAULT NULL"),
            ):
                if col_name not in emp_cols:
                    cur.execute(f"ALTER TABLE employees ADD COLUMN {col_name} {col_def}")

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks_schedules (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    employee_id INT NOT NULL,
                    assignee_email VARCHAR(150) DEFAULT NULL,
                    dept VARCHAR(64) DEFAULT 'CyberSec',
                    title VARCHAR(150) NOT NULL,
                    description TEXT,
                    schedule_date DATE NOT NULL,
                    shift_window VARCHAR(64) NOT NULL,
                    priority VARCHAR(24) DEFAULT 'NORMAL',
                    status VARCHAR(24) DEFAULT 'PENDING',
                    assigned_by VARCHAR(150) DEFAULT 'admin@gmail.com',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    CONSTRAINT fk_task_emp FOREIGN KEY (employee_id) REFERENCES employees(id) ON DELETE CASCADE
                )
                """
            )
            cur.execute("SHOW COLUMNS FROM tasks_schedules")
            task_cols = {col["Field"] for col in cur.fetchall()}
            if "status" not in task_cols:
                cur.execute("ALTER TABLE tasks_schedules ADD COLUMN status VARCHAR(24) DEFAULT 'PENDING'")

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS messages (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    sender_email VARCHAR(150) NOT NULL,
                    sender_name VARCHAR(120) DEFAULT NULL,
                    recipient_email VARCHAR(150) NOT NULL DEFAULT 'ALL',
                    subject VARCHAR(150) DEFAULT 'General Update',
                    body TEXT NOT NULL,
                    attachment_url VARCHAR(255) DEFAULT NULL,
                    attachment_name VARCHAR(255) DEFAULT NULL,
                    attachment_type VARCHAR(32) DEFAULT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            cur.execute("SHOW COLUMNS FROM messages")
            existing_cols = {col["Field"] for col in cur.fetchall()}
            for col_name, col_def in (
                ("attachment_url", "VARCHAR(255) DEFAULT NULL"),
                ("attachment_name", "VARCHAR(255) DEFAULT NULL"),
                ("attachment_type", "VARCHAR(32) DEFAULT NULL"),
            ):
                if col_name not in existing_cols:
                    cur.execute(f"ALTER TABLE messages ADD COLUMN {col_name} {col_def}")

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS leave_requests (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    employee_id INT DEFAULT NULL,
                    employee_email VARCHAR(150) NOT NULL,
                    employee_name VARCHAR(120) DEFAULT NULL,
                    dept VARCHAR(64) DEFAULT 'CyberSec',
                    leave_type VARCHAR(48) NOT NULL,
                    start_date DATE NOT NULL,
                    end_date DATE NOT NULL,
                    reason TEXT,
                    status VARCHAR(24) DEFAULT 'PENDING',
                    reviewed_by VARCHAR(150) DEFAULT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS payroll_slips (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    employee_id INT DEFAULT NULL,
                    employee_email VARCHAR(150) NOT NULL,
                    employee_name VARCHAR(120) DEFAULT NULL,
                    dept VARCHAR(64) DEFAULT 'CyberSec',
                    pay_period VARCHAR(64) NOT NULL,
                    currency VARCHAR(16) DEFAULT 'Php',
                    basic_pay DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
                    allowances DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
                    deductions DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
                    net_pay DECIMAL(12, 2) NOT NULL DEFAULT 0.00,
                    generated_by VARCHAR(150) DEFAULT 'admin@gmail.com',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS performance_reviews (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    employee_id INT DEFAULT NULL,
                    employee_email VARCHAR(150) NOT NULL,
                    employee_name VARCHAR(120) DEFAULT NULL,
                    dept VARCHAR(64) DEFAULT 'CyberSec',
                    review_period VARCHAR(64) NOT NULL,
                    rating DECIMAL(3, 1) NOT NULL DEFAULT 4.0,
                    strengths TEXT,
                    improvements TEXT,
                    reviewer_email VARCHAR(150) DEFAULT 'admin@gmail.com',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS auth_audit_logs (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    user_email VARCHAR(150) NOT NULL,
                    user_role VARCHAR(32) NOT NULL DEFAULT 'EMPLOYEE',
                    event_type VARCHAR(16) NOT NULL,
                    ip_address VARCHAR(64) DEFAULT NULL,
                    details VARCHAR(255) DEFAULT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

            cur.execute("SELECT id FROM employees WHERE LOWER(username) = 'admin@gmail.com' LIMIT 1")
            if not cur.fetchone():
                cur.execute(
                    """
                    INSERT INTO employees (code, name, username, password, dept, role, user_role, status, salary)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        "MDB-ADMIN",
                        "System Admin",
                        "admin@gmail.com",
                        "Admin@123",
                        "HR_Command",
                        "HR Administrator",
                        "HR_ADMIN",
                        "ACTIVE",
                        65000.00,
                    ),
                )
    finally:
        conn.close()


try:
    ensure_tables()
except Exception as db_init_err:
    print(f"[DB Init Warning] {db_init_err}")


def render_page(template_name: str):
    current_user = (session.get("mdb_user") or session.get("nexus_user") or "").strip().lower()
    current_role = normalize_role(
        current_user,
        session.get("mdb_role") or session.get("nexus_role") or "EMPLOYEE",
    )
    current_dept = session.get("nexus_dept") or "CyberSec"
    return render_template(
        template_name,
        current_user=current_user,
        current_role=current_role,
        current_dept=current_dept,
    )


@app.route("/")
@app.route("/login")
def login_page():
    return render_template("login.html")


@app.route("/api/login", methods=["POST"])
def api_login():
    data = request.get_json(silent=True) or request.form or {}
    email = (data.get("username") or data.get("email") or "").strip().lower()
    password = data.get("password") or ""

    if not email or not password:
        return jsonify({"success": False, "message": "Email and password are required."}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, code, name, username, password, dept, role, user_role, status, salary
                FROM employees
                WHERE LOWER(username) = %s
                LIMIT 1
                """,
                (email,),
            )
            emp = cur.fetchone()
    finally:
        conn.close()

    if not emp or emp.get("password") != password:
        return jsonify({"success": False, "message": "Invalid email or password."}), 401

    if (emp.get("status") or "ACTIVE").upper() == "INACTIVE":
        return jsonify({"success": False, "message": "Account is inactive."}), 403

    resolved_email = (emp.get("username") or email).strip().lower()
    resolved_role = resolve_access_level(
        resolved_email,
        emp.get("role"),
        emp.get("dept"),
        emp.get("user_role"),
    )
    resolved_name = emp.get("name") or resolved_email
    resolved_dept = emp.get("dept") or "CyberSec"

    session["mdb_user"] = resolved_email
    session["mdb_role"] = resolved_role
    session["mdb_name"] = resolved_name
    session["nexus_user"] = resolved_email
    session["nexus_role"] = resolved_role
    session["nexus_dept"] = resolved_dept

    log_auth_event(resolved_email, resolved_role, "LOGIN", "Signed in to HR portal")

    return jsonify({
        "success": True,
        "message": "Signed in successfully.",
        "username": resolved_email,
        "role": resolved_role,
        "user_role": resolved_role,
        "dept": resolved_dept,
        "name": resolved_name,
        "redirect": url_for("dashboard_operatives"),
    })


@app.route("/api/logout", methods=["POST"])
def api_logout():
    data = request.get_json(silent=True) or {}
    logout_email = (
        session.get("mdb_user")
        or session.get("nexus_user")
        or request.headers.get("X-User-Email")
        or data.get("username")
        or data.get("email")
        or ""
    ).strip().lower()
    logout_role = (
        session.get("mdb_role")
        or session.get("nexus_role")
        or request.headers.get("X-User-Role")
        or "EMPLOYEE"
    ).strip().upper()

    if logout_email:
        log_auth_event(logout_email, logout_role, "LOGOUT", "Signed out of HR portal")

    session.clear()
    return jsonify({"success": True, "message": "Logged out."})


@app.route("/dashboard")
@app.route("/dashboard/operatives")
def dashboard_operatives():
    return render_page("dashboard.html")


@app.route("/dashboard/create")
def dashboard_create():
    return render_page("onboard_employee.html")


@app.route("/dashboard/messages")
def dashboard_messages():
    return render_page("messages.html")


@app.route("/dashboard/division-tasks")
def dashboard_division_tasks():
    return render_page("tasks_schedule.html")


@app.route("/dashboard/leaves")
def dashboard_leaves():
    return render_page("leave_requests.html")


@app.route("/dashboard/analytics")
def dashboard_analytics():
    return render_page("workforce_analytics.html")


@app.route("/dashboard/payroll")
def dashboard_payroll():
    return render_page("payroll_slips.html")


@app.route("/dashboard/performance")
def dashboard_performance():
    return render_page("performance_reviews.html")


@app.route("/dashboard/audit")
def dashboard_audit():
    return render_page("login_audit.html")


@app.route("/dashboard/profile")
def dashboard_profile():
    return render_page("my_profile.html")


@app.route("/api/employees", methods=["GET"])
def get_employees():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, code, name, username, dept, role, user_role, status, salary,
                       photo_url, id_type, id_number, emergency_contact, bio
                FROM employees
                ORDER BY id ASC
                """
            )
            rows = cur.fetchall()
            for r in rows:
                r["salary"] = float(r.get("salary") or 0)
            return jsonify(rows)
    finally:
        conn.close()


@app.route("/api/profile", methods=["GET", "POST"])
def my_profile_api():
    ensure_tables()

    if request.method == "POST":
        is_multipart = bool(request.files) or bool(request.form)
        data = request.form if is_multipart else (request.get_json(silent=True) or {})

        email = (
            data.get("email")
            or data.get("username")
            or request.headers.get("X-User-Email")
            or session.get("mdb_user")
            or session.get("nexus_user")
            or ""
        ).strip().lower()

        if not email:
            return jsonify({"success": False, "message": "User email is required."}), 401

        conn = get_db()
        try:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    SELECT id, name, password, photo_url, id_type, id_number, emergency_contact, bio
                    FROM employees
                    WHERE LOWER(username) = %s
                    LIMIT 1
                    """,
                    (email,),
                )
                emp = cur.fetchone()
                if not emp:
                    return jsonify({"success": False, "message": "Employee profile not found."}), 404

                updated_name = (data.get("name") or "").strip() or emp["name"]
                id_type = (data.get("id_type") or emp.get("id_type") or "Company ID").strip()
                id_number = (data.get("id_number") or "").strip()
                emergency_contact = (data.get("emergency_contact") or "").strip()
                bio = (data.get("bio") or "").strip()
                new_password = (data.get("new_password") or "").strip()

                photo_url = None
                uploaded_photo = request.files.get("photo") if request.files else None
                if uploaded_photo and uploaded_photo.filename:
                    safe_orig = secure_filename(uploaded_photo.filename)
                    ext = os.path.splitext(safe_orig)[1].lower()
                    mime_type = (uploaded_photo.mimetype or "").strip().lower()

                    if ext not in IMAGE_EXTENSIONS or not mime_type.startswith("image/"):
                        return jsonify({
                            "success": False,
                            "message": "Profile image must be PNG, JPG, JPEG, GIF, or WEBP."
                        }), 400

                    uploaded_photo.seek(0, os.SEEK_END)
                    file_size = uploaded_photo.tell()
                    uploaded_photo.seek(0)
                    if file_size > MAX_PROFILE_IMAGE_BYTES:
                        return jsonify({"success": False, "message": "Profile image must be 5 MB or smaller."}), 400

                    stored_name = f"{os.urandom(6).hex()}_{safe_orig}"
                    uploaded_photo.save(os.path.join(PROFILE_UPLOAD_ROOT, stored_name))
                    photo_url = f"/static/uploads/profiles/{stored_name}"

                final_photo = photo_url or emp.get("photo_url")
                final_password = new_password if new_password else emp["password"]

                cur.execute(
                    """
                    UPDATE employees
                    SET name = %s,
                        password = %s,
                        photo_url = %s,
                        id_type = %s,
                        id_number = %s,
                        emergency_contact = %s,
                        bio = %s
                    WHERE id = %s
                    """,
                    (
                        updated_name,
                        final_password,
                        final_photo,
                        id_type,
                        id_number,
                        emergency_contact,
                        bio,
                        emp["id"],
                    ),
                )
                session["mdb_name"] = updated_name
        finally:
            conn.close()

        return jsonify({
            "success": True,
            "message": "Profile and identification saved successfully.",
            "photo_url": final_photo,
            "updated": {
                "name": updated_name,
                "id_type": id_type,
                "id_number": id_number,
                "emergency_contact": emergency_contact,
                "bio": bio,
            },
        })

    email = (
        request.args.get("email")
        or request.headers.get("X-User-Email")
        or session.get("mdb_user")
        or session.get("nexus_user")
        or ""
    ).strip().lower()

    if not email:
        return jsonify({"success": False, "message": "Not signed in."}), 401

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM employees WHERE LOWER(username) = %s LIMIT 1", (email,))
            emp = cur.fetchone()
            if not emp:
                return jsonify({"success": False, "message": "Profile record not found."}), 404

            emp.pop("password", None)
            emp["salary"] = float(emp.get("salary") or 0)
            emp["user_role"] = resolve_access_level(
                emp.get("username") or email,
                emp.get("role"),
                emp.get("dept"),
                emp.get("user_role"),
            )
            emp["id_type"] = emp.get("id_type") or "Company ID"
            emp["id_number"] = emp.get("id_number") or ""
            emp["emergency_contact"] = emp.get("emergency_contact") or ""
            emp["bio"] = emp.get("bio") or ""
            if emp.get("created_at") is not None:
                emp["created_at"] = str(emp["created_at"])

            task_count = 0
            try:
                cur.execute("SELECT COUNT(*) AS cnt FROM tasks_schedules WHERE LOWER(assignee_email) = %s", (email,))
                task_count = int((cur.fetchone() or {}).get("cnt") or 0)
            except Exception:
                task_count = 0

            leave_count = 0
            try:
                cur.execute("SELECT COUNT(*) AS cnt FROM leave_requests WHERE LOWER(employee_email) = %s", (email,))
                leave_count = int((cur.fetchone() or {}).get("cnt") or 0)
            except Exception:
                leave_count = 0

            slips = []
            try:
                cur.execute(
                    """
                    SELECT id, pay_period, basic_pay, allowances, deductions, net_pay, created_at
                    FROM payroll_slips
                    WHERE LOWER(employee_email) = %s
                    ORDER BY id DESC LIMIT 5
                    """,
                    (email,),
                )
                slips = cur.fetchall() or []
                for s in slips:
                    for f in ("basic_pay", "allowances", "deductions", "net_pay"):
                        s[f] = float(s.get(f) or 0)
                    if s.get("created_at") is not None:
                        s["created_at"] = str(s["created_at"])
            except Exception:
                slips = []

            reviews = []
            try:
                cur.execute(
                    """
                    SELECT id, review_period, rating, strengths, improvements, created_at
                    FROM performance_reviews
                    WHERE LOWER(employee_email) = %s
                    ORDER BY id DESC LIMIT 3
                    """,
                    (email,),
                )
                reviews = cur.fetchall() or []
                for r in reviews:
                    r["rating"] = float(r.get("rating") or 0)
                    if r.get("created_at") is not None:
                        r["created_at"] = str(r["created_at"])
            except Exception:
                reviews = []

            return jsonify({
                "success": True,
                "profile": emp,
                "task_count": task_count,
                "leave_count": leave_count,
                "slips": slips,
                "reviews": reviews,
            })
    except Exception as e:
        return jsonify({"success": False, "message": f"Profile load error: {e}"}), 500
    finally:
        conn.close()


@app.route("/api/employees", methods=["POST"])
@admin_required
def create_employee():
    data = request.get_json(silent=True) or {}
    name = (data.get("name") or "").strip()
    username = (data.get("username") or "").strip().lower()
    dept = (data.get("dept") or "CyberSec").strip()
    role = (data.get("role") or "Operative").strip()
    status = (data.get("status") or "ACTIVE").strip().upper()
    salary = float(data.get("salary") or 25000)
    raw_password = data.get("password") or "Operative@123"

    if not name or not username:
        return jsonify({"success": False, "message": "Name and email are required."}), 400
    if not username.endswith("@gmail.com"):
        return jsonify({"success": False, "message": "Email must use @gmail.com."}), 400

    user_role = resolve_access_level(username, role, dept, data.get("user_role"))
    code = f"MDB-{os.urandom(2).hex().upper()}"

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM employees WHERE LOWER(username) = %s LIMIT 1", (username,))
            if cur.fetchone():
                return jsonify({"success": False, "message": "An account with that email already exists."}), 409

            cur.execute(
                """
                INSERT INTO employees (code, name, username, password, dept, role, user_role, status, salary)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (code, name, username, raw_password, dept, role, user_role, status, salary),
            )
            new_id = cur.lastrowid
    finally:
        conn.close()

    return jsonify({"success": True, "id": new_id, "code": code, "user_role": user_role, "message": "Employee created successfully."}), 201


@app.route("/api/employees/<int:emp_id>", methods=["PUT"])
@admin_required
def update_employee(emp_id):
    data = request.get_json(silent=True) or {}

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM employees WHERE id = %s LIMIT 1", (emp_id,))
            existing = cur.fetchone()
            if not existing:
                return jsonify({"success": False, "message": "Employee not found."}), 404

            name = (data.get("name") or existing["name"]).strip()
            requested_email = (data.get("username") or existing["username"]).strip().lower()
            dept = (data.get("dept") or existing["dept"]).strip()
            role = (data.get("role") or existing["role"]).strip()
            status = (data.get("status") or existing["status"]).strip().upper()
            salary = float(data.get("salary") if data.get("salary") is not None else existing["salary"])
            user_role = resolve_access_level(
                requested_email,
                role,
                dept,
                data.get("user_role") or existing.get("user_role"),
            )

            if not requested_email.endswith("@gmail.com"):
                return jsonify({"success": False, "message": "Email must use @gmail.com."}), 400

            cur.execute(
                """
                UPDATE employees
                SET name = %s, username = %s, dept = %s, role = %s, user_role = %s, status = %s, salary = %s
                WHERE id = %s
                """,
                (name, requested_email, dept, role, user_role, status, salary, emp_id),
            )
    finally:
        conn.close()

    return jsonify({"success": True, "user_role": user_role, "message": "Employee record updated."})


@app.route("/api/employees/<int:emp_id>", methods=["DELETE"])
@admin_required
def delete_employee(emp_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, user_role FROM employees WHERE id = %s LIMIT 1", (emp_id,))
            emp = cur.fetchone()
            if not emp:
                return jsonify({"success": False, "message": "Employee not found."}), 404
            if (emp.get("username") or "").lower() == "admin@gmail.com" or (emp.get("user_role") or "").upper() == "HR_ADMIN":
                return jsonify({"success": False, "message": "Protected HR_ADMIN account cannot be deleted."}), 403

            cur.execute("DELETE FROM employees WHERE id = %s", (emp_id,))
    finally:
        conn.close()

    return jsonify({"success": True, "message": "Employee removed."})


@app.route("/api/tasks", methods=["GET"])
def get_tasks():
    emp_id = (request.args.get("employee_id") or "").strip()
    email = (request.args.get("email") or "").strip().lower()

    sql = """
        SELECT
            t.id, t.employee_id, t.assignee_email, t.dept, t.title, t.description,
            t.schedule_date, t.shift_window, t.priority, t.status, t.assigned_by, t.created_at,
            e.name AS employee_name, e.code AS employee_code
        FROM tasks_schedules t
        LEFT JOIN employees e ON t.employee_id = e.id
        WHERE 1=1
    """
    params = []

    if emp_id.isdigit():
        sql += " AND t.employee_id = %s"
        params.append(int(emp_id))
    if email:
        sql += " AND LOWER(t.assignee_email) = %s"
        params.append(email)

    sql += " ORDER BY t.schedule_date DESC, t.id DESC"

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            for r in rows:
                if r.get("schedule_date") is not None:
                    r["schedule_date"] = str(r["schedule_date"])
                if r.get("created_at") is not None:
                    r["created_at"] = str(r["created_at"])
            return jsonify(rows)
    finally:
        conn.close()


@app.route("/api/tasks", methods=["POST"])
@admin_required
def create_task_and_schedule():
    data = request.get_json(silent=True) or {}
    employee_id = data.get("employee_id")
    title = (data.get("title") or "").strip()
    description = (data.get("description") or "").strip()
    schedule_date = (data.get("schedule_date") or "").strip()
    shift_window = (data.get("shift_window") or "").strip()
    priority = (data.get("priority") or "NORMAL").strip().upper()
    dept = (data.get("dept") or "CyberSec").strip()
    assignee_email = (data.get("assignee_email") or "").strip().lower()

    if not employee_id or not title or not schedule_date or not shift_window:
        return jsonify({
            "success": False,
            "message": "Operative, task title, schedule date, and shift window are required."
        }), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, username, dept FROM employees WHERE id = %s LIMIT 1", (int(employee_id),))
            emp = cur.fetchone()
            if not emp:
                return jsonify({"success": False, "message": "Selected operative does not exist."}), 404

            cur.execute(
                """
                INSERT INTO tasks_schedules
                    (employee_id, assignee_email, dept, title, description, schedule_date, shift_window, priority, status, assigned_by)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'PENDING', %s)
                """,
                (
                    emp["id"],
                    assignee_email or emp["username"],
                    dept or emp["dept"],
                    title,
                    description,
                    schedule_date,
                    shift_window,
                    priority,
                    session.get("mdb_user") or request.headers.get("X-User-Email") or "admin@gmail.com",
                ),
            )
            task_id = cur.lastrowid
    finally:
        conn.close()

    return jsonify({"success": True, "id": task_id, "message": "Task and schedule assigned successfully."}), 201


@app.route("/api/tasks/<int:task_id>", methods=["PUT"])
def update_task_status(task_id):
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip().upper()
    if new_status not in {"PENDING", "IN_PROGRESS", "COMPLETED"}:
        return jsonify({"success": False, "message": "Invalid task status."}), 400

    requester_email = (
        request.headers.get("X-User-Email")
        or session.get("mdb_user")
        or session.get("nexus_user")
        or data.get("requester_email")
        or ""
    ).strip().lower()

    if not requester_email:
        return jsonify({"success": False, "message": "User identity is required to update task status."}), 401

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT t.id, t.assignee_email, e.username AS employee_username
                FROM tasks_schedules t
                LEFT JOIN employees e ON t.employee_id = e.id
                WHERE t.id = %s
                LIMIT 1
                """,
                (task_id,),
            )
            task = cur.fetchone()
            if not task:
                return jsonify({"success": False, "message": "Task not found."}), 404

            assigned_emails = {
                (task.get("assignee_email") or "").strip().lower(),
                (task.get("employee_username") or "").strip().lower(),
            }
            assigned_emails.discard("")

            if requester_email not in assigned_emails:
                return jsonify({
                    "success": False,
                    "message": "Only the employee assigned to this task can mark its status."
                }), 403

            cur.execute("UPDATE tasks_schedules SET status = %s WHERE id = %s", (new_status, task_id))
    finally:
        conn.close()

    return jsonify({"success": True, "message": f"Task marked as {new_status}."})


@app.route("/api/tasks/<int:task_id>", methods=["DELETE"])
@admin_required
def delete_task(task_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM tasks_schedules WHERE id = %s", (task_id,))
            if cur.rowcount == 0:
                return jsonify({"success": False, "message": "Task not found."}), 404
    finally:
        conn.close()

    return jsonify({"success": True, "message": "Task removed."})


@app.route("/api/messages", methods=["GET"])
def get_messages():
    email = (request.args.get("email") or session.get("mdb_user") or session.get("nexus_user") or "").strip().lower()

    sql = """
        SELECT
            id, sender_email, sender_name, recipient_email, subject, body,
            attachment_url, attachment_name, attachment_type, created_at
        FROM messages
        WHERE 1=1
    """
    params = []

    if email:
        sql += """
            AND (
                UPPER(recipient_email) = 'ALL'
                OR LOWER(recipient_email) = %s
                OR LOWER(sender_email) = %s
            )
        """
        params.extend([email, email])

    sql += " ORDER BY id DESC LIMIT 100"

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            for row in rows:
                if row.get("created_at") is not None:
                    row["created_at"] = str(row["created_at"])
            return jsonify(rows)
    finally:
        conn.close()


@app.route("/api/messages", methods=["POST"])
def send_message():
    is_multipart = bool(request.files)
    data = request.form if is_multipart else (request.get_json(silent=True) or {})

    sender_email = (
        data.get("sender_email")
        or request.headers.get("X-User-Email")
        or session.get("mdb_user")
        or session.get("nexus_user")
        or ""
    ).strip().lower()
    recipient_email = (data.get("recipient_email") or "ALL").strip().lower()
    if recipient_email == "all":
        recipient_email = "ALL"

    subject = (data.get("subject") or "Team Message").strip()
    body = (data.get("body") or "").strip()

    attachment_url = None
    attachment_name = None
    attachment_type = None

    uploaded_file = request.files.get("file") if is_multipart else None
    if uploaded_file and uploaded_file.filename:
        safe_orig = secure_filename(uploaded_file.filename)
        ext = os.path.splitext(safe_orig)[1].lower()
        upload_kind = (data.get("upload_kind") or "").strip().lower()
        mime_type = (uploaded_file.mimetype or "").strip().lower()

        if upload_kind == "file":
            if ext in IMAGE_EXTENSIONS or mime_type.startswith("image/"):
                return jsonify({
                    "success": False,
                    "message": "Pictures cannot be sent as files. Choose a document, spreadsheet, PDF, text, or ZIP file."
                }), 400
            if ext not in FILE_EXTENSIONS:
                return jsonify({
                    "success": False,
                    "message": "Unsupported file type. Allowed: PDF, DOC/DOCX, XLS/XLSX, CSV, TXT, ZIP, PPT/PPTX."
                }), 400
        elif upload_kind == "image":
            if ext not in IMAGE_EXTENSIONS or not mime_type.startswith("image/"):
                return jsonify({
                    "success": False,
                    "message": "Only picture files (PNG, JPG, JPEG, GIF, WEBP) are allowed here."
                }), 400
        elif ext not in ALLOWED_EXTENSIONS:
            return jsonify({"success": False, "message": f"Unsupported file type ({ext or 'none'})."}), 400

        uploaded_file.seek(0, os.SEEK_END)
        file_size = uploaded_file.tell()
        uploaded_file.seek(0)
        if file_size > MAX_ATTACHMENT_BYTES:
            return jsonify({"success": False, "message": "Attachment exceeds 15 MB limit."}), 400

        stored_name = f"{os.urandom(6).hex()}_{safe_orig}"
        uploaded_file.save(os.path.join(UPLOAD_ROOT, stored_name))

        attachment_url = f"/static/uploads/messages/{stored_name}"
        attachment_name = safe_orig
        attachment_type = "image" if ext in IMAGE_EXTENSIONS else "file"

    if not sender_email:
        return jsonify({"success": False, "message": "Sender email is required."}), 400
    if not body and not attachment_url:
        return jsonify({"success": False, "message": "Type a message or choose a picture/file."}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT name FROM employees WHERE LOWER(username) = %s LIMIT 1", (sender_email,))
            sender_row = cur.fetchone()
            sender_name = (sender_row.get("name") if sender_row else None) or session.get("mdb_name") or sender_email

            cur.execute(
                """
                INSERT INTO messages
                    (sender_email, sender_name, recipient_email, subject, body, attachment_url, attachment_name, attachment_type)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    sender_email,
                    sender_name,
                    recipient_email,
                    subject,
                    body,
                    attachment_url,
                    attachment_name,
                    attachment_type,
                ),
            )
            msg_id = cur.lastrowid
    finally:
        conn.close()

    return jsonify({"success": True, "id": msg_id, "message": "Message sent."}), 201


@app.route("/api/leaves", methods=["GET"])
def get_leaves():
    email = (request.args.get("email") or "").strip().lower()
    sql = """
        SELECT id, employee_id, employee_email, employee_name, dept,
               leave_type, start_date, end_date, reason, status, reviewed_by, created_at
        FROM leave_requests
        WHERE 1=1
    """
    params = []
    if email:
        sql += " AND LOWER(employee_email) = %s"
        params.append(email)
    sql += " ORDER BY id DESC"

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            for r in rows:
                for field in ("start_date", "end_date", "created_at"):
                    if r.get(field) is not None:
                        r[field] = str(r[field])
            return jsonify(rows)
    finally:
        conn.close()


@app.route("/api/leaves", methods=["POST"])
def create_leave_request():
    data = request.get_json(silent=True) or {}
    employee_email = (
        data.get("employee_email")
        or request.headers.get("X-User-Email")
        or session.get("mdb_user")
        or session.get("nexus_user")
        or ""
    ).strip().lower()
    leave_type = (data.get("leave_type") or "Vacation").strip()
    start_date = (data.get("start_date") or "").strip()
    end_date = (data.get("end_date") or "").strip()
    reason = (data.get("reason") or "").strip()

    if not employee_email or not start_date or not end_date:
        return jsonify({"success": False, "message": "Employee email, start date, and end date are required."}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, name, dept FROM employees WHERE LOWER(username) = %s LIMIT 1", (employee_email,))
            emp = cur.fetchone()
            emp_id = emp["id"] if emp else None
            emp_name = (data.get("employee_name") or (emp["name"] if emp else None) or employee_email).strip()
            dept = (data.get("dept") or (emp["dept"] if emp else None) or "CyberSec").strip()

            cur.execute(
                """
                INSERT INTO leave_requests
                    (employee_id, employee_email, employee_name, dept, leave_type, start_date, end_date, reason, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'PENDING')
                """,
                (emp_id, employee_email, emp_name, dept, leave_type, start_date, end_date, reason),
            )
            leave_id = cur.lastrowid
    finally:
        conn.close()

    return jsonify({"success": True, "id": leave_id, "message": "Leave request submitted."}), 201


@app.route("/api/leaves/<int:leave_id>", methods=["PUT"])
@admin_required
def review_leave_request(leave_id):
    data = request.get_json(silent=True) or {}
    new_status = (data.get("status") or "").strip().upper()
    if new_status not in {"PENDING", "APPROVED", "REJECTED"}:
        return jsonify({"success": False, "message": "Invalid leave status."}), 400

    reviewer = (
        session.get("mdb_user")
        or request.headers.get("X-User-Email")
        or "admin@gmail.com"
    ).strip().lower()

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE leave_requests SET status = %s, reviewed_by = %s WHERE id = %s",
                (new_status, reviewer, leave_id),
            )
            if cur.rowcount == 0:
                return jsonify({"success": False, "message": "Leave request not found."}), 404
    finally:
        conn.close()

    return jsonify({"success": True, "message": f"Leave request {new_status.lower()}."})


@app.route("/api/analytics", methods=["GET"])
def get_analytics():
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, dept, status, salary FROM employees")
            employees = cur.fetchall()

            cur.execute("SELECT id, status, priority FROM tasks_schedules")
            tasks = cur.fetchall()

            cur.execute("SELECT id, status FROM leave_requests")
            leaves = cur.fetchall()

            cur.execute("SELECT COALESCE(SUM(net_pay), 0) AS total_net_pay FROM payroll_slips")
            payroll_row = cur.fetchone() or {}

        total_employees = len(employees)
        active_employees = sum(1 for e in employees if (e.get("status") or "ACTIVE").upper() == "ACTIVE")
        inactive_employees = total_employees - active_employees
        monthly_payroll_base = sum(float(e.get("salary") or 0) for e in employees if (e.get("status") or "ACTIVE").upper() == "ACTIVE")

        dept_counts: dict[str, int] = {}
        for e in employees:
            d = e.get("dept") or "Unassigned"
            dept_counts[d] = dept_counts.get(d, 0) + 1

        task_status_counts = {"PENDING": 0, "IN_PROGRESS": 0, "COMPLETED": 0}
        for t in tasks:
            st = (t.get("status") or "PENDING").upper()
            task_status_counts[st] = task_status_counts.get(st, 0) + 1

        leave_status_counts = {"PENDING": 0, "APPROVED": 0, "REJECTED": 0}
        for lv in leaves:
            st = (lv.get("status") or "PENDING").upper()
            leave_status_counts[st] = leave_status_counts.get(st, 0) + 1

        return jsonify({
            "currency": "Php",
            "total_employees": total_employees,
            "active_employees": active_employees,
            "inactive_employees": inactive_employees,
            "monthly_payroll_base": round(monthly_payroll_base, 2),
            "total_payslips_net": round(float(payroll_row.get("total_net_pay") or 0), 2),
            "departments": [{"dept": k, "count": v} for k, v in sorted(dept_counts.items())],
            "tasks": task_status_counts,
            "leaves": leave_status_counts,
        })
    finally:
        conn.close()


@app.route("/api/payroll", methods=["GET"])
def get_payroll_slips():
    email = (request.args.get("email") or "").strip().lower()
    sql = """
        SELECT id, employee_id, employee_email, employee_name, dept,
               pay_period, currency, basic_pay, allowances, deductions, net_pay,
               generated_by, created_at
        FROM payroll_slips
        WHERE 1=1
    """
    params = []
    if email:
        sql += " AND LOWER(employee_email) = %s"
        params.append(email)
    sql += " ORDER BY id DESC"

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            for r in rows:
                r["currency"] = "Php"
                for num_field in ("basic_pay", "allowances", "deductions", "net_pay"):
                    r[num_field] = float(r.get(num_field) or 0)
                if r.get("created_at") is not None:
                    r["created_at"] = str(r["created_at"])
            return jsonify(rows)
    finally:
        conn.close()


@app.route("/api/payroll", methods=["POST"])
@admin_required
def create_payroll_slip():
    data = request.get_json(silent=True) or {}
    employee_id = data.get("employee_id")
    employee_email = (data.get("employee_email") or "").strip().lower()
    pay_period = (data.get("pay_period") or "").strip()

    if not pay_period or (not employee_id and not employee_email):
        return jsonify({"success": False, "message": "Employee and pay period are required."}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if str(employee_id or "").isdigit():
                cur.execute("SELECT id, name, username, dept, salary FROM employees WHERE id = %s LIMIT 1", (int(employee_id),))
            else:
                cur.execute("SELECT id, name, username, dept, salary FROM employees WHERE LOWER(username) = %s LIMIT 1", (employee_email,))
            emp = cur.fetchone()
            if not emp:
                return jsonify({"success": False, "message": "Selected employee not found."}), 404

            basic_pay = float(data.get("basic_pay") if data.get("basic_pay") not in (None, "") else emp.get("salary") or 0)
            allowances = float(data.get("allowances") or 0)
            deductions = float(data.get("deductions") or 0)
            net_pay = round(basic_pay + allowances - deductions, 2)
            generator = (session.get("mdb_user") or request.headers.get("X-User-Email") or "admin@gmail.com").strip().lower()

            cur.execute(
                """
                INSERT INTO payroll_slips
                    (employee_id, employee_email, employee_name, dept, pay_period, currency,
                     basic_pay, allowances, deductions, net_pay, generated_by)
                VALUES (%s, %s, %s, %s, %s, 'Php', %s, %s, %s, %s, %s)
                """,
                (
                    emp["id"],
                    emp["username"].lower(),
                    emp["name"],
                    emp["dept"],
                    pay_period,
                    round(basic_pay, 2),
                    round(allowances, 2),
                    round(deductions, 2),
                    net_pay,
                    generator,
                ),
            )
            slip_id = cur.lastrowid
    finally:
        conn.close()

    return jsonify({"success": True, "id": slip_id, "net_pay": net_pay, "currency": "Php", "message": "Payslip generated."}), 201


@app.route("/api/performance", methods=["GET"])
def get_performance_reviews():
    email = (request.args.get("email") or "").strip().lower()
    sql = """
        SELECT id, employee_id, employee_email, employee_name, dept,
               review_period, rating, strengths, improvements, reviewer_email, created_at
        FROM performance_reviews
        WHERE 1=1
    """
    params = []
    if email:
        sql += " AND LOWER(employee_email) = %s"
        params.append(email)
    sql += " ORDER BY id DESC"

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            for r in rows:
                r["rating"] = float(r.get("rating") or 0)
                if r.get("created_at") is not None:
                    r["created_at"] = str(r["created_at"])
            return jsonify(rows)
    finally:
        conn.close()


@app.route("/api/performance", methods=["POST"])
@admin_required
def create_performance_review():
    data = request.get_json(silent=True) or {}
    employee_id = data.get("employee_id")
    employee_email = (data.get("employee_email") or "").strip().lower()
    review_period = (data.get("review_period") or "").strip()
    rating = float(data.get("rating") or 4.0)
    strengths = (data.get("strengths") or "").strip()
    improvements = (data.get("improvements") or "").strip()

    if not review_period or (not employee_id and not employee_email):
        return jsonify({"success": False, "message": "Employee and review period are required."}), 400
    if rating < 1.0 or rating > 5.0:
        return jsonify({"success": False, "message": "Rating must be between 1.0 and 5.0."}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if str(employee_id or "").isdigit():
                cur.execute("SELECT id, name, username, dept FROM employees WHERE id = %s LIMIT 1", (int(employee_id),))
            else:
                cur.execute("SELECT id, name, username, dept FROM employees WHERE LOWER(username) = %s LIMIT 1", (employee_email,))
            emp = cur.fetchone()
            if not emp:
                return jsonify({"success": False, "message": "Selected employee not found."}), 404

            reviewer = (session.get("mdb_user") or request.headers.get("X-User-Email") or "admin@gmail.com").strip().lower()

            cur.execute(
                """
                INSERT INTO performance_reviews
                    (employee_id, employee_email, employee_name, dept, review_period, rating, strengths, improvements, reviewer_email)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                """,
                (
                    emp["id"],
                    emp["username"].lower(),
                    emp["name"],
                    emp["dept"],
                    review_period,
                    round(rating, 1),
                    strengths,
                    improvements,
                    reviewer,
                ),
            )
            review_id = cur.lastrowid
    finally:
        conn.close()

    return jsonify({"success": True, "id": review_id, "message": "Performance review saved."}), 201


@app.route("/api/audit-logs", methods=["GET"])
def get_audit_logs():
    email = (request.args.get("email") or "").strip().lower()
    event_type = (request.args.get("event_type") or "").strip().upper()

    sql = """
        SELECT id, user_email, user_role, event_type, ip_address, details, created_at
        FROM auth_audit_logs
        WHERE 1=1
    """
    params = []

    if email:
        sql += " AND LOWER(user_email) = %s"
        params.append(email)
    if event_type in {"LOGIN", "LOGOUT"}:
        sql += " AND UPPER(event_type) = %s"
        params.append(event_type)

    sql += " ORDER BY id DESC LIMIT 200"

    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
            for r in rows:
                if r.get("created_at") is not None:
                    r["created_at"] = str(r["created_at"])
            return jsonify(rows)
    finally:
        conn.close()


if __name__ == "__main__":
    ensure_tables()
    app.run(host="0.0.0.0", port=5000, debug=True)