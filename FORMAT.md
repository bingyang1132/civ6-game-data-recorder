# 数据文件格式 / Log format

格式版本 / format version: **4**（`LOAD` 行第 2 个字段 / field 2 of the `LOAD` line）

写给想自己读这些文件的工具作者。每个字段的顺序就是文件里的顺序。
For authors of other tools. The order of the fields is the order in the file.

## 兼容规则 / Compatibility

- 旧文件一直能读。以后只会**增加**字段（加在一行的末尾）和新的记录种类；已有字段的位置和含义不变。
- 请忽略不认识的记录种类、多出来的字段；缺少的末尾字段当作空。
- Old files stay readable. Later versions only **add** fields (at the end of a line) and new record kinds; existing fields keep their place and meaning.
- Ignore record kinds and extra fields you do not know, and treat missing fields at the end as empty.

| 版本 / Version | 变化 / Change |
|---|---|
| 1、2 | 公开之前的测试版 / test versions before the first release |
| 3 | `LOAD` 的 `session`，`LBL` 的 `detail`，`CONT` 记录 / `session` in `LOAD`, `detail` in `LBL`, the `CONT` record |
| 4 | `NAME` 记录 / the `NAME` record |

## 文件 / Files

- `文档\My Games\Sid Meier's Civilization VI\GameDataLogs\GameData_<game seed>.log`；每局一个文件，每次开局或读档接着写。
  `Documents\...\GameData_<game seed>.log`: one file per game; every start or load of that game appends to it.
- UTF-8，没有 BOM，换行是 LF。UTF-8 without BOM, LF line ends.
- 数据行以 `BLOG,` 开头，字段用英文逗号分隔，没有引号和转义：文字里的逗号和换行写入时已换成空格。不以 `BLOG,` 开头的行是给人看的说明或错误信息，可以跳过。
  Data lines start with `BLOG,`; fields are separated by commas, without quotes or escapes: commas and line breaks inside a text are written as spaces. Other lines are messages for people and can be skipped.
- 写不了自己的文件时，同样的行写进游戏的 `Lua.log`，前面多一段 `GameDataRecorder: `，所以请在行内查找 `BLOG,`。
  When the file cannot be written, the same lines go to the game's `Lua.log` with `GameDataRecorder: ` in front, so look for `BLOG,` inside the line.
- 整数不带小数点，其他数保留两位小数；是/否写成 1/0；没有值就是空。
  Whole numbers have no decimals, other numbers have two; yes/no is 1/0; no value is empty.
- 类型 id（`TECH_POTTERY`）是游戏数据库里的 id。Type ids are the ids of the game's database.
- 列表字段用 `;` 分隔。Lists inside a field are separated by `;`.

## 读法 / How to read a file

1. `LOAD` 开始一段游戏过程，之后的行都属于它，直到下一个 `LOAD`。`LBL` 的编号只在这一段内有效；`NAME` 对整局有效，以最后一次为准。
   `LOAD` starts a play session; the lines up to the next `LOAD` belong to it. `LBL` numbers are valid in that session only; `NAME` lines hold for the whole game, the last one wins.
2. 读旧档重玩：遇到回合为 L 的 `LOAD`，丢掉同一局之前记下的、回合 ≥ L 的数据。
   After loading an older save: at a `LOAD` with turn L, drop what the same game recorded earlier for turns ≥ L.
3. `CONT` 说明那一段的文件中途写不了了，后半段在这之后（只出现在 `Lua.log`）。
   `CONT` means that the file of that session could not be written any more; the rest follows (only in `Lua.log`).
4. 同一段（回合、种子、`session` 都相同）出现多次，是文件的多份副本，取行数最多的一份。
   The same session (same turn, seed and `session`) more than once means copies of a file; take the longest.

`parse_blog.py` 就是这样读的，可以当参照。`parse_blog.py` reads the files this way and can serve as the reference.

## 记录 / Records

「玩家」指本机的人类玩家。每回合的记录在点“下一回合”的那一刻写。
"Player" is the human player of this computer. Per-turn records are written at the moment End Turn is pressed.

