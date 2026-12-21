"""Wait for the configured Windows game process, then stop only our server."""

import ctypes
from ctypes import wintypes
import os
from pathlib import Path
import threading


class GameProcess:
    def __init__(self, kernel, handle):
        self.kernel, self.handle = kernel, handle

    def exited(self):
        result = self.kernel.WaitForSingleObject(self.handle, 0)
        if result == 0xFFFFFFFF:
            raise ctypes.WinError(ctypes.get_last_error())
        return result == 0

    def close(self):
        self.kernel.CloseHandle(self.handle)


def find_game(executable):
    """Retain a process handle to avoid confusing a recycled PID with this game."""
    if os.name != "nt":
        raise OSError("Game lifecycle monitoring requires Windows")
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)

    class Entry(ctypes.Structure):
        _fields_ = [
            ("dwSize", wintypes.DWORD),
            ("cntUsage", wintypes.DWORD),
            ("th32ProcessID", wintypes.DWORD),
            ("th32DefaultHeapID", ctypes.c_size_t),
            ("th32ModuleID", wintypes.DWORD),
            ("cntThreads", wintypes.DWORD),
            ("th32ParentProcessID", wintypes.DWORD),
            ("pcPriClassBase", wintypes.LONG),
            ("dwFlags", wintypes.DWORD),
            ("szExeFile", wintypes.WCHAR * 260),
        ]

    signatures = {
        "CreateToolhelp32Snapshot": ([wintypes.DWORD, wintypes.DWORD], wintypes.HANDLE),
        "Process32FirstW": ([wintypes.HANDLE, ctypes.POINTER(Entry)], wintypes.BOOL),
        "Process32NextW": ([wintypes.HANDLE, ctypes.POINTER(Entry)], wintypes.BOOL),
        "OpenProcess": ([wintypes.DWORD, wintypes.BOOL, wintypes.DWORD], wintypes.HANDLE),
        "QueryFullProcessImageNameW": (
            [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)],
            wintypes.BOOL,
        ),
        "WaitForSingleObject": ([wintypes.HANDLE, wintypes.DWORD], wintypes.DWORD),
        "CloseHandle": ([wintypes.HANDLE], wintypes.BOOL),
    }
    for name, (arguments, result) in signatures.items():
        function = getattr(kernel, name)
        function.argtypes, function.restype = arguments, result
    snapshot = kernel.CreateToolhelp32Snapshot(2, 0)
    if snapshot == ctypes.c_void_p(-1).value:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        entry = Entry()
        entry.dwSize = ctypes.sizeof(Entry)
        present = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while present:
            if entry.szExeFile.lower() == Path(executable).name.lower():
                handle = kernel.OpenProcess(0x100000 | 0x1000, False, entry.th32ProcessID)
                if not handle:
                    raise ctypes.WinError(ctypes.get_last_error())
                retained = False
                try:
                    name = ctypes.create_unicode_buffer(32768)
                    length = wintypes.DWORD(len(name))
                    if not kernel.QueryFullProcessImageNameW(handle, 0, name, ctypes.byref(length)):
                        raise ctypes.WinError(ctypes.get_last_error())
                    if os.path.normcase(os.path.abspath(name.value)) == os.path.normcase(
                        os.path.abspath(executable)
                    ):
                        retained = True
                        return GameProcess(kernel, handle)
                finally:
                    if not retained:
                        kernel.CloseHandle(handle)
            present = kernel.Process32NextW(snapshot, ctypes.byref(entry))
        error = ctypes.get_last_error()
        if error != 18:  # ERROR_NO_MORE_FILES
            raise ctypes.WinError(error)
        return None
    finally:
        kernel.CloseHandle(snapshot)


def monitor(executable, shutdown, stop, finder=find_game, log=print, interval=0.5):
    game = None
    try:
        log("Lifecycle: waiting for DiRT Rally; server will stop after that game exits.")
        while not stop.is_set():
            if game is None:
                game = finder(executable)
                if game:
                    log("Lifecycle: game detected; monitoring its process handle.")
            elif game.exited():
                log("Lifecycle: game closed; stopping this DR1 server.")
                shutdown()
                return
            stop.wait(interval)
    except OSError as error:
        log(f"Lifecycle monitoring unavailable: {error}. Server remains running; stop with Ctrl+C.")
    finally:
        if game:
            game.close()


def start_monitor(executable, shutdown):
    stop = threading.Event()
    thread = threading.Thread(
        target=monitor,
        args=(executable, shutdown, stop),
        kwargs={"log": lambda message: print(message, flush=True)},
        daemon=True,
    )
    thread.start()
    return stop, thread
