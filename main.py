# File: `ProjectEntry/main.py`
from flask import Flask, render_template, request, redirect, url_for, abort
import sqlite3
from typing import Optional
from auth import auth as auth_bp, login_manager, init_user_table
from flask_login import login_required
import os

DB_PATH = "time_tracking.db"

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS employee (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            hours_week INTEGER NOT NULL DEFAULT 0,
            project_id INTEGER,
            hours_approved INTEGER NOT NULL DEFAULT 0
        );
        """)
        cur.execute("""
        CREATE TABLE IF NOT EXISTS project (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            manager_id INTEGER,
            total_hours INTEGER NOT NULL DEFAULT 0,
            FOREIGN KEY (manager_id) REFERENCES employee(id) ON DELETE SET NULL
        );
        """)
        # If an older DB exists without the new column, try to add it safely.
        try:
            cur.execute("ALTER TABLE employee ADD COLUMN hours_approved INTEGER NOT NULL DEFAULT 0;")
        except sqlite3.OperationalError:
            # column already exists
            pass
        conn.commit()

def add_employee(name: str, hours_week: int = 0) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("INSERT INTO employee (name, hours_week, hours_approved) VALUES (?, ?, ?);", (name, hours_week, 0))
        return cur.lastrowid

def add_project(name: str, manager_id: int, total_hours: int = 0) -> int:
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("INSERT INTO project (name, manager_id, total_hours) VALUES (?, ?, ?);", (name, manager_id, total_hours))
        return cur.lastrowid

def log_hours_for_employee(employee_id: int, project_id: int, hours: int):
    with get_conn() as conn:
        cur = conn.cursor()
        # mark as unapproved when submitting new hours
        cur.execute("""
            UPDATE employee
            SET project_id = ?, hours_week = ?, hours_approved = 0
            WHERE id = ?;
        """, (project_id, hours, employee_id))
        conn.commit()

def approve_employee_hours(employee_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        # set approved hours to current logged hours
        cur.execute("UPDATE employee SET hours_approved = 1 WHERE id = ?;", (employee_id,))
        cur.execute("SELECT project_id FROM employee WHERE id = ?;", (employee_id,))
        row = cur.fetchone()
        project_id = row["project_id"]
        conn.commit()
    if project_id:
        update_project_summary(project_id)

def submit_employee_hours(employee_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        # set approved hours to current logged hours
        cur.execute("UPDATE employee SET hours_approved = 0 WHERE id = ?;", (employee_id,))
        cur.execute("SELECT project_id FROM employee WHERE id = ?;", (employee_id,))
        row = cur.fetchone()
        project_id = row["project_id"]
        conn.commit()
    if project_id:
        update_project_summary(project_id)

def update_project_summary(project_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COALESCE(SUM(hours_week), 0) AS total FROM employee WHERE project_id = ? AND hours_approved = 1;", (project_id,))
        total = cur.fetchone()["total"]
        cur.execute("UPDATE project SET total_hours = ? WHERE id = ?;", (total, project_id))
        conn.commit()

def get_project(project_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT p.*, e.name as manager_name from project p left join employee e on p.manager_id = e.id where p.id=?;", (project_id,))
        row = cur.fetchone()
        return dict(row) if row is not None else None

def list_projects():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT p.*, e.name AS manager_name FROM project p LEFT JOIN employee e ON p.manager_id = e.id;")
        return [dict(r) for r in cur.fetchall()]

def list_employees():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM employee;")
        return [dict(r) for r in cur.fetchall()]

def list_employees_for_project(project_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM employee WHERE project_id = ?;", (project_id,))
        return [dict(r) for r in cur.fetchall()]

def get_employee(employee_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM employee WHERE id = ?;", (employee_id,))
        row = cur.fetchone()
        return dict(row) if row is not None else None

app = Flask(__name__, template_folder="templates")
app.secret_key = os.environ.get("SECRET_KEY", "dev-secret")
login_manager.login_view = "auth.login"  # ensure login redirect target
login_manager.init_app(app)
app.register_blueprint(auth_bp)
# ensure the user table exists
init_user_table()

init_db()


@app.route('/time_approval')
@login_required
def time_approval():
    return render_template('time_approval.html')

@app.route('/')
@login_required
def index():
    return render_template('index.html')

@app.route('/projects')
@login_required
def projects():
    projects = list_projects()
    return render_template('projects.html', projects=projects)

@app.route('/projects/<int:project_id>')
@login_required
def project_detail(project_id: int):
    project = get_project(project_id)
    if project is None:
        abort(404)
    employees = list_employees_for_project(project_id)
    return render_template('project_detail.html', project=project, employees=employees)
@app.route("/submit_employee", methods=["get", "post"])
@login_required
def submit_hours_employee():
    if request.method == "GET":
        employees = list_employees()
        projects = list_projects()
        return render_template("submit_employee.html", employees=employees, projects=projects)
    form = request.form

    if 'pending' in form:
        try:
            employee_id = int(form['employee_id'])
        except(KeyError, ValueError):
            abort(400)
        submit_employee_hours(employee_id)
        emp=get_employee(employee_id)
        project_id = emp.get("project_id") if emp else None
        if project_id:
            return redirect(url_for("project_detail", project_id=project_id))
        return redirect(url_for("index"))
    try:
        employee_id = int(form["employee_id"])
        project_id = int(form["project_id"])
        hours = int(form["hours"])
    except (KeyError, ValueError):
        abort(400)
    log_hours_for_employee(employee_id, project_id, hours)
    update_project_summary(project_id)
    return redirect(url_for("project_detail", project_id=project_id))

@app.route('/submit', methods=["GET", "POST"])
@login_required
def submit_hours():
    if request.method == 'GET':
        employees = list_employees()
        print(employees)
        projects = list_projects()
        return render_template('submit.html', employees=employees, projects=projects)
    # POST
    form = request.form
    # Approve action if the submit button named "approve" was used
    if 'approve' in form:
        try:
            employee_id = int(form['employee_id'])
        except (KeyError, ValueError):
            abort(400)
        approve_employee_hours(employee_id)
        emp = get_employee(employee_id)
        project_id = emp.get('project_id') if emp else None
        if project_id:
            return redirect(url_for('project_detail', project_id=project_id))
        return redirect(url_for('index'))
    # Regular submission: update hours and mark unapproved
    try:
        employee_id = int(form['employee_id'])
        project_id = int(form['project_id'])
        hours = int(form['hours'])
    except (KeyError, ValueError):
        abort(400)
    log_hours_for_employee(employee_id, project_id, hours)
    update_project_summary(project_id)
    return redirect(url_for('project_detail', project_id=project_id))


def main():
    init_db()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) as c FROM employee;")
        if cur.fetchone()["c"] == 0:
            alice = add_employee("Alice")
            bob = add_employee("Bob", 0)
            carol = add_employee("Carol", 0)
            joe = add_employee("Joe", 0)
            john = add_employee("John", 0)
            add_project("Website Redesign", manager_id=alice)
    app.run(debug=True, port=5000)

main()