#!/usr/bin/env python
"""
Idempotent migration script to upgrade an existing Judiciary ERP MySQL database
with all complete-system features (safe to run multiple times without losing data):
  1. Widens system_users.password to VARCHAR(255) & adds is_active column
  2. Hashes any remaining plaintext passwords using Werkzeug
  3. Creates documents, judgments, and payments tables if missing
"""
import os
import sys
import mysql.connector
from werkzeug.security import generate_password_hash

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, PROJECT_ROOT)
from config import Config


def column_exists(cursor, db_name, table_name, column_name):
    cursor.execute(
        """SELECT COUNT(*) FROM information_schema.columns
           WHERE table_schema = %s AND table_name = %s AND column_name = %s""",
        (db_name, table_name, column_name)
    )
    return cursor.fetchone()[0] > 0


def is_hashed_password(pw):
    return isinstance(pw, str) and (pw.startswith('scrypt:') or pw.startswith('pbkdf2:'))


def main():
    conn = mysql.connector.connect(
        host=Config.MYSQL_HOST,
        user=Config.MYSQL_USER,
        password=Config.MYSQL_PASSWORD,
        database=Config.MYSQL_DB
    )
    cursor = conn.cursor()
    try:
        # 1. Widen system_users.password to VARCHAR(255)
        cursor.execute("ALTER TABLE `system_users` MODIFY COLUMN `password` VARCHAR(255) NOT NULL")
        print("OK: system_users.password is VARCHAR(255)")

        # 2. Add is_active column if missing
        if not column_exists(cursor, Config.MYSQL_DB, 'system_users', 'is_active'):
            cursor.execute("ALTER TABLE `system_users` ADD COLUMN `is_active` TINYINT(1) NOT NULL DEFAULT 1")
            print("OK: Added system_users.is_active")
        else:
            print("OK: system_users.is_active already exists")

        # 3. Hash any plaintext passwords in system_users
        cursor.execute("SELECT user_id, username, password FROM `system_users`")
        rows = cursor.fetchall()
        hashed_count = 0
        for user_id, username, pw in rows:
            if not is_hashed_password(pw):
                new_hash = generate_password_hash(pw)
                cursor.execute(
                    "UPDATE `system_users` SET `password` = %s WHERE `user_id` = %s",
                    (new_hash, user_id)
                )
                hashed_count += 1
        print(f"OK: Hashed {hashed_count} plaintext password(s) (total users: {len(rows)})")

        # 4. Create documents table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS `documents` (
                `document_id` INT NOT NULL AUTO_INCREMENT,
                `case_id` INT NOT NULL,
                `title` VARCHAR(150) NOT NULL,
                `original_filename` VARCHAR(255) NOT NULL,
                `stored_filename` VARCHAR(255) NOT NULL,
                `uploaded_by` VARCHAR(50) NOT NULL,
                `uploaded_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (`document_id`),
                KEY `idx_doc_case` (`case_id`),
                CONSTRAINT `fk_doc_case` FOREIGN KEY (`case_id`)
                    REFERENCES `case` (`case_id`) ON DELETE CASCADE ON UPDATE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """)
        print("OK: Table 'documents' ready")

        # 5. Create judgments table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS `judgments` (
                `judgment_id` INT NOT NULL AUTO_INCREMENT,
                `case_id` INT NOT NULL,
                `judge_id` INT NOT NULL,
                `outcome` VARCHAR(50) NOT NULL,
                `summary` TEXT NOT NULL,
                `verdict_date` DATE NOT NULL,
                `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (`judgment_id`),
                KEY `idx_judgment_case` (`case_id`),
                KEY `idx_judgment_judge` (`judge_id`),
                CONSTRAINT `fk_judgment_case` FOREIGN KEY (`case_id`)
                    REFERENCES `case` (`case_id`) ON DELETE CASCADE ON UPDATE CASCADE,
                CONSTRAINT `fk_judgment_judge` FOREIGN KEY (`judge_id`)
                    REFERENCES `judge` (`judge_id`) ON DELETE RESTRICT ON UPDATE CASCADE
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """)
        print("OK: Table 'judgments' ready")

        # 6. Create payments table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS `payments` (
                `payment_id` INT NOT NULL AUTO_INCREMENT,
                `case_id` INT NOT NULL,
                `description` VARCHAR(150) NOT NULL,
                `amount` DECIMAL(10, 2) NOT NULL,
                `status` VARCHAR(20) NOT NULL DEFAULT 'Pending',
                `receipt_number` VARCHAR(50) DEFAULT NULL,
                `payment_date` DATE DEFAULT NULL,
                `created_at` DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (`payment_id`),
                UNIQUE KEY `uk_receipt_number` (`receipt_number`),
                KEY `idx_payment_case` (`case_id`),
                CONSTRAINT `fk_payment_case` FOREIGN KEY (`case_id`)
                    REFERENCES `case` (`case_id`) ON DELETE CASCADE ON UPDATE CASCADE,
                CONSTRAINT `chk_payment_amount` CHECK (`amount` >= 0),
                CONSTRAINT `chk_payment_status` CHECK (`status` IN ('Pending', 'Paid'))
            ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci
        """)
        print("OK: Table 'payments' ready")

        conn.commit()
        print("\nMIGRATION COMPLETE!")
    except Exception:
        conn.rollback()
        raise
    finally:
        cursor.close()
        conn.close()


if __name__ == '__main__':
    main()
