#!/usr/bin/env python
"""
Database Setup Script for Judiciary ERP.
Reads database/judiciary_database.sql (supporting DELIMITER blocks & triggers)
and imports it using credentials from config.py / .env.
"""
import os
import sys
import mysql.connector

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
from config import Config

SQL_PATH = os.path.join(PROJECT_ROOT, 'database', 'judiciary_database.sql')


def parse_sql_statements(sql_text):
    """Split a MySQL script into executable statements, honoring DELIMITER directives."""
    statements = []
    delimiter = ';'
    buffer = []

    for raw_line in sql_text.splitlines():
        stripped = raw_line.strip()

        if not stripped or stripped.startswith('--'):
            continue

        # Handle MySQL client DELIMITER directive (used for triggers)
        if stripped.upper().startswith('DELIMITER '):
            delimiter = stripped.split(None, 1)[1].strip()
            continue

        buffer.append(raw_line)
        joined = '\n'.join(buffer).rstrip()

        if joined.endswith(delimiter):
            statement = joined[:-len(delimiter)].strip()
            if statement:
                statements.append(statement)
            buffer = []

    # Flush any trailing statement without delimiter
    leftover = '\n'.join(buffer).strip()
    if leftover:
        statements.append(leftover)

    return statements


def main():
    print("=" * 60)
    print("JUDICIARY ERP - DATABASE SETUP")
    print("=" * 60)

    if not os.path.exists(SQL_PATH):
        print(f"ERROR: SQL file not found at {SQL_PATH}")
        sys.exit(1)

    with open(SQL_PATH, 'r', encoding='utf-8') as f:
        statements = parse_sql_statements(f.read())
    print(f"Parsed {len(statements)} SQL statements from judiciary_database.sql")

    conn = None
    cursor = None
    try:
        conn = mysql.connector.connect(
            host=Config.MYSQL_HOST,
            user=Config.MYSQL_USER,
            password=Config.MYSQL_PASSWORD
        )
        cursor = conn.cursor()
        print("Connected to MySQL Server.")

        executed = 0
        for stmt in statements:
            cursor.execute(stmt)
            executed += 1

        conn.commit()
        print(f"Executed {executed} statements successfully!")

        cursor.execute("USE `judiciary_case_management`")
        cursor.execute("SHOW TABLES")
        tables = [row[0] for row in cursor.fetchall()]
        print(f"\nTables ({len(tables)}): {', '.join(tables)}")

        cursor.execute("SHOW TRIGGERS")
        triggers = [row[0] for row in cursor.fetchall()]
        print(f"Triggers ({len(triggers)}): {', '.join(triggers)}")

        # Hash seeded passwords & ensure new tables/columns exist
        cursor.close()
        conn.close()
        cursor = None
        conn = None
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import migrate_db
        migrate_db.main()

        print("\nDATABASE SETUP COMPLETE!")
    except mysql.connector.Error as err:
        if err.errno == 2003:
            print("ERROR: Cannot connect to MySQL at localhost. Is MySQL Server running?")
        elif err.errno == 1045:
            print("ERROR: Access denied. Check MYSQL_USER and MYSQL_PASSWORD in .env")
        else:
            print(f"Database Error: {err}")
        sys.exit(1)
    finally:
        if cursor:
            cursor.close()
        if conn and conn.is_connected():
            conn.close()


if __name__ == '__main__':
    main()
