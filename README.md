# 对局数据记录

[English](README.en.md)

**适用场景**：大型模组和独立模组的开发与测试。

《文明 VI：风云变幻》模组。通过记录与可视化每回合的产出、系数、伟人点等实时数据，辅助设计者进行模组平衡性调整。数据写入本机文件，由随附的离线网页显示为图表。不修改游戏规则，兼容和而不同（HD），不依赖 HD。

版本 1.2.1。创意工坊：<https://steamcommunity.com/sharedfiles/filedetails/?id=3863901955>

## 记录内容

以人类玩家为主：

- 每座城、六种产出（食物、生产力、金币、科技、文化、信仰）各自的基础、系数和总产出，以及各项来源；
- 伟人点：每类伟人的累计、每回合、招募价格，每座城的基础伟人点；
- 生效中的百分比加成、伟人点加成、尤里卡和鼓舞强度，以及所属的政策卡、政体、建筑、信条、总督等；
- 科技、市政、尤里卡、鼓舞、奇观、伟人、新城市、项目、政体、时代，所在的回合；
- 游戏结束画面的结算曲线，读档时整段导出，中途启用模组时可补全此前的回合。

AI 文明每回合只记录全国总数，用作对照。启用罗马共同体模组时，另外记录城市等级、罗马法和国内商路。所有数值由游戏计算得出，或取自游戏数据库；只列数据，不作强弱评价。

## 安装

