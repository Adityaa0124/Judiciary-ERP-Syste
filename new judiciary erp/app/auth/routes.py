import time
from collections import defaultdict
from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from werkzeug.security import check_password_hash, generate_password_hash
from app.db import get_db_connection, execute_query
from app.utils import login_required, friendly_db_error

auth_bp = Blueprint('auth', __name__)

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_SECONDS = 300  # 5 minutes
_failed_logins = defaultdict(list)


def _prune_and_check_lockout(key):
    now = time.time()
    recent = [ts for ts in _failed_logins[key] if now - ts < LOCKOUT_SECONDS]
    _failed_logins[key] = recent
    return len(recent) >= MAX_FAILED_ATTEMPTS


def _record_failed_login(key):
    _failed_logins[key].append(time.time())


def _clear_failed_logins(key):
    _failed_logins.pop(key, None)


def _verify_password(stored_password, supplied_password):
    """Verify Werkzeug-hashed password (also accepts legacy plaintext during transition)."""
    if stored_password.startswith('scrypt:') or stored_password.startswith('pbkdf2:'):
        return check_password_hash(stored_password, supplied_password)
    return stored_password == supplied_password


@auth_bp.route('/')
def index():
    return redirect(url_for('auth.login'))


@auth_bp.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        username = (request.form.get('username') or '').strip()
        password = request.form.get('password') or ''

        if not username or not password:
            flash('Please enter both username and password.', 'warning')
            return render_template('auth/login.html')

        limit_key = (request.remote_addr or 'local', username.lower())
        if _prune_and_check_lockout(limit_key):
            flash('Too many failed login attempts. Please wait 5 minutes and try again.', 'danger')
            return render_template('auth/login.html'), 429

        user = execute_query(
            "SELECT user_id, username, password, role, reference_id, is_active "
            "FROM system_users WHERE username = %s",
            (username,),
            fetchone=True
        )

        if user and not user.get('is_active', 1):
            flash('Your account has been deactivated. Contact the administrator.', 'danger')
            return render_template('auth/login.html')

        if user and _verify_password(user['password'], password):
            _clear_failed_logins(limit_key)
            session.clear()
            session.permanent = True
            session['user_id'] = user['user_id']
            session['username'] = user['username']
            session['role'] = user['role']
            session['reference_id'] = user['reference_id']

            role_redirect = {
                'Admin': 'admin.dashboard',
                'Clerk': 'clerk.dashboard',
                'Judge': 'judge.dashboard',
                'Lawyer': 'lawyer.dashboard',
                'Party': 'party.dashboard',
            }
            return redirect(url_for(role_redirect.get(user['role'], 'auth.login')))

        _record_failed_login(limit_key)
        flash('Invalid username or password.', 'danger')

    return render_template('auth/login.html')


@auth_bp.route('/register', methods=['GET', 'POST'])
def register():
    """Public self-registration for Parties/Clients only (staff accounts are Admin-created)."""
    if request.method == 'POST':
        full_name = (request.form.get('full_name') or '').strip()
        username = (request.form.get('username') or '').strip()
        password = request.form.get('password') or ''
        confirm_pw = request.form.get('confirm_password') or ''
        email = (request.form.get('email') or '').strip()
        phone = (request.form.get('phone') or '').strip()
        address = (request.form.get('address') or '').strip()
        party_type = request.form.get('party_type') or 'Plaintiff'

        if not all([full_name, username, email, phone, address]):
            flash('All fields are required to create a client account.', 'danger')
            return render_template('auth/register.html')
        if len(password) < 6:
            flash('Password must be at least 6 characters.', 'danger')
            return render_template('auth/register.html')
        if password != confirm_pw:
            flash('Passwords do not match.', 'danger')
            return render_template('auth/register.html')

        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            conn.start_transaction()
            cursor.execute(
                "INSERT INTO party (name, email, phone, address, party_type) VALUES (%s, %s, %s, %s, %s)",
                (full_name, email, phone, address, party_type)
            )
            party_id = cursor.lastrowid
            cursor.execute(
                "INSERT INTO system_users (username, password, role, reference_id, is_active) "
                "VALUES (%s, %s, 'Party', %s, 1)",
                (username, generate_password_hash(password), party_id)
            )
            conn.commit()
            flash('Account created successfully! Please sign in.', 'success')
            return redirect(url_for('auth.login'))
        except Exception as e:
            conn.rollback()
            flash(friendly_db_error(e), 'danger')
        finally:
            cursor.close()
            conn.close()

    return render_template('auth/register.html')


@auth_bp.route('/change_password', methods=['GET', 'POST'])
@login_required
def change_password():
    if request.method == 'POST':
        current_pw = request.form.get('current_password') or ''
        new_pw = request.form.get('new_password') or ''
        confirm_pw = request.form.get('confirm_password') or ''

        if len(new_pw) < 6:
            flash('New password must be at least 6 characters.', 'danger')
            return render_template('auth/change_password.html')
        if new_pw != confirm_pw:
            flash('New password and confirmation do not match.', 'danger')
            return render_template('auth/change_password.html')

        user = execute_query(
            "SELECT password FROM system_users WHERE user_id = %s",
            (session['user_id'],),
            fetchone=True
        )
        if not user or not _verify_password(user['password'], current_pw):
            flash('Current password is incorrect.', 'danger')
            return render_template('auth/change_password.html')

        try:
            execute_query(
                "UPDATE system_users SET password = %s WHERE user_id = %s",
                (generate_password_hash(new_pw), session['user_id']),
                commit=True
            )
            flash('Password updated successfully!', 'success')
            return redirect(url_for(f"{session['role'].lower()}.dashboard"))
        except Exception as e:
            flash(friendly_db_error(e), 'danger')

    return render_template('auth/change_password.html')


@auth_bp.route('/logout')
def logout():
    session.clear()
    flash('You have been logged out.', 'info')
    return redirect(url_for('auth.login'))
