"""Keep private evidence separate from the small issue export."""

import hashlib
import json
import os
import re
import subprocess
import shutil
import sys
import csv
import time
from pathlib import Path


def attribution(env, agent=None, job=None):
    if agent or job:
        return {"agent": agent or "manual", "job": job}
    for name, key in [
        ("potbot", "POTBOT_TASK_ID"),
        ("potbot", "POTBOT_JOB_ID"),
        ("claude-code", "CLAUDE_CODE_SESSION_ID"),
        ("codex", "CODEX_THREAD_ID"),
    ]:
        if env.get(key):
            return {"agent": name, "job": env[key][:160]}
    return {"agent": "claude-code" if env.get("CLAUDECODE") else "python", "job": None}


def gpu():
    # Never run an executable selected from the job's working directory on Windows.
    exe = (
        Path(os.environ["SystemRoot"]) / "System32/nvidia-smi.exe"
        if sys.platform == "win32"
        else shutil.which("nvidia-smi")
    )
    try:
        if not exe or not Path(exe).is_file():
            return {"status": "unavailable"}

        def query(*opts):
            return subprocess.check_output(
                [str(exe), *opts], stderr=subprocess.DEVNULL, text=True, timeout=4
            )

        rows = csv.reader(
            query(
                "--query-gpu=name,driver_version,memory.used,memory.total",
                "--format=csv,noheader,nounits",
            ).splitlines(),
            skipinitialspace=True,
        )
        devices = [
            dict(name=n, driver=d, used_mib=int(u), total_mib=int(t))
            for n, d, u, t in rows
        ]
        version = re.search(r"CUDA Version:\s*([\d.]+)", query())
        return dict(
            status="sampled" if devices else "unavailable",
            devices=devices,
            driver_cuda_max=version[1] if version else None,
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"status": "unavailable"}


def evidence(trace, exit_code):
    blocks = trace.split("Native x64 first-chance exception ")
    native = []
    for block in blocks[1:]:
        code = re.match(r"0x[0-9a-f]{8}", block)
        if not code:
            continue
        frames = re.findall(
            r"^  #\d+ 0x[0-9a-f]+ ([^\r\n]+?)\+(0x[0-9a-f]+) \(PE ([0-9a-f]+) size ([0-9a-f]+)\) function RVA (0x[0-9a-f]+) *([^\r\n]*)",
            block,
            re.M,
        )
        native.append(
            {
                "code": code[0],
                "frames": [
                    dict(
                        zip(
                            ("module", "offset", "stamp", "size", "entry", "export"),
                            row,
                        )
                    )
                    for row in frames
                ],
            }
        )
    lines = re.findall(r'^  File "([^"\n]+)", line (\d+) in (.+)$', trace, re.M)
    exc = re.findall(r"^Unhandled Python (\w+)", trace, re.M)
    matching = [
        event for event in native if int(event["code"], 16) == (exit_code & 0xFFFFFFFF)
    ]
    last = matching[-1] if matching else native[-1] if native else None
    if exc:
        kind = "python-exception"
    elif matching:
        kind = "native-exit"
    elif exit_code:
        kind = "nonzero-exit"
    elif trace:
        kind = "observed-only"
    else:
        kind = "success"
    basis = [kind, exit_code, exc[-1:] or None]
    if last and not exc and (matching or not exit_code):
        basis.extend(
            [
                last["code"],
                [
                    (f["module"].lower(), f["stamp"], f["offset"])
                    for f in last["frames"][:8]
                ],
            ]
        )
    elif lines:
        basis.append(
            [
                (Path(f).name, n, fn)
                for f, n, fn in lines[-8:]
                if not f.startswith("<frozen")
            ]
        )
    key = (
        hashlib.sha256(json.dumps(basis).encode()).hexdigest()[:20]
        if trace or exit_code
        else None
    )
    return dict(kind=kind, fingerprint=key, native=native, python_frames=len(lines))


def public(r):
    # Reconstruct a strict allowlist. Never pass arbitrary text from a report through.
    kind = r["kind"]
    if kind not in {
        "success",
        "nonzero-exit",
        "observed-only",
        "python-exception",
        "native-exit",
    }:
        raise ValueError("Invalid outcome")
    key = r["fingerprint"]
    if key is not None and not re.fullmatch("[a-f0-9]{20}", key):
        raise ValueError("Invalid fingerprint")
    return {
        "schema": 1,
        "kind": kind,
        "fingerprint": key,
        "exit_code": int(r["exit_code"]),
        "python_frames": int(r["python_frames"]),
        "native_events": len(r["native"]),
        "native_frame_counts": [len(e["frames"]) for e in r["native"]],
        "platform": r["platform"]
        if r["platform"] in ("win32", "linux", "darwin")
        else "other",
    }


def save(path, record):
    tmp = path.with_suffix(".tmp")
    with tmp.open("x", encoding="utf8") as f:
        json.dump(record, f, indent=2)
    tmp.replace(path)


def notify(record, timeout=4):
    try:
        from danceflow_vibeflow import moves

        name = "CrashMoves"
        if not moves.ensure_service(producer=name):
            return "unavailable"
        until = time.monotonic() + timeout
        while not moves.has_subscribers(producer=name, assets=True):
            if time.monotonic() >= until:
                return "no-subscriber"
            time.sleep(0.1)
        ok = moves.publish_bytes(
            json.dumps(public(record)).encode(),
            name="crash-" + record["fingerprint"] + ".json",
            producer=name,
            kind="data",
            stage="final",
            media_type="application/json",
        )
        return "submitted" if ok else "declined"
    except Exception:
        return "unavailable"
