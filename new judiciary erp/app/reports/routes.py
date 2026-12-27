import csv
import io
from flask import Blueprint, render_template, redirect, url_for, session, flash, request, Response
from app.db import execute_query

reports_bp = Blueprint('reports', __name__)


@reports_bp.before_request
def require_login():
    if not session.get('user_id'):
        flash('Please log in to view analytics.', 'danger')
        return redirect(url_for('auth.login'))


@reports_bp.route('/analytics')
def analytics():
    start_date = (request.args.get('start') or '').strip()
    end_date = (request.args.get('end') or '').strip()

    where = []
    params = []
    if start_date:
        where.append("filing_date >= %s")
        params.append(start_date)
    if end_date:
        where.append("filing_date <= %s")
        params.append(end_date)

    where_sql = f"WHERE {' AND '.join(where)}" if where else ""
    join_filter = ""
    join_params = []
    if start_date:
        join_filter += " AND c.filing_date >= %s"
        join_params.append(start_date)
    if end_date:
        join_filter += " AND c.filing_date <= %s"
        join_params.append(end_date)

    case_stats = execute_query(
        f"SELECT status, COUNT(*) AS total FROM `case` {where_sql} GROUP BY status",
        tuple(params), fetchall=True
    ) or []
    case_types = execute_query(
        f"SELECT case_type, COUNT(*) AS total FROM `case` {where_sql} GROUP BY case_type",
        tuple(params), fetchall=True
    ) or []
    judge_workload = execute_query(
        f"""SELECT j.name, COUNT(c.case_id) AS case_count
            FROM judge j
            LEFT JOIN `case` c ON j.judge_id = c.judge_id {join_filter}
            GROUP BY j.judge_id, j.name
            ORDER BY case_count DESC""",
        tuple(join_params), fetchall=True
    ) or []
    courtroom_usage = execute_query(
        """SELECT courtroom AS room_name, 'Main Complex' AS location, COUNT(*) AS hearing_count
           FROM hearing
           WHERE courtroom IS NOT NULL
           GROUP BY courtroom
           ORDER BY courtroom""",
        fetchall=True
    ) or []
    monthly_filings = execute_query(
        f"""SELECT DATE_FORMAT(filing_date, '%Y-%m') AS month, COUNT(*) AS total
            FROM `case` {where_sql}
            GROUP BY month
            ORDER BY month""",
        tuple(params), fetchall=True
    ) or []

    total_cases = sum(r['total'] for r in case_stats)
    disposed_cases = sum(r['total'] for r in case_stats if r['status'] in ('Closed', 'Dismissed', 'Settled'))
    disposal_rate = round((disposed_cases * 100 / total_cases), 1) if total_cases else 0
    total_hearings = sum(r['hearing_count'] for r in courtroom_usage)

    return render_template(
        'reports/analytics.html',
        case_stats=case_stats,
        case_types=case_types,
        judge_workload=judge_workload,
        courtroom_usage=courtroom_usage,
        monthly_filings=monthly_filings,
        total_cases=total_cases,
        disposal_rate=disposal_rate,
        total_hearings=total_hearings,
        start_date=start_date,
        end_date=end_date
    )


@reports_bp.route('/export/cases.csv')
def export_cases_csv():
    if session.get('role') not in ('Admin', 'Clerk', 'Judge'):
        flash('Access denied for CSV export.', 'danger')
        return redirect(url_for('reports.analytics'))

    rows = execute_query(
        """SELECT c.case_number, c.case_type, c.priority_level, c.status,
                  c.filing_date, j.name AS judge_name, c.description
           FROM `case` c
           LEFT JOIN judge j ON c.judge_id = j.judge_id
           ORDER BY c.filing_date DESC""",
        fetchall=True
    ) or []

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['Case Number', 'Type', 'Priority', 'Status', 'Filing Date', 'Judge', 'Description'])
    for r in rows:
        writer.writerow([r['case_number'], r['case_type'], r['priority_level'],
                         r['status'], r['filing_date'], r['judge_name'] or '', r['description']])

    return Response(
        buf.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=judiciary_cases.csv'}
    )


@reports_bp.route('/export/audit.csv')
def export_audit_csv():
    if session.get('role') not in ('Admin', 'Clerk'):
        flash('Access denied for audit export.', 'danger')
        return redirect(url_for('reports.analytics'))

    rows = execute_query(
        """SELECT h.history_id, h.update_date, c.case_number, h.status, h.remarks
           FROM case_status_history h
           JOIN `case` c ON h.case_id = c.case_id
           ORDER BY h.history_id DESC""",
        fetchall=True
    ) or []

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(['History ID', 'Date', 'Case Number', 'Status', 'Remarks'])
    for r in rows:
        writer.writerow([r['history_id'], r['update_date'], r['case_number'], r['status'], r['remarks'] or ''])

    return Response(
        buf.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': 'attachment; filename=judiciary_audit_log.csv'}
    )
