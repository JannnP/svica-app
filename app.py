"""Start SVICA: python app.py  (start.bat does this for you)."""
import threading
import webbrowser

from core.web import create_app

HOST, PORT = "127.0.0.1", 5077

if __name__ == "__main__":
    app = create_app()
    threading.Timer(1.2, lambda: webbrowser.open(f"http://{HOST}:{PORT}/")).start()
    app.run(host=HOST, port=PORT, debug=False)
