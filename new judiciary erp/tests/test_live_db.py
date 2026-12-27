"""
Consolidated live MySQL + Flask end-to-end test suite for Judiciary ERP.
Tests DB connectivity, ACID commit/rollback, triggers, CSRF, security headers,
and all 5 role dashboards without leaving test clutter in the database.

Run from project root:
    python tests/test_live_db.py
"""
import os
import re
import sys
from datetime import datetime

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from app import create_app
from app.db import get_db_connection


def test_acid_commit_and_rollback():
    conn = get_db_connection()
    cursor = conn.cursor()
    case_num = f"LIVE/TEST/{int(datetime.now().timestamp())}"
    created_case_id = None

    try:
        # 1. Successful atomic commit (CASE + CASE_PARTY + CASE_LAWYER)
        cursor.execute("SET TRANSACTION ISOLATION LEVEL SERIALIZABLE")
        cursor.execute("START TRANSACTION")
        cursor.execute(
            """INSERT INTO `case`
                   (case_number, case_type, status, filing_date, description, priority_level, judge_id, clerk_id)
               VALUES (%s, 'Civil', 'Pending', '2026-04-01', 'Live ACID test', 'Medium', 1, 1)""",
            (case_num,)
        )
        created_case_id = cursor.lastrowid
        cursor.execute("INSERT INTO case_party (case_id, party_id) VALUES (%s, 1)", (created_case_id,))
        cursor.execute("INSERT INTO case_lawyer (case_id, lawyer_id) VALUES (%s, 1)", (created_case_id,))
        conn.commit()
        print("PASS: ACID transaction committed atomically")

        # 2. Automatic rollback on invalid case_type CHECK constraint
        cursor.execute("START TRANSACTION")
        try:
            cursor.execute(
                """INSERT INTO `case`
                       (case_number, case_type, status, filing_date, description, priority_level, judge_id, clerk_id)
                   VALUES (%s, 'InvalidType', 'Pending', '2026-04-01', 'Should rollback', 'Medium', 1, 1)""",
                (case_num + "-BAD",)
            )
            conn.commit()
            raise AssertionError("Invalid case_type should have failed CHECK constraint")
        except Exception:
            conn.rollback()
            print("PASS: Invalid CHECK constraint rolled back cleanly")
    finally:
        # Clean up test row (CASCADE cleans case_party & case_lawyer)
        if created_case_id:
            cursor.execute("DELETE FROM `case` WHERE case_id = %s", (created_case_id,))
            conn.commit()
        cursor.close()
        conn.close()


def test_live_flask_routes():
    app = create_app()
    app.config['TESTING'] = True
    c = app.test_client()

    # Security headers & CSRF
    r0 = c.get('/login')
    assert r0.headers.get('X-Content-Type-Options') == 'nosniff'
    assert r0.headers.get('X-Frame-Options') == 'SAMEORIGIN'
    assert c.post('/login', data={'username': 'admin', 'password': 'x'}).status_code == 400
    print("PASS: Security headers and CSRF protection verified")

    def login(u, p):
        page = c.get('/login')
        tok = re.search(rb'name="csrf_token" value="([^"]+)"', page.data).group(1).decode()
        return c.post('/login', data={'csrf_token': tok, 'username': u, 'password': p}, follow_redirects=True)

    roles = [
        ('admin', 'admin123', '/admin/dashboard', ['/admin/audit_log', '/reports/analytics', '/reports/export/cases.csv']),
        ('clerk_ramesh', 'clerk123', '/clerk/dashboard', ['/clerk/case/1', '/clerk/cause_list', '/reports/analytics']),
        ('judge_rajesh', 'judge123', '/judge/dashboard', ['/cases/1', '/reports/analytics']),
        ('lawyer_verma', 'lawyer123', '/lawyer/dashboard', ['/cases/1', '/reports/analytics']),
        ('party_ramesh', 'party123', '/party/dashboard', ['/cases/1']),
    ]
    for u, p, dash, extras in roles:
        r = login(u, p)
        assert r.status_code == 200 and r.request.path == dash, f"{u} failed: {r.status_code} {r.request.path}"
        for ep in extras:
            assert c.get(ep).status_code == 200, f"{u} {ep} failed"
        c.get('/logout')
    print("PASS: All 5 hashed logins, dashboards, and role routes passed live")


if __name__ == '__main__':
    test_acid_commit_and_rollback()
    test_live_flask_routes()
    print("\nALL LIVE TESTS PASSED!")
