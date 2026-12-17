"""desk: token-efficient Windows computer-use MCP server.
Tools: ui (accessibility tree as compact text), act (batched input DSL), shot (scaled JPEG), wins (window list).
"""
import os, sys
if "--release" in sys.argv:  # Claude Code Stop hook: turn over -> running servers switch the blue border off
    open(os.path.expanduser("~/.claude/desk-release"), "w").close(); sys.exit()
import base64, ctypes, io, json, re, subprocess, threading, time
from concurrent.futures import ThreadPoolExecutor
from ctypes import wintypes as W

ctypes.windll.shcore.SetProcessDpiAwareness(2)  # physical pixels everywhere
import mss
from PIL import Image as PILImage

U = ctypes.windll.user32
EX = ThreadPoolExecutor(1)  # all COM/UIA work on one thread
S = {"els": {}, "frame": (0, 0, 1.0), "hwnd": None}  # element cache, last shot frame (ox, oy, scale), target window

# ---------- input (SendInput) ----------
ULONG_PTR = ctypes.c_size_t
class KI(ctypes.Structure): _fields_ = [("vk", W.WORD), ("scan", W.WORD), ("flags", W.DWORD), ("time", W.DWORD), ("extra", ULONG_PTR)]
class MI(ctypes.Structure): _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("data", W.DWORD), ("flags", W.DWORD), ("time", W.DWORD), ("extra", ULONG_PTR)]
class _U(ctypes.Union): _fields_ = [("ki", KI), ("mi", MI), ("pad", ctypes.c_byte * 32)]
class INPUT(ctypes.Structure): _fields_ = [("type", W.DWORD), ("u", _U)]

def _send(*ins):
    if S.get("watch") and _user_active(): S["intr"] = True  # checked before every event: our next event would mask the user's
    arr = (INPUT * len(ins))(*ins)
    U.SendInput(len(ins), arr, ctypes.sizeof(INPUT))
    S["inj"] = ctypes.windll.kernel32.GetTickCount()  # our own input also resets the idle clock: remember when

class _LII(ctypes.Structure): _fields_ = [("size", W.UINT), ("time", W.DWORD)]
def _last_input():
    li = _LII(8, 0); U.GetLastInputInfo(ctypes.byref(li)); return li.time

def _user_active():  # input newer than our own last injection = the user is working
    return _last_input() > S.get("inj", 0) + 50  # tolerance: GetTickCount ticks in ~16 ms steps

def _watch():
    """Called between whole key/click actions during a takeover (never between down/up: no stuck keys)."""
    if S.get("watch") and (S.get("intr") or _user_active()): raise RuntimeError("user used mouse/keyboard - stopped mid-step; check the state, then resend (waits until the user is idle)")

def _k(vk=0, scan=0, flags=0):
    i = INPUT(1); i.u.ki = KI(vk, scan, flags, 0, 0); return i

def _m(flags, data=0, dx=0, dy=0):
    i = INPUT(0); i.u.mi = MI(dx, dy, data & 0xFFFFFFFF, flags, 0, 0); return i

def _on_screen(x, y):
    l, t, w, h = S.get("screen") or (x, y, 1, 1)
    return l <= x < l + w and t <= y < t + h

def _mv(x, y):  # real move event (SetCursorPos alone is invisible to WinUI/ink/CAD canvases)
    if not _on_screen(x, y): raise RuntimeError(f"{x},{y} is outside the allowed screen (screen all lifts it)")
    vx, vy, vw, vh = (U.GetSystemMetrics(i) for i in (76, 77, 78, 79))
    _send(_m(0xC001, 0, round((x - vx) * 65535 / (vw - 1)), round((y - vy) * 65535 / (vh - 1))))  # move|abs|virtualdesk

VK = {"ctrl": 0x11, "control": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D, "return": 0x0D,
      "esc": 0x1B, "escape": 0x1B, "tab": 0x09, "space": 0x20, "backspace": 0x08, "bs": 0x08, "delete": 0x2E,
      "del": 0x2E, "insert": 0x2D, "home": 0x24, "end": 0x23, "pgup": 0x21, "pageup": 0x21, "pgdn": 0x22,
      "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "menu": 0x5D, "apps": 0x5D,
      "printscreen": 0x2C, "capslock": 0x14, "minus": 0xBD, "plus": 0xBB, **{f"f{i}": 0x6F + i for i in range(1, 25)}}
EXT = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x26, 0x28, 0x25, 0x27, 0x5B, 0x5D}

def _vk(name):  # -> list of vks incl. Shift/Ctrl/Alt the layout needs for that char ('*' = shift+'+' on DE)
    n = name.lower()
    if n in VK: return [VK[n]]
    if len(name) == 1:
        r = U.VkKeyScanW(ord(name))
        if r != -1: return [m for b, m in ((1, 0x10), (2, 0x11), (4, 0x12)) if r >> 8 & b] + [r & 0xFF]
    raise ValueError(f"unknown key {name!r}")

def key(combo):
    """'ctrl+shift+s', 'enter*3', '*', 'ctrl++'"""
    c, _, rep = combo.rpartition("*")
    if not (c and rep.isdigit()): c, rep = combo, "1"
    vks = list(dict.fromkeys(v for p in re.split(r"\+(?=.)", c) for v in _vk(p)))
    ev = lambda v, f: _k(v, U.MapVirtualKeyW(v, 0), f | (1 if v in EXT else 0))  # scan code too: WinUI reads it
    for _ in range(int(rep)):  # one event per SendInput with pauses: WinUI drops bursts (alt+f4 in Notepad)
        _watch()
        for v in vks: _send(ev(v, 0)); time.sleep(0.015)
        for v in reversed(vks): _send(ev(v, 2)); time.sleep(0.015)
        time.sleep(0.02)

def type_text(t):
    for ch in t:  # one event per SendInput with pauses: WinUI apps drop events from bursts (lost key-up -> autorepeat)
        _watch()
        if ch == "\n": key("enter"); time.sleep(0.06)  # scan code needed (Word); apps re-layout after Enter, drop input
        elif (r := U.VkKeyScanW(ord(ch)) if ord(ch) < 0x10000 else -1) != -1 and r >> 8 in (0, 1, 6):  # plain, Shift, AltGr (\ @ { on DE)
            vks = ([0xA2, 0xA5] if r >> 8 == 6 else [0x10] if r >> 8 else []) + [r & 0xFF]  # AltGr = LCtrl + RAlt; real keys: Notepad mixed up consecutive VK_PACKET umlauts
            ev = lambda v, f: _k(v, U.MapVirtualKeyW(v, 0), f | (1 if v == 0xA5 else 0))  # RAlt is an extended key
            for v in vks: _send(ev(v, 0)); time.sleep(0.01)
            for v in reversed(vks): _send(ev(v, 2)); time.sleep(0.01)
        else:
            b = ch.encode("utf-16-le")
            units = [int.from_bytes(b[j:j + 2], "little") for j in range(0, len(b), 2)]
            time.sleep(0.15)  # busy Notepad (word end) split a surrogate pair typed right after real keys
            for c in units: _send(_k(0, c, 4)); time.sleep(0.01); _send(_k(0, c, 6)); time.sleep(0.01)  # down/up apart: bursts lost key-ups (autorepeat)
            time.sleep(0.15)  # and lost the next real key
        time.sleep(0.01)

