#!/usr/bin/env python3
"""parse_blog.py - turn Game Data Recorder files (BLOG,... lines) into CSV tables and a short summary.

Usage:
    python parse_blog.py <log file or folder> [more files/folders ...] [-o OUT_DIR] [--by-name] [--game SEED]

* Input: the mod's own files, Documents/My Games/Sid Meier's Civilization VI/GameDataLogs/GameData_<seed>.log,
  and Lua.log files (older versions of the mod, or sessions in which the mod could not write its own file).
  File names do not matter. A folder is searched recursively for *.log files that contain BLOG lines.
* One file can hold many play sessions; each starts with a LOAD line. Since BLOG v3 the LOAD line has the
  start time of the session: if every session has one, sessions are ordered by it. Otherwise files are
  read in modification-time order (oldest first), or by path name with --by-name.
* A session is written either to the mod's file or to Lua.log, never to both. If writing the file fails in the
  middle, the rest is in Lua.log after a CONT line: give both files and the two parts are joined.
  Copies of the same file (an older and a newer one, for example) are counted once.
* Replayed turns: every game load writes a LOAD line with its turn L. Everything recorded
  earlier for turns >= L is dropped, so after reloading an older save only the timeline that
  was played last is kept.
* If the logs contain several games (different game seeds), only the game of the last load is
  used unless --game SEED is given.

Output (default folder: blog_out next to the first input):
    players.csv  cities.csv  yields.csv  yield_sources.csv  city_gpp.csv  player_gpp.csv
    modifiers.csv  events.csv  rome.csv  replay.csv  human_curve.csv  names.csv  api.txt  summary.md

The tables hold type ids (TECH_POTTERY). names.csv gives the name of each id in the language the game ran in
(recorded since BLOG v4); summary.md uses these names. Folders of the computer are never written to the output.

Only the Python standard library is used.
"""
import argparse
import csv
import math
import re
import os
import statistics
import sys
from collections import defaultdict

# Field names of each line kind, in the order GameDataRecorder.lua writes them (BLOG v1-v4).
P_FIELDS = ["turn", "pid", "civ", "leader", "human", "science", "culture", "gold_net", "gold_balance",
            "faith", "faith_balance", "production", "food", "tourism", "cities", "population",
            "specialty_districts", "wonders", "techs", "civics", "researching", "progressing_civic",
            "government", "government_tier", "era", "era_score", "dark_threshold", "golden_threshold",
            "age", "dedications", "trade_routes", "trade_capacity"]
C_FIELDS = ["turn", "pid", "city_id", "name", "capital", "population", "food", "production", "gold",
            "science", "culture", "faith", "food_surplus", "specialty_districts", "districts", "wonders",
            "producing_kind", "producing", "rome_rank", "in_domestic_routes", "route_pct"]
ROME_FIELDS = ["turn", "pid", "municipia", "coloniae", "metropoles", "urbs", "capital_in_routes",
               "metropolis_in_routes", "laws"]
LOAD_FIELDS = ["turn", "version", "game_seed", "map_seed", "local_pid", "civ", "leader", "speed",
               "map_size", "start_turn", "hd", "rome_mod", "majors", "session"]
# Events: turn, kind, pid, then kind-specific fields.
E_FIELDS = {
    "TECH":    ["item", "cost", "boosted", "boost_amount", "canceled"],
    "CIVIC":   ["item", "cost", "boosted", "boost_amount", "canceled"],
    "TBOOST":  ["item", "cost", "before", "after", "boost_amount", "completed_now", "was_current"],
    "CBOOST":  ["item", "cost", "before", "after", "boost_amount", "completed_now", "was_current"],
    "WONDER":  ["item", "city_id"],
    "GP":      ["class", "item"],
    "CITY":    ["city_id", "x", "y", "city_count"],
    "PROJECT": ["item", "city_id", "space_race"],
    "GOV":     ["item"],
    "ERA":     ["item", "previous"],
}
EVENT_COLUMNS = ["turn", "kind", "pid", "item", "cost", "boosted", "boost_amount", "before", "after",
                 "completed_now", "was_current", "canceled", "city_id", "class", "x", "y", "city_count",
                 "space_race", "previous"]
YIELD_NAMES = ["food", "production", "gold", "science", "culture", "faith"]

KNOWN_VERSIONS = ("1", "2", "3", "4")

LAUNCH_PROJECT = "PROJECT_LAUNCH_EXOPLANET_EXPEDITION"


def num(s):
    if s is None or s == "":
        return None
    try:
        v = float(s)
    except ValueError:
        return None
    return int(v) if v.is_integer() else v


# ----------------------------------------------------------------------------- reading
def find_logs(paths, by_name):
    files = []
    for p in paths:
        if os.path.isdir(p):
            for root, _, names in os.walk(p):
                for n in names:
                    if n.lower().endswith(".log"):
                        files.append(os.path.join(root, n))
        elif os.path.isfile(p):
            files.append(p)
        else:
            print(f"warning: not found: {p}", file=sys.stderr)
    files = [f for f in files if has_blog(f)]
    files.sort(key=(lambda f: f.lower()) if by_name else (lambda f: (os.path.getmtime(f), f.lower())))
    return files


def has_blog(path):
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            if "BLOG," in line:
                return True
    return False


# "D:\folder\...\File.lua" -> "File.lua" (also \\server\...). No version writes folders into a record on purpose;
# this makes sure that none gets from an old or edited log into the tables.
FOLDERS = re.compile(r"(^|[^A-Za-z])(?:[A-Za-z]:[\\/]|\\\\)[^,:;|]*[\\/]")


