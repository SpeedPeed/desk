"""Turn the invisible virtual monitor (Virtual Display Driver) on/off.
usage: python vscreen.py on|off|status
on  = extend the desktop onto it, placed diagonally top-left of the primary screen
      (touching only at a corner, so the user's mouse practically never strays onto it).
"""
import sys, ctypes
from ctypes import wintypes as W

U = ctypes.windll.user32

class DD(ctypes.Structure):
    _fields_ = [("cb", W.DWORD), ("DeviceName", W.WCHAR * 32), ("DeviceString", W.WCHAR * 128),
                ("StateFlags", W.DWORD), ("DeviceID", W.WCHAR * 128), ("DeviceKey", W.WCHAR * 128)]

class DEVMODE(ctypes.Structure):
    _fields_ = [("dmDeviceName", W.WCHAR * 32), ("dmSpecVersion", W.WORD), ("dmDriverVersion", W.WORD),
                ("dmSize", W.WORD), ("dmDriverExtra", W.WORD), ("dmFields", W.DWORD),
                ("dmPositionX", W.LONG), ("dmPositionY", W.LONG), ("dmDisplayOrientation", W.DWORD),
                ("dmDisplayFixedOutput", W.DWORD), ("dmColor", ctypes.c_short), ("dmDuplex", ctypes.c_short),
                ("dmYResolution", ctypes.c_short), ("dmTTOption", ctypes.c_short), ("dmCollate", ctypes.c_short),
                ("dmFormName", W.WCHAR * 32), ("dmLogPixels", W.WORD), ("dmBitsPerPel", W.DWORD),
                ("dmPelsWidth", W.DWORD), ("dmPelsHeight", W.DWORD), ("dmDisplayFlags", W.DWORD),
                ("dmDisplayFrequency", W.DWORD), ("dmICMMethod", W.DWORD), ("dmICMIntent", W.DWORD),
                ("dmMediaType", W.DWORD), ("dmDitherType", W.DWORD), ("dmReserved1", W.DWORD),
                ("dmReserved2", W.DWORD), ("dmPanningWidth", W.DWORD), ("dmPanningHeight", W.DWORD)]

DM_POSITION, DM_BITSPERPEL, DM_PELSWIDTH, DM_PELSHEIGHT, DM_DISPLAYFREQUENCY = 0x20, 0x40000, 0x80000, 0x100000, 0x400000
CDS_UPDATEREGISTRY, CDS_NORESET = 0x1, 0x10000000
ATTACHED = 0x1


def find():
    i = 0
    while True:
        d = DD(); d.cb = ctypes.sizeof(d)
        if not U.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
            return None
        if "Virtual Display" in d.DeviceString:
            return d
        i += 1


def apply(name, dm, flags):
    r = U.ChangeDisplaySettingsExW(name, ctypes.byref(dm) if dm else None, None, flags, None)
    if r != 0:
        raise SystemExit(f"ChangeDisplaySettingsEx failed: {r}")
    U.ChangeDisplaySettingsExW(None, None, None, 0, None)  # commit


def main(cmd):
    d = find()
    if not d:
        raise SystemExit("Virtual Display Driver not installed")
    on = bool(d.StateFlags & ATTACHED)
    if cmd == "status":
        return f"{d.DeviceName} {'on' if on else 'off'}"  # returned, not printed: desk's stdout is JSON-RPC
    dm = DEVMODE(); dm.dmSize = ctypes.sizeof(dm)
    if cmd == "on":
        if not on:  # the legacy API cannot attach an IddCx display; "extend" topology can
            import subprocess, time
            subprocess.run(["DisplaySwitch.exe", "/extend"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); time.sleep(3)
        dm.dmFields = DM_POSITION | DM_PELSWIDTH | DM_PELSHEIGHT | DM_BITSPERPEL | DM_DISPLAYFREQUENCY
        dm.dmPelsWidth, dm.dmPelsHeight, dm.dmBitsPerPel, dm.dmDisplayFrequency = 1920, 1080, 32, 30
        dm.dmPositionX, dm.dmPositionY = -1920, -1080  # diagonal: corner contact only
    else:  # off = detach (zero size)
        dm.dmFields = DM_POSITION | DM_PELSWIDTH | DM_PELSHEIGHT
    apply(d.DeviceName, dm, CDS_UPDATEREGISTRY | CDS_NORESET)
    return main("status")


if __name__ == "__main__":
    print(main(sys.argv[1] if len(sys.argv) > 1 else "status"))
