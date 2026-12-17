"""CrashMoves command line."""

import argparse
import json
import os
import sys
import subprocess
import time
import uuid
import collections
from pathlib import Path
from . import __version__
from .report import attribution, evidence, gpu, notify, public, save


def home():
    return (
        Path(os.environ.get("CRASHMOVES_HOME", Path.home() / ".crashmoves"))
        .expanduser()
        .resolve()
    )


def supervise(args):
    target = args.target
    if target[:1] == ["--"]:
        target = target[1:]
    if not target or (target[0] == "-m" and len(target) < 2):
        raise SystemExit("Supply a script or -- -m module")
    root = home()
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix" and (
        root.stat().st_mode & 0o077 or root.stat().st_uid != os.getuid()
    ):
        raise SystemExit("Choose a private CRASHMOVES_HOME directory")
    directory = root / uuid.uuid4().hex
    directory.mkdir(mode=0o700)
    print("CrashMoves report", directory, file=sys.stderr, flush=True)
    record = dict(
        schema=1,
        version=__version__,
        platform=sys.platform,
        python=sys.version.split()[0],
        started=time.time(),
        **attribution(os.environ, args.agent, args.job),
    )
    if args.gpu:
        record["gpu_before"] = gpu()
    env = dict(os.environ, PYTHON_CRASH_WATCH_DISABLE="1", CRASHMOVES_AUTO="0")
    child = subprocess.Popen(
        [sys.executable, "-m", "crashmoves.capture", str(directory), *target], env=env
    )
    record["pid"] = child.pid
    save(directory / "start.json", record)
    try:
        status = child.wait()
    except KeyboardInterrupt:
        try:
            status = child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.terminate()
            status = child.wait()
    record.update(exit_code=status, ended=time.time())
    if args.gpu:
        record["gpu_after"] = gpu()
    path = directory / "trace.txt"
    text = ""
    if path.is_file():
        with path.open("rb") as f:
            f.seek(max(0, path.stat().st_size - 4_000_000))
            text = f.read().decode("utf8", "replace")
    marker = directory / "capture"
    record["capture"] = marker.read_text() if marker.exists() else "failed"
    record.update(evidence(text, status))
    save(directory / "report.json", record)
    if args.vibeflow and status:
        record["vibeflow"] = notify(record)
        save(directory / "report.json", record)
    return 128 - status if status < 0 else status


def main():
    p = argparse.ArgumentParser(prog="crashmoves")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)
    run = sub.add_parser("run", help="supervise a Python script or -- -m module")
    run.add_argument("--agent")
    run.add_argument("--job")
    run.add_argument("--gpu", action="store_true")
    run.add_argument("--vibeflow", action="store_true")
    run.add_argument("target", nargs=argparse.REMAINDER)
    sub.add_parser("groups", help="count matching incidents")
    sub.add_parser("gpu", help="inspect local NVIDIA telemetry")
    for name in ("export", "show"):
        sub.add_parser(name).add_argument("report", type=Path)
    for name in ("arm", "disarm"):
        sub.add_parser(
            name, help="configure optional startup capture in this virtual environment"
        )
    args = p.parse_args()
    if args.cmd in ("arm", "disarm"):
        from .automatic import configure

        print(json.dumps(configure(args.cmd)))
        return 0
    if args.cmd == "run":
        return supervise(args)
    if args.cmd == "groups":
        counts = collections.Counter()
        for f in home().glob("*/report.json"):
            key = json.loads(f.read_text(encoding="utf8"))["fingerprint"]
            if key:
                counts[key] += 1
        for path in home().glob("auto-*/trace.txt"):
            if path.stat().st_size:
                with path.open("rb") as f:
                    f.seek(max(0, path.stat().st_size - 4_000_000))
                    key = evidence(f.read().decode("utf8", "replace"), 0)["fingerprint"]
                    if key:
                        counts[key] += 1
        result = dict(counts.most_common())
    elif args.cmd == "gpu":
        result = gpu()
    else:
        path = args.report
        if path.is_dir():
            path = path / "report.json"
        result = json.loads(path.read_text(encoding="utf8"))
        if args.cmd == "export":
            result = public(result)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