BTN = {"l": (2, 4), "r": (8, 16), "m": (32, 64)}

def mouse(x, y, btn="l", n=1):
    _watch(); _mv(x, y); time.sleep(0.03)
    d, u = BTN[btn]
    for _ in range(n): _send(_m(d), _m(u))

def drag(a, b, btn="l"):
    d, u = BTN[btn]
    _watch(); _mv(*a); time.sleep(0.03); _send(_m(d)); time.sleep(0.05)
    for i in range(1, 21):
        _mv(a[0] + (b[0] - a[0]) * i // 20, a[1] + (b[1] - a[1]) * i // 20); time.sleep(0.015)
    time.sleep(0.05); _send(_m(u))

# ---------- windows ----------
def _title(h):
    n = U.GetWindowTextLengthW(h); b = ctypes.create_unicode_buffer(n + 1); U.GetWindowTextW(h, b, n + 1); return b.value

def _windows(owned=False):  # visible top-level windows in z-order; owned=True adds untitled/owned popups
    out = []
    cb = ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)
    def f(h, _):
        cloaked = ctypes.c_int(0)
        ctypes.windll.dwmapi.DwmGetWindowAttribute(h, 14, ctypes.byref(cloaked), 4)
        if U.IsWindowVisible(h) and not cloaked.value and ((t := _title(h)) and not U.GetWindow(h, 4) or owned):
            out.append((h, t))
        return True
    U.EnumWindows(cb(f), 0)
    return out

def _find_win(q):
    q = q.lower()
    for h, t in _windows(True):  # owned too: dialogs and floating panels
        if t and q in t.lower(): return h
    raise ValueError(f"no window matching {q!r}")

def _adopt(h):
    if S.get("hwnd") != h and _root(S.get("hwnd") or 0) != _root(h): S["field"] = None  # bg `type` field belongs to the old app
    pid = W.DWORD(); U.GetWindowThreadProcessId(h, ctypes.byref(pid)); S["hwnd"], S["pid"], S["before"] = h, pid.value, None
    if S.get("evtid"): U.PostThreadMessageW(S["evtid"], 0x8001, 0, 0)  # event thread: hook the new target now

