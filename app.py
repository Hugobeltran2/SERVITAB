import os
from app import create_app

app = create_app()

if __name__ == "__main__":
    debug_mode = os.environ.get("FLASK_DEBUG", "0").lower() in ("1", "true")
    print(f" * SERVITAB listo en http://127.0.0.1:5000")
    app.run(host="127.0.0.1", port=5000, debug=debug_mode, use_reloader=False)