def without_folders(text):
    return FOLDERS.sub(r"\1", text) if "\\" in text or ":/" in text else text


def read_blog_lines(path):
    """Yield the BLOG record of each line as a list of fields (prefix and kind included)."""
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for line in f:
            i = line.find("BLOG,")
            if i < 0:
                continue
            yield without_folders(line[i + 5:].rstrip("\r\n")).split(",")


def segments(files):
    """Split the logs into play segments, one per LOAD line, in playing order."""
    segs = []
    known = {}      # (turn, game seed, session) -> segment; only for LOAD lines with a session time
    conts = []      # parts that went on in Lua.log after the mod's own file could not be written
    for path in files:
        cur = None  # records before the first LOAD of a file have no game context: skipped
        for rec in read_blog_lines(path):
            if rec[0] == "LOAD":
                load = dict(zip(LOAD_FIELDS, rec[1:]))
                cur = {"load": load, "file": path, "records": []}
                key = (load.get("turn"), load.get("game_seed"), load.get("session"))
                if key[2] and key in known:
                    known[key].append(cur)          # another copy of the same session
                else:
                    copies = [cur]
                    segs.append(copies)
                    if key[2]:
                        known[key] = copies
            elif rec[0] == "CONT":
                key = tuple((rec[1:] + ["", "", ""])[:3])
                cur = {"load": dict(zip(("turn", "game_seed", "session"), key)), "file": path, "records": []}
                conts.append((key, cur))
            elif cur is not None:
                cur["records"].append(rec)
    out = [max(copies, key=lambda c: len(c["records"])) for copies in segs]     # the most complete copy
    by_key = {(c["load"].get("turn"), c["load"].get("game_seed"), c["load"].get("session")): c for c in out}
    joined = set()
    for key, part in sorted(conts, key=lambda kp: -len(kp[1]["records"])):
        if key in joined:
            continue                                # another copy of the same Lua.log
        joined.add(key)
        if key in by_key:
            by_key[key]["records"].extend(part["records"])
        elif part["records"]:
            print(f"warning: {os.path.basename(part['file'])}: the first part of this session is in GameData_{key[1]}.log, "
                  f"which was not given", file=sys.stderr)
            out.append(part)
    times = [num(c["load"].get("session")) for c in out]
    if out and all(isinstance(t, int) for t in times):
        out.sort(key=lambda c: num(c["load"]["session"]))       # stable: equal times keep the file order
    return out


# ----------------------------------------------------------------------------- timeline
class Timeline:
    """Keeps only the timeline played last: a LOAD at turn L drops all data with turn >= L."""

    def __init__(self):
        self.players = {}       # (turn, pid) -> row dict
        self.cities = {}        # (turn, pid, city_id) -> row
        self.rome = {}          # (turn, pid) -> row
        self.events = []        # row dicts, in order
        self.replay = {}        # (dataset, pid, turn) -> value
        self.replay_names = {}  # dataset -> display name
        self.yields = {}        # (turn, city_id, yield) -> row with "entries" [(value, pct, label, is_detail)]
        self.city_gpp = {}      # (turn, city_id) -> {class: points}
        self.player_gpp = {}    # (turn, pid, class) -> row
        self.mods = []          # MOD records in order: {turn, sign, ...}
        self.api = {}           # object -> [names], from the last load
        self.ge = None
        self.loads = []
        self.names = {}         # type id -> name in the game's language, from every load of this game

    def truncate(self, turn):
        self.players = {k: v for k, v in self.players.items() if k[0] < turn}
        self.cities = {k: v for k, v in self.cities.items() if k[0] < turn}
        self.rome = {k: v for k, v in self.rome.items() if k[0] < turn}
        self.events = [e for e in self.events if e["turn"] < turn]
        self.replay = {k: v for k, v in self.replay.items() if k[2] < turn}
        self.yields = {k: v for k, v in self.yields.items() if k[0] < turn}
        self.city_gpp = {k: v for k, v in self.city_gpp.items() if k[0] < turn}
        self.player_gpp = {k: v for k, v in self.player_gpp.items() if k[0] < turn}
        self.mods = [m for m in self.mods if m["turn"] < turn]

    def add_segment(self, seg):
        L = num(seg["load"]["turn"])
        self.loads.append(seg["load"] | {"file": os.path.basename(seg["file"])})
        if L is not None:
            self.truncate(L)
        labels = {}
        api = {}
        for rec in seg["records"]:
            kind, f = rec[0], rec[1:]
            if kind == "P" and len(f) >= 3:
                row = dict(zip(P_FIELDS, f))
                self.players[(num(row["turn"]), num(row["pid"]))] = row
            elif kind == "C" and len(f) >= 3:
                row = dict(zip(C_FIELDS, f))
                self.cities[(num(row["turn"]), num(row["pid"]), row["city_id"])] = row
            elif kind == "ROME" and len(f) >= 3:
                row = dict(zip(ROME_FIELDS, f))
                self.rome[(num(row["turn"]), num(row["pid"]))] = row
            elif kind == "E" and len(f) >= 3:
                ek = f[1]
                row = {"turn": num(f[0]), "kind": ek, "pid": num(f[2])}
                row.update(dict(zip(E_FIELDS.get(ek, []), f[3:])))
                self.events.append(row)
            elif kind == "NAME" and len(f) >= 2:
                if f[1]:
                    self.names[f[0]] = f[1]
            elif kind == "LBL" and len(f) >= 2:
                # third field "D": a per-building / per-district line that repeats part of a summary line
                labels[f[0]] = (f[1], len(f) >= 3 and f[2] == "D")
            elif kind == "Y" and len(f) >= 4:
                entries = []
                for part in (f[4].split(";") if len(f) > 4 and f[4] else []):
                    v, pc, lab = (part.split("|") + ["", "", ""])[:3]
                    text, detail = labels.get(lab, ("#" + lab, False))
                    v, pc = num(v), num(pc)
                    if pc is None and BONUS_LABEL.match(text):   # files of early versions hold these as values
                        v, pc = None, v
                    entries.append((v, pc, text, detail))
                fill_percent_values(num(f[3]), entries)
                self.yields[(num(f[0]), f[1], f[2])] = {"turn": num(f[0]), "city_id": f[1], "yield": f[2],
                                                        "total": num(f[3]), "entries": entries}
            elif kind == "CG" and len(f) >= 2:
                pts = {}
                for part in (f[2].split(";") if len(f) > 2 and f[2] else []):
                    if "=" in part:
                        k, v = part.split("=", 1)
                        if not k.startswith("GREAT_PERSON_CLASS_"):
                            k = "GREAT_PERSON_CLASS_" + k
                        pts[k] = num(v)
                self.city_gpp[(num(f[0]), f[1])] = pts
            elif kind == "GPP" and len(f) >= 8:
                row = dict(zip(["turn", "pid", "class", "points_total", "points_per_turn", "recruit_cost",
                                "candidate", "city_base_sum"], f))
                self.player_gpp[(num(f[0]), num(f[1]), f[2])] = row
            elif kind == "MOD" and len(f) >= 2:
                m = dict(zip(["turn", "sign", "modifier", "source", "effect", "target", "amount", "owner"], f))
                m["turn"] = num(m["turn"])
                self.mods.append(m)
            elif kind == "GE":
                self.ge = f
            elif kind == "API" and len(f) >= 3:
                api.setdefault(f[0], []).extend(x for x in f[2].split(";") if x)
            elif kind == "GDS" and len(f) >= 4:
                self.replay_names[f[2]] = f[3]
            elif kind == "G" and len(f) >= 5:
                ds, pid, t0 = f[1], num(f[2]), num(f[3])
                for i, v in enumerate(f[4].split(";")):
                    if v != "":
                        self.replay[(ds, pid, t0 + i)] = num(v)
        if api:
            self.api = api

    def name(self, type_id, prefix=""):
        """The name of a type id; the id (without the prefix) if the log has no name for it."""
        type_id = type_id or ""
        return self.names.get(type_id) or type_id.removeprefix(prefix)

    def dedupe_events(self):
        """One TECH/CIVIC/boost/WONDER per player and item (the last one in the kept timeline)."""
        unique_kinds = {"TECH", "CIVIC", "TBOOST", "CBOOST", "WONDER"}
        last = {}
        for i, e in enumerate(self.events):
            if e["kind"] in unique_kinds:
                last[(e["kind"], e["pid"], e.get("item"))] = i
        self.events = [e for i, e in enumerate(self.events)
                       if e["kind"] not in unique_kinds or last[(e["kind"], e["pid"], e.get("item"))] == i]
        self.events.sort(key=lambda e: (e["turn"], e["pid"] if e["pid"] is not None else -1))


