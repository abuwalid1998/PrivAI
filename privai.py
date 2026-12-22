#!/usr/bin/env python3
"""PrivAI Guard, local edition. One command, everything stays on this computer.

    python3 privai.py            install what is missing, start, open the browser
    python3 privai.py --prepare  install what is missing, but do not start
    python3 privai.py --check    install what is missing and run the tests
    python3 privai.py --reset    delete all local data (asks first)
"""
import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BACK, FRONT, VENV = ROOT / "backend", ROOT / "frontend", ROOT / ".venv"
TOOLS = ROOT / ".tools"  # private copies made by install.sh or install.ps1
PY = VENV / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def use_private_tools() -> None:
    """Put the tools the installer downloaded, if any, within reach."""
    dirs = [TOOLS / "node" / ("" if os.name == "nt" else "bin")]
    if os.name == "nt":
        dirs.append(Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tesseract-OCR")
    os.environ["PATH"] = os.pathsep.join([str(d) for d in dirs if d.is_dir()] + [os.environ.get("PATH", "")])
    if (TOOLS / "tessdata").is_dir():
        os.environ.setdefault("TESSDATA_PREFIX", str(TOOLS / "tessdata"))


def stamp_ok(stamp: Path, files: list[Path]) -> tuple[bool, str]:
    h = hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()
    return stamp.exists() and stamp.read_text() == h, h


def run(cmd, cwd=ROOT, **kw):
    try:
        subprocess.run([str(c) for c in cmd], cwd=cwd, check=True, **kw)
    except subprocess.CalledProcessError as e:
        sys.exit(f"\nThis step failed: {' '.join(map(str, cmd))}\nThe messages above say why. Fix it and run the command again.")


def prepare(dev: bool) -> None:
    if not (3, 11) <= sys.version_info[:2] <= (3, 13):
        sys.exit(f"Python 3.11, 3.12 or 3.13 is needed. This is {sys.version.split()[0]}.")
    reqs = BACK / ("requirements-dev.txt" if dev else "requirements.txt")
    stamp = VENV / ("dev" if dev else "run")
    ok, h = stamp_ok(stamp, [BACK / "requirements.txt", BACK / "constraints.txt", reqs])
    if not ok:
        print("Installing the Python packages. The first time takes a few minutes.", flush=True)
        if not PY.exists():
            run([sys.executable, "-m", "venv", VENV])
        run([PY, "-m", "pip", "install", "-q", "--disable-pip-version-check", "-r", reqs, "-c", BACK / "constraints.txt"])
        stamp.write_text(h)
    src = sorted(p for p in [*(FRONT / "src").rglob("*"), *(FRONT / "public").rglob("*"), FRONT / "package-lock.json", FRONT / "index.html",
                              ROOT / "docs" / "user-guide.md"] if p.is_file())
    stamp = FRONT / "dist" / ".stamp"
    ok, h = stamp_ok(stamp, src)
    if not ok:
        npm = shutil.which("npm")
        if not npm:
            sys.exit("Node.js 20 or newer is needed once, to build the interface. Install it from nodejs.org and run this again.")
        print("Building the interface.", flush=True)
        run([npm, "ci", "--silent", "--no-audit", "--no-fund"], FRONT)
        run([npm, "run", "--silent", "build"], FRONT, stdout=subprocess.DEVNULL)
        stamp.write_text(h)


def announce(url: str, browser: bool) -> None:
    for _ in range(240):
        try:
            urllib.request.build_opener(urllib.request.ProxyHandler({})).open(url + "/api/v1/auth/config", timeout=2)
            print(f"\nPrivAI Guard is ready: {url}\nPress Ctrl+C to stop.\n", flush=True)
            if browser:
                webbrowser.open(url)
            return
        except OSError:
            time.sleep(.5)


def main() -> None:
    p = argparse.ArgumentParser(description="PrivAI Guard, local edition")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument("--data", type=Path, default=ROOT / "data", help="where to keep the database, vault and keys")
    p.add_argument("--no-browser", action="store_true")
    p.add_argument("--prepare", action="store_true")
    p.add_argument("--check", action="store_true")
    p.add_argument("--reset", action="store_true")
    a = p.parse_args()
    data = a.data.resolve()
    if a.reset:
        if not (data / "secrets").is_dir():
            sys.exit(f"There is no PrivAI data in {data}.")
        if input(f"Delete everything in {data}, including the vault keys? Tokens can never be restored afterwards. Type DELETE: ") == "DELETE":
            shutil.rmtree(data)
            print("Deleted.")
        return
    use_private_tools()
    prepare(a.check)
    if a.prepare:
        return
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    if a.check:
        sys.exit(subprocess.run([str(PY), "-m", "pytest", "-q"], cwd=BACK, env=env).returncode)
    # Local edition only: this server listens on the loopback address and nowhere else
    env |= {"PRIVAI_EDITION": "local", "PRIVAI_DATA_DIR": str(data), "PRIVAI_PUBLIC_URL": f"http://localhost:{a.port}"}
    threading.Thread(target=announce, args=(f"http://localhost:{a.port}", not a.no_browser), daemon=True).start()
    server = subprocess.Popen([str(PY), "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", str(a.port), "--no-server-header", "--log-level", "warning"], cwd=BACK, env=env)
    try:
        sys.exit(server.wait())
    except KeyboardInterrupt:
        server.wait()


if __name__ == "__main__":
    main()
