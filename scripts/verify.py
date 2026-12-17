"""Build from clean source and test the installed wheel outside the source tree."""

from pathlib import Path
import hashlib
import subprocess
import sys
import tempfile
import os
import zipfile
import tarfile
import tomllib
import json
import runpy
import re

root = Path(__file__).resolve().parents[1]
os.chdir(root)
version = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
if sys.argv[1:] != ["v" + version] or not re.fullmatch(r"\d+\.\d+\.\d+", version):
    raise SystemExit("Tag and package must match")
if subprocess.check_output(["git", "status", "--porcelain"]).strip():
    raise SystemExit("Dirty source")
out = root / "dist"
out.mkdir(exist_ok=True)
if any(out.iterdir()):
    raise SystemExit("Require fresh dist")


def call(*command, cwd=root):
    subprocess.run(list(map(str, command)), check=True, timeout=300, cwd=cwd)


with tempfile.TemporaryDirectory() as scratch:
    work = Path(scratch)
    probe = work / "check"
    probe.write_bytes(b"test")
    assert probe.read_bytes() == b"test"
    probe.rename(work / "renamed").unlink()
    call(
        "uv",
        "build",
        "--python",
        sys.executable,
        "--no-build-isolation",
        "--out-dir",
        out,
    )
    (wheel,) = out.glob("*.whl")
    (source,) = out.glob("*.tar.gz")
    with zipfile.ZipFile(wheel) as z, tarfile.open(source) as t:
        for p in Path("src/crashmoves").glob("*.py"):
            assert z.read(p.relative_to("src").as_posix()) == p.read_bytes()
            assert (
                t.extractfile("crashmoves-" + version + "/" + p.as_posix()).read()
                == p.read_bytes()
            )
        assert ("crashmoves/crashmoves.dll" in z.namelist()) == (os.name == "nt")
        for name in z.namelist() + t.getnames():
            assert not set(name.split("/")) & {
                "models",
                ".venv",
                ".git",
                "__pycache__",
                ".crashmoves",
            }
            assert not name.endswith((".dmp", ".jsonl", ".pdb", ".obj", ".log", ".pyc"))
    if os.name == "nt":
        dll = work / "probe.dll"
        runpy.run_path("hatch_build.py")["compile_dll"]("native/probe.c", dll)
        os.environ["CRASHMOVES_PROBE"] = str(dll)
    env = work / "clean"
    call("uv", "venv", "--python", sys.executable, env)
    python = env / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    call("uv", "pip", "install", "--python", python, "--no-index", wheel)
    os.environ.pop("PYTHONPATH", None)
    call(
        python,
        "-I",
        "-c",
        f"import crashmoves,importlib.metadata as m; assert crashmoves.__version__==m.version('crashmoves')=={version!r}",
        cwd=work,
    )
    call(python, "-m", "unittest", "discover", "-s", root / "tests", "-v", cwd=work)
    call(python, "-m", "crashmoves.cli", "gpu", cwd=work)
    call(python, "-m", "crashmoves.cli", "arm", cwd=work)
    check = dict(
        os.environ, CRASHMOVES_AUTO="1", CRASHMOVES_HOME=str(work / "automatic")
    )
    subprocess.run(
        [
            str(python),
            "-c",
            "import faulthandler as f; assert f.is_enabled() and f._crashmoves",
        ],
        env=check,
        cwd=work,
        check=True,
        timeout=60,
    )
    assert len(list((work / "automatic").glob("auto-*/start.json"))) == 1
    call(python, "-m", "crashmoves.cli", "disarm", cwd=work)
    subprocess.run(
        [
            str(python),
            "-c",
            "import faulthandler as f; assert not hasattr(f,'_crashmoves')",
        ],
        env=check,
        cwd=work,
        check=True,
        timeout=60,
    )
manifest = {
    "version": version,
    "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
    "files": {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (wheel, source)
    },
}
(out / "release-manifest.json").write_text(json.dumps(manifest, indent=2))
