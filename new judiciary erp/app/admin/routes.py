from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from werkzeug.security import generate_password_hash
from app.db import get_db_connection, execute_query
from app.utils import friendly_db_error, CASE_STATUSES

admin_bp = Blueprint('admin', __name__)


@admin_bp.before_request
def require_admin():
    if session.get('role') != 'Admin':
        flash('Access denied. Admins only.', 'danger')
        return redirect(url_for('auth.login'))


@admin_bp.route('/dashboard')
def dashboard():
    judges = execute_query("SELECT COUNT(*) AS cnt FROM judge", fetchone=True)['cnt']
    clerks = execute_query("SELECT COUNT(*) AS cnt FROM clerk", fetchone=True)['cnt']
    lawyers = execute_query("SELECT COUNT(*) AS cnt FROM lawyer", fetchone=True)['cnt']
    parties = execute_query("SELECT COUNT(*) AS cnt FROM party", fetchone=True)['cnt']
    cases = execute_query("SELECT COUNT(*) AS cnt FROM `case`", fetchone=True)['cnt']
    users = execute_query(
        "SELECT user_id, username, role, is_active FROM system_users ORDER BY user_id DESC",
        fetchall=True
    )

    return render_template(
        'admin/dashboard.html',
        judges=judges,
        clerks=clerks,
        lawyers=lawyers,
        parties=parties,
        cases=cases,
        users=users
    )


@admin_bp.route('/register_user', methods=['POST'])
def register_user():
    username = (request.form.get('username') or '').strip()
    password = request.form.get('password') or ''
    role = (request.form.get('role') or '').strip()
    full_name = (request.form.get('full_name') or '').strip()
    email = (request.form.get('email') or '').strip()
    phone = (request.form.get('phone') or '').strip()

    if role not in ('Judge', 'Clerk', 'Lawyer', 'Party'):
        flash('Please select a valid role.', 'danger')
        return redirect(url_for('admin.dashboard'))

    if not username or len(password) < 6 or not full_name or not email or not phone:
        flash('Name, email, phone, username, and a password (min 6 characters) are required.', 'danger')
        return redirect(url_for('admin.dashboard'))

    if role == 'Lawyer' and not (request.form.get('bar_number') or '').strip():
        flash('Bar Council number is required for Lawyers.', 'danger')
        return redirect(url_for('admin.dashboard'))

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        conn.start_transaction()

        if role == 'Judge':
            designation = request.form.get('designation') or 'District Judge'
            court_name = (request.form.get('court_name') or '').strip() or 'Delhi District Court'
            cursor.execute(
                "INSERT INTO judge (name, email, phone, designation, court_name) "
                "VALUES (%s, %s, %s, %s, %s)",
                (full_name, email, phone, designation, court_name)
            )
        elif role == 'Clerk':
            department = request.form.get('department') or 'Civil'
            cursor.execute(
                "INSERT INTO clerk (name, department, phone) VALUES (%s, %s, %s)",
                (full_name, department, phone)
            )
        elif role == 'Lawyer':
            bar_number = (request.form.get('bar_number') or '').strip()
            specialization = request.form.get('specialization') or 'Civil Law'
            cursor.execute(
                "INSERT INTO lawyer (name, bar_registration_number, email, phone, specialization) "
                "VALUES (%s, %s, %s, %s, %s)",
                (full_name, bar_number, email, phone, specialization)
            )
        elif role == 'Party':
            address = (request.form.get('address') or '').strip() or 'Not Provided'
            party_type = request.form.get('party_type') or 'Plaintiff'
            cursor.execute(
                "INSERT INTO party (name, email, phone, address, party_type) "
                "VALUES (%s, %s, %s, %s, %s)",
                (full_name, email or None, phone or None, address, party_type)
            )

        reference_id = cursor.lastrowid
        hashed_pw = generate_password_hash(password)

        cursor.execute(
            "INSERT INTO system_users (username, password, role, reference_id, is_active) "
            "VALUES (%s, %s, %s, %s, 1)",
            (username, hashed_pw, role, reference_id)
        )

        conn.commit()
        flash(f'{role} "{full_name}" registered successfully!', 'success')
    except Exception as e:
        conn.rollback()
        flash(friendly_db_error(e), 'danger')
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('admin.dashboard'))


@admin_bp.route('/toggle_user/<int:user_id>', methods=['POST'])
def toggle_user(user_id):
    if user_id == session.get('user_id'):
        flash('You cannot deactivate your own Admin account.', 'warning')
        return redirect(url_for('admin.dashboard'))

    try:
        execute_query(
            "UPDATE system_users SET is_active = NOT is_active WHERE user_id = %s",
            (user_id,), commit=True
        )
        flash('User account status updated.', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('admin.dashboard'))


@admin_bp.route('/reset_password/<int:user_id>', methods=['POST'])
def reset_password(user_id):
    new_pw = request.form.get('new_password') or ''
    if len(new_pw) < 6:
        flash('Reset password must be at least 6 characters.', 'danger')
        return redirect(url_for('admin.dashboard'))

    try:
        execute_query(
            "UPDATE system_users SET password = %s WHERE user_id = %s",
            (generate_password_hash(new_pw), user_id), commit=True
        )
        flash('Password reset successfully.', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('admin.dashboard'))


@admin_bp.route('/audit_log')
def audit_log():
    q = (request.args.get('q') or '').strip()
    status_filter = (request.args.get('status') or '').strip()

    where = []
    params = []
    if q:
        where.append("(c.case_number LIKE %s OR h.remarks LIKE %s)")
        params.extend([f'%{q}%', f'%{q}%'])
    if status_filter:
        where.append("h.status = %s")
        params.append(status_filter)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    logs = execute_query(
        f"""SELECT h.history_id, h.update_date, h.status, h.remarks,
                   c.case_id, c.case_number, c.case_type
            FROM case_status_history h
            JOIN `case` c ON h.case_id = c.case_id
            {where_sql}
            ORDER BY h.history_id DESC
            LIMIT 200""",
        tuple(params), fetchall=True
    ) or []

    return render_template(
        'admin/audit_log.html',
        logs=logs,
        statuses=CASE_STATUSES,
        q=q,
        status_filter=status_filter
    )
