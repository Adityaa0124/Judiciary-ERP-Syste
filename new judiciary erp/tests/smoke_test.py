"""
Simple offline smoke test for the Judiciary ERP Flask app.
Verifies routes, auth guards, CSRF protection, and templates without needing MySQL.

Run from project root:
    python tests/smoke_test.py
"""
import os
import sys
from unittest.mock import patch, MagicMock
from werkzeug.security import generate_password_hash

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)

from app import create_app


def main():
    app = create_app()
    app.config['TESTING'] = True
    client = app.test_client()

    # 1. CSRF blocks POST without token
    assert client.post('/login', data={'username': 'admin', 'password': 'x'}).status_code == 400
    print('PASS: CSRF rejects POST without token (400)')

    # 2. Unauthenticated access checks + 404 handler
    protected = [
        '/', '/logout', '/change_password', '/admin/dashboard', '/admin/audit_log',
        '/clerk/dashboard', '/clerk/cause_list', '/judge/dashboard',
        '/lawyer/dashboard', '/party/dashboard', '/reports/analytics',
        '/cases/1', '/documents/1/download',
    ]
    for path in protected:
        resp = client.get(path)
        assert resp.status_code == 302, f'{path} returned {resp.status_code}'
    assert client.get('/login').status_code == 200
    assert client.get('/does-not-exist-xyz').status_code == 404
    print('PASS: Auth guards redirect (302), /login renders (200), custom 404 works')

    # Disable CSRF for mocked route rendering checks below
    app.config['CSRF_ENABLED'] = False

    case_row = {
        'case_id': 1, 'case_number': 'CIV/2024/001', 'case_type': 'Civil',
        'priority_level': 'High', 'status': 'Hearing Scheduled', 'filing_date': '2024-01-15',
        'description': 'Property dispute', 'judge_id': 1, 'judge_name': 'Justice Rajesh Kumar',
    }
    hearing_row = {
        'hearing_id': 1, 'hearing_date': '2024-04-10', 'hearing_time': '10:00:00',
        'hearing_status': 'Scheduled', 'courtroom': 'COURT-101',
        'case_id': 1, 'case_number': 'CIV/2024/001', 'case_type': 'Civil',
        'judge_name': 'Justice Rajesh Kumar', 'description': 'Property dispute',
    }
    party_row = {'party_id': 1, 'name': 'Ramesh Kumar', 'email': 'r@e.com', 'party_type': 'Plaintiff'}
    lawyer_row = {'lawyer_id': 1, 'name': 'Adv. Verma', 'bar_registration_number': 'BAR/DL/1', 'specialization': 'Civil Law'}

    # 3. Admin dashboard + audit log
    with client.session_transaction() as s:
        s.update(user_id=5, username='admin', role='Admin', reference_id=0)
    with patch('app.admin.routes.execute_query') as mq:
        mq.side_effect = [{'cnt': 10}, {'cnt': 5}, {'cnt': 8}, {'cnt': 12}, {'cnt': 15},
                          [{'user_id': 5, 'username': 'admin', 'role': 'Admin', 'is_active': 1}]]
        resp = client.get('/admin/dashboard')
        assert resp.status_code == 200 and b'Parties' in resp.data and b'Deactivate' not in resp.data
    with patch('app.admin.routes.execute_query', return_value=[]):
        assert client.get('/admin/audit_log').status_code == 200

    # 4. Clerk dashboard + cause list + case details + register_case ACID commit
    with client.session_transaction() as s:
        s.update(user_id=1, username='clerk_ramesh', role='Clerk', reference_id=1)
    with patch('app.clerk.routes.execute_query') as mq:
        mq.side_effect = [{'cnt': 1}, [case_row], [{'judge_id': 1, 'name': 'J1'}], [party_row], [lawyer_row],
                          {'total': 1, 'pending_cnt': 0, 'urgent_cnt': 1}, {'cnt': 0}]
        assert client.get('/clerk/dashboard').status_code == 200
    with patch('app.clerk.routes.execute_query') as mq:
        mq.side_effect = [[hearing_row], [{'judge_id': 1, 'name': 'J1'}]]
        assert client.get('/clerk/cause_list').status_code == 200
    with patch('app.clerk.routes.execute_query') as mq:
        mq.side_effect = [case_row, [hearing_row], [party_row], [lawyer_row], [], [], [], [],
                          [{'judge_id': 1, 'name': 'J1'}], [party_row], [lawyer_row]]
        resp = client.get('/clerk/case/1')
        assert resp.status_code == 200 and b'COURT-101' in resp.data and b'Case Documents' in resp.data

    mock_conn = MagicMock()
    mock_cur = MagicMock()
    mock_cur.fetchone.return_value = (1,)
    mock_cur.lastrowid = 99
    mock_conn.cursor.return_value = mock_cur
    with patch('app.clerk.routes.get_db_connection', return_value=mock_conn):
        resp = client.post('/clerk/register_case', data={
            'case_number': 'CIV/2026/100', 'case_type': 'Civil',
            'description': 'Test case', 'filing_date': '2026-04-01',
            'priority_level': 'High', 'judge_id': '1', 'party_id': '1', 'lawyer_id': '1',
        })
        assert resp.status_code == 302 and mock_conn.commit.called

    # 5. Hashed login check
    hashed = generate_password_hash('admin123')
    with patch('app.auth.routes.execute_query', return_value={
        'user_id': 5, 'username': 'admin', 'password': hashed,
        'role': 'Admin', 'reference_id': 0, 'is_active': 1,
    }):
        resp = client.post('/login', data={'username': 'admin', 'password': 'admin123'})
        assert resp.status_code == 302 and '/admin/dashboard' in resp.location

    # 6. Judge, Lawyer, Party, Analytics & CSV
    with client.session_transaction() as s:
        s.update(user_id=2, username='judge_rajesh', role='Judge', reference_id=1)
    with patch('app.judge.routes.execute_query') as mq:
        mq.side_effect = [{'judge_id': 1, 'name': 'Rajesh'}, [case_row], [hearing_row], []]
        assert client.get('/judge/dashboard').status_code == 200
    with patch('app.cases.routes.execute_query') as mq:
        mq.side_effect = [(1,), case_row, [hearing_row], [party_row], [lawyer_row], [], [], [], []]
        assert client.get('/cases/1').status_code == 200

    with client.session_transaction() as s:
        s.update(user_id=3, username='lawyer_verma', role='Lawyer', reference_id=1)
    with patch('app.lawyer.routes.execute_query') as mq:
        mq.side_effect = [{'lawyer_id': 1, 'name': 'Verma'}, [{**case_row, 'specialization': 'Civil Law'}], [hearing_row], []]
        assert client.get('/lawyer/dashboard').status_code == 200

    with client.session_transaction() as s:
        s.update(user_id=4, username='party_ramesh', role='Party', reference_id=1)
    with patch('app.party.routes.execute_query') as mq:
        mq.side_effect = [{'party_id': 1, 'name': 'Ramesh'}, [{**case_row, 'party_type': 'Plaintiff'}], [hearing_row], []]
        assert client.get('/party/dashboard').status_code == 200

    with patch('app.reports.routes.execute_query') as mq:
        mq.side_effect = [
            [{'status': 'Pending', 'total': 2}],
            [{'case_type': 'Civil', 'total': 2}],
            [{'name': 'J1', 'case_count': 2}],
            [{'room_name': 'COURT-101', 'location': 'Main Complex', 'hearing_count': 1}],
            [{'month': '2024-01', 'total': 2}],
        ]
        assert client.get('/reports/analytics').status_code == 200

    print('PASS: All dashboards, CRUD views, hashed login, shared case view, and analytics passed!')


if __name__ == '__main__':
    main()
