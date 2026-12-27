import os
import time
import uuid
import math
from datetime import date, timedelta
from flask import Blueprint, render_template, request, redirect, url_for, session, flash, current_app
from werkzeug.utils import secure_filename
from app.db import get_db_connection, execute_query
from app.utils import (
    friendly_db_error, allowed_file, upload_dir, get_pagination_params,
    CASE_TYPES, CASE_STATUSES, PRIORITY_LEVELS, HEARING_STATUSES, COURTROOMS
)

clerk_bp = Blueprint('clerk', __name__)


@clerk_bp.before_request
def require_clerk():
    if session.get('role') != 'Clerk':
        flash('Access denied. Clerks only.', 'danger')
        return redirect(url_for('auth.login'))


@clerk_bp.route('/dashboard')
def dashboard():
    q = (request.args.get('q') or '').strip()
    status_filter = (request.args.get('status') or '').strip()
    type_filter = (request.args.get('case_type') or '').strip()
    priority_filter = (request.args.get('priority') or '').strip()
    page, per_page, offset = get_pagination_params(per_page=10)

    where = []
    params = []
    if q:
        where.append("(c.case_number LIKE %s OR c.description LIKE %s)")
        params.extend([f'%{q}%', f'%{q}%'])
    if status_filter:
        where.append("c.status = %s")
        params.append(status_filter)
    if type_filter:
        where.append("c.case_type = %s")
        params.append(type_filter)
    if priority_filter:
        where.append("c.priority_level = %s")
        params.append(priority_filter)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    total_cases = execute_query(
        f"SELECT COUNT(*) AS cnt FROM `case` c {where_sql}",
        tuple(params), fetchone=True
    )['cnt']
    total_pages = max(1, math.ceil(total_cases / per_page))

    cases = execute_query(
        f"""SELECT c.case_id, c.case_number, c.case_type, c.description,
                   c.priority_level, c.status, c.filing_date, j.name AS judge_name
            FROM `case` c
            LEFT JOIN judge j ON c.judge_id = j.judge_id
            {where_sql}
            ORDER BY c.filing_date DESC, c.case_id DESC
            LIMIT %s OFFSET %s""",
        tuple(params) + (per_page, offset), fetchall=True
    ) or []

    all_judges = execute_query("SELECT judge_id, name FROM judge ORDER BY name", fetchall=True) or []
    all_parties = execute_query("SELECT party_id, name FROM party ORDER BY name", fetchall=True) or []
    all_lawyers = execute_query("SELECT lawyer_id, name FROM lawyer ORDER BY name", fetchall=True) or []
    kpis = execute_query(
        """SELECT COUNT(*) AS total,
                  SUM(status = 'Pending') AS pending_cnt,
                  SUM(priority_level IN ('High', 'Urgent')) AS urgent_cnt
           FROM `case`""",
        fetchone=True
    ) or {'total': 0, 'pending_cnt': 0, 'urgent_cnt': 0}
    today_hearings = execute_query(
        "SELECT COUNT(*) AS cnt FROM hearing WHERE hearing_date = CURDATE()",
        fetchone=True
    ) or {'cnt': 0}

    return render_template(
        'clerk/dashboard.html',
        cases=cases,
        all_judges=all_judges,
        all_parties=all_parties,
        all_lawyers=all_lawyers,
        kpis=kpis,
        today_hearings=today_hearings['cnt'],
        case_types=CASE_TYPES,
        case_statuses=CASE_STATUSES,
        priority_levels=PRIORITY_LEVELS,
        q=q,
        status_filter=status_filter,
        type_filter=type_filter,
        priority_filter=priority_filter,
        page=page,
        total_pages=total_pages,
        total_cases=total_cases
    )


