"""Find the PC's own C++ compiler and run it with a clean environment."""

import ctypes
import os
import shutil
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_dll_lock = Lock()
_dll_users = 0


def _windows_compilers():
    for root in (
        "C:/msys64/ucrt64",
        "C:/msys64/mingw64",
        "C:/mingw64",
        "C:/ProgramData/mingw64/mingw64",
    ):
        yield Path(root) / "bin/g++.exe"
    if local := os.environ.get("LOCALAPPDATA"):
        # winget installs WinLibs here. A running app keeps its old PATH.
        packages = Path(local) / "Microsoft/WinGet/Packages"
        yield from sorted(packages.glob("BrechtSanders.WinLibs*/mingw*/bin/g++.exe"))


def find_compiler() -> str | None:
    if sys.platform == "darwin":
        # /usr/bin/clang++ is a stub that opens an installer without these tools.
        tools = subprocess.run(["xcode-select", "-p"], capture_output=True, check=False)
        return shutil.which("clang++") if tools.returncode == 0 else None
    if found := shutil.which("g++"):
        return found
    if sys.platform == "win32":
        return next((str(p) for p in _windows_compilers() if p.is_file()), None)
    return shutil.which("clang++")


def tool_environment(compiler: str | None = None) -> dict[str, str]:
    """Keep a packaged app's private libraries away from external programs."""
    env = os.environ.copy()
    if getattr(sys, "frozen", False) and sys.platform == "linux":
        original = env.pop("LD_LIBRARY_PATH_ORIG", None)
        env.pop("LD_LIBRARY_PATH", None)
        if original is not None:
            env["LD_LIBRARY_PATH"] = original
    if compiler and (folder := os.path.dirname(compiler)):
        # MinGW's cc1plus finds its DLLs through PATH.
        env["PATH"] = folder + os.pathsep + env.get("PATH", "")
    return env


@contextmanager
def external_programs():
    """Children must not inherit PyInstaller's DLL directory on Windows."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        yield
        return
    global _dll_users
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.SetDllDirectoryW.argtypes = [ctypes.c_wchar_p]
    kernel.SetDllDirectoryW.restype = ctypes.c_int
    # The setting belongs to the whole process, and sources compile in parallel.
    with _dll_lock:
        _dll_users += 1
        kernel.SetDllDirectoryW(None)
    try:
        yield
    finally:
        with _dll_lock:
            _dll_users -= 1
            if not _dll_users:
                kernel.SetDllDirectoryW(str(sys._MEIPASS))


def compile_native(command: list[str], folder: Path, *, timeout=180):
    """Compile inside a prepared folder. The caller explains a failed build."""
    with external_programs():
        return subprocess.run(
            command,
            cwd=folder,
            env=tool_environment(command[0]),
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            creationflags=NO_WINDOW,
            check=False,
        )
