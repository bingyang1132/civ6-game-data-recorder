"""Drags real files and a folder onto viewer/查看数据.html opened from disk (file://, as by a double click) in Edge and Chrome.

The other viewer test serves the page over http, where the browser allows more than it does on file://.
Needs the playwright Python package, and Edge or Chrome. Usage: python tests/test_drop.py
"""
import os
import sys

from playwright.sync_api import sync_playwright

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = "file:///" + os.path.join(os.path.dirname(HERE), "viewer", "查看数据.html").replace("\\", "/")
FILES = os.path.join(HERE, "out", "drop files")
failed = 0


def check(ok, name, detail=""):
    global failed
    failed += not ok
    print(("PASS  " if ok else "FAIL  ") + name + ("" if ok else "  " + detail))


def write(name, seed):
    p = os.path.join(FILES, name)
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        f.write("BLOG,LOAD,1,3,%d,1,0,CIVILIZATION_ROME,LEADER_TRAJAN,GAMESPEED_STANDARD,MAPSIZE_HUGE,1,1,1,12,1797973124\n" % seed)
    return p


def drop(page, paths):
    cdp = page.context.new_cdp_session(page)
    data = {"items": [], "files": paths, "dragOperationsMask": 1}
    for kind in ("dragEnter", "dragOver", "drop"):
        cdp.send("Input.dispatchDragEvent", {"type": kind, "x": 300, "y": 150, "data": data})
    page.wait_for_timeout(700)
    return page.inner_text("body")


def main():
    os.makedirs(FILES, exist_ok=True)
    new, old, other = write("GameData_111.log", 111), write("BalanceLog_-222.log", -222), os.path.join(FILES, "note.txt")
    with open(other, "w", encoding="utf-8") as f:
        f.write("hello")
    with sync_playwright() as p:
        for channel in ("msedge", "chrome"):
            try:
                browser = p.chromium.launch(channel=channel, headless=True)
            except Exception:
                print(f"SKIP  {channel} is not installed")
                continue
            def fresh():
                page = browser.new_page()
                page.goto(PAGE)
                return page
            t = drop(fresh(), [new])
            check("111" in t and "GameData_111.log" in t, f"{channel}: drop one file", t[:300])
            t = drop(fresh(), [new, old])
            check("GameData_111.log" in t and "BalanceLog_-222.log" in t, f"{channel}: drop a new and an old file", t[:300])
            page = fresh()
            drop(page, [new])
            t = drop(page, [old])
            check("GameData_111.log" in t and "BalanceLog_-222.log" in t, f"{channel}: drop a second file later", t[:300])
            t = drop(fresh(), [other])
            check("这不是对局数据文件" in t, f"{channel}: drop another kind of file: says so", t[:300])
            t = drop(fresh(), [FILES])
            check("GameData_111.log" in t or "选择文件夹" in t and "文件夹拖不进来" in t, f"{channel}: drop a folder: opens it or says what to do", t[:300])
            print("      folder: " + ("opened" if "GameData_111.log" in t else "message shown"))
            page = fresh()
            page.set_input_files("#files", [new])
            page.wait_for_timeout(500)
            check("GameData_111.log" in page.inner_text("body"), f"{channel}: file button")
            page = fresh()
            page.set_input_files("#dir", FILES)
            page.wait_for_timeout(500)
            t = page.inner_text("body")
            check("GameData_111.log" in t and "BalanceLog_-222.log" in t, f"{channel}: folder button", t[:300])
            check("drop files" not in t, f"{channel}: folder button: shows file names without the folder", t[:300])
            browser.close()
    print("ALL PASSED" if not failed else f"{failed} FAILED")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
