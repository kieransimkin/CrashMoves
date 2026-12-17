"""Explicit, removable virtual-environment monitoring for agent workers."""

import os
import sys
import sysconfig
import time
import uuid
import faulthandler
from pathlib import Path

HOOK = b"import os; os.environ.get('CRASHMOVES_AUTO') == '1' and __import__('crashmoves.automatic',fromlist=['start']).start()\n"


def configure(action):
    if sys.prefix == sys.base_prefix:
        raise SystemExit("Select a virtual environment")
    folder = Path(sysconfig.get_path("purelib")).resolve()
    if not folder.is_relative_to(Path(sys.prefix).resolve()):
        raise SystemExit("External package directory")
    path = folder / "crashmoves_auto.pth"
    if path.is_symlink() or (path.exists() and path.read_bytes() != HOOK):
        raise SystemExit("Refusing to replace an unrelated hook")
    if action == "arm" and not path.exists():
        with path.open("xb") as f:
            f.write(HOOK)
    if action == "disarm" and path.exists():
        path.unlink()
    return {"armed": path.is_file()}


def start():
    if faulthandler.is_enabled() or getattr(faulthandler, "_crashmoves", None):
        return
    try:
        from .capture import enable
        from .report import save, attribution
        from .cli import home

        base = home()
        base.mkdir(mode=0o700, parents=True, exist_ok=True)
        if os.name == "posix" and (
            base.stat().st_uid != os.getuid() or base.stat().st_mode & 0o077
        ):
            return
        directory = base / ("auto-" + uuid.uuid4().hex)
        directory.mkdir(mode=0o700)
        stream = (directory / "trace.txt").open("xb", buffering=0)
        faulthandler._crashmoves = stream
        native = enable(stream)
        save(
            directory / "start.json",
            dict(
                pid=os.getpid(),
                started=time.time(),
                platform=sys.platform,
                native=native,
                **attribution(os.environ),
            ),
        )
    except Exception:
        return