@clerk_bp.route('/register_case', methods=['POST'])
def register_case():
    """Register a case, link party, and link lawyer in ONE ACID transaction with deadlock retry."""
    case_number = (request.form.get('case_number') or '').strip()
    case_type = (request.form.get('case_type') or '').strip()
    description = (request.form.get('description') or '').strip()
    filing_date = (request.form.get('filing_date') or '').strip()
    priority_level = (request.form.get('priority_level') or 'Medium').strip()
    judge_id = request.form.get('judge_id')
    party_id = request.form.get('party_id')
    lawyer_id = request.form.get('lawyer_id')
    clerk_username = session.get('username')

    if not all([case_number, case_type, description, filing_date, judge_id]):
        flash('Case number, type, filing date, description, and judge are required.', 'danger')
        return redirect(url_for('clerk.dashboard'))

    max_retries = 3
    retry_count = 0

    while retry_count < max_retries:
        conn = get_db_connection()
        cursor = conn.cursor()
        try:
            # 1) Strongest isolation level + explicit ACID transaction
            cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
            cursor.execute("START TRANSACTION")

            # 2) Verify logged-in clerk in clerk via system_users
            cursor.execute(
                """SELECT c.clerk_id FROM clerk c
                   JOIN system_users u ON c.clerk_id = u.reference_id
                   WHERE u.username = %s AND u.role = 'Clerk'""",
                (clerk_username,)
            )
            clerk_row = cursor.fetchone()
            if not clerk_row:
                conn.rollback()
                flash('Clerk profile not found. Please log in again.', 'danger')
                return redirect(url_for('auth.login'))
            actual_clerk_id = clerk_row[0]

            # 3) Insert main case record
            cursor.execute(
                """INSERT INTO `case`
                       (case_number, case_type, status, filing_date, description, priority_level, judge_id, clerk_id)
                   VALUES (%s, %s, 'Pending', %s, %s, %s, %s, %s)""",
                (case_number, case_type, filing_date, description, priority_level, judge_id, actual_clerk_id)
            )
            new_case_id = cursor.lastrowid

            # 4) Optionally link party (M:N)
            if party_id:
                cursor.execute(
                    "INSERT INTO case_party (case_id, party_id) VALUES (%s, %s)",
                    (new_case_id, party_id)
                )

            # 5) Optionally link lawyer (M:N)
            if lawyer_id:
                cursor.execute(
                    "INSERT INTO case_lawyer (case_id, lawyer_id) VALUES (%s, %s)",
                    (new_case_id, lawyer_id)
                )

            # 6) Commit all steps atomically
            conn.commit()
            flash('ACID Transaction Success: Case registered perfectly!', 'success')
            break

        except Exception as e:
            if conn.is_connected():
                conn.rollback()

            error_str = str(e)
            if '1213' in error_str or 'Deadlock' in error_str:
                retry_count += 1
                if retry_count < max_retries:
                    wait_time = 0.1 * (2 ** (retry_count - 1))
                    flash(f'Deadlock detected. Retrying (Attempt {retry_count}/{max_retries})...', 'warning')
                    time.sleep(wait_time)
                else:
                    flash(f'Transaction Failed after {max_retries} retries due to deadlock. Error: {e}', 'danger')
                    break
            else:
                flash(f'Transaction Failed! Rolling back database. {friendly_db_error(e)}', 'danger')
                break
        finally:
            cursor.close()
            if conn.is_connected():
                conn.close()

    return redirect(url_for('clerk.dashboard'))


