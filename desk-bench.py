"""Benchmark for desk.py over real MCP stdio (no SDK). Usage: python desk-bench.py [path\\to\\desk.py] [-n 10]
Opens its own Notepad window, types into a new tab, closes it without saving. Don't touch mouse/keyboard while it runs.
Results: table on stdout + desk-bench-last.json (next run shows the change against it)."""
import ctypes, json, os, statistics as st, subprocess, sys, threading, time
from ctypes import wintypes as W

HERE = os.path.dirname(os.path.abspath(__file__))
DESK = next((a for a in sys.argv[1:] if a.endswith(".py")), os.path.join(HERE, "desk.py"))
N = int(sys.argv[sys.argv.index("-n") + 1]) if "-n" in sys.argv else 10
LAST = os.path.join(HERE, "desk-bench-last.json")

class Desk:
    def __init__(self):
        t = time.perf_counter()
        self.p = subprocess.Popen([sys.executable, DESK], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        self.id, self.lock = 0, threading.Lock()
        r = self.rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "bench", "version": "1"}})
        self.startup = time.perf_counter() - t
        self.p.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n'); self.p.stdin.flush()
        self.init = r

    def rpc(self, method, params=None):
        self.id += 1
        self.p.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.id, "method": method, "params": params or {}}).encode() + b"\n")
        self.p.stdin.flush()
        line = self.p.stdout.readline()
        if not line: raise RuntimeError("desk exited")
        m = json.loads(line)
        assert m.get("id") == self.id, m
        if "error" in m: raise RuntimeError(m["error"])
        return m["result"]

    def call(self, name, **args):  # -> (seconds, bytes on the wire, text of first item, result)
        t = time.perf_counter(); r = self.rpc("tools/call", {"name": name, "arguments": args}); dt = time.perf_counter() - t
        txt = "\n".join(c.get("text", "") for c in r["content"] if c["type"] == "text")
        if r.get("isError") or "failed:" in txt: raise RuntimeError(f"{name} {args}: {txt[:300]}")
        return dt, len(json.dumps(r)), txt, r

    def cpu(self):  # process CPU seconds (user + kernel)
        ft = [W.FILETIME() for _ in range(4)]
        ctypes.windll.kernel32.GetProcessTimes(int(self.p._handle), *map(ctypes.byref, ft))
        return sum((f.dwHighDateTime << 32 | f.dwLowDateTime) for f in ft[2:]) / 1e7

    def close(self):
        t = time.perf_counter(); self.p.stdin.close(); self.p.wait(10); return time.perf_counter() - t

R = {}  # metric -> value

def rec(name, times=None, size=None, **extra):
    if times: R[name] = {"med_ms": round(st.median(times) * 1000, 1), "max_ms": round(max(times) * 1000, 1)}
    else: R[name] = {}
    if size is not None: R[name]["bytes"] = size
    R[name].update(extra)

def rep(d, name, **args):
    out = [d.call(name, **args) for _ in range(N)]
    return [o[0] for o in out], out[-1][1], out[-1][2]