def _onto_screen(h, root=True):
    """A window Claude opened lands on the user's screen; move it onto the confined screen (e.g. the virtual one)."""
    if not S.get("screen"): return
    if root: h = _root(h)
    l, t, r, b = _rect(h)
    if _on_screen((l + r) // 2, (t + b) // 2): return
    sl, st, sw, sh = S["screen"]; zoomed = U.IsZoomed(h)
    if zoomed: U.ShowWindow(h, 9)  # restore, move, maximize again -> maximized on the new monitor
    w, hh = min(r - l, sw), min(b - t, sh)
    U.SetWindowPos(h, 0, sl + (sw - w) // 2, st + (sh - hh) // 2, w, hh, 0x0014)  # NOZORDER|NOACTIVATE
    if zoomed: U.ShowWindow(h, 3)

def _console(h):
    cb = ctypes.create_unicode_buffer(40); U.GetClassNameW(h, cb, 40)
    return cb.value in ("ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS")

def _target():
    """Live target hwnd; if it closed (splash -> main window, dialog recreated), adopt the app's only other window."""
    h = S["hwnd"]
    if h and U.IsWindow(h) and U.IsWindowVisible(h): return h
    if S.get("before") is not None:  # slow `run`: adopt its window once it shows up
        new = [w for w, _ in _windows() if w not in S["before"] and not _console(w)]
        if new: _adopt(new[0]); _onto_screen(new[0]); return new[0]
        return None
    pid = W.DWORD()
    mine = [w for w, _ in _windows() if U.GetWindowThreadProcessId(w, ctypes.byref(pid)) and pid.value == S.get("pid")]
    if len(mine) == 1: _adopt(mine[0]); return mine[0]
    S["hwnd"] = None

def focus(h):
    if U.IsIconic(h): U.ShowWindow(h, 9)
    _adopt(h)
    if _root(U.GetForegroundWindow()) == _root(h): return
    # unassigned VK 0x88 lifts the foreground lock; an alt tap did too but opened KeyTips/menus in the target
    _send(_k(0x88), _k(0x88, flags=2))
    U.SetForegroundWindow(h); time.sleep(0.15)

def _root(h): return U.GetAncestor(h, 3)  # GA_ROOTOWNER, so dialogs of the target count as target

def guard():
    """Keystrokes only go to the target window; refocus once, else refuse (never type into the wrong app)."""
    h = _target()
    if not h: raise RuntimeError("no target window (gone or never set): use focus <title>, run or click first")
    if _title(_root(h)) == "Claude": raise RuntimeError("target is the Claude app itself - input blocked")
    l, t, r, b = _rect(_root(h))
    if not _on_screen((l + r) // 2, (t + b) // 2): raise RuntimeError("target window is outside the allowed screen")
    if _root(U.GetForegroundWindow()) == _root(h): return
    focus(h)
    if _root(U.GetForegroundWindow()) != _root(h):
        raise RuntimeError(f"foreground is '{_title(U.GetForegroundWindow())}', not target '{_title(h)}' - input blocked")

def _rect(h):
    r = W.RECT(); U.GetWindowRect(h, ctypes.byref(r)); return r.left, r.top, r.right, r.bottom

# ---------- UI Automation tree ----------
import uiautomation.uiautomation as _ua
CT = {50000: "btn", 50002: "chk", 50003: "combo", 50004: "edit", 50005: "link", 50007: "li", 50011: "menu",
      50013: "radio", 50015: "slider", 50016: "spin", 50019: "tab", 50024: "tree", 50029: "row", 50031: "split",
      50020: "txt", 50030: "doc", 50035: "hdr", 50006: "img", 50026: "grp", 50033: "pane", 50032: "win",
      50008: "list", 50018: "tabs", 50021: "toolbar", 50009: "menubar", 50010: "menubar", 50012: "prog",
      50023: "treeview", 50025: "custom", 50028: "grid", 50036: "table", 50037: "title"}
ACTIVE = {"btn", "chk", "combo", "edit", "link", "li", "menu", "radio", "slider", "spin", "tab", "tree", "row", "split", "hdr", "doc"}
_uia = None
WOKE = set()

def _covered(hw):
    """Child window hidden behind a sibling (centre hit lands outside it, its children and its parents)."""
    l, t, r, b = _rect(hw)
    if r - l < 2 or b - t < 2: return False
    hit = U.WindowFromPoint(W.POINT((l + r) // 2, (t + b) // 2))
    if U.GetAncestor(hit, 2) != U.GetAncestor(hw, 2): return False  # another app in front is no sibling: keep (ui win= on background windows was empty)
    return not (hit == hw or U.IsChild(hw, hit) or U.IsChild(hit, hw))

def _fetch(h, cr):
    """Elements of window h in pre-order; child windows hidden behind siblings are pruned with their subtree."""
    def get():
        out = []
        def walk(e):
            ch = e.GetCachedChildren()
            for i in range(ch.Length if ch else 0):
                k = ch.GetElement(i); hw = k.GetCachedPropertyValue(30020)
                if hw and (U.GetAncestor(hw, 2) == hw or _covered(hw)): continue  # owned top-level window (listed on its own) / MDI child behind the active one
                out.append(k); walk(k)
        walk(_uia.ElementFromHandle(h).BuildUpdatedCache(cr)); return out
    try: els = get()
    except Exception: time.sleep(0.7); els = get()  # fresh windows fail once
    kids = []  # Chromium/WebView2 (Edge, Teams, Electron) build a11y per renderer HWND only once asked
    U.EnumChildWindows(h, ctypes.WINFUNCTYPE(W.BOOL, W.HWND, W.LPARAM)(lambda c, _: kids.append(c) or True), 0)
    cb = ctypes.create_unicode_buffer(32)
    new = [c for c in kids if c not in WOKE and U.GetClassNameW(c, cb, 32) and cb.value.startswith("Chrome_")]
    for c in new: WOKE.add(c); U.SendMessageTimeoutW(c, 0x3D, 0, -25, 2, 500, None)  # WM_GETOBJECT UiaRootObjectId
    for _ in range(8 if new else 0):  # Teams needs ~2s; stop once the tree stops growing
        time.sleep(0.4); n = len(els); els = get()
        if len(els) >= 15 and (len(els) == n or n >= 15): break  # big tree: one re-read (fetch can take 1s+)
    return els

def _group(h):
    """Target app's visible windows, top first: owned dialogs, panels, popups, menus; main last unless modal-blocked."""
    pid, cb, out = W.DWORD(), ctypes.create_unicode_buffer(16), []
    for w, _ in _windows(True):
        if w == h: continue
        U.GetWindowThreadProcessId(w, ctypes.byref(pid)); U.GetClassNameW(w, cb, 16)
        if _root(w) == _root(h) or (cb.value == "#32768" and pid.value == S.get("pid")): out.append(w)
    out.append(h)
    return [w for w in out if U.IsWindowEnabled(w)] or out  # disabled = blocked by a modal dialog

def tree(win=None, find=None, all_=False, limit=250):
    global _uia
    if _uia is None: _uia = _ua._AutomationClient.instance().IUIAutomation
    if win: h = _find_win(win)
    elif not (h := _target()):  # no target yet: the foreground app, unless that is Claude itself (refused below)
        h = _root(U.GetForegroundWindow())
        if not h or _title(h) == "Claude" or S.get("before") is not None:  # pending run: wait for its window
            raise RuntimeError("no target window: pass win=<title> or use act focus/run first")
    if _title(_root(h)) == "Claude": raise RuntimeError("not reading the Claude app itself")
    _adopt(h)
    cr = _uia.CreateCacheRequest()
    for p in (30005, 30003, 30001, 30022, 30010, 30045, 30086, 30020):  # name type rect offscreen enabled value toggle hwnd
        cr.AddProperty(p)
    cr.TreeScope = 7  # subtree with hierarchy, so hidden child windows can be pruned whole
    cr.TreeFilter = _uia.CreateTrueCondition() if all_ else _uia.CreateAndCondition(_uia.ControlViewCondition, _uia.CreatePropertyCondition(30022, False))  # on-screen: ~40% faster
    S["els"] = {}; lines = []; q = find.lower() if find else None; snap = {}
    ids = S.setdefault("ids", {})  # stable ids: same element keeps its id across ui calls, so diffs stay usable
    if len(ids) > 20000: ids.clear()
    for w in [h] if win else _group(h):  # win: only that window (fast way to read one dialog of a slow app)
        hdr = wname = f"[{_title(w) or 'popup'}]"; wl, wt, wr, wb = _rect(w); seen = set(); last, lr = "", None
        for e in _fetch(w, cr):
            try:
                role = CT.get(e.CachedControlType)
                if not role or e.CachedIsOffscreen: continue
                r = e.CachedBoundingRectangle
                if r.right - r.left < 2 or r.bottom - r.top < 2: continue
                cx, cy = (r.left + r.right) // 2, (r.top + r.bottom) // 2
                if not (wl <= cx <= wr and wt <= cy <= wb): continue
                name = re.sub(r"[-]", "", e.CachedName or "").strip().replace("\n", " ")  # drop icon-font glyphs
                if not all_ and role not in ACTIVE and not (role == "txt" and name): continue
                if re.fullmatch(r"[A-Z]\w*(\.[A-Z]\w*){2,}", name): name = name.rsplit(".", 1)[1]  # .NET type names
                val = ""
                if role in ("edit", "combo", "doc"):
                    v = e.GetCachedPropertyValue(30045)
                    if isinstance(v, str) and v and v != name and not (role == "doc" and re.match(r"[\w.+-]+://", v)): val = re.sub(r"\r\n?|\n", "⏎", v)
                key_ = (name, cx, cy) if name else (role, cx, cy)  # li+btn / tree+txt wrappers of one thing
                inlast = name == last and lr.left <= cx <= lr.right and lr.top <= cy <= lr.bottom  # same-named child
                if key_ in seen or inlast or (role == "txt" and (not name or name.replace("_", "") in last)) or (val and val == last): continue  # child repeating its parent
                seen.add(key_)
                if role != "txt": last, lr = name, r
                n = ids.setdefault((w, role) + key_, len(ids) + 1); S["els"][n] = (e, cx, cy)
                s = role
                if name: s += f" {name[:60]}"
                if val: s += f' ="{val[:120]}"'
                if not e.CachedIsEnabled: s += " ~off"
                if e.GetCachedPropertyValue(30086) == 1: s += " ✓"  # checkbox, radio, toggle switch
                if len(snap) < limit: snap[n] = (wname, s)
                if q and q != role and q not in name.lower() and q not in val.lower(): continue  # after numbering: same ids as full ui
                s = f"{n} {s}"
                if hdr: lines.append(hdr); hdr = None  # window header only above its first listed line
                if len(lines) < limit: lines.append(s)
                elif len(lines) == limit: lines.append(f"…cut at {limit}, use find=")
                elif not q: break  # with find keep walking so later ids still match the full ui
            except Exception:
                continue
    if not q and not win: S["snap"] = snap  # baseline for then=diff
    return "\n".join(lines) or f"[{_title(h)}]"

def settled(maxwait=2.5):
    """ui once the app finished reacting - replaces guessed `wait`s. Change events: one read after they stop;
    without events from the app: re-read until two reads in a row match."""
    if _quiet(maxwait): return tree(None, None, False)
    end, prev = time.time() + maxwait, None
    while True:
        cur = tree(None, None, False)
        if cur == prev or time.time() > end: return cur
        prev = cur; time.sleep(0.12)

def diff():
    """Only what changed in the ui since the last full ui/diff: new or changed lines with ids, '-id' for gone ones."""
    old = S.get("snap") or {}
    settled(); new = S["snap"]
    out, last = [], None
    for n, (wn, s) in new.items():
        if n not in old or old[n][1] != s:  # by line only: a changed window title (Notepad shows the text in it) is no change of every line
            if wn != last: out.append(wn); last = wn
            out.append(f"{n} {s}")
    gone = [str(n) for n in old if n not in new]
    if gone: out.append("-" + " -".join(gone))
    return "\n".join(out) or "(ui unchanged)"

def _pat(e, pid, name):
    import comtypes.gen.UIAutomationClient as C  # generated by uiautomation at import
    p = e.GetCurrentPattern(pid)
    if not p: raise ValueError(f"element has no {name} pattern")
    return p.QueryInterface(getattr(C, f"IUIAutomation{name}Pattern"))

def _el(i):
    if i.startswith('"'):  # "name": fresh ui of the target, exact name first, text labels last, top window first
        q = i.strip('"').lower(); tree(None, q)
        hits = [v for v in S["els"].values() if q in (v[0].CachedName or "").lower()]
        if not hits: raise ValueError(f"no element named {i}")
        clickable = {50000, 50002, 50005, 50007, 50011, 50013, 50019}  # btn chk link li menu radio tab before row/grp wrappers (no Invoke)
        return min(hits, key=lambda v: ((v[0].CachedName or "").strip().lower() != q, v[0].CachedControlType == 50020,
                                        v[0].CachedControlType not in clickable))
    try: return S["els"][int(i)]
    except KeyError: raise ValueError(f"id {i} unknown, call ui again")

# ---------- screenshot ----------
G = ctypes.windll.gdi32
for _f in (U.GetWindowDC, G.CreateCompatibleDC, G.CreateCompatibleBitmap, G.SelectObject): _f.restype = ctypes.c_void_p
U.ReleaseDC.argtypes = [W.HWND, ctypes.c_void_p]
U.PrintWindow.argtypes = [W.HWND, ctypes.c_void_p, W.UINT]
G.CreateCompatibleDC.argtypes = [ctypes.c_void_p]; G.CreateCompatibleBitmap.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_int]
G.SelectObject.argtypes = [ctypes.c_void_p, ctypes.c_void_p]; G.DeleteObject.argtypes = G.DeleteDC.argtypes = [ctypes.c_void_p]
G.GetBitmapBits.argtypes = [ctypes.c_void_p, ctypes.c_long, ctypes.c_void_p]

def _printwin(h, w, hh):
    """Window content even when other windows cover it (background mode: the user's windows may be on top)."""
    hdc = U.GetWindowDC(h); mdc = G.CreateCompatibleDC(hdc); bmp = G.CreateCompatibleBitmap(hdc, w, hh)
    try:
        G.SelectObject(mdc, bmp); U.PrintWindow(h, mdc, 2)  # PW_RENDERFULLCONTENT: Chromium/WinUI too
        buf = ctypes.create_string_buffer(w * hh * 4); G.GetBitmapBits(bmp, len(buf), buf)
        return PILImage.frombuffer("RGB", (w, hh), buf, "raw", "BGRX")
    finally: G.DeleteObject(bmp); G.DeleteDC(mdc); U.ReleaseDC(h, hdc)

def shot(win=None, region=None, w=1280, q=60):
    with mss.MSS() as m:
        mon = m.monitors[0]
        if region: x, y, ww, hh = map(int, re.split(r"[ ,]+", region.strip()))
        elif win: l, t, r, b = _rect(win if isinstance(win, int) else _find_win(win)); x, y, ww, hh = l, t, r - l, b - t
        else: x, y, ww, hh = S.get("screen") or (mon["left"], mon["top"], mon["width"], mon["height"])
        if win and S.get("bg"): img = _printwin(win if isinstance(win, int) else _find_win(win), ww, hh)
        else: g = m.grab({"left": x, "top": y, "width": ww, "height": hh}); img = PILImage.frombytes("RGB", g.size, g.rgb)
    s = min(1.0, w / img.width)
    if s < 1: img = img.resize((round(img.width * s), round(img.height * s)), PILImage.LANCZOS)
    S["frame"] = (x, y, s)
    b = io.BytesIO(); img.save(b, "JPEG", quality=q)
    return b.getvalue(), f"{img.width}x{img.height} (coords in this image)"

# ---------- clipboard ----------
K = ctypes.windll.kernel32
U.GetClipboardData.restype = K.GlobalLock.restype = K.GlobalAlloc.restype = ctypes.c_void_p
K.GlobalLock.argtypes = K.GlobalUnlock.argtypes = [ctypes.c_void_p]; K.GlobalAlloc.argtypes = [W.UINT, ctypes.c_size_t]
U.SetClipboardData.argtypes = [W.UINT, ctypes.c_void_p]

def _open_clip():
    for _ in range(20):
        if U.OpenClipboard(0): return
        time.sleep(0.02)
    raise RuntimeError("clipboard busy")

def _idle():
    """Wait until the target app has handled queued input: busy apps (Word) read the clipboard late, and restoring
    it too early pasted the user's old clipboard text."""
    hp = K.OpenProcess(0x100400, False, S.get("pid") or 0)  # SYNCHRONIZE | QUERY_INFORMATION
    if hp: U.WaitForInputIdle(hp, 3000); K.CloseHandle(hp)
    time.sleep(0.2)

def clip_get():
    _open_clip()
    try:
        h = U.GetClipboardData(13)  # CF_UNICODETEXT
        if not h: return None
        s = ctypes.wstring_at(K.GlobalLock(h)); K.GlobalUnlock(h); return s
    finally: U.CloseClipboard()

def _hglob(t):
    b = (t + "\0").encode("utf-16-le"); h = K.GlobalAlloc(2, len(b))  # GMEM_MOVEABLE
    ctypes.memmove(K.GlobalLock(h), b, len(b)); K.GlobalUnlock(h); return h

S["pasted"] = threading.Event()

def clip_lazy(t):
    """Delayed rendering: the clipboard only promises text; the app asking for it (WM_RENDERFORMAT to our window)
    tells us the exact moment of the paste, so the old clipboard can come back at once instead of after a guessed pause."""
    S["pend"] = t; S["pasted"].clear()
    for _ in range(20):
        if U.OpenClipboard(S["cliphwnd"]): break
        time.sleep(0.02)
    else: raise RuntimeError("clipboard busy")
    try:
        U.EmptyClipboard(); U.SetClipboardData(13, None)
        U.SetClipboardData(U.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), K.GlobalAlloc(2, 1))
    finally: U.CloseClipboard()

def clip_set(t):
    h = _hglob(t)
    _open_clip()
    try:
        U.EmptyClipboard(); U.SetClipboardData(13, h)
        # clipboard history/cloud sync skip it: they held the clipboard while the app pasted (1/30 pastes lost) and kept Claude's text in Win+V
        U.SetClipboardData(U.RegisterClipboardFormatW("ExcludeClipboardContentFromMonitorProcessing"), K.GlobalAlloc(2, 1))
    finally: U.CloseClipboard()

# ---------- act DSL ----------
def _pt(tok):
    if "," in tok and not tok.startswith('"'):  # x,y in last screenshot frame
        ox, oy, s = S["frame"]; x, y = map(float, tok.split(","))
        return round(ox + x / s), round(oy + y / s)
    _, cx, cy = _el(tok); return cx, cy

_toks = lambda a: re.findall(r'"[^"]*"|\S+', a)  # ids, x,y or "quoted names"

BG_FREE = {"wait", "waitfor", "settle", "set", "invoke", "read", "clip", "screen", "bg", "focus", "run"}  # never touch mouse/keyboard

def step(line):
    if m := re.match(r'\s*(if|unless)\s+("[^"]*"|[^:]+?)\s*:\s*(.+)', line, re.S | re.I):  # if <text>: <step> - optional dialogs in one batch
        _quiet(1.0)  # the dialog a click opens needs a moment to show up
        try: present = "\n" in tree(None, m[2].strip('"').strip())
        except Exception: present = False
        return step(m[3]) if present == (m[1].lower() == "if") else None
    cmd, _, arg = line.lstrip().partition(" ")
    if cmd.lower() in ("type", "typek"): arg = arg.replace("\r\n", "\\n").replace("\n", "\\n")  # real newline = \n too
    else: arg = arg.strip()
    cmd = cmd.lower()
    if not S.get("bg") or cmd in BG_FREE: return _do(cmd, arg)
    # background mode: drive the app through UI Automation; real mouse/keys only in a short takeover while the user is idle
    if cmd in ("click", "dclick") and not re.fullmatch(r"[\d.]+,[\d.]+", arg) and _uia_click(arg): return
    if cmd == "type" and "\\n" not in arg and _uia_type(arg): return
    with _takeover():
        if cmd in ("type", "typek", "key") and S.get("field"):  # the field "clicked" via UIA has no keyboard focus yet
            guard(); S["field"].SetFocus(); time.sleep(0.1)
            if cmd != "key" and S["field"].CurrentControlType == 50030: key("ctrl+end")  # document: type at its end
        if cmd == "key": S["field"] = None  # enter/tab ends the field; later keys go to whatever has focus
        if cmd in ("click", "dclick", "rclick", "mclick", "move", "drag", "rdrag", "mdrag", "scroll") and _target():
            guard()  # target to the front first: covered (e.g. by the Claude window), the real click/wheel hit the window on top
        return _do("typek" if cmd == "type" else cmd, arg)  # typek: keeps the user's clipboard out of it

def _writable(e):
    try: return not _pat(e, 10002, "Value").CurrentIsReadOnly
    except Exception: return False

def _uia_click(tok):
    e = _el(tok)[0]
    for pid, nm, f in ((10000, "Invoke", lambda p: p.Invoke()), (10015, "Toggle", lambda p: p.Toggle()),
                       (10010, "SelectionItem", lambda p: p.Select()),
                       (10005, "ExpandCollapse", lambda p: p.Collapse() if p.CurrentExpandCollapseState == 1 else p.Expand())):
        try: f(_pat(e, pid, nm)); S["field"] = None; return True
        except Exception: pass
    if _writable(e): S["field"] = e; return True  # clicking a text field = choose where the next `type` goes
    return False

def _uia_type(text):
    e = S.get("field")
    if not e or not _writable(e): return False
    if e.CurrentControlType == 50030: return False  # document: real typing at its end
    _pat(e, 10002, "Value").SetValue(text); return True  # field: replaced, like click + select all + type (appending broke Chrome's address bar)

from contextlib import contextmanager
@contextmanager
def _takeover(idle=1.5, maxwait=60):
    """Real input only when the user has been idle for `idle` s; afterwards their cursor and foreground window come back."""
    end = time.time() + maxwait
    while _user_active() and ctypes.windll.kernel32.GetTickCount() - _last_input() < idle * 1000:
        if time.time() > end: raise RuntimeError(f"you kept working for {maxwait} s - step skipped")
        time.sleep(0.2)
    if not S.get("cur"):  # the user's cursor spot, given back at the end of act() (per step closed Blender's menus)
        pt = W.POINT(); U.GetCursorPos(ctypes.byref(pt)); S["cur"] = (pt.x, pt.y)
    S["inj"], S["watch"], S["intr"] = ctypes.windll.kernel32.GetTickCount(), True, False
    try: yield
    finally: S["watch"] = False

MODS = (0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C)  # L/R shift, ctrl, alt, win

def _unstick():
    """A modifier left down (lost key-up, e.g. AltGr = LCtrl+RAlt) turned later keys into shortcuts: one backspace became
    ctrl+backspace and ate whole words. Release whatever is still down after our input - unless the user holds it."""
    if _user_active(): return
    for v in MODS:
        if U.GetAsyncKeyState(v) & 0x8000: _send(_k(v, U.MapVirtualKeyW(v, 0), 2 | (1 if v in (0xA3, 0xA5, 0x5B, 0x5C) else 0)))

def _give_cursor():
    """End of act: cursor back to the user's spot, unless they already took it somewhere else themselves."""
    c, S["cur"] = S.get("cur"), None
    if not c: return
    pt = W.POINT(); U.GetCursorPos(ctypes.byref(pt))
    if not _user_active() or (S.get("screen") and _on_screen(pt.x, pt.y) and not _on_screen(*c)):  # never strand them on desk's screen
        U.SetCursorPos(*c)

def _give_back(fg):
    """bg mode: the user's foreground window returns after the whole act (per step it closed menus opened mid-batch)."""
    for _ in range(2):  # activation lands a moment later; retry once if an app popup grabbed it back
        if not fg or not U.IsWindow(fg) or _root(U.GetForegroundWindow()) == _root(fg): return
        _send(_k(0x88), _k(0x88, flags=2)); U.SetForegroundWindow(fg); time.sleep(0.15)

def _do(cmd, arg):
    if cmd in ("click", "dclick", "rclick", "mclick"):
        btn = {"click": "l", "dclick": "l", "rclick": "r", "mclick": "m"}[cmd]
        x, y = _pt(arg); mouse(x, y, btn, 2 if cmd == "dclick" else 1)
        _adopt(_root(U.WindowFromPoint(W.POINT(x, y))))  # clicked window becomes the keyboard target
    elif cmd == "move": _mv(*_pt(arg))
    elif cmd in ("drag", "rdrag", "mdrag"): a, b = _toks(arg); drag(_pt(a), _pt(b), {"d": "l"}.get(cmd[0], cmd[0]))
    elif cmd == "type":  # paste via clipboard: atomic + fast; old clipboard text restored
        guard(); old = clip_get()
        for i, part in enumerate(arg.split("\\n")):  # real Enter between parts: single-line edits drop pasted CRLF
            if i: key("enter"); time.sleep(0.05)
            if not part: continue
            if S.get("cliphwnd"):
                clip_lazy(part); key("ctrl+v")
                if not S["pasted"].wait(2): _idle()  # app read nothing (yet): old guessed wait
            else: clip_set(part); time.sleep(0.1); key("ctrl+v"); _idle()  # paste right after set: Notepad pasted nothing 4/150 times, 0/300 with the pause
        if old is not None: clip_set(old)  # shortcut: restores text only, images/files on the clipboard are lost
    elif cmd == "typek": guard(); type_text(arg.replace("\\n", "\n"))  # real keystrokes, for paste-blocking fields
    elif cmd == "key":
        guard()
        for c in arg.split(): key(c)
    elif cmd == "scroll":  # scroll N [at]  (N>0 = up)
        p = _toks(arg)
        _watch()
        if len(p) > 1: _mv(*_pt(p[1]))
        _send(_m(0x800, int(p[0]) * 120))
    elif cmd == "wait": time.sleep(float(arg))
    elif cmd == "focus": (_adopt if S.get("bg") else focus)(_find_win(arg))  # bg: target only, the user keeps the foreground
    elif cmd == "bg":  # bg on|off
        S["bg"] = arg.lower() != "off"; return f"background mode {'on' if S['bg'] else 'off'}"
    elif cmd == "waitfor":  # waitfor <text> [sec]: poll ui until an element name/value contains text
        txt, sec = (arg.rsplit(" ", 1) + ["x"])[:2]
        if not sec.replace(".", "").isdigit(): txt, sec = arg, "15"
        end = time.time() + float(sec)
        while True:
            try:
                r = tree(None, txt)
                if "\n" in r: return r
            except Exception: pass  # window not there yet / COM error while Chrome rebuilds the page tree
            if time.time() > end: raise RuntimeError(f"{txt!r} not found in {sec}s")
            seen, nxt = S["ev"], time.time() + 0.5  # re-read as soon as the app changes something, else every 0.5 s
            while S["ev"] == seen and time.time() < nxt: time.sleep(0.02)
    elif cmd == "settle":  # settle [sec]: until the target app stopped changing its ui (max sec, default 2.5)
        if not _quiet(float(arg or 2.5)): time.sleep(0.5)
    elif cmd == "run":
        before = {h for h, _ in _windows()}
        subprocess.Popen(f'start "" {arg}', shell=True, creationflags=0x08000000)  # start: resolves App Paths like Win+R
        prev = None
        for i in range(100):  # adopt the new window once it exists for 2 polls (up to 10s)
            time.sleep(0.1)
            new = [h for h, _ in _windows() if h not in before]
            new = [h for h in new if not _console(h)] or (new if i > 30 else [])  # code.cmd etc. flash a console first
            if new and new == prev:
                _onto_screen(new[0]); (_adopt if S.get("bg") else focus)(new[0]); return f"target: {_title(new[0])}"
            prev = new
        S["hwnd"], S["before"] = None, before
        return "no new window yet: next ui/waitfor adopts it when it appears (or use focus <title>)"
    elif cmd == "set":  # set ID text  -> ValuePattern, or select the item named text (combo/list), no keystrokes
        i, txt = re.match(r'("[^"]*"|\S+)\s*(.*)', arg, re.S).groups(); e = _el(i)[0]
        try: vp = _pat(e, 10002, "Value"); vp.SetValue(txt); ok = e.CurrentControlType != 50003 or vp.CurrentValue == txt  # Chromium select ignores it
        except Exception: ok = False
        if not ok:  # read-only/ignored value (HTML select, WinUI combo): select the child item by name
            try: _pat(e, 10005, "ExpandCollapse").Expand(); time.sleep(0.4)
            except Exception: pass
            it = e.FindFirst(4, _uia.CreatePropertyCondition(30005, txt))
            if not it: raise ValueError(f"no value pattern and no item {txt!r}")
            _pat(it, 10010, "SelectionItem").Select()
            try: _pat(e, 10005, "ExpandCollapse").Collapse()
            except Exception: pass
            time.sleep(0.1)
            if not _pat(it, 10010, "SelectionItem").CurrentIsSelected: raise RuntimeError(f"{txt!r} not selected")
    elif cmd == "invoke": _pat(_el(arg)[0], 10000, "Invoke").Invoke()
    elif cmd == "read":  # full text of one element: ui cuts values at 120 chars and lists no document body text
        e = _el(arg)[0]
        pats = [(10002, "Value", lambda p: p.CurrentValue), (10014, "Text", lambda p: p.DocumentRange.GetText(-1))]
        if e.CurrentControlType == 50030: pats.reverse()  # web page: its Value is only the URL, Text is the page
        for pid, nm, get in pats:
            try:
                if (t := get(_pat(e, pid, nm))): return t
            except Exception: pass
        return e.CurrentName or "(no text)"
    elif cmd == "clip": return clip_get() or "(clipboard empty)"
    elif cmd == "screen":  # screen <n|all>: confine mouse, keyboard target and full shots to monitor n (1 = primary)
        with mss.MSS() as m: mons = m.monitors
        if arg.lower() == "all": S["screen"] = None; return f"all {len(mons) - 1} screens"
        if arg.lower() == "v":  # invisible virtual monitor (vscreen.py), switched on if needed
            import vscreen
            d = vscreen.find()
            if not d: raise RuntimeError("no virtual display driver installed")
            if not d.StateFlags & vscreen.ATTACHED: vscreen.main("on")
            dm = vscreen.DEVMODE(); dm.dmSize = ctypes.sizeof(dm)
            U.EnumDisplaySettingsW(d.DeviceName, -1, ctypes.byref(dm))  # -1 = current settings
            mo = {"left": dm.dmPositionX, "top": dm.dmPositionY, "width": dm.dmPelsWidth, "height": dm.dmPelsHeight}
        else: mo = mons[int(arg)]
        S["screen"] = (mo["left"], mo["top"], mo["width"], mo["height"])
        return f"screen {arg}: {mo['width']}x{mo['height']} at {mo['left']},{mo['top']}"
    else: raise ValueError(f"unknown cmd {cmd}")
    time.sleep(0.05)

# ---------- takeover border: pulsing blue frame while Claude drives input ----------
# On from the first act until the task ends: `release` step, Claude Code's Stop hook touching RELEASE_FILE
# (turn over), or IDLE s without any desk call (safety net if Claude never says it is done).
IDLE = 180
RELEASE_FILE = os.path.expanduser("~/.claude/desk-release")  # home, not TEMP: hooks may run with another TEMP
S["busy"] = 0.0  # 0 = border off, else time of the last desk call during a takeover

def _border_on():
    b = S["busy"]
    if not b: return False
    try: released = os.path.getmtime(RELEASE_FILE) > b
    except OSError: released = False
    if released or time.time() - b > IDLE: S["busy"] = 0.0; return False
    return True

def _border():
    import math, tkinter as tk
    root = tk.Tk(); root.title(""); root.overrideredirect(True); root.withdraw()  # empty title: hidden from wins
    root.attributes("-topmost", True, "-transparentcolor", "black", "-alpha", 0.0)
    c = tk.Canvas(root, bg="black", highlightthickness=0); c.pack(fill="both", expand=True)
    cur = [None]
    def frame():  # around the allowed screen only (the user may work on the other one), else the virtual screen
        r = S.get("screen") or tuple(U.GetSystemMetrics(i) for i in (76, 77, 78, 79))  # physical px, DPI aware
        if r == cur[0]: return
        cur[0] = r; x, y, sw, sh = r; root.geometry(f"{sw}x{sh}+{x}+{y}"); c.delete("all")
        for w, col in ((14, "#1a4fd8"), (7, "#3b82f6"), (3, "#93c5fd")):  # soft glow: outer dark -> inner light
            c.create_rectangle(w // 2, w // 2, sw - w // 2, sh - w // 2, outline=col, width=w)
    frame(); root.update_idletasks()
    h = U.GetParent(root.winfo_id()) or root.winfo_id()
    # layered | transparent (click-through) | toolwindow (no taskbar) | noactivate (never steals focus)
    U.SetWindowLongW(h, -20, U.GetWindowLongW(h, -20) | 0x80000 | 0x20 | 0x80 | 0x08000000)
    U.SetWindowDisplayAffinity(h, 0x11)  # WDA_EXCLUDEFROMCAPTURE: border never appears in our screenshots
    U.ShowWindow(h, 4)  # SW_SHOWNOACTIVATE
    U.SetWindowPos(h, -1, 0, 0, 0, 0, 0x13)  # HWND_TOPMOST, no move/size/activate
    was = [False]
    def tick():
        on = _border_on()
        if on:
            frame()
            root.attributes("-alpha", 0.35 + 0.65 * (0.5 + 0.5 * math.sin(time.time() * 4)))
            U.SetWindowPos(h, -1, 0, 0, 0, 0, 0x13)  # stay above windows that also claim topmost
        elif was[0]: root.attributes("-alpha", 0.0)
        was[0] = on
        root.after(40 if on else 250, tick)  # idle: no redraws, slow poll (6 idle servers burned ~2% CPU each)
    tick(); root.mainloop()

def _keepalive():  # reads during a takeover keep the border on; reads alone never switch it on
    if _border_on(): S["busy"] = max(S["busy"], time.time())

threading.Thread(target=_border, daemon=True).start()

def _herd():
    """While confined to a screen, windows the target app opens itself (Blender's file dialog, render window) land on the
    user's screen; pull every titled window of the target process over (owned dialogs too, so no _root)."""
    pid = W.DWORD()
    while True:
        time.sleep(0.3)
        if not (S.get("screen") and S.get("pid")): continue
        try:
            for h, t in _windows(owned=True):
                if not t or U.IsIconic(h) or _rect(h)[0] < -20000: continue  # minimized / parked far off (-25600) stay put
                if U.GetWindowThreadProcessId(h, ctypes.byref(pid)) and pid.value == S["pid"]: _onto_screen(h, root=False)
        except Exception: pass

threading.Thread(target=_herd, daemon=True).start()

# ---------- change events: know when the target app stopped reacting, without re-reading its whole ui ----------
WINEVENTPROC = ctypes.WINFUNCTYPE(None, ctypes.c_void_p, W.DWORD, W.HWND, W.LONG, W.LONG, W.DWORD, W.DWORD)
U.SetWinEventHook.restype = ctypes.c_void_p
U.SetWinEventHook.argtypes = [W.DWORD, W.DWORD, ctypes.c_void_p, WINEVENTPROC, W.DWORD, W.DWORD, W.DWORD]
U.UnhookWinEvent.argtypes = [ctypes.c_void_p]
S["ev"], S["evn"] = 0.0, 0  # time of the target app's last ui event, events seen since it became the target

def _on_event(_h, ev, _w, obj, _c, _t, _ms):
    if obj in (-8, -9): return  # caret / cursor moves are no ui change
    S["ev"] = time.monotonic(); S["evn"] += 1

WNDPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
class WNDCLASS(ctypes.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int), ("cbWndExtra", ctypes.c_int),
                ("hInstance", ctypes.c_void_p), ("hIcon", ctypes.c_void_p), ("hCursor", ctypes.c_void_p),
                ("hbrBackground", ctypes.c_void_p), ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]
U.DefWindowProcW.argtypes = [W.HWND, W.UINT, W.WPARAM, W.LPARAM]; U.DefWindowProcW.restype = ctypes.c_ssize_t
U.CreateWindowExW.restype = W.HWND
U.CreateWindowExW.argtypes = [W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                              W.HWND, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p]
U.OpenClipboard.argtypes = [W.HWND]; U.GetOpenClipboardWindow.restype = W.HWND

def _clipproc(h, m, wp, lp):
    if m == 0x0305 and S.get("pend") is not None:  # WM_RENDERFORMAT: someone pastes our text right now
        U.SetClipboardData(13, _hglob(S["pend"]))
        o, pid = U.GetOpenClipboardWindow(), W.DWORD()
        if o: U.GetWindowThreadProcessId(o, ctypes.byref(pid))
        if not o or pid.value == S.get("pid"): S["pasted"].set()  # the target (apps often open the clipboard with no window)
        return 0
    return U.DefWindowProcW(h, m, wp, lp)

def _events():
    """Out-of-context WinEvent hooks on the target process only (all processes cost CPU on every window move).
    Chromium, WinUI, WPF, Office and Win32 all raise these: create/destroy/show/hide/name/value/state/location, menus, foreground."""
    proc, hooks, cur, msg = WINEVENTPROC(_on_event), [], None, W.MSG()
    U.PeekMessageW(ctypes.byref(msg), 0, 0, 0, 0)  # create the message queue before anyone posts to it
    wp = WNDPROC(_clipproc); wc = WNDCLASS(lpfnWndProc=wp, lpszClassName="deskclip")
    if U.RegisterClassW(ctypes.byref(wc)):
        S["cliphwnd"] = U.CreateWindowExW(0, "deskclip", None, 0, 0, 0, 0, 0, -3, None, None, None)  # HWND_MESSAGE
    S["evtid"] = K.GetCurrentThreadId()
    while True:
        if (pid := S.get("pid")) != cur:
            for h in hooks: U.UnhookWinEvent(h)
            hooks = [h for h in (U.SetWinEventHook(3, 7, None, proc, pid, 0, 0), U.SetWinEventHook(0x8000, 0x800E, None, proc, pid, 0, 0)) if h] if pid else []
            cur, S["evn"] = pid, 0
        U.MsgWaitForMultipleObjects(0, None, False, 250, 0x4FF)  # wakes on events or a new target
        while U.PeekMessageW(ctypes.byref(msg), 0, 0, 0, 1): U.DispatchMessageW(ctypes.byref(msg))  # callbacks run in here

if not os.environ.get("DESK_NOEVENTS"): threading.Thread(target=_events, daemon=True).start()  # env switch: A/B tests

def _quiet(maxwait=2.5, quiet=0.12):
    """Wait until the target raised no ui event for `quiet` s. False = no events ever seen from it: caller must poll."""
    if not S["evn"]: return False
    t0 = time.monotonic(); end = t0 + maxwait
    while (now := time.monotonic()) < end and now - max(S["ev"], t0) < quiet: time.sleep(0.02)
    return True

def _init():  # COM on the worker thread
    import comtypes; comtypes.CoInitializeEx(0)
EX.submit(_init).result()

# ---------- tools (run on the COM thread; return MCP content items) ----------
def _img(data, info): return [{"type": "image", "data": base64.b64encode(data).decode(), "mimeType": "image/jpeg"}, info]

def ui(win="", find="", all=False):
    _keepalive()
    try: return tree(win or None, find or None, all)
    except Exception as e: return f"error: {e}"

def act(steps, then="auto"):
    out = []
    S["busy"] = time.time() + 3600  # border on while steps run (a long waitfor must not time it out)
    fg = U.GetForegroundWindow(); pid = W.DWORD(); U.GetWindowThreadProcessId(fg, ctypes.byref(pid))
    if pid.value == S.get("pid") or not pid.value: fg = S.get("user_fg")  # target app popped a dialog to the front: not the user's window
    else: S["user_fg"] = fg
    if not S.get("bg"):  # foreground too: the user's own mouse/keyboard stops the batch (their input always wins)
        S["inj"], S["watch"], S["intr"] = K.GetTickCount(), True, False
    try:
        for i, s in enumerate(steps):
            if s.strip().lower() == "release": S["busy"] = 0.0; continue  # task done: border off now
            try:
                r = step(s)
                if r: out.append(r)
            except Exception as e:
                out.append(f"step {i + 1} '{s}' failed: {e}"); break
    finally:
        if not S.get("bg"): S["watch"] = False
        _unstick()
    _give_cursor()
    if S.get("bg"): _give_back(fg)
    if S["busy"]: S["busy"] = time.time()  # stays on until release / turn end / IDLE
    res = ["; ".join(out) or "ok"]
    if then == "auto":  # saves the model a whole ui round trip after nearly every act
        done = any(s.strip().lower() == "release" for s in steps)
        then = "diff" if not done and S.get("hwnd") and _target() else ""
    try:
        if then == "ui": res.append(settled())
        elif then == "diff": res.append(diff())
        elif then == "shot": res += _img(*shot(_target()))  # target window only: fewer tokens than full screen
    except Exception as e: res.append(f"{then} error: {e}")
    return res

def shot_tool(win="", region="", w=1280):
    _keepalive()
    try: return _img(*shot(win or None, region or None, w))
    except Exception as e: return f"error: {e}"

def wins():
    _keepalive(); fg = U.GetForegroundWindow()
    return "\n".join(("*" if h == fg else "") + t for h, t in _windows())

_s = lambda d="": {"type": "string", "description": d} if d else {"type": "string"}
TOOLS = {  # name: (fn, description, properties, required, read-only)
    "ui": (ui, 'Accessibility tree of target app (last focused/run) as `id role name ="value"`, open dialogs/menus first. '
           "Prefer this over shot. ids used by act and stay the same for the same element.",
           {"win": _s("only the window whose title contains it (fast for one dialog)"), "find": _s("filter by text, or a role: btn edit tab li …"),
            "all": {"type": "boolean", "description": "include non-interactive"}}, [], True),
    "act": (act, "Run input steps in order. Targets: ui id, x,y (pixels in last shot) or \"name\" (looked up in a fresh ui, saves a ui call). "
            "Steps: click|dclick|rclick|move <target>; drag|rdrag|mdrag <a> <b>; "
            "type <text> (\\n=enter); typek <text> (real keystrokes); key <combo..> e.g. ctrl+s alt+f4 enter*3 win+r; "
            "scroll <n> [at] (n>0 up); if <text>: <step> / unless <text>: <step> (runs the step only if text is / is not in the ui, e.g. if \"Ersetzen\": click \"Ja\"); settle [sec] (until the app stopped changing - use instead of guessing wait); wait <sec>; waitfor <text> [sec] (until in ui);focus <title>; "
            "run <cmd> (adopts new window); screen <n|v|all> (confine everything to monitor n, 1=primary; v = invisible virtual monitor, windows from run move onto it - use with bg on to work beside the user); "
            "bg on|off (background mode: the user keeps working; clicks on ui ids and type into a clicked field run via UI Automation, "
            "other input waits until the user is idle and restores their cursor+window; shots of the target work when covered); set <target> <text|item>; invoke <target>; read <target> (full value/document text); clip (read clipboard); "
            'release = task finished: ALWAYS send it as last step when done (the blue "Claude is working" border stays until then). '
            "Stops at first failed step.",
            {"steps": {"type": "array", "items": {"type": "string"}},
             "then": {"type": "string", "enum": ["auto", "none", "diff", "ui", "shot"], "description": "after the steps, once the ui stopped changing: "
                      "auto (default) = diff unless the steps end the task; diff = only new/changed ui lines and -ids of gone ones (ids are stable); "
                      "ui = full ui; shot = target window; none = nothing"}},
            ["steps"], False),
    "shot": (shot_tool, "Screenshot as JPEG.",
             {"win": _s("crop to window"), "region": _s("'x,y,w,h' physical px"),
              "w": {"type": "integer", "description": "max width, default 1280 (smaller = fewer tokens)"}}, [], True),
    "wins": (wins, "Visible top-level windows (title). * = foreground.", {}, [], True),
}
INSTRUCTIONS = ("Operates any Windows desktop app (Win32, UWP, Office, browsers, Electron, CAD): read it with ui, "
                "drive it with act using ui ids. Every act returns what changed in the ui, so no ui call is needed after it. "
                "Each tool call is a slow round trip: put the whole known sequence into one act, using \"names\" for elements "
                "that will appear, settle/waitfor between screens and if/unless for optional dialogs. "
                "shot only for canvases and text missing from ui.")

# ---------- MCP over stdio (newline-delimited JSON-RPC; no SDK: it cost 1.3 s startup) ----------
_out = threading.Lock()

def _reply(id_, result=None, error=None):
    msg = {"jsonrpc": "2.0", "id": id_, **({"error": error} if error else {"result": result})}
    with _out: sys.stdout.buffer.write(json.dumps(msg).encode() + b"\n"); sys.stdout.buffer.flush()

def _call(id_, p):
    try:
        fn = TOOLS[p["name"]][0]
        r = fn(**(p.get("arguments") or {}))
        items = [{"type": "text", "text": x} if isinstance(x, str) else x for x in (r if isinstance(r, list) else [r])]
        _reply(id_, {"content": items, "isError": items[0].get("text", "").startswith("error:")})
    except Exception as e: _reply(id_, {"content": [{"type": "text", "text": f"error: {e}"}], "isError": True})

def serve():
    for line in sys.stdin.buffer:
        try: m = json.loads(line)
        except ValueError: continue
        if not isinstance(m, dict): continue  # JSON-RPC batches were dropped from MCP
        meth, id_, p = m.get("method"), m.get("id"), m.get("params") or {}
        if id_ is None: continue  # notifications (initialized, cancelled) need no answer
        if meth == "initialize":
            _reply(id_, {"protocolVersion": p.get("protocolVersion", "2025-06-18"), "capabilities": {"tools": {}},
                         "serverInfo": {"name": "desk", "version": "2"}, "instructions": INSTRUCTIONS})
        elif meth == "tools/list":
            _reply(id_, {"tools": [{"name": n, "description": d, "annotations": {"readOnlyHint": ro, "destructiveHint": not ro, "openWorldHint": False},
                                    "inputSchema": {"type": "object", "properties": pr, "required": rq}}
                                   for n, (_, d, pr, rq, ro) in TOOLS.items()]})
        elif meth == "tools/call": EX.submit(_call, id_, p)  # one COM thread, in order; reader stays free for ping
        elif meth == "ping": _reply(id_, {})
        else: _reply(id_, error={"code": -32601, "message": f"unknown method {meth}"})
    EX.submit(os._exit, 0)  # client gone: exit once queued calls are done

if __name__ == "__main__":
    if "--test" in sys.argv:  # self-check without MCP
        sys.stdout.reconfigure(errors="replace")  # window titles like "【LIVE】" crashed the cp1252 console print
        print(EX.submit(lambda: [t for _, t in _windows()][:5]).result())
        print(EX.submit(shot).result()[1])
        print(EX.submit(ui).result()[:500])
        print(step("screen 1")); l, t, w, h = S["screen"]
        assert _on_screen(l, t) and not _on_screen(l + w, t) and shot()[1].startswith(f"{min(w, 1280)}x")
        try: _mv(l + w, t); raise AssertionError("move off screen allowed")
        except RuntimeError: pass
        step("screen all"); assert S["screen"] is None and _on_screen(l + w, t)
        msgs = [{"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}},
                {"jsonrpc": "2.0", "method": "notifications/initialized"}, [], "junk",
                {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "wins"}}]
        r = subprocess.run([sys.executable, __file__], input="\n".join(json.dumps(m) for m in msgs) + "\n", capture_output=True, text=True, timeout=30)
        res = [json.loads(l) for l in r.stdout.splitlines()]
        assert [x["id"] for x in res] == [1, 2, 3] and len(res[1]["result"]["tools"]) == 4 and not res[2]["result"]["isError"], r.stdout
        print("stdio protocol ok")
    else:
        serve()