@clerk_bp.route('/case/<int:case_id>')
def case_details(case_id):
    case = execute_query(
        """SELECT c.*, j.name AS judge_name
           FROM `case` c
           LEFT JOIN judge j ON c.judge_id = j.judge_id
           WHERE c.case_id = %s""",
        (case_id,), fetchone=True
    )
    if not case:
        flash('Case not found.', 'danger')
        return redirect(url_for('clerk.dashboard'))

    hearings = execute_query(
        "SELECT hearing_id, hearing_date, hearing_time, courtroom, hearing_status "
        "FROM hearing WHERE case_id = %s ORDER BY hearing_date DESC, hearing_time DESC",
        (case_id,), fetchall=True
    ) or []
    parties = execute_query(
        """SELECT p.party_id, p.name, p.email, p.party_type
           FROM case_party cp
           JOIN party p ON cp.party_id = p.party_id
           WHERE cp.case_id = %s""",
        (case_id,), fetchall=True
    ) or []
    lawyers = execute_query(
        """SELECT l.lawyer_id, l.name, l.bar_registration_number, l.specialization
           FROM case_lawyer cl
           JOIN lawyer l ON cl.lawyer_id = l.lawyer_id
           WHERE cl.case_id = %s""",
        (case_id,), fetchall=True
    ) or []
    status_history = execute_query(
        """SELECT history_id, status, update_date, remarks
           FROM case_status_history
           WHERE case_id = %s
           ORDER BY history_id DESC""",
        (case_id,), fetchall=True
    ) or []
    documents = execute_query(
        "SELECT document_id, title, original_filename, uploaded_by, uploaded_at "
        "FROM documents WHERE case_id = %s ORDER BY uploaded_at DESC",
        (case_id,), fetchall=True
    ) or []
    judgments = execute_query(
        """SELECT jg.outcome, jg.summary, jg.verdict_date, j.name AS judge_name
           FROM judgments jg JOIN judge j ON jg.judge_id = j.judge_id
           WHERE jg.case_id = %s ORDER BY jg.verdict_date DESC, jg.judgment_id DESC""",
        (case_id,), fetchall=True
    ) or []
    payments = execute_query(
        "SELECT payment_id, description, amount, status, receipt_number, payment_date "
        "FROM payments WHERE case_id = %s ORDER BY payment_id DESC",
        (case_id,), fetchall=True
    ) or []
    all_judges = execute_query("SELECT judge_id, name FROM judge ORDER BY name", fetchall=True) or []
    all_parties = execute_query("SELECT party_id, name FROM party ORDER BY name", fetchall=True) or []
    all_lawyers = execute_query("SELECT lawyer_id, name FROM lawyer ORDER BY name", fetchall=True) or []

    return render_template(
        'clerk/case_details.html',
        case=case,
        hearings=hearings,
        parties=parties,
        lawyers=lawyers,
        status_history=status_history,
        documents=documents,
        judgments=judgments,
        payments=payments,
        all_judges=all_judges,
        all_parties=all_parties,
        all_lawyers=all_lawyers,
        case_types=CASE_TYPES,
        priority_levels=PRIORITY_LEVELS,
        hearing_statuses=HEARING_STATUSES,
        courtrooms=COURTROOMS
    )


