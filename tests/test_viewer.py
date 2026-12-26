"""Tests of viewer/查看数据.html in headless Edge (or Chrome): its tables must equal those of parse_blog.py, cell by cell.

Cases: a made-up 5 MB log, the output of the mock game in tests/out/mock if there is one (made by a private test), a folder
of real logs if the environment variable GDR_REAL_LOGS names one, and files given as arguments. Then number formatting against Python, the CSV and zip export, hostile and damaged files, and the time a
5 MB log takes. The page is served from 127.0.0.1 with a test script added (and without its network ban, which would
block the results); a separate check makes sure that the page itself has no network or HTML-injection code.

Usage: python test_viewer.py [log file or folder ...]
"""
import base64
import csv
import glob
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import parse_blog  # noqa: E402

PAGE = os.path.join(ROOT, "viewer", "查看数据.html")
OUT = os.path.join(HERE, "out", "viewer")
MOCK = os.path.join(HERE, "out", "mock")
REAL = os.environ.get("GDR_REAL_LOGS", "")
BROWSERS = [r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe", r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
fails = []


def check(ok, what, detail=""):
    print(("PASS  " if ok else "FAIL  ") + what + (f"  {detail}" if detail and not ok else ""))
    if not ok:
        fails.append(what)


HOSTILE = "<img src=x onerror=window.pwned=1><script>window.pwned=1</script>"
LOAD = "BLOG,LOAD,{t},3,{seed},2,0,CIVILIZATION_ROME,LEADER_TRAJAN,GAMESPEED_STANDARD,MAPSIZE_HUGE,1,1,1,2,{s}"


# Texts that the pages of the mock game must show: names from NAME lines, with the id next to them.
NAMES = {"overview": ["名字 CIVILIZATION_ROME ROME", "名字 LEADER_X0 X0", "名字 GAMESPEED_ONLINE", "名字 MAPSIZE_STANDARD"], "modifiers": ["名字 POLICY_MOCK POLICY_MOCK", "名字 YIELD_SCIENCE"],
         "gpp": ["名字 GREAT_PERSON_CLASS_WRITER", "名字 GREAT_PERSON_INDIVIDUAL_4 4"], "events": ["名字 GOVERNMENT_DEMOCRACY GOVERNMENT_DEMOCRACY", "名字 ERA_1", "名字 TECH_1 TECH_1", "名字 BUILDING_WONDER_2"],
         "rome": ["名字 RRW_LAW_A RRW_LAW_A"]}


def hostile_files():
    p = "1,5,5,5,5,5,5,5,5,0,1,4,0,0,3,4,,,GOV,,0,1,1,1,NORMAL,,0,1"
    evil = [LOAD.format(t=1, seed=HOSTILE, s=5).replace("CIVILIZATION_ROME", HOSTILE),
            f"BLOG,P,1,0,{HOSTILE},L,{p}", f"BLOG,P,1,1,{HOSTILE},L,0{p[1:]}", f"BLOG,C,1,0,65536,{HOSTILE},1,4,5,5,5,5,5,5,1,0,0,0,U,{HOSTILE},4,0,0",
            f"BLOG,LBL,1,=cmd|'/c calc'!A1{HOSTILE},", "BLOG,LBL,2,constructor,D", "BLOG,Y,1,65536,SCIENCE,5,4||1;1|25|1;2||2;x|y|__proto__",
            f"BLOG,Y,1,65536,{HOSTILE},5,1||1", f"BLOG,MOD,1,+,__proto__,{HOSTILE},toString,YIELD_constructor,=1+1,City: 65536",
            f"BLOG,GPP,1,0,{HOSTILE},1,1,60,{HOSTILE},1", "BLOG,CG,1,65536,__proto__=3;constructor=1", f"BLOG,E,1,TECH,0,{HOSTILE},5,1,2,0",
            "BLOG,E,1,constructor,0,x", f"BLOG,ROME,1,0,1,1,1,1,1,1,0:{HOSTILE}@3", f"BLOG,GDS,1,0,{HOSTILE},{HOSTILE},1", f"BLOG,G,1,{HOSTILE},0,1,1;2;3",
            "BLOG,P", "BLOG,P,,,", "BLOG,Y,NaN,1,2,3", "BLOG,P,1e999,0,x", "BLOG,G,1,x,0,zz,1;2", "BLOG,", "BLOG,GE"]
    short = [LOAD.format(t=3, seed=8, s=1), "BLOG,P,3,0", "BLOG,P,3,0,CIV", "BLOG,C,3,0,65536", "BLOG,Y,3,65536,FOOD,", "BLOG,MOD,3,+", "BLOG,MOD,3,+,X", "BLOG,GPP,3,0,A,1,1,1,1,1", "BLOG,ROME,3,0,1", "BLOG,E,3,CITY,0"]
    return {"evil": "\n".join(evil), "short": "\n".join(short), "nolog": "hello\nworld " + HOSTILE, "empty": "", "nohead": "BLOG,P,1,0,X,Y\n",
            "hugeline": LOAD.format(t=1, seed=9, s=1) + "\nBLOG,P,1,0,X," + "y" * 3_000_000 + "\nBLOG,LBL,1," + "z" * 100000 + ",\nBLOG,Y,1,65536,FOOD,3,3||1",
            "binary": "".join(chr(random.randrange(1, 0x3000)) for _ in range(20000)), "loadonly": LOAD.format(t=1, seed=10, s=1)}


def big_file():
    """About 5 MB: 20 cities, 8 players, 400 turns."""
    out = [LOAD.format(t=1, seed=777, s=1)] + [f"BLOG,LBL,{i},来自第{i}种来源," + ("D" if i in (3, 4) else "") for i in range(1, 13)]
    r = random.Random(1)
    size = 0
    for t in range(1, 1000):
        lines = [f"BLOG,P,{t},{p},CIVILIZATION_{p},L,{int(p == 0)},{t * 3.17 + p:.2f},{t * 2.2:.2f},50,900,{t},100,{t * 2},{t * 3},0,20,{t},40,3,30,30,TECH_A,CIVIC_A,GOVERNMENT_X,2,3,40,11,25,NORMAL,,5,9" for p in range(8)]
        for c in range(20):
            cid = 65536 * (c + 1)
            lines.append(f"BLOG,C,{t},0,{cid},城市{c},{int(c == 0)},12,30,40,20,50,40,10,4,4,6,1,W,BUILDING_X,2,1,10")
            for y in parse_blog.YIELD_ORDER:
                e = [r.randrange(1, 900) / 100 for _ in range(9)]
                lines.append(f"BLOG,Y,{t},{cid},{y},{sum(e):.2f}," + ";".join(f"{v}||{i + 1}" for i, v in enumerate(e)) + f";{e[0] / 10:.2f}|15|10;{e[1] / 10:.2f}|5|11")
        size += sum(len(x.encode()) + 1 for x in lines)
        out += lines
        if size > 5 << 20:
            return "\n".join(out)


SCRIPT = r"""
(async () => {
  const send = (path, data) => fetch(path, {method: "POST", body: JSON.stringify(data)});
  try {
    const job = await (await fetch("/job")).json();
    const text = async p => new TextDecoder().decode(await (await fetch("/file?" + encodeURIComponent(p))).arrayBuffer());
    const out = {cases: {}, page: {}};
    for (const c of job.cases) {
      const files = [];
      for (const f of c.files) files.push(GDV.readFile({name: f.path, path: f.path, time: f.time, text: await text(f.path)}));
      const r = GDV.build(files, false);
      out.cases[c.name] = {last: r.games[r.games.length - 1].load.game_seed, warnings: r.warnings,
        games: r.games.map(g => ({seed: g.load.game_seed, mismatches: g.mismatches().length, tables: [...g.tables()].map(([n, [cols, rows]]) => [n, cols, rows.map(x => cols.map(k => x[k] === undefined ? null : x[k]))])}))};
    }
    out.round = job.numbers.map(x => [GDV.round(x, 1), GDV.round(x, 2), GDV.round(x, 4)]);
    out.g = job.numbers.map(x => GDV.g(x));
    out.cells = job.cells.map(x => GDV.csvCell(x));
    out.zip = await new Promise(async r => { const f = new FileReader(); f.onload = () => r(f.result.split(",")[1]);
      f.readAsDataURL(GDV.zipFile([["a.csv", GDV.csv(["x", "名"], [{x: 1, "名": "=1+1"}, {x: -2.5, "名": "中文,\"引号\""}])], ["b.txt", ""]])); });
    // the page itself: add() is what a drop or the file button calls
    const errors = []; const keep = console.error; console.error = (...a) => { errors.push(a.map(x => x && x.stack || String(x)).join(" ")); };
    addEventListener("error", e => errors.push("error: " + e.message));
    const tour = async () => {
      const seen = {};
      for (const tab of ["overview", "yields", "modifiers", "gpp", "events", "rome", "compare", "checks"]) {
        const b = [...document.querySelectorAll("#tabs button")].find(x => x.textContent === TAB_NAMES[tab]);
        if (!b) continue;
        const t0 = performance.now(); b.click(); document.body.offsetHeight;
        seen[tab] = {ms: Math.round(performance.now() - t0), text: $("view").textContent.length, svg: $("view").querySelectorAll("svg").length};
        const words = document.querySelector("main").innerText;
        seen[tab].secret = words.includes("Secret"); seen[tab].names = (job.names[tab] || []).filter(x => !words.includes(x));
      }
      return seen;
    };
    for (const [name, list] of Object.entries(job.pages)) {
      $("clear").click(); errors.length = 0;
      const files = [];
      for (const p of list) files.push(new File([await (await fetch("/file?" + encodeURIComponent(p))).arrayBuffer()], p.split(/[\\/]/).pop(), {lastModified: 1e12}));
      const t0 = performance.now();
      await add(files.map(f => { if (name === "paths") Object.defineProperty(f, "webkitRelativePath", {value: "SecretName/" + f.name}); return {file: f}; }));
      document.body.offsetHeight;
      state.ai = name === "all"; state.mod.live = false; state.ev.who = "all";
      const load = Math.round(performance.now() - t0);
      const secret = state.games.some(g => JSON.stringify([...g.tables()].concat(g.files, g.loads)).includes("Secret"));
      const ids = /ROME[\s\S]*TRAJAN/.test($("games").innerText);
      out.page[name] = {load, secret, ids, games: state.games.length, messages: state.messages, tabs: await tour(), errors: errors.slice(), pwned: !!window.pwned,
        injected: document.querySelectorAll("main img, main script").length, title: state.game ? $("games").textContent.slice(0, 200) : ""};
    }
    console.error = keep;
    // same file name from two people, and one file per game
    $("clear").click();
    const two = job.pages.all.slice(0, 1).concat(job.pages.all.slice(0, 1)), l = [];
    for (const [i, p] of two.entries()) l.push({file: new File([await (await fetch("/file?" + encodeURIComponent(p))).arrayBuffer()], "same.log", {lastModified: 1e12 + i})});
    await add(l);
    const merged = state.games.length; state.separate = true; rebuild();
    out.two = [state.files.map(f => f.path), merged, state.games.length];
    await send("/done", out);
  } catch (e) { await send("/done", {crash: String(e && e.stack || e)}); }
})();
"""


class Handler(BaseHTTPRequestHandler):
    job, allowed, result, done = {}, {}, None, threading.Event()

    def log_message(self, *a):
        pass

    def reply(self, data, kind):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        from urllib.parse import unquote
        if self.path == "/":
            with open(PAGE, encoding="utf-8") as f:
                page = re.sub(r'<meta http-equiv="Content-Security-Policy"[^>]*>', "", f.read())
            self.reply(page.replace("</body>", f"<script>{SCRIPT}</script></body>").encode(), "text/html; charset=utf-8")
        elif self.path == "/job":
            self.reply(json.dumps(self.job).encode(), "application/json")
        elif self.path.startswith("/file?") and unquote(self.path[6:]) in self.allowed:
            with open(unquote(self.path[6:]), "rb") as f:
                self.reply(f.read(), "application/octet-stream")
        else:
            self.send_error(404)

    def do_POST(self):
        Handler.result = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.reply(b"ok", "text/plain")
        self.done.set()


def same_cell(want, got):
    """want: text in the CSV of parse_blog.py; got: value in the page. Numbers must be the same number (20.0 = 20)."""
    if got is None:
        return want == ""
    if isinstance(got, str):
        return want == got
    try:
        w = float(want)
    except ValueError:
        return False
    return w == got or abs(w - got) <= 1e-12 * max(1, abs(w))      # last bit of an unrounded division


def compare(name, inputs, got):
    total = 0
    exact = True
    for game in got["games"]:
        out = os.path.join(OUT, "ref", re.sub(r"\W", "_", f"{name}_{game['seed']}"))
        with open(os.devnull, "w") as null:
            keep, sys.stdout, sys.stderr = (sys.stdout, sys.stderr), null, null
            try:
                parse_blog.main(list(inputs) + ["-o", out, "--game", game["seed"]])
            finally:
                sys.stdout, sys.stderr = keep
        bad = []
        for file, cols, rows in game["tables"]:
            with open(os.path.join(out, file), encoding="utf-8-sig", newline="") as f:
                want = list(csv.reader(f))
            if want[0] != cols or len(want) - 1 != len(rows):
                bad.append(f"{file}: columns or rows differ ({len(want) - 1} / {len(rows)})")
                continue
            for i, (w, r) in enumerate(zip(want[1:], rows)):
                for c, a, b in zip(cols, w, r):
                    total += 1
                    if not same_cell(a, b):
                        bad.append(f"{file} row {i + 1} {c}: {a!r} / {b!r}")
                    elif not isinstance(b, str) and b is not None and float(a) != b:
                        exact = False
        with open(os.path.join(out, "summary.md"), encoding="utf-8") as f:
            m = re.search(r"- (\d+) 条城市产出的「各来源基础之和」", f.read())
        if (int(m.group(1)) if m else 0) != game["mismatches"]:
            bad.append(f"mismatch count {m and m.group(1)} / {game['mismatches']}")
        check(not bad, f"{name}: game {game['seed']}: tables equal to parse_blog.py", str(bad[:5]) + f" and {len(bad)} in all")
    print(f"      {total} cells compared" + ("" if exact else ", some differ in the last bit of an unrounded division"))


WRITTEN = []


def write_files():
    for n, t in (hostile_files() | {"big": big_file()}).items():
        with open(os.path.join(OUT, "files", n + ".log"), "w", encoding="utf-8", newline="\n") as f:
            f.write(t)
        WRITTEN.append(n)


def main():
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(os.path.join(OUT, "files"))
    with open(PAGE, encoding="utf-8") as f:
        page = f.read()
    code = re.sub(r"\"http://www\.w3\.org/2000/svg\"", "", page)
    found = re.findall(r"https?://|innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\b|new Function|fetch\(|XMLHttpRequest|WebSocket|sendBeacon|import\(|<link|srcset| src=", code)
    check(not found and "default-src 'none'" in page, "page: no network access, no HTML from data, no eval", str(found))

    cases = []
    paths = {}
    if os.path.isdir(MOCK):
        paths = {m: [os.path.join(MOCK, m)] for m in ("print", "file", "dll", "lone", "broken", "noopen", "copies", "cut")}
        paths["paths"] = [os.path.join(MOCK, "paths", "SecretName")]
        paths["print+file"] = [os.path.join(MOCK, "print"), os.path.join(MOCK, "file")]
        norome = os.path.join(HERE, "out", "mock_norome", "file")
        if os.path.isdir(norome):
            paths["norome"] = [norome]
    else:
        print("SKIP  mock game: tests/out/mock is missing")
    write_files()
    paths["big"] = [os.path.join(OUT, "files", "big.log")]
    if os.path.isdir(REAL):
        paths["real logs"] = [REAL]
    for a in sys.argv[1:]:
        paths[os.path.basename(a)] = [os.path.abspath(a)]
    # the real logs are copied, so a game that is running cannot change them under the test
    for name, inputs in paths.items():
        files = parse_blog.find_logs(inputs, False)
        cases.append({"name": name, "files": [{"path": f, "time": os.path.getmtime(f)} for f in files]})

    pages = {}
    for n in WRITTEN:
        pages[n] = [os.path.join(OUT, "files", n + ".log")]
    by_name = {c["name"]: [f["path"] for f in c["files"]] for c in cases}
    if "file" in by_name:
        pages.update({"paths": by_name["paths"], "mock": by_name["file"], "cut mock": by_name["cut"]})
    pages["all"] = pages.get("mock", pages["big"]) + by_name.get("real logs", []) + pages["evil"] + pages["nolog"]
    r = random.Random(7)
    numbers = [r.uniform(-300, 300) for _ in range(4000)] + [r.randrange(-99999, 99999) / 100 for _ in range(4000)] + \
              [k / 8 for k in range(-400, 400)] + [k / 32 for k in range(-400, 400)] + [r.uniform(-1, 1) * 10 ** r.randrange(-8, 9) for _ in range(4000)] + [0.0, 1e6, 123456.5, 12345.25]
    cells = ["=1+1", "+1", "-2.5", "-x", "@a", "-", "\t=1", "a,b", 'q"q', None, 5, "正常", "+5%"]
    Handler.job = {"cases": cases, "pages": pages, "numbers": numbers, "cells": cells, "names": NAMES}
    Handler.allowed = {p for l in list(pages.values()) + list(by_name.values()) for p in l}

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    browser = next(b for b in BROWSERS if os.path.isfile(b))
    profile = tempfile.mkdtemp(prefix="gdr_viewer_")
    t0 = time.time()
    proc = subprocess.Popen([browser, "--headless=new", "--disable-gpu", "--no-first-run", "--window-size=1280,900", f"--user-data-dir={profile}",
                             f"http://127.0.0.1:{server.server_address[1]}/"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    ok = Handler.done.wait(100)
    proc.terminate()
    proc.wait(20)
    server.shutdown()
    time.sleep(0.5)
    shutil.rmtree(profile, ignore_errors=True)
    res = Handler.result or {"crash": "no answer from the browser"}
    if not ok or "crash" in res:
        check(False, "browser run", res.get("crash", "timeout"))
        return 1
    print(f"      browser run: {time.time() - t0:.0f} s")

    for c in cases:
        compare(c["name"], paths[c["name"]], res["cases"][c["name"]])
    if "broken" in paths:
        check(len(res["cases"].get("broken", {}).get("warnings", [])) == 0, "broken: no warning when both parts are given")
    if "real logs" in paths:
        segs = parse_blog.segments(parse_blog.find_logs([REAL], False))
        check(res["cases"]["real logs"]["last"] == segs[-1]["load"]["game_seed"], "real logs: same default game")

    bad = [(x, a, [round(x, n) for n in (1, 2, 4)]) for x, a in zip(numbers, res["round"]) if a != [round(x, n) for n in (1, 2, 4)]]
    check(not bad, f"round() like Python on {len(numbers)} numbers", str(bad[:3]))
    bad = [(x, a, f"{x:g}") for x, a in zip(numbers, res["g"]) if a != f"{x:g}"]
    check(not bad, f"number text like Python on {len(numbers)} numbers", str(bad[:3]))
    check(res["cells"] == ["'=1+1", "+1", "-2.5", "'-x", "'@a", "-", "'\t=1", '"a,b"', '"q""q"', "", "5", "正常", "'+5%"], "CSV cells: quoting, formulas disarmed, numbers kept", str(res["cells"]))
    z = zipfile.ZipFile(io.BytesIO(base64.b64decode(res["zip"])))
    check(z.testzip() is None and z.namelist() == ["a.csv", "b.txt"] and z.read("a.csv").decode("utf-8") == '\ufeffx,名\r\n1,\'=1+1\r\n-2.5,"中文,""引号"""\r\n',
          "zip export opens, UTF-8 with BOM")

    for name, p in res["page"].items():
        games = {"nolog": 0, "empty": 0, "nohead": 0, "binary": 0}.get(name)
        ok = not p["errors"] and not p["pwned"] and not p["injected"] and (p["games"] == 0 and p["messages"] if games == 0 else p["games"] > 0 and all(t["text"] for t in p["tabs"].values()))
        check(bool(ok), f"page: {name}: {p['games']} game(s), {len(p['tabs'])} tabs, load {p['load']} ms, slowest tab {max([t['ms'] for t in p['tabs'].values()] or [0])} ms", json.dumps(p, ensure_ascii=False)[:900])
        if p["messages"]:
            print("      " + " | ".join(m[:120] for m in p["messages"]))
    if "mock" in pages:
        missing = {tab: t["names"] for tab, t in res["page"]["mock"]["tabs"].items() if t["names"]}
        check(not missing, "names: every view shows them with the id", str(missing))
        check(res["page"]["paths"]["ids"], "names: a file without NAME lines shows the ids")
    leaks = [(n, tab) for n, p in res["page"].items() for tab, t in p["tabs"].items() if t["secret"]] + [n for n, p in res["page"].items() if p["secret"]]
    check(res["page"].get("paths", {"games": 1})["games"] == 1 and not leaks, "paths: no folder on any page or in any table", str(leaks))
    b = res["page"]["big"]
    check(b["load"] < 3000 and max(t["ms"] for t in b["tabs"].values()) < 1500, f"5 MB file ({os.path.getsize(pages['big'][0]) / 1048576:.1f} MB) stays responsive", str(b))
    check(res["two"] == [["same.log", "same.log（第 2 份）"], 1, 2], "two files with one name are both kept; can be counted separately", str(res["two"]))
    print(f"\n{'ALL PASSED' if not fails else str(len(fails)) + ' FAILED'}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
