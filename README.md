# CrashMoves

When several Python jobs run at once, a Windows error box rarely tells you which job failed. CrashMoves links a job ID and exit code to the Python call stack and, on Windows x64, the DLL frames from the faulting thread.

[CrashMoves on DanceFlow](https://kieransimkin.co.uk/danceflow/#crashmoves) · [Kieran Simkin](https://kieransimkin.co.uk/) · [DanceFlow source](https://github.com/kieransimkin/DanceFlow) · [Release downloads](https://github.com/kieransimkin/CrashMoves/releases) · [How we test](docs/qualification.md) · [Privacy](SECURITY.md)

![Diagram showing Python and native frames going to a private report and a separate issue summary](docs/architecture.svg)

## Try it in a virtual environment

Use Python 3.11 or later. Install from [PyPI](https://pypi.org/project/crashmoves/) with `python -m pip install crashmoves`. The Windows x64 wheel includes the native observer. The portable wheel provides Python-only capture elsewhere.

For an offline installation, download the matching wheel and SHA256SUMS.txt from the same GitHub release. Check its SHA-256 before installing.

```powershell
Get-FileHash .\crashmoves-0.1.1-py3-none-win_amd64.whl
python -m pip install .\crashmoves-0.1.1-py3-none-win_amd64.whl
crashmoves run --gpu --agent render --job take-12 .\render.py
crashmoves groups
```

Run scripts with their original arguments or use `crashmoves run -- -m package.module`. The supervisor prints a private directory and waits for the job to exit. Open trace.txt there. Use `crashmoves show DIRECTORY` to inspect the JSON and `crashmoves export DIRECTORY` to produce a small issue summary. Review that output before sharing. No report is uploaded automatically.

## Reading a crash

The Windows fixture raises a controlled write exception inside a DLL. Its stack starts with RaiseException, probe_leaf and probe_outer. The caller catches it and exits successfully. CrashMoves marks this as **observed-only**. A matching fatal Windows exit is **native-exit**. A Python exception with a traceback is **python-exception**. An exit without matching evidence remains **nonzero-exit**.

Native capture resolves matching exported function names locally. Other entries retain DLL offsets, PE build stamps, image size and function entry offsets for matching symbols offline. Private symbols and line numbers inside proprietary libraries may be unavailable. Capture is bounded to 64 frames and 32 selected exceptions. Fast termination, stack corruption, simultaneous faults or a replaced handler can prevent capture. Fingerprints ignore relocated image addresses. A shared fingerprint is a diagnostic clue, not proof of a common root cause.

## Jobs and notifications

- Explicit --agent and --job values take priority. Otherwise CrashMoves reads POTBOT_TASK_ID, POTBOT_JOB_ID, CLAUDE_CODE_SESSION_ID or CODEX_THREAD_ID when supplied. CLAUDECODE identifies a host without a session ID. Pass explicit IDs when a launcher strips variables. These labels describe provenance and provide no authentication.
- Run `crashmoves gpu` or add --gpu for NVIDIA driver, VRAM and CUDA driver capability before and after the process. These are snapshots. They cannot establish peak usage or the version of CUDA imported by a job.
- For local desktop events, install [VibeFlow](https://github.com/kieransimkin/VibeFlow) 0.3.1 in the same environment and use --vibeflow with an active receiver. A failed job sends a job.failed CUE containing only summary fields. A queue result does not prove a desktop notification was displayed.

## Optional automatic capture

Run `crashmoves arm` inside a dedicated virtual environment. Set CRASHMOVES_AUTO=1 in the environment of future agent jobs to enable its startup hook. This opens a private trace and start record per interpreter, including successful jobs. It skips interpreters with an existing fault handler. This mode cannot establish exit codes. Use supervised runs for exit correlation, notifications and GPU sampling. Run `crashmoves disarm` before `python -m pip uninstall crashmoves`. Removal refuses unrelated hook contents.

Reports stay under ~/.crashmoves or a private CRASHMOVES_HOME that you choose. Keep that directory out of source control and clean up records after investigation. Raw reports can contain filenames, session IDs and function names. The export excludes those fields, command lines and GPU details. Normal Python stderr remains visible to the job owner.

## Build and verify

Use a clean checkout with uv. On Windows install Visual Studio C++ x64 Build Tools and a Windows SDK. Run `uv sync --locked --dev --no-install-project`, then `uv run --no-sync python scripts/verify.py v0.1.1` with a fresh dist directory. The suite builds a source archive and a wheel, installs offline and tests a separate native fixture on Windows. GitHub Actions tests Python 3.11 and 3.14 on Windows and Linux. PyPI publishing requires a configured trusted publisher and CRASHMOVES_PUBLISH_PYPI=true.

MIT © 2026 Kieran Simkin