1. 任选一种方式：
   - 在创意工坊订阅（链接见本页开头）；
   - 或从 [Releases](https://github.com/bingyang1132/civ6-game-data-recorder/releases) 下载 `GameDataRecorder-1.2.1.zip`，将其中的 `GameDataRecorder` 文件夹解压到游戏的 Mods 文件夹（`文档\My Games\Sid Meier's Civilization VI\Mods\`）。解压后应是 `Mods\GameDataRecorder\GameDataRecorder.modinfo`。
2. 在游戏的“额外内容”里启用“对局数据记录”。
3. 开始新游戏或读档。未安装加载器 Civ6DllLoader 时，首次进入对局会自动安装，并提示重启一次。

## 查看数据

数据文件和网页位于 `文档\My Games\Sid Meier's Civilization VI\GameDataLogs`（按 Win + R，粘贴 `shell:Personal\My Games\Sid Meier's Civilization VI\GameDataLogs`）：

- `GameData_<游戏种子>.log`：每局一个文件，同一局的多次游玩写入同一文件。游戏运行时可以复制。
- `查看数据.html`：双击打开，将 `GameData_` 开头的文件拖入网页。支持 Edge 和 Chrome，离线运行，文件只在本机读取。各页均可导出 CSV；载入多局时可对比同一项数据。

**仅查看数据**：无需安装模组。从 Releases 下载 zip，解压后双击其中的 `查看数据.html`。

**提供测试数据**：将 `GameData_` 开头的文件发给使用数据进行平衡调整的开发者。

多人使用同一存档时，文件的游戏种子相同，网页默认合并为一局；勾选“每个文件单独算一局”后分开显示。读取旧档重玩时，重玩的回合以最后一次为准。

## 数据文件与隐私

- 模组和网页均不上传任何内容。
- 数据文件包含：对局数据、游戏和地图的种子、每次开局或读档的时间、城市名（包括玩家自定义的名称）。
- 数据文件不包含：Steam 名、玩家昵称、Windows 用户名、电脑名、文件夹位置。脚本错误只记录文件名和行号。
- 用于排查问题的 `Lua.log` 和 `Civ6DllLoader_Loader.log` 是游戏和加载器的日志，文件夹路径中**可能含有 Windows 用户名**，对外提供前应先检查。

## 命令行（parse_blog.py）

输出与网页相同的 CSV 表格，以及摘要 `summary.md`。需要 Python 3.12 或更新版本，无其他依赖。

```
python parse_blog.py <文件或文件夹> [更多文件或文件夹 ...] [-o 输出文件夹] [--game 游戏种子]
```

| 文件 | 内容 |
|---|---|
| `summary.md` | 摘要：曲线、关键回合、系数、生效中的修正、伟人点、尤里卡和鼓舞的实际值、各文明对比、数据检查 |
| `yields.csv` | 每城每回合每种产出：总产出、基础、系数 |
| `yield_sources.csv` | 上述产出的各项来源，每项一行 |
| `modifiers.csv` | 系数类修正：来源、对象、数值、所属（全国或城市）、起止回合 |
| `player_gpp.csv`、`city_gpp.csv` | 每类伟人每回合；各城基础伟人点 |
| `human_curve.csv` | 玩家每回合的总数、首都占比、各产出的基础和系数 |
| `cities.csv`、`players.csv` | 每城每回合；所有主要文明每回合 |
| `events.csv` | 事件 |
| `names.csv` | 类型 id 及其游戏内名称（记录时的游戏语言） |
| `rome.csv`、`replay.csv`、`api.txt` | 罗马共同体的数据；游戏自带的结算曲线；游戏提供的函数名 |

表格使用类型 id（例如 `TECH_POTTERY`），对应名称见 `names.csv`；网页和摘要直接显示名称。

## 文件格式和兼容

[FORMAT.md](FORMAT.md) 列出全部记录种类和字段，供其他工具读取。兼容规则：**旧文件始终可读；后续版本只增加字段和记录种类，已有字段的位置和含义不变。**

## 数据口径

- 记录时机：点击“下一回合”时的局面。
- 城市产出：取自城市面板的产出提示。基础 = 总产出 − 各百分比行带来的产出；系数 = 总产出 ÷ 基础 − 1。游戏将政策、政体等百分比合并为一行“修正值”，各项明细见修正列表。
- 修正列表：只检查拥有者条件，不检查作用对象条件（例如“有学院的城市”），因此列出的修正不一定对每座城市生效。单座城市的实际百分比以城市产出为准。
- 伟人点：累计、每回合点数和招募价格为游戏实际数值。游戏不提供单座城市的伟人点，因此城市一级只含数据库中建筑和区域自带的点数，不含专家、项目和修正。
- 尤里卡和鼓舞的实际值：触发后进度 − 触发前进度，只取触发时未在研究且未当场完成的样本。

## 兼容性

- 需要“风云变幻”。
- **与不基于 Civ6DllLoader 的 DLL 模组（整体替换游戏核心的模组）不保证兼容；基于 Civ6DllLoader 的 DLL 模组原则上都兼容。遇到 bug 时，请优先检查是否启用了不基于 Civ6DllLoader 的 DLL 模组。**
- 不影响存档，可随时启用或停用。插件未加载或文件无法写入时，数据改写入游戏的 `Lua.log`（每次启动游戏时清空），网页同样可以读取。

日志：`%LOCALAPPDATA%\Firaxis Games\Sid Meier's Civilization VI\Logs\Civ6DllLoader_Loader.log`。正常时包含 `[GameDataRecorder] 1.2.1 loaded` 和 `[GameDataRecorder] Open: writing to …`；`Open FAILED` 之后为失败原因。同一文件夹的 `Lua.log` 包含 `GameDataRecorder: loaded (BLOG v4)`。

## 致谢

Civ6DllLoader 的薄壳和加载器本体经加载器作者同意随附（原样未改，见 [THIRD_PARTY_Civ6DllLoader.txt](THIRD_PARTY_Civ6DllLoader.txt)）：<https://github.com/sociometry/Civ6DllLoader>。

感谢 Claude 的协助。此致谢仅针对这份工作本身，不代表对任何公司的认可。

## 从源码构建

需要：Visual Studio 2022 或 Build Tools（C++ x64）、[Civ6DllLoader 1.5.5](https://github.com/sociometry/Civ6DllLoader/releases) 的发布包（解压即可；`SDK\HookAPI.h` 不随本仓库分发，sha256 `e1c74f2e8800b07c107e499a3d6ce1c6ed8f7fd94d319995619b354b016ae8f5`）。

```
build.cmd <解压目录>\SDK
test.cmd <解压目录>\SDK
```

`build.cmd` 核对加载器文件的 sha256，编译插件（网页作为资源放进 DLL），组装 `out\Mods\GameDataRecorder\`，可直接复制到游戏的 Mods 文件夹。`test.cmd` 测试插件的写文件逻辑，再把网页的表格和 `parse_blog.py` 的结果逐格比对（需要 Python 3.12+ 和 Edge 或 Chrome；拖放测试另需 `playwright` 包，缺少时跳过）。记录脚本的测试依赖不可分发的文件，未包含在本仓库中。

| 路径 | 内容 |
|---|---|
| `mod/` | 模组文件夹模板：modinfo、记录脚本 `UI/GameDataRecorder.lua`、加载器接入用的 `Config/GameDataRecorder_LoaderShell.sql` |
| `src/` | 插件源码：为界面脚本提供写文件函数，并将网页写入数据文件夹 |
| `viewer/查看数据.html` | 网页，一个文件，没有外部依赖 |
| `parse_blog.py` | 命令行解析脚本，网页的计算以它为准 |
| `tests/` | 测试 |

## 许可

本模组与 Firaxis Games、2K 没有关联，也未经其认可；仓库和发布包里不含任何游戏文件。

MIT（[LICENSE](LICENSE)）。不包括随附的两个 Civ6DllLoader 文件，见 [THIRD_PARTY_Civ6DllLoader.txt](THIRD_PARTY_Civ6DllLoader.txt)。
