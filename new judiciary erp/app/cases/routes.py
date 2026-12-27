"""Shared authorized case view and document download routes."""
import os
from flask import Blueprint, render_template, session, flash, redirect, url_for, send_from_directory, current_app
from app.db import execute_query
from app.utils import login_required, upload_dir

cases_bp = Blueprint('cases', __name__)


def _can_access_case(case_id):
    role = session.get('role')
    ref_id = session.get('reference_id')

    if role in ('Admin', 'Clerk'):
        return True
    if role == 'Judge':
        row = execute_query(
            "SELECT 1 FROM `case` WHERE case_id = %s AND judge_id = %s",
            (case_id, ref_id), fetchone=True
        )
        return bool(row)
    if role == 'Lawyer':
        row = execute_query(
            "SELECT 1 FROM case_lawyer WHERE case_id = %s AND lawyer_id = %s",
            (case_id, ref_id), fetchone=True
        )
        return bool(row)
    if role == 'Party':
        row = execute_query(
            "SELECT 1 FROM case_party WHERE case_id = %s AND party_id = %s",
            (case_id, ref_id), fetchone=True
        )
        return bool(row)
    return False


@cases_bp.route('/cases/<int:case_id>')
@login_required
def view_case(case_id):
    if session.get('role') == 'Clerk':
        return redirect(url_for('clerk.case_details', case_id=case_id))

    if not _can_access_case(case_id):
        flash('You do not have permission to view that case.', 'danger')
        role = session.get('role', '').lower()
        return redirect(url_for(f'{role}.dashboard') if role in ('admin', 'judge', 'lawyer', 'party') else url_for('auth.login'))

    case = execute_query(
        """SELECT c.*, j.name AS judge_name
           FROM `case` c
           LEFT JOIN judge j ON c.judge_id = j.judge_id
           WHERE c.case_id = %s""",
        (case_id,), fetchone=True
    )
    if not case:
        flash('Case not found.', 'danger')
        return redirect(url_for('auth.login'))

    hearings = execute_query(
        "SELECT hearing_date, hearing_time, courtroom, hearing_status "
        "FROM hearing WHERE case_id = %s ORDER BY hearing_date DESC",
        (case_id,), fetchall=True
    ) or []
    parties = execute_query(
        """SELECT p.name, p.email, p.party_type
           FROM case_party cp JOIN party p ON cp.party_id = p.party_id
           WHERE cp.case_id = %s""",
        (case_id,), fetchall=True
    ) or []
    lawyers = execute_query(
        """SELECT l.name, l.bar_registration_number, l.specialization
           FROM case_lawyer cl JOIN lawyer l ON cl.lawyer_id = l.lawyer_id
           WHERE cl.case_id = %s""",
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
        "SELECT description, amount, status, receipt_number, payment_date "
        "FROM payments WHERE case_id = %s ORDER BY payment_id DESC",
        (case_id,), fetchall=True
    ) or []
    status_history = execute_query(
        "SELECT status, update_date, remarks FROM case_status_history "
        "WHERE case_id = %s ORDER BY history_id DESC",
        (case_id,), fetchall=True
    ) or []

    return render_template(
        'cases/view.html',
        case=case, hearings=hearings, parties=parties, lawyers=lawyers,
        documents=documents, judgments=judgments, payments=payments,
        status_history=status_history
    )


@cases_bp.route('/documents/<int:doc_id>/download')
@login_required
def download_document(doc_id):
    doc = execute_query(
        "SELECT case_id, original_filename, stored_filename FROM documents WHERE document_id = %s",
        (doc_id,), fetchone=True
    )
    if not doc:
        flash('Document not found.', 'danger')
        return redirect(url_for('auth.login'))

    if not _can_access_case(doc['case_id']):
        flash('Access denied for this document.', 'danger')
        return redirect(url_for('auth.login'))

    folder = upload_dir(current_app)
    if not os.path.exists(os.path.join(folder, doc['stored_filename'])):
        flash('File is missing from server storage.', 'danger')
        return redirect(url_for('cases.view_case', case_id=doc['case_id']))

    return send_from_directory(
        folder, doc['stored_filename'], as_attachment=True, download_name=doc['original_filename']
    )
