"""
Application Factory — Initializes Flask, security headers, logging, CSRF, error handlers, and Blueprints.
"""
import hmac
import logging
import os
from logging.handlers import RotatingFileHandler
from flask import Flask, request, session, render_template, abort
from config import Config
from app.utils import MAX_UPLOAD_BYTES, get_csrf_token


def _configure_logging(app):
    if app.testing or app.debug:
        return
    log_dir = os.path.join(app.instance_path, 'logs')
    os.makedirs(log_dir, exist_ok=True)
    handler = RotatingFileHandler(
        os.path.join(log_dir, 'app.log'), maxBytes=1_000_000, backupCount=3, encoding='utf-8'
    )
    handler.setLevel(logging.INFO)
    handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s [%(name)s] %(message)s'))
    app.logger.addHandler(handler)
    app.logger.setLevel(logging.INFO)


def create_app():
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config['MAX_CONTENT_LENGTH'] = MAX_UPLOAD_BYTES
    app.config.setdefault('CSRF_ENABLED', True)
    _configure_logging(app)

    @app.context_processor
    def inject_helpers():
        def fmt_time(val):
            """Format MySQL TIME/timedelta as HH:MM for HTML <input type='time'>."""
            if val is None:
                return ''
            if hasattr(val, 'total_seconds'):
                total = int(val.total_seconds())
                h, rem = divmod(total, 3600)
                m, _ = divmod(rem, 60)
                return f'{h:02d}:{m:02d}'
            s = str(val)
            parts = s.split(':')
            if len(parts) >= 2:
                return f'{int(parts[0]):02d}:{int(parts[1]):02d}'
            return s[:5]

        return {'csrf_token': get_csrf_token, 'fmt_time': fmt_time}

    @app.before_request
    def csrf_protect():
        if not app.config.get('CSRF_ENABLED', True):
            return
        if request.method == 'POST':
            expected = session.get('csrf_token', '')
            provided = request.form.get('csrf_token', '')
            if not expected or not hmac.compare_digest(expected, provided):
                abort(400, description='Invalid or missing CSRF token. Please refresh the page and try again.')

    @app.after_request
    def add_security_headers(response):
        response.headers.setdefault('X-Content-Type-Options', 'nosniff')
        response.headers.setdefault('X-Frame-Options', 'SAMEORIGIN')
        response.headers.setdefault('Referrer-Policy', 'strict-origin-when-cross-origin')
        return response

    @app.errorhandler(404)
    def not_found(_e):
        return render_template('errors/404.html'), 404

    @app.errorhandler(500)
    def server_error(e):
        app.logger.error('Unhandled server error: %s', e)
        return render_template('errors/500.html'), 500

    # Register Blueprints
    from app.auth.routes import auth_bp
    from app.admin.routes import admin_bp
    from app.clerk.routes import clerk_bp
    from app.judge.routes import judge_bp
    from app.lawyer.routes import lawyer_bp
    from app.party.routes import party_bp
    from app.reports.routes import reports_bp
    from app.cases.routes import cases_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp, url_prefix='/admin')
    app.register_blueprint(clerk_bp, url_prefix='/clerk')
    app.register_blueprint(judge_bp, url_prefix='/judge')
    app.register_blueprint(lawyer_bp, url_prefix='/lawyer')
    app.register_blueprint(party_bp, url_prefix='/party')
    app.register_blueprint(reports_bp, url_prefix='/reports')
    app.register_blueprint(cases_bp)

    return app
