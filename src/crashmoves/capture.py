"""Capture inside the faulting interpreter. No callbacks into Python on native faults."""

import faulthandler
import os
import sys
import traceback
import runpy
from pathlib import Path


def enable(stream):
    faulthandler.enable(file=stream, all_threads=True)
    dll = Path(__file__).with_name("crashmoves.dll")
    if sys.platform != "win32" or not dll.is_file():
        return False
    import ctypes
    import msvcrt

    helper = ctypes.WinDLL(str(dll), winmode=0x800)
    helper.start_watch.argtypes = [ctypes.c_void_p]
    if not helper.start_watch(msvcrt.get_osfhandle(stream.fileno())):
        raise RuntimeError("Native observer registration failed")
    return True


def main():
    directory = Path(sys.argv[1])
    stream = (directory / "trace.txt").open("xb", buffering=0)
    native = enable(stream)
    (directory / "capture").write_text("windows-x64" if native else "python")
    sys.argv = sys.argv[2:]
    try:
        if sys.argv[0] == "-m":
            sys.argv.pop(0)
            sys.path[0:0] = [os.getcwd()]
            runpy.run_module(sys.argv[0], run_name="__main__", alter_sys=True)
        else:
            sys.path[0:0] = [str(Path(sys.argv[0]).resolve().parent)]
            runpy.run_path(sys.argv[0], run_name="__main__")
    except Exception as exc:
        # No source lines, locals, or exception messages in the stored traceback.
        stream.write(("\nUnhandled Python " + type(exc).__name__ + "\n").encode())
        for f in reversed(traceback.extract_tb(exc.__traceback__)):
            stream.write(
                f'  File "{f.filename}", line {f.lineno} in {f.name}\n'.encode(
                    "utf8", "replace"
                )
            )
        raise


if __name__ == "__main__":
    main()
