"""Windows: sets the screen to 1920 x 1080 and its scaling, as in Windows' settings. For a CI machine.

  python win_scale.py 150"""
import ctypes, sys, time

STEPS = [100, 125, 150, 175, 200, 225]
u = ctypes.WinDLL("user32")
ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
mode = ctypes.create_string_buffer(220)                         # DEVMODEW
word, number = (lambda at: ctypes.c_ushort.from_buffer(mode, at)), (lambda at: ctypes.c_uint32.from_buffer(mode, at))
word(68).value = 220                                            # its size
u.EnumDisplaySettingsW(None, -1, mode)
number(172).value, number(176).value, number(72).value = 1920, 1080, 0x180000       # width, height; and that those are meant
print("resolution:", "ok" if u.ChangeDisplaySettingsW(mode, 0) == 0 else "not changed")
time.sleep(2)

def now():
    monitor, x, y = u.MonitorFromPoint(ctypes.c_longlong(0), 1), ctypes.c_uint(), ctypes.c_uint()
    ctypes.WinDLL("shcore").GetDpiForMonitor(ctypes.c_void_p(monitor), 0, ctypes.byref(x), ctypes.byref(y))
    return round(x.value / 96 * 100)

# there's no documented way: 0x9F takes how many steps it is from the recommended one (0)
u.SystemParametersInfoW(0x9F, 0, None, 1); time.sleep(2)
start, want = now(), int(sys.argv[1])
u.SystemParametersInfoW(0x9F, ctypes.c_uint((STEPS.index(want) - STEPS.index(start)) & 0xFFFFFFFF), None, 1); time.sleep(3)
print(f"the screen: {u.GetSystemMetrics(0)} x {u.GetSystemMetrics(1)} at {now()}% (recommended: {start}%)")
sys.exit(0 if now() == want else 1)
