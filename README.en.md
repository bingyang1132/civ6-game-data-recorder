# Game Data Recorder

[中文](README.md)

**Intended use**: development and testing of large and standalone mods.

A mod for Civilization VI: Gathering Storm. It records and visualizes yields, coefficients, great person points and other live data of every turn, to support designers in balancing their mods. Data is written to a local file and shown as charts by the included offline page. It does not change game rules. Compatible with Harmony in Diversity (HD); HD is not required.

Version 1.2.1. Steam Workshop: <https://steamcommunity.com/sharedfiles/filedetails/?id=3863901955>

## What it records

Primarily for the human player:

- for every city and each of the six yields (food, production, gold, science, culture, faith): base, coefficient and total, and every single source;
- great person points: total, per turn and recruit cost per class, and the base points of each city;
- active percentage bonuses, great person bonuses, eureka and inspiration strength, and the policy card, government, building, belief, governor and so on they come from;
- the turn of technologies, civics, eurekas, inspirations, wonders, great people, new cities, projects, governments and eras;
- the graphs of the end-of-game screen, exported completely at every load, which fills in earlier turns when the mod is enabled mid-game.

For each AI, only empire totals are recorded per turn, as a comparison. With the Rome rework mod, city ranks, Roman laws and domestic trade routes are recorded as well. All numbers are calculated by the game itself or read from its database; the mod lists data and does not rate it.

## Install

