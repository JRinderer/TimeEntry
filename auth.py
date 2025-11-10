# File: `auth.py`
from flask import Blueprint, render_template, request, redirect, url_for, flash
from flask_login import LoginManager, login_user, logout_user, login_required, UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
import sqlite3

DB_PATH = "time_tracking.db"

def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn

def init_user_table():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("""
        CREATE TABLE IF NOT EXISTS user (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL
        );
        """)
        conn.commit()

def add_user(username: str, password: str) -> int:
    pw_hash = generate_password_hash(password)
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("INSERT INTO user (username, password_hash) VALUES (?, ?);", (username, pw_hash))
        return cur.lastrowid

def find_user_by_id(user_id: int):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM user WHERE id = ?;", (user_id,))
        row = cur.fetchone()
        return dict(row) if row else None

def find_user_by_username(username: str):
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM user WHERE username = ?;", (username,))
        row = cur.fetchone()
        return dict(row) if row else None

class User(UserMixin):
    def __init__(self, id, username):
        self.id = id
        self.username = username

login_manager = LoginManager()
login_manager.login_view = "auth.login"  # blueprint name + view

@login_manager.user_loader
def load_user(user_id):
    row = find_user_by_id(int(user_id))
    return User(row["id"], row["username"]) if row else None

auth = Blueprint('auth', __name__, template_folder='templates')

@auth.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'GET':
        return render_template('login.html')
    username = request.form.get('username')
    password = request.form.get('password')
    if not username or not password:
        flash('Missing credentials')
        return redirect(url_for('auth.login'))
    row = find_user_by_username(username)
    if not row or not check_password_hash(row['password_hash'], password):
        flash('Invalid username or password')
        return redirect(url_for('auth.login'))
    user = User(row['id'], row['username'])
    login_user(user)
    next_url = request.args.get('next') or url_for('index')
    return redirect(next_url)

@auth.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('index'))

@auth.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'GET':
        return render_template('register.html')
    username = request.form.get('username')
    password = request.form.get('password')
    if not username or not password:
        flash('Missing fields')
        return redirect(url_for('auth.register'))
    if find_user_by_username(username):
        flash('User exists')
        return redirect(url_for('auth.register'))
    add_user(username, password)
    flash('Registered, please login')
    return redirect(url_for('auth.login'))
