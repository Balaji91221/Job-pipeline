"""Start the existing local RoleTrail application in a Windows app window."""

from __future__ import annotations

import errno
import os
import socket
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

# The portable repair launcher runs inside the existing project's venv.
PORTABLE = __name__ == "__main__" and sys.argv[1:] == ["--installed"]
ROOT = Path.cwd().resolve() if PORTABLE else Path(__file__).resolve().parents[1]
VENV = ROOT / ".venv"
PYTHON = VENV / "Scripts" / "python.exe"
HOST = "127.0.0.1"
PORT = 8765


def dependencies_ready() -> bool:
    # packaging is installed with pytest, one of the declared dependencies.
    from importlib.metadata import PackageNotFoundError, version

    try:
        from packaging.requirements import Requirement
    except ImportError:
        return False
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.partition("#")[0].strip()
        if not line:
            continue
        requirement = Requirement(line)
        if requirement.marker and not requirement.marker.evaluate():
            continue
        try:
            if version(requirement.name) not in requirement.specifier:
                return False
        except PackageNotFoundError:
            return False
    return True


def install() -> bool:
    print("RoleTrail needs a local Python environment and the packages in requirements.txt.")
    print("Setup downloads dependencies into this folder's .venv. No paid keys are needed.")
    if input("Install dependencies now? [y/N] ").strip().lower() not in {"y", "yes"}:
        print("Setup cancelled.")
        return False
    if not PYTHON.is_file():
        subprocess.run([sys.executable, "-I", "-m", "venv", str(VENV)], cwd=ROOT, check=True)
    subprocess.run(
        [str(PYTHON), "-I", "-m", "pip", "--require-virtualenv", "--disable-pip-version-check",
         "install", "-r", "requirements.txt"],
        cwd=ROOT, check=True,
    )
    return True


def open_window(url: str) -> None:
    if os.environ.get("ROLETRAIL_BROWSER_TAB") == "1":
        try:
            os.startfile(url)
        except (OSError, AttributeError):
            print(f"Open {url} in your browser.")
        return
    for executable in ("Microsoft/Edge/Application/msedge.exe", "Google/Chrome/Application/chrome.exe"):
        for variable in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            base = os.environ.get(variable)
            if not base or not Path(base).is_absolute():
                continue
            path = Path(base) / executable
            if path.is_file():
                try:
                    subprocess.Popen([str(path), "--app=" + url])
                    return
                except OSError:
                    continue
    try:
        os.startfile(url)
    except (OSError, AttributeError):
        print(f"Open {url} in your browser.")


def serve(listener: socket.socket) -> None:
    import uvicorn

    from jobfinder.web import app

    host, port = listener.getsockname()

    class DesktopServer(uvicorn.Server):
        async def startup(self, sockets=None):
            await super().startup(sockets=sockets)
            if self.started and not self.should_exit:
                url = f"http://{host}:{port}/"
                print(f"RoleTrail is running at {url}")
                print(f"Check workspace status at {url}status")
                print("Keep this window open. Press Ctrl+C here to stop RoleTrail.")
                open_window(url)

    config = uvicorn.Config(app, host=host, port=port, workers=1, proxy_headers=False,
                            log_level="warning", access_log=False)
    DesktopServer(config).run(sockets=[listener])


def reserve_listener() -> socket.socket:
    """Bind once and pass the same socket to Uvicorn, including on fallback."""
    for port in dict.fromkeys((PORT, 8766, 0)):
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
                listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            listener.bind((HOST, port))
        except OSError as exc:
            listener.close()
            busy = (exc.errno in {errno.EADDRINUSE, errno.EACCES}
                    or getattr(exc, "winerror", None) in {10048, 10013})
            if not port or not busy:
                raise
            print(f"Port {port} is unavailable. Trying a different local port.")
            continue
        return listener
    raise OSError("Could not reserve a local port.")


def main(args: list[str]) -> int:
    if sys.version_info < (3, 11):
        print("Install Python 3.13 for Windows, then start RoleTrail again.")
        return 1
    if args == ["--setup"]:
        return 0 if install() else 1
    if args or Path(sys.prefix).resolve() != VENV.resolve() or sys.prefix == sys.base_prefix:
        print("Open Start RoleTrail.cmd in your project folder.")
        return 1
    if PORTABLE and not all((ROOT / name).is_file() for name in
                            ("jf.py", "tools/launch_roletrail.py", "jobfinder/web.py", "requirements.txt")):
        print("Select the installed RoleTrail folder containing jf.py and Start RoleTrail.cmd.")
        return 1
    # A separate OS-backed lock prevents two copies of this launcher running
    # collectors against the same project. It releases even on process exit.
    lock_path = ROOT / "data" / "desktop-lock.db"
    try:
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        lock = sqlite3.connect(lock_path, timeout=0)
    except (OSError, sqlite3.Error) as exc:
        print(f"Cannot open the launcher lock in {lock_path.parent}: {exc}")
        return 1
    with closing(lock):
        try:
            lock.execute("BEGIN IMMEDIATE")
        except sqlite3.Error as exc:
            print(f"Another RoleTrail window may already be running for this project ({exc}).")
            print("Check the original terminal for its address. No new server started.")
            return 1
        try:
            listener = reserve_listener()
        except OSError as exc:
            print(f"Windows could not reserve a local address on {HOST}: {exc}")
            print("No window opened. Check whether local web servers are permitted on this device.")
            return 1
        with listener:
            if not dependencies_ready() and not install():
                return 1
            sys.path.insert(0, str(ROOT))
            serve(listener)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main([] if PORTABLE else sys.argv[1:]))
    except KeyboardInterrupt:
        print("RoleTrail stopped.")
    except (OSError, EOFError, subprocess.CalledProcessError, ImportError):
        print("Could not start RoleTrail. Check Python, folder permissions and the installation.")
        sys.exit(1)
