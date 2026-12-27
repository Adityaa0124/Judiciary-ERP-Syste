from flask import Blueprint, render_template, request, redirect, url_for, session, flash
from app.db import get_db_connection, execute_query
from app.utils import friendly_db_error, CASE_STATUSES, HEARING_STATUSES

judge_bp = Blueprint('judge', __name__)


@judge_bp.before_request
def require_judge():
    if session.get('role') != 'Judge':
        flash('Access denied. Judges only.', 'danger')
        return redirect(url_for('auth.login'))


@judge_bp.route('/dashboard')
def dashboard():
    judge = execute_query(
        "SELECT * FROM judge WHERE judge_id = %s",
        (session['reference_id'],), fetchone=True
    )
    if not judge:
        flash('Judge profile not found.', 'danger')
        return redirect(url_for('auth.login'))

    q = (request.args.get('q') or '').strip()
    status_filter = (request.args.get('status') or '').strip()

    where = ["judge_id = %s"]
    params = [judge['judge_id']]
    if q:
        where.append("(case_number LIKE %s OR description LIKE %s)")
        params.extend([f'%{q}%', f'%{q}%'])
    if status_filter:
        where.append("status = %s")
        params.append(status_filter)

    cases = execute_query(
        f"""SELECT case_id, case_number, description, case_type, priority_level, status, filing_date
            FROM `case`
            WHERE {' AND '.join(where)}
            ORDER BY filing_date DESC""",
        tuple(params), fetchall=True
    ) or []

    hearings = execute_query(
        """SELECT h.hearing_id, h.hearing_date, h.hearing_time, h.hearing_status,
                  h.courtroom, c.case_id, c.case_number, c.description
           FROM hearing h
           JOIN `case` c ON h.case_id = c.case_id
           WHERE c.judge_id = %s
           ORDER BY h.hearing_date ASC, h.hearing_time ASC""",
        (judge['judge_id'],), fetchall=True
    ) or []

    upcoming_alerts = execute_query(
        """SELECT h.hearing_date, h.hearing_time, h.courtroom, c.case_number
           FROM hearing h
           JOIN `case` c ON h.case_id = c.case_id
           WHERE c.judge_id = %s
             AND h.hearing_status = 'Scheduled'
             AND h.hearing_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 7 DAY)
           ORDER BY h.hearing_date ASC, h.hearing_time ASC""",
        (judge['judge_id'],), fetchall=True
    ) or []

    return render_template(
        'judge/dashboard.html',
        judge=judge,
        cases=cases,
        hearings=hearings,
        upcoming_alerts=upcoming_alerts,
        case_statuses=CASE_STATUSES,
        hearing_statuses=HEARING_STATUSES,
        q=q,
        status_filter=status_filter
    )


@judge_bp.route('/update_case_status', methods=['POST'])
def update_case_status():
    case_id = request.form.get('case_id', type=int)
    new_status = request.form.get('status')

    if not case_id or new_status not in CASE_STATUSES:
        flash('Invalid case or status.', 'danger')
        return redirect(url_for('judge.dashboard'))

    try:
        execute_query(
            "UPDATE `case` SET status = %s WHERE case_id = %s AND judge_id = %s",
            (new_status, case_id, session['reference_id']),
            commit=True
        )
        flash(f'Case status updated to "{new_status}".', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('judge.dashboard'))


@judge_bp.route('/update_hearing_status', methods=['POST'])
def update_hearing_status():
    hearing_id = request.form.get('hearing_id', type=int)
    new_status = request.form.get('status')

    if not hearing_id or new_status not in HEARING_STATUSES:
        flash('Invalid hearing or status.', 'danger')
        return redirect(url_for('judge.dashboard'))

    try:
        execute_query(
            """UPDATE hearing h
               JOIN `case` c ON h.case_id = c.case_id
               SET h.hearing_status = %s
               WHERE h.hearing_id = %s AND c.judge_id = %s""",
            (new_status, hearing_id, session['reference_id']),
            commit=True
        )
        flash(f'Hearing status updated to "{new_status}".', 'success')
    except Exception as e:
        flash(friendly_db_error(e), 'danger')

    return redirect(url_for('judge.dashboard'))


@judge_bp.route('/add_judgment', methods=['POST'])
def add_judgment():
    case_id = request.form.get('case_id', type=int)
    outcome = (request.form.get('outcome') or '').strip()
    summary = (request.form.get('summary') or '').strip()
    verdict_date = (request.form.get('verdict_date') or '').strip()
    judge_id = session.get('reference_id')

    if not case_id or outcome not in ('Closed', 'Dismissed', 'Settled', 'Under Review') or not summary or not verdict_date:
        flash('Valid outcome, date, and order summary are required.', 'danger')
        return redirect(url_for('judge.dashboard') if not case_id else url_for('cases.view_case', case_id=case_id))

    conn = get_db_connection()
    cursor = conn.cursor()
    try:
        conn.start_transaction()
        cursor.execute(
            "SELECT 1 FROM `case` WHERE case_id = %s AND judge_id = %s",
            (case_id, judge_id)
        )
        if not cursor.fetchone():
            conn.rollback()
            flash('You are not assigned to that case.', 'danger')
            return redirect(url_for('judge.dashboard'))

        cursor.execute(
            """INSERT INTO judgments (case_id, judge_id, outcome, summary, verdict_date)
               VALUES (%s, %s, %s, %s, %s)""",
            (case_id, judge_id, outcome, summary, verdict_date)
        )
        cursor.execute(
            "UPDATE `case` SET status = %s WHERE case_id = %s AND judge_id = %s",
            (outcome, case_id, judge_id)
        )
        conn.commit()
        flash(f'Order/Judgment recorded and case marked "{outcome}".', 'success')
    except Exception as e:
        conn.rollback()
        flash(friendly_db_error(e), 'danger')
    finally:
        cursor.close()
        conn.close()

    return redirect(url_for('cases.view_case', case_id=case_id))