### LOAD — 每次开局或读档一行 / one line per start or load

| 字段 / Field | 中文 | English |
|---|---|---|
| `turn` | 当时的回合 | turn at that moment |
| `version` | 格式版本 | format version |
| `game_seed` | 游戏种子，用来区分对局 | game seed, identifies the game |
| `map_seed` | 地图种子 | map seed |
| `local_pid` | 玩家编号 | player number |
| `civ` | 文明 | civilization |
| `leader` | 领袖 | leader |
| `speed` | 游戏速度 | game speed |
| `map_size` | 地图大小 | map size |
| `start_turn` | 开局回合 | first turn of the game |
| `hd` | 装了“和而不同”（HD）为 1 | 1 with Harmony in Diversity (HD) |
| `rome_mod` | 装了罗马共同体模组为 1 | 1 with the Rome rework mod |
| `majors` | 主要文明数 | number of major civilizations |
| `session` | 开始时间，Unix 秒（第 3 版起） | start time, Unix seconds (since version 3) |

### NAME — id 的名字 / name of an id（第 4 版起 / since version 4）

每次读档后，一个 id 第一次用到时写一行。文字是当时游戏界面的语言，去掉了图标等标记。没有名字的 id 没有这一行。
Once per load, when an id is first used. In the language the game runs in, without icon markup. An id without a name has no line.

| 字段 / Field | 中文 | English |
|---|---|---|
| `id` | 类型 id；时代写作 `ERA:<编号>` | type id; eras are written as `ERA:<number>` |
| `name` | 名字 | name |

### CONT — 接着写 / continued

| 字段 / Field | 中文 | English |
|---|---|---|
| `turn`、`game_seed`、`session` | 与那次 `LOAD` 相同 | as in the `LOAD` line it continues |

### P — 每个主要文明每回合一行 / each major civilization, each turn

| 字段 / Field | 中文 | English |
|---|---|---|
| `turn` | 回合 | turn |
| `pid` | 玩家编号 | player number |
| `civ` | 文明 | civilization |
| `leader` | 领袖 | leader |
| `human` | 人类为 1 | 1 for a human |
| `science` | 科技产出 | science per turn |
| `culture` | 文化产出 | culture per turn |
| `gold_net` | 金币净收入（产出减维护费） | net gold per turn (income minus maintenance) |
| `gold_balance` | 金币存量 | gold in the treasury |
| `faith` | 信仰产出 | faith per turn |
| `faith_balance` | 信仰存量 | faith in store |
| `production` | 各城生产力之和 | production of all cities |
| `food` | 各城食物之和 | food of all cities |
| `tourism` | 旅游业绩 | tourism per turn |
| `cities` | 城市数 | cities |
| `population` | 人口 | population |
| `specialty_districts` | 已建成的专业化区域数 | completed specialty districts |
| `wonders` | 奇观数 | wonders |
| `techs` | 已有科技数 | completed technologies |
| `civics` | 已有市政数 | completed civics |
| `researching` | 正在研究的科技 | technology being researched |
| `progressing_civic` | 正在研究的市政 | civic in progress |
| `government` | 政体 | government |
| `government_tier` | 政体级别 | tier of the government |
| `era` | 世界时代编号，从 0 数起 | number of the world era, from 0 |
| `era_score` | 时代得分 | era score |
| `dark_threshold` | 避开黑暗时代的得分 | score needed to avoid a dark age |
| `golden_threshold` | 进入黄金时代的得分 | score needed for a golden age |
| `age` | `NORMAL`、`GOLDEN`、`DARK`、`HEROIC` | the same four words |
| `dedications` | 生效中的着力点，列表 | active dedications, list |
| `trade_routes` | 在用的商路数 | outgoing trade routes |
| `trade_capacity` | 商路容量 | trade route capacity |

### C — 玩家每座城每回合一行 / each city of the player, each turn

