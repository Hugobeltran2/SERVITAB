"""
Punto de entrada WSGI para producción (Gunicorn, uWSGI, Waitress).
SERVITAB S.A. de C.V. - Villahermosa, Tabasco
"""

from app import create_app

app = create_app()

if __name__ == "__main__":
    app.run()