@clerk_bp.route('/case/<int:case_id>/edit', methods=['POST'])
def edit_case(case_id):
    case_type = (request.form.get('case_type') or '').strip()
    priority_level = (request.form.get('priority_level') or '').strip()
    description = (request.form.get('description') or '').strip()

    if not all([case_type, priority_level, description]):
        flash('Case type, priority, and description are required.', 'danger')
        return redirect(url_for('clerk.case_details', case_id=case_id))

    try:
        execute_query(
            "UPDATE `case` SET case_type = %s, priority_level = %s, description = %s WHERE case_id = %s",
            (case_type, priority_level, description, case_id),
            commit=True
        )
        flash('Case details updated.', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/schedule_hearing', methods=['POST'])
def schedule_hearing():
    case_id = request.form.get('case_id', type=int)
    hearing_date = request.form.get('hearing_date')
    hearing_time = request.form.get('hearing_time')
    courtroom = request.form.get('courtroom')

    if not case_id:
        flash('Invalid case selected.', 'danger')
        return redirect(url_for('clerk.dashboard'))

    try:
        execute_query(
            """INSERT INTO hearing (case_id, hearing_date, hearing_time, courtroom, hearing_status)
               VALUES (%s, %s, %s, %s, 'Scheduled')""",
            (case_id, hearing_date, hearing_time, courtroom),
            commit=True
        )
        flash('Hearing scheduled successfully!', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/update_hearing', methods=['POST'])
def update_hearing():
    case_id = request.form.get('case_id', type=int)
    hearing_id = request.form.get('hearing_id', type=int)
    hearing_date = request.form.get('hearing_date')
    hearing_time = request.form.get('hearing_time')
    courtroom = request.form.get('courtroom')
    hearing_status = request.form.get('hearing_status')

    if not case_id or not hearing_id:
        flash('Invalid hearing or case.', 'danger')
        return redirect(url_for('clerk.dashboard'))

    try:
        execute_query(
            """UPDATE hearing
               SET hearing_date = %s, hearing_time = %s, courtroom = %s, hearing_status = %s
               WHERE hearing_id = %s AND case_id = %s""",
            (hearing_date, hearing_time, courtroom, hearing_status, hearing_id, case_id),
            commit=True
        )
        flash('Hearing updated.', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/delete_hearing', methods=['POST'])
def delete_hearing():
    case_id = request.form.get('case_id', type=int)
    hearing_id = request.form.get('hearing_id', type=int)

    if not case_id or not hearing_id:
        flash('Invalid hearing or case.', 'danger')
        return redirect(url_for('clerk.dashboard'))

    try:
        execute_query(
            "DELETE FROM hearing WHERE hearing_id = %s AND case_id = %s",
            (hearing_id, case_id), commit=True
        )
        flash('Hearing removed.', 'info')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/assign_judge', methods=['POST'])
def assign_judge():
    case_id = request.form.get('case_id', type=int)
    judge_id = request.form.get('judge_id', type=int)

    if not case_id or not judge_id:
        flash('Please select a valid judge.', 'danger')
        return redirect(url_for('clerk.dashboard'))

    try:
        execute_query(
            "UPDATE `case` SET judge_id = %s WHERE case_id = %s",
            (judge_id, case_id), commit=True
        )
        flash('Judge assigned successfully!', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/link_party', methods=['POST'])
def link_party():
    case_id = request.form.get('case_id', type=int)
    party_id = request.form.get('party_id', type=int)

    if not case_id or not party_id:
        flash('Please select a valid party.', 'danger')
        return redirect(url_for('clerk.dashboard'))

    try:
        execute_query(
            "INSERT INTO case_party (case_id, party_id) VALUES (%s, %s)",
            (case_id, party_id), commit=True
        )
        flash('Party linked to case!', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/unlink_party', methods=['POST'])
def unlink_party():
    case_id = request.form.get('case_id', type=int)
    party_id = request.form.get('party_id', type=int)

    if not case_id or not party_id:
        return redirect(url_for('clerk.dashboard'))

    try:
        execute_query(
            "DELETE FROM case_party WHERE case_id = %s AND party_id = %s",
            (case_id, party_id), commit=True
        )
        flash('Party unlinked from case.', 'info')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/link_lawyer', methods=['POST'])
def link_lawyer():
    case_id = request.form.get('case_id', type=int)
    lawyer_id = request.form.get('lawyer_id', type=int)

    if not case_id or not lawyer_id:
        flash('Please select a valid lawyer.', 'danger')
        return redirect(url_for('clerk.dashboard'))

    try:
        execute_query(
            "INSERT INTO case_lawyer (case_id, lawyer_id) VALUES (%s, %s)",
            (case_id, lawyer_id), commit=True
        )
        flash('Lawyer linked to case!', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/unlink_lawyer', methods=['POST'])
def unlink_lawyer():
    case_id = request.form.get('case_id', type=int)
    lawyer_id = request.form.get('lawyer_id', type=int)

    if not case_id or not lawyer_id:
        return redirect(url_for('clerk.dashboard'))

    try:
        execute_query(
            "DELETE FROM case_lawyer WHERE case_id = %s AND lawyer_id = %s",
            (case_id, lawyer_id), commit=True
        )
        flash('Lawyer unlinked from case.', 'info')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/case/<int:case_id>/upload_document', methods=['POST'])
def upload_document(case_id):
    title = (request.form.get('title') or '').strip()
    file = request.files.get('file')

    if not title or not file or not file.filename:
        flash('Document title and file are required.', 'danger')
        return redirect(url_for('clerk.case_details', case_id=case_id))

    if not allowed_file(file.filename):
        flash('Unsupported file type. Allowed: pdf, doc, docx, txt, png, jpg, jpeg.', 'danger')
        return redirect(url_for('clerk.case_details', case_id=case_id))

    ext = file.filename.rsplit('.', 1)[1].lower()
    orig_name = secure_filename(file.filename)
    if '.' not in orig_name:
        orig_name = f"document.{ext}"
    stored_name = f"{uuid.uuid4().hex}.{ext}"
    folder = upload_dir(current_app)
    dest = os.path.join(folder, stored_name)

    try:
        file.save(dest)
        execute_query(
            """INSERT INTO documents (case_id, title, original_filename, stored_filename, uploaded_by)
               VALUES (%s, %s, %s, %s, %s)""",
            (case_id, title, orig_name, stored_name, session.get('username', 'clerk')),
            commit=True
        )
        flash('Document uploaded successfully!', 'success')
    except Exception as e:
        if os.path.exists(dest):
            os.remove(dest)
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/case/<int:case_id>/add_payment', methods=['POST'])
def add_payment(case_id):
    description = (request.form.get('description') or '').strip()
    raw_amount = (request.form.get('amount') or '').strip()
    status = request.form.get('status') or 'Pending'
    receipt_number = (request.form.get('receipt_number') or '').strip() or None
    payment_date = (request.form.get('payment_date') or '').strip() or None

    try:
        amount = round(float(raw_amount), 2)
        if amount < 0:
            raise ValueError
    except ValueError:
        flash('Please enter a valid non-negative fee amount.', 'danger')
        return redirect(url_for('clerk.case_details', case_id=case_id))

    if not description:
        flash('Fee description is required.', 'danger')
        return redirect(url_for('clerk.case_details', case_id=case_id))

    if status == 'Paid':
        payment_date = payment_date or date.today().isoformat()
        receipt_number = receipt_number or f"RCP-{date.today().strftime('%Y%m%d')}-{uuid.uuid4().hex[:6].upper()}"

    try:
        execute_query(
            """INSERT INTO payments (case_id, description, amount, status, receipt_number, payment_date)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (case_id, description, amount, status, receipt_number, payment_date),
            commit=True
        )
        flash('Fee/payment record added.', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/payment/<int:payment_id>/mark_paid', methods=['POST'])
def mark_payment_paid(payment_id):
    case_id = request.form.get('case_id', type=int)
    if not case_id:
        return redirect(url_for('clerk.dashboard'))
    receipt = f"RCP-{date.today().strftime('%Y%m%d')}-{payment_id}"

    try:
        execute_query(
            """UPDATE payments
               SET status = 'Paid',
                   payment_date = COALESCE(payment_date, CURDATE()),
                   receipt_number = COALESCE(receipt_number, %s)
               WHERE payment_id = %s AND case_id = %s""",
            (receipt, payment_id, case_id), commit=True
        )
        flash(f'Payment marked as Paid (Receipt: {receipt}).', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('clerk.case_details', case_id=case_id))


@clerk_bp.route('/cause_list')
def cause_list():
    selected_date = (request.args.get('date') or '').strip()
    courtroom = (request.args.get('courtroom') or '').strip()
    judge_id = (request.args.get('judge_id') or '').strip()

    where = []
    params = []
    if selected_date:
        where.append("h.hearing_date = %s")
        params.append(selected_date)
    if courtroom:
        where.append("h.courtroom = %s")
        params.append(courtroom)
    if judge_id:
        where.append("c.judge_id = %s")
        params.append(judge_id)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    hearings = execute_query(
        f"""SELECT h.hearing_date, h.hearing_time, h.courtroom, h.hearing_status,
                   c.case_id, c.case_number, c.case_type, c.description, j.name AS judge_name
            FROM hearing h
            JOIN `case` c ON h.case_id = c.case_id
            LEFT JOIN judge j ON c.judge_id = j.judge_id
            {where_sql}
            ORDER BY h.hearing_date ASC, h.hearing_time ASC, h.courtroom ASC""",
        tuple(params), fetchall=True
    ) or []

    all_judges = execute_query("SELECT judge_id, name FROM judge ORDER BY name", fetchall=True) or []
    today_str = date.today().isoformat()
    tomorrow_str = (date.today() + timedelta(days=1)).isoformat()
    return render_template(
        'clerk/cause_list.html',
        hearings=hearings,
        all_judges=all_judges,
        courtrooms=COURTROOMS,
        selected_date=selected_date,
        courtroom=courtroom,
        judge_id=judge_id,
        today_str=today_str,
        tomorrow_str=tomorrow_str
    )
