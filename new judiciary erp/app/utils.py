"""Shared helper functions for validation, CSRF, uploads, and friendly DB errors."""
import os
import re
import secrets
from functools import wraps
from flask import session, flash, redirect, url_for, request

ALLOWED_EXTENSIONS = {'pdf', 'doc', 'docx', 'txt', 'png', 'jpg', 'jpeg'}
MAX_UPLOAD_BYTES = 10 * 1024 * 1024  # 10 MB

CASE_TYPES = ('Civil', 'Criminal', 'Family', 'Constitutional', 'Tax', 'Labor', 'Property')
CASE_STATUSES = ('Pending', 'In Progress', 'Hearing Scheduled', 'Under Review', 'Closed', 'Dismissed', 'Settled')
PRIORITY_LEVELS = ('Low', 'Medium', 'High', 'Urgent')
HEARING_STATUSES = ('Scheduled', 'In Progress', 'Completed', 'Postponed', 'Cancelled')
COURTROOMS = tuple(f'COURT-{i}' for i in range(101, 111))


def get_csrf_token():
    """Return the current session CSRF token, creating one if absent."""
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']


def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS


def friendly_db_error(err):
    """Convert common MySQL errors into clear, readable messages."""
    msg = str(err)
    errno = getattr(err, 'errno', None)

    if errno == 1062 or '1062' in msg or 'Duplicate entry' in msg:
        if 'case_number' in msg:
            return 'A case with that case number already exists.'
        if 'username' in msg:
            return 'That username is already taken. Choose another.'
        if 'email' in msg:
            return 'That email address is already registered.'
        if 'bar_registration_number' in msg:
            return 'That Bar Council number is already registered.'
        if 'uk_hearing_slot' in msg:
            return 'That courtroom is already booked for the selected date and time.'
        if 'receipt_number' in msg:
            return 'That receipt number is already used.'
        if 'PRIMARY' in msg:
            return 'That record is already linked.'
        return 'Duplicate record: this entry already exists.'

    if errno == 3819 or '3819' in msg or 'CHECK constraint' in msg.upper():
        return 'One of the values does not meet database validation rules. Please check dropdowns, email, and phone (10-15 digits).'

    if errno == 1452 or '1452' in msg:
        return 'Referenced record does not exist. Please pick a valid selection.'

    if errno == 1451 or '1451' in msg:
        return 'Cannot delete this record because other records still depend on it.'

    if errno == 1213 or '1213' in msg or 'Deadlock' in msg:
        return 'Database conflict (deadlock) occurred. Please try again.'

    return f'Database error: {re.sub(r"^\\d+\\s*\\([^)]+\\):\\s*", "", msg)}'


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get('user_id'):
            flash('Please log in to continue.', 'danger')
            return redirect(url_for('auth.login'))
        return view(*args, **kwargs)
    return wrapped


def get_pagination_params(per_page=10):
    try:
        page = max(1, int(request.args.get('page', 1)))
    except ValueError:
        page = 1
    offset = (page - 1) * per_page
    return page, per_page, offset


def upload_dir(app):
    path = os.path.join(app.instance_path, 'uploads')
    os.makedirs(path, exist_ok=True)
    return path
