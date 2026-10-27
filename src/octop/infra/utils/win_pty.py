"""Windows ConPTY (pseudoconsole) backend for the web terminal.

Wraps the Windows pseudoconsole API (Windows 10 1809+) in a small PTY-like
class: spawn an interactive console shell, stream its output, feed input,
resize and terminate. Used by :mod:`octop.api.routers.terminal` on Windows
where POSIX PTYs do not exist.

Import is safe on any platform — on non-Windows hosts :func:`available`
returns ``False`` and :class:`WinPty` raises :class:`WinPtyError`.
"""

from __future__ import annotations

import contextlib
import ctypes
import os
import subprocess
from typing import Any

_IS_WINDOWS = os.name == "nt"

if _IS_WINDOWS:  # pragma: no cover - only on Windows
    import msvcrt
    from ctypes import wintypes

    _kernel32: Any = ctypes.WinDLL("kernel32", use_last_error=True)

    class COORD(ctypes.Structure):
        _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

    class STARTUPINFOW(ctypes.Structure):
        _fields_ = [
            ("cb", wintypes.DWORD),
            ("lpReserved", wintypes.LPWSTR),
            ("lpDesktop", wintypes.LPWSTR),
            ("lpTitle", wintypes.LPWSTR),
            ("dwX", wintypes.DWORD),
            ("dwY", wintypes.DWORD),
            ("dwXSize", wintypes.DWORD),
            ("dwYSize", wintypes.DWORD),
            ("dwXCountChars", wintypes.DWORD),
            ("dwYCountChars", wintypes.DWORD),
            ("dwFillAttribute", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("wShowWindow", wintypes.WORD),
            ("cbReserved2", wintypes.WORD),
            ("lpReserved2", ctypes.POINTER(wintypes.BYTE)),
            ("hStdInput", wintypes.HANDLE),
            ("hStdOutput", wintypes.HANDLE),
            ("hStdError", wintypes.HANDLE),
        ]

    class STARTUPINFOEXW(ctypes.Structure):
        _fields_ = [("StartupInfo", STARTUPINFOW), ("lpAttributeList", ctypes.c_void_p)]

    class PROCESS_INFORMATION(ctypes.Structure):
        _fields_ = [
            ("hProcess", wintypes.HANDLE),
            ("hThread", wintypes.HANDLE),
            ("dwProcessId", wintypes.DWORD),
            ("dwThreadId", wintypes.DWORD),
        ]

    HPCON = ctypes.c_void_p

    # PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE — feed an HPCON to CreateProcessW.
    _PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE = 0x00020016
    _EXTENDED_STARTUPINFO_PRESENT = 0x00080000
    _CREATE_UNICODE_ENVIRONMENT = 0x00000400
    _STARTF_USESTDHANDLES = 0x00000100
    _WAIT_OBJECT_0 = 0x00000000

    _kernel32.CreatePipe.argtypes = [
        ctypes.POINTER(wintypes.HANDLE),
        ctypes.POINTER(wintypes.HANDLE),
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    _kernel32.CreatePipe.restype = wintypes.BOOL

    _kernel32.CreatePseudoConsole.argtypes = [
        COORD,
        wintypes.HANDLE,
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(HPCON),
    ]
    _kernel32.CreatePseudoConsole.restype = ctypes.c_long  # HRESULT

    _kernel32.ResizePseudoConsole.argtypes = [HPCON, COORD]
    _kernel32.ResizePseudoConsole.restype = ctypes.c_long

    _kernel32.ClosePseudoConsole.argtypes = [HPCON]
    _kernel32.ClosePseudoConsole.restype = None

    _kernel32.InitializeProcThreadAttributeList.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    _kernel32.InitializeProcThreadAttributeList.restype = wintypes.BOOL

    _kernel32.UpdateProcThreadAttribute.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    _kernel32.UpdateProcThreadAttribute.restype = wintypes.BOOL

    _kernel32.DeleteProcThreadAttributeList.argtypes = [ctypes.c_void_p]
    _kernel32.DeleteProcThreadAttributeList.restype = None

    _kernel32.CreateProcessW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.LPWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.BOOL,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.LPCWSTR,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    _kernel32.CreateProcessW.restype = wintypes.BOOL

    _kernel32.PeekNamedPipe.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
        ctypes.POINTER(wintypes.DWORD),
    ]
    _kernel32.PeekNamedPipe.restype = wintypes.BOOL

    _kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    _kernel32.WaitForSingleObject.restype = wintypes.DWORD

    _kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    _kernel32.GetExitCodeProcess.restype = wintypes.BOOL

    _kernel32.TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
    _kernel32.TerminateProcess.restype = wintypes.BOOL

    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL


class WinPtyError(RuntimeError):
    """ConPTY spawn / lifecycle failure, or running on a non-Windows host."""


def available() -> bool:
    """True when this host exposes the ConPTY API (Windows 10 1809+)."""
    if not _IS_WINDOWS:
        return False
    return hasattr(_kernel32, "CreatePseudoConsole")


def _win_error(prefix: str) -> WinPtyError:
    return WinPtyError(f"{prefix}: [WinError {ctypes.get_last_error()}]")


def _build_env_block(env: dict[str, str]) -> Any:
    """NUL-separated ``KEY=VALUE`` UTF-16 environment block (extra NUL at end)."""
    block = "".join(f"{k}={v}\0" for k, v in sorted(env.items())) + "\0"
    return ctypes.create_unicode_buffer(block)


def _clamp_dim(value: int) -> int:
    return max(1, min(int(value), 32767))


class WinPty:
    """One interactive console shell attached to a Windows pseudoconsole.

    Mirrors the slice of POSIX PTY semantics the terminal router needs:
    pollable non-blocking output reads, byte input, resize, and kill.
    """

    def __init__(
        self,
        argv: list[str],
        *,
        cwd: str | None = None,
        env: dict[str, str] | None = None,
        cols: int = 80,
        rows: int = 24,
    ) -> None:
        if not _IS_WINDOWS:  # pragma: no cover - defensive
            raise WinPtyError("WinPty requires Windows")
        self.pid = -1
        self._closed = False
        self._exit_code: int | None = None
        self._hpc: Any = None
        self._h_process: Any = None
        self._h_out_read: Any = None
        self._fd_in: int | None = None
        self._fd_out: int | None = None

        h_in_read, h_in_write = self._create_pipe()
        h_out_read, h_out_write = self._create_pipe()
        try:
            self._hpc = self._create_pseudoconsole(cols, rows, h_in_read, h_out_write)
        except Exception:
            for h in (h_in_read, h_in_write, h_out_read, h_out_write):
                self._close_handle(h)
            raise
        # The console owns these ends now; keep only our input write end and
        # output read end.
        self._close_handle(h_in_read)
        self._close_handle(h_out_write)

        try:
            proc_info = self._create_process(argv, cwd, env)
        except Exception:
            self._close_handle(h_in_write)
            self._close_handle(h_out_read)
            with contextlib.suppress(Exception):
                _kernel32.ClosePseudoConsole(self._hpc)
            self._hpc = None
            raise

        self._close_handle(proc_info.hThread)
        self._h_process = proc_info.hProcess
        self.pid = int(proc_info.dwProcessId)
        self._h_out_read = h_out_read
        # os.* owns these from here on (open_osfhandle takes ownership).
        # NOTE: use ``.value`` — ``int(c_void_p)`` misparses the raw buffer.
        self._fd_in = msvcrt.open_osfhandle(int(h_in_write.value), 0)
        self._fd_out = msvcrt.open_osfhandle(int(h_out_read.value), 0)

    # ── setup helpers ──────────────────────────────────────────────────────

    def _create_pipe(self) -> tuple[Any, Any]:
        h_read = wintypes.HANDLE()
        h_write = wintypes.HANDLE()
        if not _kernel32.CreatePipe(
            ctypes.byref(h_read), ctypes.byref(h_write), None, 0
        ):
            raise _win_error("CreatePipe failed")
        return h_read, h_write

    def _create_pseudoconsole(self, cols: int, rows: int, h_in: Any, h_out: Any) -> Any:
        hpc = HPCON()
        hr = _kernel32.CreatePseudoConsole(
            COORD(_clamp_dim(cols), _clamp_dim(rows)), h_in, h_out, 0, ctypes.byref(hpc)
        )
        if hr != 0:
            raise WinPtyError(f"CreatePseudoConsole failed: hr=0x{hr & 0xFFFFFFFF:08X}")
        return hpc

    def _create_process(
        self, argv: list[str], cwd: str | None, env: dict[str, str] | None
    ) -> Any:
        cmdline = subprocess.list2cmdline(argv)
        size = ctypes.c_size_t(0)
        _kernel32.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
        attr_buf = ctypes.create_string_buffer(size.value)
        if not _kernel32.InitializeProcThreadAttributeList(
            attr_buf, 1, 0, ctypes.byref(size)
        ):
            raise _win_error("InitializeProcThreadAttributeList failed")
        try:
            if not _kernel32.UpdateProcThreadAttribute(
                attr_buf,
                0,
                _PROC_THREAD_ATTRIBUTE_PSEUDOCONSOLE,
                self._hpc,
                ctypes.sizeof(HPCON),
                None,
                None,
            ):
                raise _win_error("UpdateProcThreadAttribute failed")

            si = STARTUPINFOEXW()
            si.StartupInfo.cb = ctypes.sizeof(STARTUPINFOEXW)
            # NULL std handles: the pseudoconsole provides CONIN$/CONOUT$.
            si.StartupInfo.dwFlags |= _STARTF_USESTDHANDLES
            si.lpAttributeList = ctypes.cast(attr_buf, ctypes.c_void_p)

            flags = _EXTENDED_STARTUPINFO_PRESENT
            env_ptr: Any = None
            if env is not None:
                flags |= _CREATE_UNICODE_ENVIRONMENT
                env_ptr = ctypes.cast(_build_env_block(env), ctypes.c_void_p)

            proc_info = PROCESS_INFORMATION()
            cmd_buf = ctypes.create_unicode_buffer(cmdline)
            ok = _kernel32.CreateProcessW(
                None,
                ctypes.cast(cmd_buf, wintypes.LPWSTR),
                None,
                None,
                False,  # bInheritHandles MUST be False or the child keeps the
                # parent's std handles instead of the pseudoconsole ones.
                flags,
                env_ptr,
                cwd,
                ctypes.byref(si),
                ctypes.byref(proc_info),
            )
            if not ok:
                raise _win_error("CreateProcessW failed")
            return proc_info
        finally:
            _kernel32.DeleteProcThreadAttributeList(attr_buf)

    # ── PTY-like API (mirrors the posix master fd usage in terminal.py) ───

    def read_available(self, max_bytes: int = 65536) -> bytes | None:
        """Return pending output, ``None`` when none is ready, ``b""`` on EOF."""
        if self._fd_out is None or self._closed:
            return b""
        avail = wintypes.DWORD()
        if not _kernel32.PeekNamedPipe(
            self._h_out_read, None, 0, None, ctypes.byref(avail), None
        ):
            return b""  # broken pipe → EOF
        if avail.value == 0:
            return None
        try:
            return os.read(self._fd_out, min(int(avail.value), max_bytes))
        except OSError:
            return b""

    def write(self, data: bytes) -> None:
        if self._fd_in is None or self._closed:
            raise WinPtyError("pseudoconsole input is closed")
        view = memoryview(data)
        while view:
            written = os.write(self._fd_in, view)
            view = view[written:]

    def resize(self, cols: int, rows: int) -> None:
        if self._hpc is None or self._closed:
            return
        hr = _kernel32.ResizePseudoConsole(
            self._hpc, COORD(_clamp_dim(cols), _clamp_dim(rows))
        )
        if hr != 0:  # non-fatal: keep the session usable
            raise WinPtyError(f"ResizePseudoConsole failed: hr=0x{hr & 0xFFFFFFFF:08X}")

    # ── process lifecycle (duck-types subprocess.Popen for terminal.py) ───

    def poll(self) -> int | None:
        if self._exit_code is not None:
            return self._exit_code
        if self._h_process is None:
            return self._exit_code
        result = _kernel32.WaitForSingleObject(self._h_process, 0)
        if result != _WAIT_OBJECT_0:
            return None
        code = wintypes.DWORD()
        if _kernel32.GetExitCodeProcess(self._h_process, ctypes.byref(code)):
            self._exit_code = int(code.value)
        else:  # pragma: no cover - defensive
            self._exit_code = -1
        return self._exit_code

    def wait(self, timeout: float | None = None) -> int:
        if self._h_process is not None and self._exit_code is None:
            ms = 0xFFFFFFFF if timeout is None else int(max(timeout, 0) * 1000)
            _kernel32.WaitForSingleObject(self._h_process, ms)
        code = self.poll()
        return code if code is not None else -1

    def terminate_tree(self, exit_code: int = 1) -> None:
        """Kill the shell (and its attached console session)."""
        if self._h_process is None or self._exit_code is not None:
            return
        _kernel32.TerminateProcess(self._h_process, exit_code)
        self.wait(2.0)

    def close(self) -> None:
        """Release every OS resource. Idempotent."""
        if self._closed:
            return
        self._closed = True
        if self.poll() is None:
            with contextlib.suppress(Exception):
                self.terminate_tree()
        # Drain leftover output so ClosePseudoConsole cannot block on a full
        # output pipe nobody reads any more.
        with contextlib.suppress(Exception):
            for _ in range(64):
                if self.read_available() is None:
                    break
        if self._fd_in is not None:
            with contextlib.suppress(OSError):
                os.close(self._fd_in)
            self._fd_in = None
        if self._fd_out is not None:
            with contextlib.suppress(OSError):
                os.close(self._fd_out)
            self._fd_out = None
        self._h_out_read = None
        if self._hpc is not None:
            with contextlib.suppress(Exception):
                _kernel32.ClosePseudoConsole(self._hpc)
            self._hpc = None
        if self._h_process is not None:
            with contextlib.suppress(Exception):
                _kernel32.CloseHandle(self._h_process)
            self._h_process = None

    @staticmethod
    def _close_handle(handle: Any) -> None:
        if handle:
            with contextlib.suppress(Exception):
                _kernel32.CloseHandle(handle)