def main():
    # startup / shutdown (fresh processes)
    starts, stops = [], []
    for _ in range(max(3, N // 2)):
        d = Desk(); starts.append(d.startup); stops.append(d.close())
    rec("startup", starts); rec("shutdown", stops)

    d = Desk()
    tl = d.rpc("tools/list")
    rec("tools/list", size=len(json.dumps(tl)), instructions=len(d.init.get("instructions", "")))

    t, b, _ = rep(d, "wins"); rec("wins", t, b)
    t, b, _ = rep(d, "act", steps=["wait 0"]); rec("act overhead", t, b)
    for w in (1280, 800, 400):
        t, b, _ = rep(d, "shot", w=w); rec(f"shot w={w}", t, b)

    # Notepad: own window, own tab
    np_before = sum("Notepad" in l or "Editor" in l for l in d.call("wins")[2].splitlines())
    dt, _, txt, _ = d.call("act", steps=["run notepad", "wait 1"])
    np_after = sum("Notepad" in l or "Editor" in l for l in d.call("wins")[2].splitlines())
    own_window = np_after > np_before
    rec("run notepad", [dt])
    try:
        d.call("act", steps=["key ctrl+n", "wait 0.5"])
        t = [d.call("ui")[0]]; t2, b, _ = rep(d, "ui"); rec("ui notepad (first)", t); rec("ui notepad", t2, b)
        t, b, _ = rep(d, "ui", find="Datei"); rec("ui find", t, b)
        text = "Benchmark äöü 🙂 " * 12  # ~200 chars
        dt, *_ = d.call("act", steps=[f"type {text}"]); rec("type 200 chars", [dt])
        dt, *_ = d.call("act", steps=["typek Hello World 1234567890 äöüÄÖÜß 🙂 @€ ok"]); rec("typek 38 chars", [dt])
        dt, *_ = d.call("act", steps=["key ctrl+home", "key ctrl+end"]); rec("key 2 combos", [dt])
        full = d.call("ui")[1]
        dt, b, out, _ = d.call("act", steps=["typek x"], then="diff"); rec("act+diff (1 change)", [dt], b, full_ui_bytes=full)
        d.call("act", steps=["key backspace"])
        docs = d.call("ui", find="doc")[2].splitlines()[1:]
        if not docs: raise RuntimeError("Notepad text area not found (window lost focus? another program or Claude session using the PC?)")
        doc = docs[0].split()[0]
        dt, _, got, _ = d.call("act", steps=[f"read {doc}"], then="none"); rec("read full text", [dt])
        t, *_ = rep(d, "act", steps=['read "Text-Editor"'], then="none"); rec("read by \"name\"", t)  # name lookup = one ui inside act
        want = text + "Hello World 1234567890 äöüÄÖÜß 🙂 @€ ok"
        rec("typed text correct", ok=got == want)
        if got != want: R["typed text correct"]["got"] = got  # what actually arrived
        dt, _, out, _ = d.call("act", steps=["waitfor hello 5"]); rec("waitfor (present)", [dt])
        dt, _, out, _ = d.call("act", steps=['if "zzz nowhere": key ctrl+a', 'unless "zzz nowhere": wait 0'], then="none")
        rec("if+unless", [dt])
        if "failed" in out: raise RuntimeError(out)
        t, b, out = rep(d, "ui", find="tab"); rec("ui find role", t, b, lines=len(out.splitlines()) - 1)
        n_fg = len(d.call("ui", win="Notepad")[2].splitlines())
        d.call("act", steps=["focus Claude", "wait 0.3"])  # Notepad now behind another window
        dt, _, out, _ = d.call("ui", win="Notepad"); rec("ui win= background", [dt], lines=f"{len(out.splitlines())}/{n_fg}")
    finally:  # close our tab without saving, then our window
        d.call("act", steps=["key ctrl+w", "wait 0.7"])
        lines = d.call("ui")[2].splitlines()
        btn = next((l.split()[0] for l in lines if " btn " in f" {l} " and ("nicht speichern" in l.lower() or "don't save" in l.lower())), None)
        if btn: d.call("act", steps=[f"click {btn}", "wait 0.5"])
        if own_window: d.call("act", steps=["key alt+f4", "wait 0.5"])
        d.call("act", steps=["release"])

    # idle CPU, border off then on
    c = d.cpu(); time.sleep(5); rec("idle cpu border off", pct=round((d.cpu() - c) / 5 * 100, 2))
    d.call("act", steps=["wait 0"]); c = d.cpu(); time.sleep(5); rec("idle cpu border on", pct=round((d.cpu() - c) / 5 * 100, 2))
    d.call("act", steps=["release"]); d.close()

def show():
    try: prev = json.load(open(LAST, encoding="utf-8"))
    except (OSError, ValueError): prev = {}
    print(f"desk benchmark  n={N}  {DESK}\n")
    print(f"{'metric':24} {'median':>9} {'max':>9} {'bytes':>8} {'other':>8}   change vs last")
    for k, v in R.items():
        other = v.get("pct", v.get("ok", v.get("lines", v.get("instructions", ""))))
        p = prev.get(k, {}); ch = []
        for f, u in (("med_ms", "ms"), ("bytes", "B"), ("pct", "%")):
            if f in v and f in p and p[f]: ch.append(f"{(v[f] - p[f]) / p[f] * 100:+.0f}% {f.split('_')[0]}")
        fmt = lambda f: f"{v[f]:.1f}" if f in v else "-"
        print(f"{k:24} {fmt('med_ms'):>9} {fmt('max_ms'):>9} {str(v.get('bytes', '-')):>8} {str(other):>8}   {', '.join(ch)}")
    json.dump(R, open(LAST, "w", encoding="utf-8"), indent=1)

if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    try: main()
    finally: show()
