import os
import shutil
import signal
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from .model import Context, Evidence, Status
from .workspace import artifact


@dataclass(frozen=True)
class Execution:
    argv: tuple[str, ...]
    exit_code: int | None
    status: Status
    stdout: Path
    stderr: Path
    artifacts: tuple[Evidence, ...]
    detail: str | None = None

    def record(self) -> dict:
        return {
            "argv": list(self.argv),
            "exit_code": self.exit_code,
            "status": self.status,
            "detail": self.detail,
        }

    def text(self) -> str:
        if self.stdout.stat().st_size > 32 * 1024 * 1024:
            raise ValueError("Native stdout exceeds 32 MiB parsing budget; raw evidence retained")
        return self.stdout.read_text(encoding="utf-8", errors="replace")


class CommandRunner(Protocol):
    def run(self, context: Context, argv: tuple[str, ...], label: str) -> Execution: ...


class Runner:
    def run(self, context: Context, argv: tuple[str, ...], label: str) -> Execution:
        stdout, stderr = (context.output / f"{label}.{suffix}" for suffix in ("stdout", "stderr"))
        home = context.output / "runtime-home"
        home.mkdir(exist_ok=True)
        env = {
            key: os.environ[key]
            for key in (
                "PATH",
                "SYSTEMROOT",
                "WINDIR",
                "COMSPEC",
                "PATHEXT",
                "LD_LIBRARY_PATH",
                "VIRTUAL_ENV",
            )
            if key in os.environ
        }
        env.update(
            {
                "HOME": str(home),
                "USERPROFILE": str(home),
                "PYTHONHASHSEED": "0",
                "PYTHONPYCACHEPREFIX": str(home / "pycache"),
                "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
                "PYTHONDONTWRITEBYTECODE": "1",
                "TZ": "UTC",
                "LC_ALL": "C.UTF-8",
                "NO_COLOR": "1",
            }
        )
        code, detail = None, None
        status: Status = "completed"
        with stdout.open("wb") as out, stderr.open("wb") as err:
            try:
                executable = shutil.which(argv[0], path=env.get("PATH"))
                if executable is None:
                    raise FileNotFoundError(argv[0])
                process = subprocess.Popen(
                    (executable, *argv[1:]),
                    cwd=context.root,
                    env=env,
                    stdout=out,
                    stderr=err,
                    start_new_session=os.name != "nt",
                )
                job = WindowsJob(process) if os.name == "nt" else None
                try:
                    code = process.wait(timeout=context.timeout)
                except subprocess.TimeoutExpired:
                    if os.name != "nt":
                        try:
                            os.killpg(process.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    elif job is not None:
                        job.terminate()
                    process.wait()
                    status, detail = "timeout", f"Exceeded {context.timeout}s"
                finally:
                    if job is not None:
                        job.close()
            except FileNotFoundError as exc:
                status, detail = "unavailable", str(exc)
            except OSError as exc:
                status, detail = "error", str(exc)
        return Execution(
            argv,
            code,
            status,
            stdout,
            stderr,
            (artifact(context.output, stdout), artifact(context.output, stderr)),
            detail,
        )


class WindowsJob:
    def __init__(self, process: subprocess.Popen) -> None:
        import ctypes
        from ctypes import wintypes

        self.api = ctypes.WinDLL("kernel32", use_last_error=True)
        self.api.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
        self.api.CreateJobObjectW.restype = wintypes.HANDLE
        self.api.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
        self.api.AssignProcessToJobObject.restype = wintypes.BOOL
        self.api.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
        self.api.TerminateJobObject.restype = wintypes.BOOL
        self.api.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.api.CloseHandle.restype = wintypes.BOOL
        self.handle = self.api.CreateJobObjectW(None, None)
        if not self.handle:
            process.kill()
            process.wait()
            raise ctypes.WinError(ctypes.get_last_error())
        if not self.api.AssignProcessToJobObject(self.handle, getattr(process, "_handle")):
            error = ctypes.WinError(ctypes.get_last_error())
            self.close()
            process.kill()
            process.wait()
            raise error

    def terminate(self) -> None:
        import ctypes

        if not self.api.TerminateJobObject(self.handle, 1):
            raise ctypes.WinError(ctypes.get_last_error())

    def close(self) -> None:
        self.api.CloseHandle(self.handle)
