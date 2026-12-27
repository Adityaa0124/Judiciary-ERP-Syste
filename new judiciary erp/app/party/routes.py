from flask import Blueprint, render_template, redirect, url_for, session, flash
from app.db import execute_query

party_bp = Blueprint('party', __name__)


@party_bp.before_request
def require_party():
    if session.get('role') != 'Party':
        flash('Access denied. Parties only.', 'danger')
        return redirect(url_for('auth.login'))


@party_bp.route('/dashboard')
def dashboard():
    party = execute_query(
        "SELECT * FROM party WHERE party_id = %s",
        (session['reference_id'],), fetchone=True
    )
    if not party:
        flash('Party profile not found.', 'danger')
        return redirect(url_for('auth.login'))

    cases = execute_query(
        """SELECT c.case_id, c.case_number, c.description, c.case_type,
                  c.priority_level, c.status, p.party_type, j.name AS judge_name
           FROM case_party cp
           JOIN `case` c ON cp.case_id = c.case_id
           JOIN party p ON cp.party_id = p.party_id
           LEFT JOIN judge j ON c.judge_id = j.judge_id
           WHERE cp.party_id = %s
           ORDER BY c.filing_date DESC""",
        (party['party_id'],), fetchall=True
    ) or []

    hearings = execute_query(
        """SELECT h.hearing_date, h.hearing_time, h.hearing_status,
                  h.courtroom, c.case_id, c.case_number, c.description
           FROM hearing h
           JOIN `case` c ON h.case_id = c.case_id
           JOIN case_party cp ON cp.case_id = c.case_id
           WHERE cp.party_id = %s
           ORDER BY h.hearing_date ASC, h.hearing_time ASC""",
        (party['party_id'],), fetchall=True
    ) or []

    upcoming_alerts = execute_query(
        """SELECT h.hearing_date, h.hearing_time, h.courtroom, c.case_number
           FROM hearing h
           JOIN `case` c ON h.case_id = c.case_id
           JOIN case_party cp ON cp.case_id = c.case_id
           WHERE cp.party_id = %s
             AND h.hearing_status = 'Scheduled'
             AND h.hearing_date BETWEEN CURDATE() AND DATE_ADD(CURDATE(), INTERVAL 7 DAY)
           ORDER BY h.hearing_date ASC, h.hearing_time ASC""",
        (party['party_id'],), fetchall=True
    ) or []

    return render_template(
        'party/dashboard.html',
        party=party, cases=cases, hearings=hearings, upcoming_alerts=upcoming_alerts
    )
