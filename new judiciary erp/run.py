"""
Judiciary ERP System — Main Entry Point.
Uses Waitress WSGI server when FLASK_DEBUG is false and waitress is installed;
otherwise falls back to Flask's server.
"""
import os
from app import create_app

app = create_app()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', '5000'))
    host = os.environ.get('HOST', '127.0.0.1')
    debug = app.config.get('DEBUG', False)

    if not debug:
        try:
            from waitress import serve
            print(f"Serving Judiciary ERP with Waitress on http://{host}:{port}")
            serve(app, host=host, port=port)
            raise SystemExit(0)
        except ImportError:
            print("Tip: install 'waitress' (pip install -r requirements.txt) for production WSGI serving.")

    app.run(host=host, port=port, debug=debug)