# ----------------------------------------------------------------------------- output helpers
def write_csv(path, columns, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore")
        w.writeheader()
        for r in rows:
            w.writerow(r)


def fmt(v, digits=1):
    if v is None:
        return "-"
    if isinstance(v, float):
        if abs(v) >= 100:
            return f"{v:,.0f}"
        return f"{v:.{digits}f}"
    return str(v)


def pct(v, digits=1):
    return "-" if v is None else f"{v * 100:.{digits}f}%"


def md_table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    for r in rows:
        out.append("| " + " | ".join(str(x) for x in r) + " |")
    return "\n".join(out)


def geo_mean_growth(series, t0, t1):
    """Average per-turn growth between turns t0 and t1 (compound)."""
    a, b = series.get(t0), series.get(t1)
    if not a or not b or a <= 0 or t1 <= t0:
        return None
    return (b / a) ** (1.0 / (t1 - t0)) - 1


# ----------------------------------------------------------------------------- analysis
def human_pid(tl):
    for load in reversed(tl.loads):
        v = num(load.get("local_pid"))
        if v is not None and v >= 0:
            return v
    return None


def build_human_curve(tl, hp):
    """Per-turn empire numbers of the human player, with the capital's share."""
    by_turn_cities = defaultdict(list)
    for (t, pid, _), row in tl.cities.items():
        if pid == hp:
            by_turn_cities[t].append(row)
    curve = []
    prev_sci = None
    coefs = {t: empire_coefficients(tl, hp, t) for t in sorted({k[0] for k in tl.yields})}
    for (t, pid), p in sorted(tl.players.items()):
        if pid != hp:
            continue
        sci, cul = num(p["science"]), num(p["culture"])
        cities = by_turn_cities.get(t, [])
        cap = next((c for c in cities if c["capital"] == "1"), None)
        tot = {y: sum(num(c[y]) or 0 for c in cities) for y in YIELD_NAMES}
        share = {}
        for y in ("science", "culture", "production", "gold", "faith", "food"):
            share[y] = (num(cap[y]) / tot[y]) if cap and tot[y] else None
        wonder_prod = sum(num(c["production"]) or 0 for c in cities if c["producing_kind"] == "W")
        n_cities = len(cities) or num(p["cities"])
        row = {
            "turn": t, "science": sci, "culture": cul,
            "science_plus_culture": (sci or 0) + (cul or 0),
            "science_growth": (sci / prev_sci - 1) if sci and prev_sci else None,
            "gold_net": num(p["gold_net"]), "faith": num(p["faith"]), "production": num(p["production"]),
            "food": num(p["food"]), "cities": num(p["cities"]), "population": num(p["population"]),
            "specialty_districts": num(p["specialty_districts"]),
            "specialty_per_city": (num(p["specialty_districts"]) / n_cities) if n_cities else None,
            "wonders": num(p["wonders"]), "techs": num(p["techs"]), "civics": num(p["civics"]),
            "capital_science_share": share["science"], "capital_culture_share": share["culture"],
            "capital_production_share": share["production"], "capital_gold_share": share["gold"],
            "capital_faith_share": share["faith"], "capital_food_share": share["food"],
            "capital_population": num(cap["population"]) if cap else None,
            "wonder_production": wonder_prod,
            "wonder_production_share": (wonder_prod / tot["production"]) if tot["production"] else None,
            "government": p["government"], "era": num(p["era"]), "age": p["age"],
        }
        for yname, key in (("SCIENCE", "science"), ("CULTURE", "culture"), ("PRODUCTION", "production"),
                           ("GOLD", "gold"), ("FAITH", "faith"), ("FOOD", "food")):
            c = coefs.get(t, {}).get(yname)
            row[f"{key}_city_base"] = round(c["base"], 1) if c else None
            row[f"{key}_coefficient"] = round(c["coef"], 4) if c and c["coef"] is not None else None
        curve.append(row)
        prev_sci = sci
    return curve


def first_turn(curve, key, threshold):
    for r in curve:
        v = r.get(key)
        if v is not None and v >= threshold:
            return r["turn"]
    return None


def boost_stats(events, pid, boost_kind, done_kind):
    boosts = [e for e in events if e["kind"] == boost_kind and e["pid"] == pid]
    clean = []
    for e in boosts:
        amt, cost = num(e.get("boost_amount")), num(e.get("cost"))
        if amt and cost and amt > 0 and e.get("was_current") != "1" and e.get("completed_now") != "1":
            clean.append(amt / cost)
    done = [e for e in events if e["kind"] == done_kind and e["pid"] == pid]
    return boosts, clean, done


YIELD_ORDER = {"FOOD": 0, "PRODUCTION": 1, "GOLD": 2, "SCIENCE": 3, "CULTURE": 4, "FAITH": 5}
YIELD_COLUMNS = ["turn", "city_id", "city_name", "yield", "total", "base", "coefficient", "pct_total",
                 "flat_sum", "pct_detail", "flat_detail"]
PLAYER_GPP_COLUMNS = ["turn", "pid", "class", "points_total", "points_per_turn", "recruit_cost", "candidate",
                      "city_base_sum", "per_turn_over_base", "turns_to_recruit"]
MOD_COLUMNS = ["modifier", "source", "effect", "target", "amount", "owner", "city_id", "from_turn", "to_turn"]


# "-15 towards districts": a percentage, though the game's tooltip shows no percent sign and no amount.
BONUS_LABEL = re.compile("建造|towards ")


def fill_percent_values(total, entries):
    """Percent lines without an amount: every percentage applies to the same base, so
    total = base + known amounts + base * (their percentages) / 100 gives the base and then the amounts."""
    open_pct = sum(pc for v, pc, _, _ in entries if v is None and pc is not None)
    if total is None or not open_pct or open_pct <= -100:
        return
    base = (total - sum(v for v, pc, _, _ in entries if v is not None and pc is not None)) / (1 + open_pct / 100)
    for i, (v, pc, lab, d) in enumerate(entries):
        if v is None and pc is not None:
            entries[i] = (round(base * pc / 100, 2), pc, lab, d)


def yield_row(y):
    """Base = total minus the values of the percent lines; coefficient = total / base - 1.
    flat_sum is the sum of the flat lines, as a cross-check of base. Detail lines (one building or
    district) repeat part of a summary line, so they are listed in flat_detail but not summed."""
    total = y["total"]
    pct_vals = [v for v, pc, _, _ in y["entries"] if pc is not None and v is not None]
    pct_total = sum(pc for _, pc, _, _ in y["entries"] if pc is not None)
    flat = [(v, lab) for v, pc, lab, d in y["entries"] if pc is None and v is not None and not d]
    detail = [(v, lab) for v, pc, lab, d in y["entries"] if pc is None and v is not None and d]
    base = (total - sum(pct_vals)) if total is not None else None
    return {
        "turn": y["turn"], "city_id": y["city_id"], "yield": y["yield"], "total": total,
        "base": round(base, 2) if base is not None else None,
        "coefficient": round(total / base - 1, 4) if base else None,
        "pct_total": pct_total,
        "flat_sum": round(sum(v for v, _ in flat), 2) if flat else None,
        "pct_detail": "; ".join(f"{lab}:{pc:+g}%" for v, pc, lab, _ in y["entries"] if pc is not None),
        "flat_detail": "; ".join([f"{lab}:{v:g}" for v, lab in flat] + [f"（{lab}:{v:g}）" for v, lab in detail]),
    }


def player_gpp_row(r):
    out = dict(r)
    per, base, total, cost = (num(r.get(k)) for k in ("points_per_turn", "city_base_sum", "points_total", "recruit_cost"))
    out["per_turn_over_base"] = round(per / base, 3) if per and base else None
    out["turns_to_recruit"] = math.ceil((cost - total) / per) if per and cost is not None and total is not None and cost > total else None
    return out


def modifier_intervals(mods):
    """MOD records -> one row per stretch of turns a modifier was active (to_turn exclusive, empty = still active).
    A load prints RESET and the full list; a modifier listed again at that load keeps its stretch."""
    open_ = {}      # key -> row
    pending = {}    # key -> row, open before a RESET and not yet listed again
    reset_turn = None
    rows = []

    def flush_pending():
        for key, row in pending.items():
            row["to_turn"] = reset_turn
            rows.append(row)
        pending.clear()

    for m in mods:
        if reset_turn is not None and m["turn"] != reset_turn:
            flush_pending()
            reset_turn = None
        key = (m.get("modifier"), m.get("owner"))
        if m["sign"] == "RESET":
            flush_pending()
            pending.update(open_)
            open_.clear()
            reset_turn = m["turn"]
        elif m["sign"] == "+":
            if key in pending:
                open_[key] = pending.pop(key)
            elif key not in open_:
                owner = m.get("owner") or ""
                # "City: 65536 ..." or "District: 65536 ... City: 65536 ..." -> the city id
                mc = re.search(r"City[:\s(]+(\d+)", owner)
                city = mc.group(1) if mc else ""
                open_[key] = {k: m.get(k) for k in ("modifier", "source", "effect", "target", "amount", "owner")} | {
                    "city_id": city, "from_turn": m["turn"], "to_turn": None}
        elif m["sign"] == "-":
            row = open_.pop(key, None) or pending.pop(key, None)
            if row:
                row["to_turn"] = m["turn"]
                rows.append(row)
    flush_pending()
    rows.extend(open_.values())
    rows.sort(key=lambda r: (r["from_turn"] or 0, r["modifier"] or ""))
    return rows


def empire_coefficients(tl, hp, turn):
    """Per yield at one turn, over the human player's cities: total, base, coefficient, and each percent
    label's share (sum of its values / sum of bases)."""
    cities = [cid for (t, pid, cid) in tl.cities if t == turn and pid == hp]    # a list: a fixed order of adding
    out = {}
    for yname in YIELD_ORDER:
        tot = base = 0.0
        by_label = defaultdict(float)
        n = 0
        for cid in cities:
            y = tl.yields.get((turn, cid, yname))
            if not y or y["total"] is None:
                continue
            r = yield_row(y)
            if r["base"] is None:
                continue
            n += 1
            tot += r["total"]
            base += r["base"]
            for v, pc, lab, _ in y["entries"]:
                if pc is not None and v is not None:
                    by_label[lab] += v
        if n:
            out[yname] = {"total": tot, "base": base, "coef": (tot / base - 1) if base else None,
                          "labels": {k: (v / base if base else None) for k, v in by_label.items()}}
    return out


def summary(tl, out_dir):
    hp = human_pid(tl)
    lines = []
    w = lines.append
    load = tl.loads[-1] if tl.loads else {}
    w("# Game Data Recorder 摘要\n")
    w(f"- 人类玩家：{tl.name(load.get('civ', '?'))} / {tl.name(load.get('leader', '?'))}（玩家 {hp}）")
    w(f"- 速度 {tl.name(load.get('speed', '?'))}，地图 {tl.name(load.get('map_size', '?'))}，游戏种子 {load.get('game_seed', '?')}，"
      f"地图种子 {load.get('map_seed', '?')}；HD {'是' if load.get('hd') == '1' else '否'}，"
      f"罗马 mod {'是' if load.get('rome_mod') == '1' else '否'}")
    w(f"- 读档次数 {len(tl.loads)}：" + "，".join(f"T{l['turn']}（{l['file']}）" for l in tl.loads))
    turns = sorted({t for (t, pid) in tl.players if pid == hp})
    if turns:
        missing = [t for t in range(turns[0], turns[-1] + 1) if t not in set(turns)]
        w(f"- 有记录的回合：T{turns[0]}–T{turns[-1]}，共 {len(turns)} 回合"
          + (f"；缺 {len(missing)} 回合：{compress_turns(missing)}" if missing else "；无缺口"))
    w("")

    curve = build_human_curve(tl, hp) if hp is not None else []
    write_csv(os.path.join(out_dir, "human_curve.csv"), list(curve[0].keys()) if curve else ["turn"], curve)

    if curve:
        sci = {r["turn"]: r["science"] for r in curve}
        w("## 人类帝国曲线（每 5 回合；完整逐回合见 human_curve.csv）\n")
        w("增长 = 科技产出比上回合的增幅；5 回合均 = 前 5 回合的复合平均每回合增幅。"
          "首都占比 = 首都该项产出 ÷ 全部城市该项产出之和（城市产出，不含城外来源）。\n")
        rows = []
        for r in curve:
            t = r["turn"]
            if t % 5 != 0 and r is not curve[-1]:
                continue
            rows.append([f"T{t}", fmt(r["science"]), fmt(r["culture"]), pct(r["science_growth"]),
                         pct(geo_mean_growth(sci, t - 5, t)), fmt(r["cities"]), fmt(r["population"]),
                         pct(r["capital_science_share"], 0), pct(r["capital_culture_share"], 0),
                         pct(r["capital_production_share"], 0), fmt(r["specialty_per_city"], 2),
                         fmt(r["wonders"]), pct(r["wonder_production_share"], 0)])
        w(md_table(["回合", "科技", "文化", "增长", "5回合均", "城市", "人口", "首都科技%", "首都文化%",
                    "首都生产%", "专业区/城", "奇观", "造奇观锤%"], rows))
        w("")

        w("## 科技产出平均每回合增长率（复合）\n")
        rows = []
        t_first, t_last = curve[0]["turn"], curve[-1]["turn"]
        start = max(t_first, 10 * math.ceil(t_first / 10))
        for t0 in range(start, t_last, 10):
            t1 = min(t0 + 10, t_last)
            rows.append([f"T{t0}–T{t1}", pct(geo_mean_growth(sci, t0, t1), 2)])
        if rows:
            w(md_table(["区间", "每回合增长"], rows))
        w("")

        w("## 关键回合\n")
        rows = []
        for th in (100, 200, 500, 1000, 2000):
            rows.append([f"科技 ≥ {th}", turn_or_dash(first_turn(curve, "science", th))])
        for th in (500, 1000, 2000):
            rows.append([f"科技+文化 ≥ {th}", turn_or_dash(first_turn(curve, "science_plus_culture", th))])
        for th in (5, 10, 15, 20):
            rows.append([f"城市 ≥ {th}", turn_or_dash(first_turn(curve, "cities", th))])
        prev_gov = None
        for r in curve:
            if r["government"] != prev_gov and r["government"]:
                rows.append([f"政体 {tl.name(r['government'])}", f"T{r['turn']}"])
            prev_gov = r["government"]
        prev_era = None
        for r in curve:
            if r["era"] != prev_era:
                rows.append([f"世界时代 {tl.names.get('ERA:' + str(r['era']), r['era'])}（{r['age']}）", f"T{r['turn']}"])
            prev_era = r["era"]
        for e in tl.events:
            if e["kind"] == "PROJECT" and e["pid"] == hp and e.get("space_race") == "1":
                rows.append([tl.name(e["item"]) + ("（发射）" if e["item"] == LAUNCH_PROJECT else ""), f"T{e['turn']}"])
        w(md_table(["事件", "回合"], rows))
        wonders = [f"{tl.name(e['item'])}@T{e['turn']}" for e in tl.events if e["kind"] == "WONDER" and e["pid"] == hp]
        if wonders:
            w("\n人类奇观：" + "，".join(wonders))
        w("")

    if hp is not None:
        w("## 尤里卡 / 鼓舞的实际价值（人类玩家）\n")
        w("实测量 = 触发后进度 − 本回合开始时的进度。只用干净样本（触发时不是当前研究、没有当场完成）估算比例；"
          "「+1% 值多少」= 这些被触发项目的成本之和 × 1%，即尤里卡/鼓舞强度每多 1% 在该时段多给的点数。\n")
        rows = []
        for bk, dk, name in (("TBOOST", "TECH", "尤里卡（科技）"), ("CBOOST", "CIVIC", "鼓舞（市政）")):
            boosts, clean, done = boost_stats(tl.events, hp, bk, dk)
            costs_all = [num(e.get("cost")) or 0 for e in boosts]
            late = [num(e.get("cost")) or 0 for e in boosts if e["turn"] >= 60]
            med = statistics.median(clean) if clean else None
            rows.append([name, len(boosts), len(done), pct(med, 1), len(clean),
                         fmt(sum(costs_all) * 0.01, 0), fmt(sum(late) * 0.01, 0)])
        w(md_table(["", "触发次数", "完成数", "实测比例(中位)", "干净样本", "+1% 全局值", "+1% T60 后值"], rows))
        w("")

    if hp is not None and tl.yields:
        w("## 系数（人类玩家全部城市）\n")
        w("来自游戏自己的城市产出 tooltip（城市面板悬停那一份）：基础 = 总产出 − 各百分比行的数值；"
          "系数 = 总产出 ÷ 基础 − 1。百分比行游戏只分「修正值」（政策、政体、建筑等全部 % 加成的合计）"
          "和「宜居度」等几类，按来源拆分见下一节和 modifiers.csv。只算城市产出，城外来源不在内。\n")
        yturns = sorted({k[0] for k in tl.yields})
        marks = [t for t in yturns if t % 30 == 0] + ([yturns[-1]] if yturns[-1] % 30 else [])
        labels_all = []
        for t in marks:
            for yname, c in empire_coefficients(tl, hp, t).items():
                for lab in c["labels"]:
                    if lab not in labels_all:
                        labels_all.append(lab)
        rows = []
        for t in marks:
            co = empire_coefficients(tl, hp, t)
            for yname in YIELD_ORDER:
                c = co.get(yname)
                if not c:
                    continue
                rows.append([f"T{t}", yname, fmt(c["total"]), fmt(c["base"]), pct(c["coef"])]
                            + [pct(c["labels"].get(lab)) for lab in labels_all])
        w(md_table(["回合", "产出", "总产出", "基础", "系数"] + labels_all, rows))
        w("")

        intervals = modifier_intervals(tl.mods)
        if intervals:
            last = max(t for (t, _) in tl.players)
            live = [r for r in intervals if r["to_turn"] is None]
            w(f"## T{last} 生效中的系数类修正（人类玩家，来源）\n")
            w("来自游戏的修正列表（GameEffects），已查表标出来源。只检查了「拥有者条件」，没检查「作用对象条件」"
              "（例如「有学院的城市」），所以列出的修正不一定对每座城都生效。完整的起止回合见 modifiers.csv。\n")
            rows = [[r["effect"], tl.name(r["target"]), r["amount"], source_name(tl, r["source"]) or "?", r["modifier"],
                     ("城市 " + r["city_id"]) if r["city_id"] else "全国", f"T{r['from_turn']}"]
                    for r in sorted(live, key=lambda r: (r["effect"] or "", r["target"] or "", r["modifier"] or ""))]
            w(md_table(["效果", "对象", "数值", "来源", "修正", "挂在", "起"], rows))
            w("")

    if hp is not None and tl.player_gpp:
        last = max(k[0] for k in tl.player_gpp)
        w(f"## 伟人点（人类玩家，T{last}）\n")
        w("累计、每回合、招募价格都是游戏自己的数（所有来源和系数都算进去了，HD 的翻倍也在内）。"
          "城市基础 = 各城已有建筑和已建成区域在数据库里的伟人点之和（不含专家、项目、修正）；"
          "每回合 ÷ 城市基础 就是其余来源和系数合起来的倍数。逐城见 city_gpp.csv，逐回合见 player_gpp.csv。\n")
        rows = []
        for (t, pid, cls), r in sorted(tl.player_gpp.items()):
            if t != last or pid != hp:
                continue
            g = player_gpp_row(r)
            rows.append([tl.name(cls, "GREAT_PERSON_CLASS_"), fmt(num(g["points_total"])), fmt(num(g["points_per_turn"])),
                         fmt(num(g["recruit_cost"])), tl.name(g["candidate"], "GREAT_PERSON_INDIVIDUAL_"),
                         fmt(num(g["city_base_sum"])), fmt(g["per_turn_over_base"], 2), fmt(g["turns_to_recruit"])])
        w(md_table(["类别", "累计", "每回合", "招募价格", "当前候选", "城市基础", "每回合÷基础", "还需回合"], rows))
        w("")

    w("## 各文明对比\n")
    pids = sorted({pid for (_, pid) in tl.players})
    last_turn = max((t for (t, _) in tl.players), default=None)
    marks = [t for t in (30, 60, 90) if last_turn and t <= last_turn] + ([last_turn] if last_turn and last_turn not in (30, 60, 90) else [])
    rows = []
    for pid in pids:
        series = {t: p for (t, q), p in tl.players.items() if q == pid}
        civ = next(iter(series.values()))["civ"] if series else "?"
        cells = [f"{pid}{'*' if pid == hp else ''} {tl.name(civ)}"]
        for t in marks:
            p = series.get(t)
            cells.append(f"{fmt(num(p['science']))} / {fmt(num(p['culture']))}" if p else "-")
        reach = next((t for t in sorted(series) if (num(series[t]["science"]) or 0) + (num(series[t]["culture"]) or 0) >= 1000), None)
        last = series.get(last_turn)
        cells += [turn_or_dash(reach), last["cities"] if last else "-", last["techs"] if last else "-",
                  last["civics"] if last else "-", last["wonders"] if last else "-"]
        rows.append(cells)
    w(md_table(["玩家"] + [f"T{t} 科技/文化" for t in marks] + ["科+文≥1000", "城市", "科技", "市政", "奇观"], rows))
    w("")

    if tl.rome:
        w("## 罗马（罗马共同体 mod）\n")
        rows = []
        for (t, pid), r in sorted(tl.rome.items()):
            if t % 10 == 0 or (t, pid) == max(tl.rome):
                rows.append([f"T{t}", pid, r["municipia"], r["coloniae"], r["metropoles"], r["urbs"],
                             r["capital_in_routes"], r["metropolis_in_routes"]])
        w(md_table(["回合", "玩家", "自治市", "特许市", "都会", "罗马城", "进罗马的国内商路", "进都会以上的国内商路"], rows))
        laws = {}
        for (t, pid), r in sorted(tl.rome.items()):
            for item in filter(None, r["laws"].split(";")):
                laws.setdefault((pid, item.split("@")[0]), law_name(tl, item))
        if laws:
            w("\n罗马法（阶:法律@颁布回合）：" + "，".join(sorted(laws.values())))
        w("")

    w("## 数据检查\n")
    checks = []
    for pid in [hp] if hp is not None else []:
        series = {t: p for (t, q), p in tl.players.items() if q == pid}
        if not series:
            continue
        lt = max(series)
        n_tech_ev = sum(1 for e in tl.events if e["kind"] == "TECH" and e["pid"] == pid)
        n_civic_ev = sum(1 for e in tl.events if e["kind"] == "CIVIC" and e["pid"] == pid)
        st, sc = num(series[lt]["techs"]), num(series[lt]["civics"])
        if st is not None and n_tech_ev != st:
            checks.append(f"- 玩家 {pid}：T{lt} 已有科技 {st}，记到的科技完成事件 {n_tech_ev}（开局赠送、读档前、或读档时丢失的事件会造成差异）")
        if sc is not None and n_civic_ev != sc:
            checks.append(f"- 玩家 {pid}：T{lt} 已有市政 {sc}，记到的市政完成事件 {n_civic_ev}")
    w("\n".join(checks) if checks else "- 事件数与每回合快照一致")
    if tl.yields:
        bad = []
        for y in tl.yields.values():
            r = yield_row(y)
            if r["base"] and r["flat_sum"] is not None and abs(r["flat_sum"] - r["base"]) > max(0.6, 0.02 * abs(r["base"])):
                bad.append(r)
        if bad:
            w(f"- {len(bad)} 条城市产出的「各来源基础之和」与「总产出 − 百分比部分」差超过 2%：tooltip 可能有没解析的行，"
              f"或游戏的显示有取整。例：T{bad[0]['turn']} 城市 {bad[0]['city_id']} {bad[0]['yield']}，"
              f"基础 {bad[0]['base']}，各来源之和 {bad[0]['flat_sum']}（yield_sources.csv 有原始行）")
        else:
            w("- 城市产出：各来源基础之和与「总产出 − 百分比部分」一致")
    if tl.ge is not None:
        w(f"- 游戏修正列表：{','.join(tl.ge)}（回合, 修正总数, 系数类修正数）")
    if not tl.replay:
        w("- 没有游戏自带的结算曲线数据（GINFO 行说明了原因）")
    else:
        w(f"- 游戏自带的结算曲线数据：{len(tl.replay_names)} 组，见 replay.csv")
    w("")

    text = "\n".join(lines)
    with open(os.path.join(out_dir, "summary.md"), "w", encoding="utf-8") as f:
        f.write(text)
    return text


def source_name(tl, source):
    """Policy:POLICY_X -> name（POLICY_X）"""
    type_id = (source or "").partition(":")[2]
    return f"{tl.names[type_id]}（{type_id}）" if type_id in tl.names else source


def law_name(tl, item):
    """0:LAW@12 -> 0:name@12"""
    stage, colon, rest = item.partition(":")
    law, at, turn = rest.partition("@")
    return stage + colon + tl.name(law) + at + turn


def turn_or_dash(t):
    return f"T{t}" if t is not None else "-"


def compress_turns(ts):
    out, i = [], 0
    while i < len(ts):
        j = i
        while j + 1 < len(ts) and ts[j + 1] == ts[j] + 1:
            j += 1
        out.append(f"T{ts[i]}" if i == j else f"T{ts[i]}–T{ts[j]}")
        i = j + 1
    return "，".join(out)


# ----------------------------------------------------------------------------- main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("inputs", nargs="+", help="GameData_*.log / Lua.log files, or folders with them")
    ap.add_argument("-o", "--out", help="output folder (default: blog_out next to the first input)")
    ap.add_argument("--by-name", action="store_true", help="read log files in path name order instead of modification time")
    ap.add_argument("--game", help="game seed to keep when the logs contain several games")
    a = ap.parse_args(argv)

    files = find_logs(a.inputs, a.by_name)
    if not files:
        print("no BLOG lines found (is the Game Data Recorder mod enabled?)", file=sys.stderr)
        return 1
    segs = segments(files)
    seeds = []
    for s in segs:
        if s["load"].get("game_seed") not in seeds:
            seeds.append(s["load"].get("game_seed"))
    game = a.game or (segs[-1]["load"].get("game_seed") if segs else None)
    if len(seeds) > 1:
        print(f"note: logs contain {len(seeds)} games (seeds {', '.join(map(str, seeds))}); using {game}. "
              f"Pick another with --game.", file=sys.stderr)
    for s in segs:
        if s["load"].get("version", "3") not in KNOWN_VERSIONS:
            print(f"warning: {os.path.basename(s['file'])}: BLOG version {s['load'].get('version')}, this parser knows 1-{KNOWN_VERSIONS[-1]}", file=sys.stderr)

    tl = Timeline()
    for s in segs:
        if s["load"].get("game_seed") == game:
            tl.add_segment(s)
    tl.dedupe_events()

    first = a.inputs[0]
    out = a.out or os.path.join(first if os.path.isdir(first) else os.path.dirname(os.path.abspath(first)), "blog_out")
    os.makedirs(out, exist_ok=True)

    write_csv(os.path.join(out, "players.csv"), P_FIELDS, [tl.players[k] for k in sorted(tl.players)])
    write_csv(os.path.join(out, "cities.csv"), C_FIELDS, [tl.cities[k] for k in sorted(tl.cities, key=lambda k: (k[0], k[1], int(k[2]) if k[2].isdigit() else 0))])
    write_csv(os.path.join(out, "events.csv"), EVENT_COLUMNS, tl.events)
    city_names = {k[2]: v["name"] for k, v in tl.cities.items()}
    yrows, srows = [], []
    for key in sorted(tl.yields, key=lambda k: (k[0], int(k[1]) if k[1].isdigit() else 0, YIELD_ORDER.get(k[2], 9))):
        r = yield_row(tl.yields[key])
        r["city_name"] = city_names.get(key[1], "")
        yrows.append(r)
        for v, pc, lab, d in tl.yields[key]["entries"]:
            srows.append({"turn": key[0], "city_id": key[1], "yield": key[2], "label": lab,
                          "value": v, "pct": pc, "kind": "pct" if pc is not None else ("detail" if d else "flat")})
    write_csv(os.path.join(out, "yields.csv"), YIELD_COLUMNS, yrows)
    write_csv(os.path.join(out, "yield_sources.csv"), ["turn", "city_id", "yield", "kind", "label", "value", "pct"], srows)
    write_csv(os.path.join(out, "city_gpp.csv"), ["turn", "city_id", "city_name", "class", "base_points"],
              [{"turn": t, "city_id": c, "city_name": city_names.get(c, ""), "class": k, "base_points": v}
               for (t, c), pts in sorted(tl.city_gpp.items(), key=lambda kv: (kv[0][0], kv[0][1])) for k, v in sorted(pts.items())])
    write_csv(os.path.join(out, "player_gpp.csv"), PLAYER_GPP_COLUMNS,
              [player_gpp_row(tl.player_gpp[k]) for k in sorted(tl.player_gpp)])
    write_csv(os.path.join(out, "modifiers.csv"), MOD_COLUMNS, modifier_intervals(tl.mods))
    with open(os.path.join(out, "api.txt"), "w", encoding="utf-8") as f:
        f.write("# function names the game exposes (BLOG API lines of the last load)\n")
        for obj, names in tl.api.items():
            f.write(f"\n[{obj}]\n" + "\n".join(names) + "\n")
    write_csv(os.path.join(out, "names.csv"), ["id", "name"], [{"id": k, "name": v} for k, v in sorted(tl.names.items())])
    write_csv(os.path.join(out, "rome.csv"), ROME_FIELDS, [tl.rome[k] for k in sorted(tl.rome)])
    write_csv(os.path.join(out, "replay.csv"), ["dataset", "display_name", "pid", "turn", "value"],
              [{"dataset": ds, "display_name": tl.replay_names.get(ds, ""), "pid": pid, "turn": t, "value": v}
               for (ds, pid, t), v in sorted(tl.replay.items())])
    summary(tl, out)
    print(f"read {len(files)} log file(s), {len(tl.loads)} load(s); wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
