from flask import Blueprint, render_template, redirect, url_for, session, flash
from app.db import execute_query

lawyer_bp = Blueprint('lawyer', __name__)


@lawyer_bp.before_request
def require_lawyer():
    if session.get('role') != 'Lawyer':
        flash('Access denied. Lawyers only.', 'danger')
        return redirect(url_for('auth.login'))


@lawyer_bp.route('/dashboard')
def dashboard():
    lawyer = execute_query(
        "SELECT * FROM lawyer WHERE lawyer_id = %s",
        (session['reference_id'],), fetchone=True
    )
    if not lawyer:
        flash('Lawyer profile not found.', 'danger')
        return redirect(url_for('auth.login'))

    cases = execute_query(
        """SELECT c.case_id, c.case_number, c.description, c.case_type,
                  c.priority_level, c.status, l.specialization, j.name AS judge_name
           FROM case_lawyer cl
           JOIN `case` c ON cl.case_id = c.case_id
           JOIN lawyer l ON cl.lawyer_id = l.lawyer_id
           LEFT JOIN judge j ON c.judge_id = j.judge_id
           WHERE cl.lawyer_id = %s
           ORDER BY c.filing_date DESC""",
        (lawyer['lawyer_id'],), fetchall=True
    ) or []

    hearings = execute_query(
        """SELECT h.hearing_date, h.hearing_time, h.hearing_status,
                  h.courtroom, c.case_id, c.case_number, c.description
           FROM hearing h
           JOIN `case` c ON h.case_id = c.case_id
           JOIN case_lawyer cl ON cl.case_id = c.case_id
           WHERE cl.lawyer_id = %s
           ORDER BY h.hearing_date ASC, h.hearing_time ASC""",
        (lawyer['lawyer_id'],), fetchall=True
    ) or []

    upcoming_alerts = execute_query(
        """SELECT h.hearing_date, h.hearing_time, h.courtroom, c.case_number
           FROM hearing h
           JOIN `case` c ON h.case_id = c.case_id
           JOIN case_lawyer cl ON cl.case_id = c.case_id
           WHERE cl.lawyer_id = %s
             AND h.hearing_status = 'Scheduled'
             AND h.hearing_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 7 DAY)
           ORDER BY h.hearing_date ASC, h.hearing_time ASC""",
        (lawyer['lawyer_id'],), fetchall=True
    ) or []

    return render_template(
        'lawyer/dashboard.html',
        lawyer=lawyer, cases=cases, hearings=hearings, upcoming_alerts=upcoming_alerts
    )