1. Either:
   - subscribe on the Steam Workshop (link at the top of this page),
   - or download `GameDataRecorder-1.2.1.zip` from [Releases](https://github.com/bingyang1132/civ6-game-data-recorder/releases) and extract the `GameDataRecorder` folder into the game's Mods folder (`Documents\My Games\Sid Meier's Civilization VI\Mods\`). The result must be `Mods\GameDataRecorder\GameDataRecorder.modinfo`.
2. Enable "Game Data Recorder" in Additional Content.
3. Start or load a game. If the Civ6DllLoader loader is not installed, it is installed the first time a game is entered and asks for one restart.

## Viewing the data

Data files and the page are located in `Documents\My Games\Sid Meier's Civilization VI\GameDataLogs` (press Win + R and paste `shell:Personal\My Games\Sid Meier's Civilization VI\GameDataLogs`):

- `GameData_<game seed>.log`: one file per game; later sessions of the same game continue the same file. It can be copied while the game runs.
- `查看数据.html` (the viewer): double-click it and drag the file starting with `GameData_` onto the page. Supports Edge and Chrome, runs offline and reads files locally only. Every page can export CSV; several games can be compared side by side. The page is in Chinese; the names of technologies, buildings and so on appear in the language the game ran in.

**Viewing data only**: the mod is not required. Download the zip from Releases, extract it and double-click `查看数据.html`.

**Providing test data**: send the file starting with `GameData_` to the developers who use the data for balancing.

Files from several people playing the same save share a game seed and are merged into one game by default; tick "每个文件单独算一局" (count each file as its own game) to keep them apart. After loading an older save, replayed turns use the latest version.

## Data file and privacy

- Neither the mod nor the page uploads anything.
- The data file contains: game data, the seeds of game and map, the time of each start or load, city names (including names entered by the player).
- It does not contain: Steam name, player name, Windows user name, computer name, folders. Script errors are written with file name and line number only.
- `Lua.log` and `Civ6DllLoader_Loader.log`, which help to find problems, are logs of the game and the loader and **can contain the Windows user name** as part of folder paths; check them before sharing.

## Command line (parse_blog.py)

Writes the same CSV tables as the page, plus a summary `summary.md` (in Chinese). Requires Python 3.12 or newer, no other dependencies.

```
python parse_blog.py <file or folder> [more files or folders ...] [-o output folder] [--game game seed]
```

| File | Content |
|---|---|
| `summary.md` | summary: curves, key turns, coefficients, active modifiers, great person points, real value of boosts, comparison of civilizations, data checks |
| `yields.csv` | per city, turn and yield: total, base, coefficient |
| `yield_sources.csv` | every source of these numbers, one per line |
| `modifiers.csv` | coefficient modifiers: source, target, amount, owner, first and last turn |
| `player_gpp.csv`, `city_gpp.csv` | per great person class and turn; base points of each city |
| `human_curve.csv` | the player's totals per turn, share of the capital, base and coefficient of each yield |
| `cities.csv`, `players.csv` | per city and turn; every major civilization per turn |
| `events.csv` | events |
| `names.csv` | type ids and their names in the language the game ran in |
| `rome.csv`, `replay.csv`, `api.txt` | data of the Rome rework mod; the game's own end-of-game graphs; names of functions the game offers |

The tables hold type ids (such as `TECH_POTTERY`); look up their names in `names.csv`. The page and the summary show the names directly.

## Format and compatibility of the files

[FORMAT.md](FORMAT.md) lists every record and field for authors of other tools. The rule: **old files stay readable; later versions only add fields and record kinds, and existing fields keep their place and meaning.**

## Data definitions

- Time of recording: the state when Next Turn is pressed.
- City yields: from the game's yield tooltip in the city panel. Base = total minus what the percent lines add; coefficient = total ÷ base − 1. The game joins the percentages of policies, governments and so on into one line "modifiers"; the modifier list shows them one by one.
- Modifier list: only the condition of the owner is checked, not the condition of what it applies to (for example "cities with a Campus"), so a listed modifier does not necessarily work in every city. The percentage a city actually receives is shown in the city yields.
- Great person points: total, per turn and recruit cost are the game's numbers. The game does not offer the points of a single city, so per city there are only the points that the database gives to buildings and districts, without specialists, projects and modifiers.
- Real value of eurekas and inspirations: progress after minus progress before, only from samples that were not being researched and not completed at that moment.

## Compatibility

- Requires Gathering Storm.
- **Not guaranteed to be compatible with DLL mods that do not use Civ6DllLoader (mods that replace the whole GameCore); DLL mods that use Civ6DllLoader are compatible in principle. If you run into a bug, first check whether a DLL mod that does not use Civ6DllLoader is enabled.**
- Saves do not depend on it; it can be enabled or disabled at any time. If the plugin is not loaded or the file cannot be written, the data goes to the game's `Lua.log` (emptied at every start of the game), which the page reads as well.

Log: `%LOCALAPPDATA%\Firaxis Games\Sid Meier's Civilization VI\Logs\Civ6DllLoader_Loader.log`. When it works it has `[GameDataRecorder] 1.2.1 loaded` and `[GameDataRecorder] Open: writing to …`; after `Open FAILED` comes the reason. `Lua.log` in the same folder has `GameDataRecorder: loaded (BLOG v4)`.

## Thanks

Civ6DllLoader's shell and runtime are included with the loader author's permission (unchanged, see [THIRD_PARTY_Civ6DllLoader.txt](THIRD_PARTY_Civ6DllLoader.txt)): <https://github.com/sociometry/Civ6DllLoader>.

Thanks to Claude for its help. This credit is for the work itself and is not an endorsement of any company.

## Building from source

Needs: Visual Studio 2022 or Build Tools (C++ x64) and the [Civ6DllLoader 1.5.5](https://github.com/sociometry/Civ6DllLoader/releases) release (extracted; `SDK\HookAPI.h` is not distributed with this repository, sha256 `e1c74f2e8800b07c107e499a3d6ce1c6ed8f7fd94d319995619b354b016ae8f5`).

```
build.cmd <extracted release>\SDK
test.cmd <extracted release>\SDK
```

`build.cmd` checks the sha256 of the loader files, builds the plugin (the page is a resource of the DLL) and assembles `out\Mods\GameDataRecorder\`; copy it into the game's Mods folder. `test.cmd` tests how the plugin writes files, then compares every table of the page with `parse_blog.py`, cell by cell (needs Python 3.12+ and Edge or Chrome; the drag-and-drop test also needs the `playwright` package and is skipped without it). The tests of the recording script need files that cannot be distributed, so they are not in this repository.

| Path | Content |
|---|---|
| `mod/` | mod folder template: modinfo, recording script `UI/GameDataRecorder.lua`, `Config/GameDataRecorder_LoaderShell.sql` for the loader |
| `src/` | plugin source: gives the interface script a function to write files, and puts the page next to the data |
| `viewer/查看数据.html` | the page, one file without external parts |
| `parse_blog.py` | command-line parser; the page follows its calculations |
| `tests/` | tests |

## License

Not affiliated with or endorsed by Firaxis Games or 2K. No game files are included in this repository or the release packages.

MIT ([LICENSE](LICENSE)). The two bundled Civ6DllLoader files are not covered; see [THIRD_PARTY_Civ6DllLoader.txt](THIRD_PARTY_Civ6DllLoader.txt).
