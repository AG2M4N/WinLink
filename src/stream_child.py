"""A program WinLink runs for itself (Sunshine, Moonlight). It ends when WinLink does, even if WinLink crashes."""

import concurrent.futures
import ctypes
import os
import signal
import subprocess
import sys
import threading
import time

IS_WIN = sys.platform == "win32"
IS_LINUX = sys.platform.startswith("linux")


# Linux ends a program when the thread that started it does (PR_SET_PDEATHSIG), not only when WinLink does: so all of them are
# started by one thread, which stays.
_starter = concurrent.futures.ThreadPoolExecutor(1, "starts programs")


class Child:
    """Started right away. mark: a file where its number is kept, so a WinLink that crashed (Mac) is tidied up after.
    goodbye: Windows has no signal that asks a program to end, so this says it in its own way: goodbye(number) -> True if it was heard."""

    def __init__(self, command, folder, mark=None, env=None, output=None, hidden=True, goodbye=None):
        self.mark, self.goodbye = mark, goodbye
        clear(mark, command[0])
        more = {}
        if IS_WIN:
            more["creationflags"] = 0x08000000 if hidden else 0                # no console window
        elif IS_LINUX:
            more["preexec_fn"] = _with_parent                                 # noqa: PLW1509  (one call into libc)
        self.proc = _starter.submit(subprocess.Popen, command, cwd=folder, env={**os.environ, **(env or {})}, stdin=subprocess.DEVNULL,
                                    stdout=output or subprocess.DEVNULL, stderr=subprocess.STDOUT if output else subprocess.DEVNULL, **more).result()
        if IS_WIN:
            _in_our_job(self.proc)
        if mark:
            with open(mark, "w", encoding="ascii") as f:
                f.write(str(self.proc.pid))

    @property
    def running(self):
        return self.proc.poll() is None

    def stop(self, patience=4):
        """Asks it to end, then ends it."""
        if self.running:
            if not (IS_WIN and self.goodbye and self.goodbye(self.proc.pid)):
                self.proc.terminate()
            try:
                self.proc.wait(patience)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait(5)
        if self.mark:
            try:
                os.remove(self.mark)
            except OSError:
                pass

    def watch(self, ended):
        """ended(code), on a thread of its own, when it's over."""
        threading.Thread(target=lambda: ended(self.proc.wait()), daemon=True, name=f"{os.path.basename(self.proc.args[0])} ends").start()


def clear(mark, program):
    """Ends the one an earlier WinLink left behind, if that number still is this program."""
    if not mark or IS_WIN:                       # (Windows ends it with WinLink)
        return
    try:
        with open(mark, encoding="ascii") as f:
            pid = int(f.read())
        now = subprocess.run(["ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout
        if os.path.basename(program) in now:
            os.kill(pid, signal.SIGTERM)
            for _ in range(30):
                time.sleep(0.1)
                os.kill(pid, 0)
            os.kill(pid, signal.SIGKILL)
    except (OSError, ValueError, subprocess.SubprocessError):
        pass


def tell_windows(pid, message, value=0, kind=None):
    """Windows: sends a message to a program's windows: the ones one can see, or those of one kind. True if there were any."""
    u, P = ctypes.WinDLL("user32"), ctypes.c_void_p
    each = ctypes.WINFUNCTYPE(ctypes.c_int, P, P)
    u.EnumWindows.argtypes = [each, P]
    u.GetWindowThreadProcessId.argtypes = [P, ctypes.POINTER(ctypes.c_ulong)]
    u.GetClassNameW.argtypes = [P, ctypes.c_wchar_p, ctypes.c_int]
    u.IsWindowVisible.argtypes = [P]
    u.PostMessageW.argtypes = [P, ctypes.c_uint, P, P]
    told = []

    def look(window, _):
        owner, name = ctypes.c_ulong(), ctypes.create_unicode_buffer(200)
        u.GetWindowThreadProcessId(window, ctypes.byref(owner))
        if owner.value == pid:
            u.GetClassNameW(window, name, 200)
            if (name.value == kind if kind else u.IsWindowVisible(window)) and u.PostMessageW(window, message, value, 0):
                told.append(window)
        return 1
    u.EnumWindows(each(look), None)
    return bool(told)


def _with_parent():
    ctypes.CDLL("libc.so.6").prctl(1, signal.SIGTERM)                         # PR_SET_PDEATHSIG


_job = None


def _in_our_job(proc):
    """Windows: everything in this "job" ends when its last handle closes, and only WinLink has one."""
    global _job
    k, P = ctypes.WinDLL("kernel32"), ctypes.c_void_p
    k.CreateJobObjectW.restype = P
    k.SetInformationJobObject.argtypes = [P, ctypes.c_int, P, ctypes.c_ulong]
    k.AssignProcessToJobObject.argtypes = [P, P]
    if _job is None:
        _job = k.CreateJobObjectW(None, None)
        limits = (ctypes.c_byte * 144)()                                      # JOBOBJECT_EXTENDED_LIMIT_INFORMATION (64 bit)
        ctypes.c_uint32.from_buffer(limits, 16).value = 0x2000 | 0x1000       # KILL_ON_JOB_CLOSE, SILENT_BREAKAWAY_OK: what it starts may stay
        k.SetInformationJobObject(_job, 9, limits, 144)
    k.AssignProcessToJobObject(_job, int(proc._handle))
