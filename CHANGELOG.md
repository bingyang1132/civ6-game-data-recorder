# 更新日志 / Changelog

## 1.2.0（2026-12-26）

- 第一个公开版本。每回合记录人类玩家的对局数据，每局一个文件；用 `查看数据.html` 看图表和导出表格，也可以用 `parse_blog.py`。
- 数据文件里带上科技、建筑、政策等在游戏里的名字（格式版本 4），网页和摘要直接显示名字。
- 自带 Civ6DllLoader 1.5.5 的薄壳和加载器本体（原样未改，经加载器作者同意随附）。

---

- First public release. Records the human player's game data every turn, one file per game; `查看数据.html` shows charts and exports tables, `parse_blog.py` does the same on the command line.
- The data file holds the names of technologies, buildings, policies and so on as the game shows them (format version 4); the page and the summary show these names.
- Includes the shell and runtime of Civ6DllLoader 1.5.5 (unchanged, with the loader author's permission).
