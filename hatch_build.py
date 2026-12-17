import sys
import os
import sysconfig
import subprocess
import shutil
from pathlib import Path
from hatchling.builders.hooks.plugin.interface import BuildHookInterface


def compile_dll(source, target):
    target = Path(target).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    command = [
        "cl.exe",
        "/nologo",
        "/O2",
        "/MT",
        "/LD",
        "/W4",
        "/guard:cf",
        str(Path(source).resolve()),
        "/link",
        "/guard:cf",
        "/out:" + str(target),
    ]
    if not shutil.which("cl.exe"):
        finder = (
            Path(os.environ["ProgramFiles(x86)"])
            / "Microsoft Visual Studio/Installer/vswhere.exe"
        )
        vs = subprocess.check_output(
            [
                str(finder),
                "-latest",
                "-products",
                "*",
                "-requires",
                "Microsoft.VisualStudio.Component.VC.Tools.x86.x64",
                "-property",
                "installationPath",
            ],
            text=True,
        ).strip()
        vc = Path(vs) / "VC/Auxiliary/Build/vcvars64.bat"
        env = subprocess.check_output(
            'cmd.exe /d /c call "' + str(vc) + '" >nul && set',
            text=True,
            errors="replace",
        )
        settings = dict(
            s.split("=", 1)
            for s in env.splitlines()
            if "=" in s and not s.startswith("=")
        )
        command[0] = (
            shutil.which(
                "cl.exe",
                path=next(v for k, v in settings.items() if k.upper() == "PATH"),
            )
            or "cl.exe"
        )
    else:
        settings = os.environ.copy()
    subprocess.run(command, cwd=target.parent, env=settings, check=True, timeout=240)


class Native(BuildHookInterface):
    def initialize(self, version, build_data):
        if sys.platform == "win32" and sysconfig.get_platform() == "win-amd64":
            output = Path(self.root) / "build/native/crashmoves.dll"
            compile_dll(Path(self.root) / "native/watch.c", output)
            build_data["pure_python"] = False
            build_data["tag"] = "py3-none-win_amd64"
            build_data["force_include"][str(output)] = "crashmoves/crashmoves.dll"