| 字段 / Field | 中文 | English |
|---|---|---|
| `turn` | 回合 | turn |
| `pid` | 玩家编号 | player number |
| `city_id` | 城市 id | city id |
| `name` | 城市名（改过名的城市是玩家取的名字） | city name (the player's own text if the city was renamed) |
| `capital` | 首都为 1 | 1 for the capital |
| `population` | 人口 | population |
| `food`、`production`、`gold`、`science`、`culture`、`faith` | 六项总产出 | total of the six yields |
| `food_surplus` | 余粮 | food surplus |
| `specialty_districts` | 已建成的专业化区域数 | completed specialty districts |
| `districts` | 已建成的区域数，含市中心 | completed districts, city center included |
| `wonders` | 奇观数 | wonders |
| `producing_kind` | 在造的种类：`W` 奇观、`B` 建筑、`D` 区域、`U` 单位、`P` 项目、`-` 没有、`?` 认不出 | kind of the current production: wonder, building, district, unit, project, none, unknown |
| `producing` | 在造什么 | current production |
| `rome_rank` | 罗马共同体的城市等级（没有这个模组时为空） | city rank of the Rome rework mod (empty without it) |
| `in_domestic_routes` | 进这座城的国内商路数（同上） | incoming domestic trade routes (same) |
| `route_pct` | 这些商路带来的百分比（同上） | percentage given by these routes (same) |

### Y — 玩家每座城、每种产出、每回合一行 / each city, each yield, each turn

| 字段 / Field | 中文 | English |
|---|---|---|
| `turn` | 回合 | turn |
| `city_id` | 城市 id | city id |
| `yield` | `FOOD`、`PRODUCTION`、`GOLD`、`SCIENCE`、`CULTURE`、`FAITH` | the same six words |
| `total` | 总产出 | total |
| `entries` | 列表，每项是 `数值\|百分比\|LBL 编号`，对应游戏城市面板里产出提示的一行 | list of `value\|percent\|LBL number`, one per line of the game's yield tooltip |

有百分比的项是系数，数值是它带来的产出；没有百分比的项是固定来源。基础 = 总产出 − 有百分比的项的数值之和。“建造区域时 -15%”这类项游戏只给百分比，数值为空，它带来的产出 = 基础 × 百分比。
An entry with a percent is a coefficient and its value is what it adds; an entry without one is a flat source. Base = total minus the values of the percent entries. For entries such as "-15% towards districts" the game gives only the percentage: the value is empty, and what it adds is base × percent.

### LBL — `Y` 里用的来源文字 / source texts used by `Y`

| 字段 / Field | 中文 | English |
|---|---|---|
| `number` | 编号，只在这次读档内有效 | number, valid within this session |
| `text` | 来源的文字，游戏界面的语言 | text of the source, in the language of the game |
| `detail` | （第 3 版起）`D`：单个建筑或区域的明细，已经含在另一行里，不要重复相加 | (since version 3) `D`: one building or district that another line already includes; do not add it again |

### CG — 玩家每座城每回合的基础伟人点 / base great person points of a city

| 字段 / Field | 中文 | English |
|---|---|---|
| `turn` | 回合 | turn |
| `city_id` | 城市 id | city id |
| `points` | 列表，每项是 `类别=点数`，类别省去了 `GREAT_PERSON_CLASS_`。只含建筑和区域在数据库里的点数 | list of `class=points`, class without `GREAT_PERSON_CLASS_`. Only what the database gives to its buildings and districts |

### GPP — 玩家每类伟人每回合一行 / each great person class, each turn

| 字段 / Field | 中文 | English |
|---|---|---|
| `turn` | 回合 | turn |
| `pid` | 玩家编号 | player number |
| `class` | 类别 | class |
| `points_total` | 累计点数 | points so far |
| `points_per_turn` | 每回合点数，含所有来源 | points per turn, all sources |
| `recruit_cost` | 当前候选的招募价格 | recruit cost of the current candidate |
| `candidate` | 当前候选 | current candidate |
| `city_base_sum` | 各城 `CG` 点数之和 | sum of the `CG` points of all cities |

### MOD — 玩家的系数类修正 / coefficient modifiers of the player

| 字段 / Field | 中文 | English |
|---|---|---|
| `turn` | 回合 | turn |
| `sign` | `RESET` 清空（读档时，后面跟着完整列表）、`+` 开始生效、`-` 停止 | `RESET` clears the list (at a load, the full list follows), `+` became active, `-` stopped |
| `modifier` | 修正 id | modifier id |
| `source` | 来源，写作 `种类:类型 id`，查不到为空 | source as `kind:type id`, empty if unknown |
| `effect` | 效果类型 | effect type |
| `target` | 作用的产出、伟人类别、区域或建筑 | yield, great person class, district or building it applies to |
| `amount` | 数值 | amount |
| `owner` | 游戏对拥有者的描述，含城市 id 和城市名 | the game's description of the owner, with city id and city name |

### E — 事件 / events

前三个字段相同 / the first three fields are always the same: `turn`, `kind`, `pid`。

| `kind` | 之后的字段 / Following fields | 说明 / Meaning |
|---|---|---|
| `TECH`, `CIVIC` | `item`, `cost`, `boosted`, `boost_amount`, `canceled` | 玩家完成科技、市政 / completed by the player |
| `TBOOST`, `CBOOST` | `item`, `cost`, `before`, `after`, `boost_amount`, `completed_now`, `was_current` | 玩家的尤里卡、鼓舞：触发前后的进度 / the player's eureka or inspiration with the progress before and after |
| `WONDER` | `item`, `city_id` | 任何文明建成奇观 / completed by anyone |
| `GP` | `class`, `item` | 玩家获得伟人 / great person of the player |
| `CITY` | `city_id`, `x`, `y`, `city_count` | 玩家的新城市 / new city of the player |
| `PROJECT` | `item`, `city_id`, `space_race` | 玩家的项目；太空项目记所有文明 / projects of the player; space race projects of everyone |
| `GOV` | `item` | 玩家换政体 / the player changed government |
| `ERA` | `item`, `previous` | 世界时代改变，编号从 0 数起，`pid` 为 -1 / new world era, numbered from 0, `pid` is -1 |

### ROME — 装了罗马共同体模组的罗马玩家每回合一行 / Rome players, only with the Rome rework mod

| 字段 / Field | 中文 | English |
|---|---|---|
| `turn` | 回合 | turn |
| `pid` | 玩家编号 | player number |
| `municipia`、`coloniae`、`metropoles`、`urbs` | 四种等级的城市数 | cities of each of the four ranks |
| `capital_in_routes` | 进首都的国内商路 | domestic routes into the capital |
| `metropolis_in_routes` | 进第三级以上城市的国内商路 | domestic routes into cities of the third rank or higher |
| `laws` | 列表，每项是 `阶:法律@颁布回合` | list of `stage:law@turn enacted` |

### GDS, G, GINFO — 游戏自带的结算曲线 / the game's own end-of-game graphs

读档时和每 10 回合写一次。Written at each load and every 10 turns.

| 记录 / Record | 字段 / Fields | 说明 / Meaning |
|---|---|---|
| `GINFO` | `turn`, `reason`, `count`, `first_turn` | 开始导出，共几组曲线；读不到时第 3 个字段是原因 / start of a dump and number of graphs; if there are none, field 3 is the reason |
| `GDS` | `turn`, `index`, `dataset`, `display_name`, `has_values` | 一组曲线的名字 / name of one graph |
| `G` | `turn`, `dataset`, `pid`, `first_turn`, `values` | 一个文明从 `first_turn` 起逐回合的值，列表 / values of one civilization, one per turn from `first_turn`, list |

### GE, API — 诊断 / diagnostics

| 记录 / Record | 字段 / Fields | 说明 / Meaning |
|---|---|---|
| `GE` | `turn`, `modifiers`, `relevant` | 读档时游戏里的修正总数和其中的系数类数量；读不到时第 2 个字段是原因 / modifiers in the game and how many are coefficients; if not available, field 2 is the reason |
| `API` | `object`, `first_index`, `names` | 游戏在几个对象上提供的函数名，列表 / names of functions the game offers on some objects, list |
