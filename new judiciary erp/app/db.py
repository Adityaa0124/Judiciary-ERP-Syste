"""
Central MySQL Database Connection Service with connection pooling.
"""
from mysql.connector import pooling
from config import Config

_pool = None


def _get_pool():
    global _pool
    if _pool is None:
        _pool = pooling.MySQLConnectionPool(
            pool_name='judiciary_erp_pool',
            pool_size=Config.MYSQL_POOL_SIZE,
            pool_reset_session=True,
            host=Config.MYSQL_HOST,
            user=Config.MYSQL_USER,
            password=Config.MYSQL_PASSWORD,
            database=Config.MYSQL_DB,
        )
    return _pool


def get_db_connection():
    """Return a pooled MySQL connection using credentials from Config."""
    return _get_pool().get_connection()


def execute_query(query, params=None, fetchone=False, fetchall=False, commit=False):
    """
    Convenience wrapper around cursor.execute().
    Returns rows for SELECT queries; commits and returns lastrowid for writes.
    """
    conn = get_db_connection()
    cursor = conn.cursor(dictionary=True)
    try:
        cursor.execute(query, params or ())
        if commit:
            conn.commit()
            return cursor.lastrowid
        if fetchone:
            return cursor.fetchone()
        if fetchall:
            return cursor.fetchall()
    finally:
        cursor.close()
        conn.close()
