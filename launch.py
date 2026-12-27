"""One-click launcher. Double-click run.bat, or run: python launch.py

First run: creates .venv, installs packages, creates the tables, imports the
dataset. Later runs: starts the app and opens the browser.

Options:
    --mysql       use DATABASE_URL from .env instead of the local SQLite file
    --no-browser  do not open the browser
"""
import hashlib
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

ROOT = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(ROOT, ".venv")
VENV_PYTHON = os.path.join(
    VENV,
    *(("Scripts", "python.exe") if os.name == "nt" else ("bin", "python")),
)
REQUIREMENTS = os.path.join(ROOT, "requirements.txt")
INSTALL_MARKER = os.path.join(VENV, "installed.txt")
USE_MYSQL = "--mysql" in sys.argv
OPEN_BROWSER = "--no-browser" not in sys.argv
PORTS = range(5000, 5010)


class LaunchError(Exception):
    pass


def step(message):
    print(f"\n>> {message}", flush=True)


def run(*command, error):
    if subprocess.run(command, cwd=ROOT).returncode != 0:
        raise LaunchError(error)


def venv_works():
    try:
        return subprocess.run(
            [VENV_PYTHON, "--version"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        ).returncode == 0
    except OSError:
        return False


def prepare_packages():
    if not venv_works():
        # Also covers a .venv copied from another computer.
        step("Creating the Python environment (first run only)")
        run(
            sys.executable, "-m", "venv", "--clear", VENV,
            error="The Python environment could not be created.",
        )

    # MySQL 8 logins need cryptography, which requirements.txt does not list.
    extra = ["cryptography"] if USE_MYSQL else []
    with open(REQUIREMENTS, "rb") as requirements:
        wanted = hashlib.sha256(requirements.read()).hexdigest()
    wanted += "+mysql" if USE_MYSQL else ""
    installed = ""
    if os.path.exists(INSTALL_MARKER):
        with open(INSTALL_MARKER, encoding="ascii") as marker:
            installed = marker.read()
    # An install that included the MySQL extra also satisfies SQLite mode.
    if installed in (wanted, f"{wanted}+mysql"):
        return
    step("Installing packages (needs internet, a few minutes)")
    run(
        VENV_PYTHON, "-m", "pip", "install", "--disable-pip-version-check",
        "-r", REQUIREMENTS, *extra,
        error="The packages could not be installed. Check your internet connection.",
    )
    with open(INSTALL_MARKER, "w", encoding="ascii") as marker:
        marker.write(wanted)


def app_is_running(port):
    try:
        with urllib.request.urlopen(
            f"http://127.0.0.1:{port}/health", timeout=2
        ) as response:
            return b'"ok"' in response.read(200)
    except (OSError, ValueError):
        return False


def port_is_free(port):
    # Binding answers at once; connecting to a closed port is slow on Windows.
    with socket.socket() as probe:
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        try:
            probe.bind(("127.0.0.1", port))
        except OSError:
            return False
        return True


def prepare_database():
    step("Checking the database")
    run(
        sys.executable, "-m", "flask", "--app", "app", "db", "upgrade",
        error=(
            "The database could not be opened. Check that MySQL is running, the "
            "database exists, and DATABASE_URL in .env is correct."
            if USE_MYSQL
            else "The database tables could not be created."
        ),
    )
    from app import app
    from extensions import db
    from models import AcademicRecord, Role

    with app.app_context():
        is_empty = not (
            db.session.query(Role).count()
            or db.session.query(AcademicRecord).count()
        )
        db.session.remove()
        db.engine.dispose()
    if is_empty:
        step("Importing the dataset (first run only)")
        run(
            sys.executable, "import_dataset.py",
            error="The dataset could not be imported.",
        )


def open_when_ready(port):
    for _ in range(60):
        if app_is_running(port):
            webbrowser.open(f"http://127.0.0.1:{port}")
            return
        time.sleep(0.5)


def start_app():
    """Runs inside .venv, after the packages are installed."""
    os.chdir(ROOT)
    sys.path.insert(0, ROOT)
    if not USE_MYSQL:
        folder = os.path.join(ROOT, "instance")
        os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, "tamper_ledger.db").replace("\\", "/")
        os.environ["DATABASE_URL"] = f"sqlite:///{path}"

    port = next((port for port in PORTS if port_is_free(port)), None)
    if port is None:
        raise LaunchError("Ports 5000-5009 are all in use.")
    prepare_database()
    from app import app

    step(f"Running at http://127.0.0.1:{port}")
    print(f"   Database: {'MySQL from .env' if USE_MYSQL else 'SQLite (local file)'}")
    print("   Keep this window open. Press Ctrl+C here to stop.", flush=True)
    if OPEN_BROWSER:
        threading.Thread(target=open_when_ready, args=(port,), daemon=True).start()
    app.run(port=port, debug=False)


def main():
    if sys.version_info < (3, 11):
        raise LaunchError("Python 3.11 or newer is required.")
    if not os.path.exists(os.path.join(ROOT, ".env")):
        raise LaunchError(
            "The .env file is missing. Copy .env.example to .env and set SECRET_KEY."
        )
    if "--inside-venv" in sys.argv:
        start_app()
        return
    running = next(
        (port for port in PORTS if not port_is_free(port) and app_is_running(port)),
        None,
    )
    if running:
        step(f"The app is already running at http://127.0.0.1:{running}")
        if OPEN_BROWSER:
            webbrowser.open(f"http://127.0.0.1:{running}")
        return
    prepare_packages()
    result = subprocess.run(
        [VENV_PYTHON, os.path.abspath(__file__), "--inside-venv", *sys.argv[1:]],
        cwd=ROOT,
    )
    sys.exit(result.returncode)


if __name__ == "__main__":
    try:
        main()
    except LaunchError as problem:
        print(f"\nERROR: {problem}", flush=True)
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nStopped.")
