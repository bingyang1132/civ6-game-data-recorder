# 对局数据记录

[English](README.en.md)

《文明 VI：风云变幻》模组：照常玩，它把每回合的对局数据记进一个文件，再用随附的网页看图表。给大型模组的开发者和测试者调平衡用；想追踪自己每局数据的玩家也可以用它把数据画出来。不改动游戏里的任何东西。装不装“和而不同”（HD）都能用。

版本 1.2.0。创意工坊：<https://steamcommunity.com/sharedfiles/filedetails/?id=3863901955>

## 记录什么

重点是人类玩家：

- 每座城、六种产出（食物、生产力、金币、科技、文化、信仰）各自的基础、系数和总产出，以及每一项来源；
- 伟人点：每类伟人的累计、每回合、招募价格，每座城的基础伟人点；
- 生效中的百分比加成、伟人点加成、尤里卡和鼓舞强度，以及它们来自哪张政策卡、哪个政体、建筑、信条、总督等；
- 科技、市政、尤里卡、鼓舞、奇观、伟人、新城市、项目、政体、时代，各在哪一回合；
- 游戏结束画面里的那些曲线，读档时整段导出，所以玩到一半才装上也看得到前面的回合。

AI 每回合只记一行总数，作对照。装了罗马共同体模组时，还会记城市等级、罗马法和国内商路。数都是游戏自己算出来的，或者直接查游戏数据库；只列数据，不评价强弱。

## 安装

1. 二选一：
   - 在创意工坊订阅（链接见本页开头）；
   - 或从 [Releases](https://github.com/bingyang1132/civ6-game-data-recorder/releases) 下载 `GameDataRecorder-1.2.0.zip`，把里面的 `GameDataRecorder` 文件夹解压到游戏的 Mods 文件夹（`文档\My Games\Sid Meier's Civilization VI\Mods\`）。解压后应是 `Mods\GameDataRecorder\GameDataRecorder.modinfo`。
2. 在游戏的“额外内容”里启用“对局数据记录”。
3. 开新局或读档。没装过加载器 Civ6DllLoader 的话，第一次会自动安装并提示重启游戏，重启一次即可。

## 看数据

数据和网页都在 `文档\My Games\Sid Meier's Civilization VI\GameDataLogs`（按 Win + R，粘贴 `shell:Personal\My Games\Sid Meier's Civilization VI\GameDataLogs`）：

- `GameData_<游戏种子>.log`：每局一个文件，同一局分几天玩会接着写。游戏开着时也可以复制。
- `查看数据.html`：双击，把 `GameData_` 开头的文件拖进去。用 Edge 或 Chrome，不联网，文件只在本机打开。每一页都能导出 CSV；放进几局可以同一项对比。

**只想看别人发来的数据**：不用装模组，从 Releases 下载 zip，解压后双击里面的 `查看数据.html`。

**发给使用数据进行平衡调整的开发者**：把 `GameData_` 开头的文件发给对方就行。

几个人玩同一个存档时，文件的游戏种子相同，网页会按读档接成一局；勾上“每个文件单独算一局”可以分开看。读旧档重玩时，只保留最后玩的那条线。

## 文件里有什么，没有什么

- 模组和网页都不会上传任何东西。
- 数据文件里有：对局数据、游戏和地图的种子、每次开局或读档的时间、城市名（改过名的城市是玩家自己取的名字）。
- 没有：Steam 名、玩家昵称、Windows 用户名、电脑名、文件夹位置。脚本出错时只写文件名和行号。
- 排查问题用的 `Lua.log`、`Civ6DllLoader_Loader.log` 是游戏和加载器的日志，**里面可能有 Windows 用户名**（文件夹路径里带的），发给别人之前请先看一下。

## 命令行（parse_blog.py）

得到和网页一样的 CSV 表格，外加一份摘要 `summary.md`。只需要 Python 3.12 或更新版本。

```
python parse_blog.py <文件或文件夹> [更多文件或文件夹 ...] [-o 输出文件夹] [--game 游戏种子]
```

| 文件 | 内容 |
|---|---|
| `summary.md` | 摘要：曲线、关键回合、系数、生效中的修正、伟人点、尤里卡和鼓舞的实际值、各文明对比、数据检查 |
| `yields.csv` | 每城每回合每种产出：总产出、基础、系数 |
| `yield_sources.csv` | 上面每一项的来源，一行一个 |
| `modifiers.csv` | 系数类修正：来源、对象、数值、挂在哪、起止回合 |
| `player_gpp.csv`、`city_gpp.csv` | 每类伟人每回合；各城基础伟人点 |
| `human_curve.csv` | 玩家每回合的总数、首都占比、各产出的基础和系数 |
| `cities.csv`、`players.csv` | 每城每回合；所有主要文明每回合 |
| `events.csv` | 事件 |
| `names.csv` | 类型 id 和它在游戏里的名字（记录时游戏用的语言） |
| `rome.csv`、`replay.csv`、`api.txt` | 罗马共同体的数据；游戏自带的结算曲线；游戏提供的函数名 |

表格里用类型 id（例如 `TECH_POTTERY`），名字查 `names.csv`；网页和摘要直接显示名字。

## 文件格式和兼容

[FORMAT.md](FORMAT.md) 列出每种记录和每个字段，方便其他工具读取。规则：**旧文件一直能读；以后只增加字段和记录种类，已有字段的位置和含义不变。**

## 数是怎么来的

- 时机：点“下一回合”的那一刻。
- 城市产出：取自游戏的产出提示（城市面板上悬停产出时看到的那份）。基础 = 总产出 − 各百分比行带来的产出；系数 = 总产出 ÷ 基础 − 1。游戏把政策、政体等百分比合成一行“修正值”，分别是什么看修正列表。
- 修正列表：只检查了拥有者的条件，没检查作用对象的条件（例如“有学院的城市”），所以列出的修正不一定对每座城都生效。每座城实际的百分比以城市产出为准。
- 伟人点：累计、每回合、招募价格是游戏给出的数。游戏没有提供每座城的伟人点，所以每城只有建筑和区域在数据库里写的点数，不含专家、项目和修正。
- 尤里卡和鼓舞的实际值：触发后进度 − 触发前进度，只用触发时没有正在研究、也没有当场完成的样本。

## 兼容性

- 需要“风云变幻”。
- **与不基于 Civ6DllLoader 的 DLL 模组（整体替换游戏核心的模组）不保证兼容；基于 Civ6DllLoader 的 DLL 模组原则上都兼容。遇到 bug 时，请优先检查是否启用了不基于 Civ6DllLoader 的 DLL 模组。**
- 不影响存档，随时可以开关。插件没加载或文件写不了时，数据改写进游戏的 `Lua.log`（每次启动游戏会清空），网页同样能读。

日志：`%LOCALAPPDATA%\Firaxis Games\Sid Meier's Civilization VI\Logs\Civ6DllLoader_Loader.log`。正常时有 `[GameDataRecorder] 1.2.0 loaded` 和 `[GameDataRecorder] Open: writing to …`；写着 `Open FAILED` 时后面有原因。同一文件夹的 `Lua.log` 里有 `GameDataRecorder: loaded (BLOG v4)`。

## 致谢

Civ6DllLoader 的薄壳和加载器本体经加载器作者同意随附（原样未改，见 [THIRD_PARTY_Civ6DllLoader.txt](THIRD_PARTY_Civ6DllLoader.txt)）：<https://github.com/sociometry/Civ6DllLoader>。

感谢 Claude 的协助。此致谢仅针对这份工作本身，不代表对任何公司的认可。

## 从源码构建

需要：Visual Studio 2022 或 Build Tools（C++ x64）、[Civ6DllLoader 1.5.5](https://github.com/sociometry/Civ6DllLoader/releases) 的发布包（解压即可；`SDK\HookAPI.h` 不随本仓库分发，sha256 `e1c74f2e8800b07c107e499a3d6ce1c6ed8f7fd94d319995619b354b016ae8f5`）。

```
build.cmd <解压目录>\SDK
test.cmd <解压目录>\SDK
```

`build.cmd` 核对加载器文件的 sha256，编译插件（网页作为资源放进 DLL），组装 `out\Mods\GameDataRecorder\`，复制到游戏的 Mods 文件夹即可。`test.cmd` 测试插件的写文件逻辑，再把网页的表格和 `parse_blog.py` 的结果逐格比对（需要 Python 3.12+ 和 Edge 或 Chrome；拖放测试另外需要 `playwright` 包，没有就跳过）。记录脚本的测试要用到不能分发的文件，不在本仓库里。

| 路径 | 内容 |
|---|---|
| `mod/` | 模组文件夹模板：modinfo、记录脚本 `UI/GameDataRecorder.lua`、加载器接入用的 `Config/GameDataRecorder_LoaderShell.sql` |
| `src/` | 插件源码：给界面脚本加上写文件的函数，并把网页写到数据旁边 |
| `viewer/查看数据.html` | 网页，一个文件，没有外部依赖 |
| `parse_blog.py` | 命令行解析脚本，网页的计算以它为准 |
| `tests/` | 测试 |

## 许可

本模组与 Firaxis Games、2K 没有关联，也未经其认可；仓库和发布包里不含任何游戏文件。

MIT（[LICENSE](LICENSE)）。不包括随附的两个 Civ6DllLoader 文件，见 [THIRD_PARTY_Civ6DllLoader.txt](THIRD_PARTY_Civ6DllLoader.txt)。
