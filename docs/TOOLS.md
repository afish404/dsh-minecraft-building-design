# 工具参考

本插件 7 个工具都是 **Host 工具**（`host: 'independent'`），在 DSH 中由模型按需调用。工具描述是模型选择工具的主要依据；本页给人类维护者/高级用户更完整的参数、行为与排错说明。所有参数对象都是 JSON；未列出的字段会被拒绝（`additionalProperties: false`）。

**路径约定**

- 相对路径从当前会话工作区解析；可以用绝对路径。Windows 反斜杠 JSON 需写成 `\\`。
- 输入文件可在工作区外。**输出文件/目录必须在工作区（或已明确配置的 knowledgeDir）内**；越界返回 `output_outside_workspace`。
- 源 `.litematic`、参考/client jar 只读。每次写入都应预期会刷新对应报告/索引/项目文件。
- 默认输出在 `<工作区>/.mcdesign/` 下；脚手架项目在指定目录内。
- 工具只在本地会话工作（远程执行 host 会被拒绝）。当前会话新建工具可能需要新会话/重载后才会出现在模型工具列表中。

**公共返回与失败**

- 成功 canonical 值总有 `ok: boolean`、`summary: string`。模型实际看到的是 `summary`（`output.render`），其余字段供程序/后续调用读取；细节可能较长。
- 对预期失败（文件不存在、client jar 缺失、域不支持），工具通常返回 `ok:false` + `error.code/message` 或顶层 `code`，而不是崩溃；这些仍算工具调用成功返回，不代表操作成功。
- Python 子进程失败时返回 `ok:false`，`error.code` 可能是 `python_not_found`、`python_command_failed`、`python_timeout`；`summary` 会带关键 stderr 摘要（最多约 3500 字符）。
- 输出 schema 只强制 `ok` 和 `summary`，其余字段随工具变化。

## 1. `mc_analyze`

只读汇总一个有效的 Litematica 文件，不产生副作用（除非 `outFile`）。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `file` | string | 是 | — | 要分析的文件 |
| `outFile` | string | 否 | — | 工作区内的完整分析 JSON 输出路径（覆盖同名文件） |

返回/摘要包含：Litematica Version/SubVersion、MinecraftDataVersion、作者/名称、区域数、占用包络（X×Y×Z）、非空气方块/体积、方块种类/非空气状态、方块实体/实体/待执行刻数量、按方块 ID 的计数（摘要截取前 8–12）、SHA-256、层计数。完整 JSON 还含区域列表、占用包围盒、metadata、前 20 状态等。

```json
{"file":"D:\\work\\house.litematic","outFile":".mcdesign\\house-analysis.json"}
```

注意：

- 它做严格位流解码，区域超过安全上限会失败。当前默认 25,000,000 格位/区域；可设 `MC_DESIGN_MAX_REGION_CELLS`，但请先评估内存。
- 未知 Litematica 主版本只要能按现代结构解析仍会返回摘要，并在 `format.supported=false`/摘要里警告；不应当作校验通过。
- `cave_air`/`void_air` 视为空气；非空气方块统计不含它们。
- 多区域文件按各区域 `Position` 转换到全局坐标；区域重叠会列入 `issues`。

## 2. `mc_validate`

结构校验 + 可选官方资源校验，写报告。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `file` | string | 是 | — | 要校验的 `.litematic` |
| `clientJar` | string | 否 | 配置/env 优先 | 官方客户端 jar；显式给了但不存在 → `client_jar_not_found` |
| `verifyResources` | boolean | 否 | `true` | `false` 时跳过官方 blockstate 资源核对，仅结构校验 |
| `outDir` | string | 否 | `.mcdesign/validation/<名称-路径哈希>/` | 报告目录，必须在工作区内 |

输出文件：`validation.json`、`REPORT.md`。`ok` 为 `true` 仅当 `errors` 为空；警告不使失败。

检查范围：

1. gzip 可解、NBT 可完整解析、根元素、格式版本；
2. 每个区域的 palette（非空、类型正确、重复状态、0 号为 air）、`BlockStates` long 数量公式、索引范围、解包；
3. 区域坐标/尺寸有效；占用包络可计算；
4. Metadata：RegionCount、TotalBlocks 不符为错误；TotalVolume、EnclosingSize、可选字段缺失等为警告（有不同区域的汇总口径差异）；
5. 每区域非空与紧贴性（未贴边的 padding 只警告）；
6. TileEntities：必填字段、坐标是整数、重复坐标、与区块方块/共享方块实体类型匹配；
7. 可选资源：方块命名空间/ID、variants/multipart 中所建模属性的命中；资源未建模属性（如 waterlogged、distance、persistent 等）不保证验证；
8. 门上下半/朝向/铰链、床方向/头尾、悬挂灯笼支撑 → 警告；
9. Entities/PendingTicks 只统计，不判定实机行为。

示例：

```json
{"file":"out\\sakura.litematic","clientJar":"C:\\mc\\client-26.4.1.jar","outDir":"checks"}
{"file":"out\\sakura.litematic","verifyResources":false,"outDir":"checks-structure-only"}
```

限制：资源检查是官方客户端 `blockstates` JSON 层面的近似，不等价于启动 Java 注册表探针；不是所有方块属性组合都能被它证明有效。报告通过 ≠ 图形客户端加载/试玩通过。缺失/错误 jar 或 jar 与目标版本不匹配会产生错误，不能按“校验失败就忽略”处理。

## 3. `mc_render`

用官方客户端 jar 的方块模型/贴图渲染近似预览。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `file` | string | 是 | — | 源投影 |
| `clientJar` | string | 否（实际必需） | 配置/env | 客户端 jar |
| `outDir` | string | 否 | `.mcdesign/renders/<名称-路径哈希>/` | PNG 输出目录，必须工作区内 |
| `views` | string[] | 否 | `["exterior"]` | `exterior,aerial,front,back,east,west,custom,all`；`all` = 六个预设 |
| `width` | integer | 否 | `1600` | 256–4096 |
| `height` | integer | 否 | `1300` | 256–4096 |
| `supersample` | integer | 否 | `2` | 1、2 或 3；2 通常清晰但更慢/占用更高 |
| `terrain` | boolean | 否 | `true` | 最低层下方的预览草/泥台座；不属于蓝图 |
| `customAz` / `customEl` | number | `views` 含 `custom` 时必需 | — | 自定义方位角/仰角（度） |
| `maxBlocks` | integer | 否 | `300000` | 1–2,000,000；超过时拒绝渲染 |

预设视角（方位/仰角大致）：exterior (-27°,22°)，aerial (-32°,42°)，front (0°,10°)，back (155°,20°)，east (62°,18°)，west (-62°,18°)。方位角以 +Z 前方为基准，具体观感以实际生成图片为准。需要背面/山墙或室内时，加视角或写项目专用剖切。

输出：`<view>.png`、`render-report.json`；返回中有每张图的绝对路径/尺寸、被跳过的状态及原因、SHA-256、是否加了预览台座。**模型近似，不是截图**：实体、流体、方块实体专用渲染（如箱子、潜影盒、告示牌等）和一些特殊方块可能被跳过；跳过列表是报告的一部分，不表示方块无效。默认只读取 `minecraft:` 资源命名空间。

```json
{"file":"D:\\work\\house.litematic","clientJar":"C:\\mc\\client-26.4.1.jar","outDir":"previews","views":["exterior","aerial","front","back"],"width":1600,"height":1300,"supersample":2}
```

渲染完请用图片查看工具打开每个关键视角；不要从命令成功推断图像正确。室内剖视需项目专用函数；插件不会自动切掉屋顶并假装那是交付文件。

## 4. `mc_study`

为一个或多个参考生成样式卡，可选渲染。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `files` | string[] | 是 | — | 最多 20 个参考 `.litematic` |
| `outDir` | string | 否 | `.mcdesign/studies/` | 共享输出目录；命名 `<名称安全化>-<sha8>.json/.md` |
| `render` | boolean | 否 | `false` | 为每个成功读取的参考生成预览（需 Jar/numpy/Pillow） |
| `clientJar` | string | 否 | 配置/env | `render=true` 时的 jar |
| `views` | string[] | 否 | `["exterior"]` | 参考预览视角（同 `mc_render`） |
| `width`/`height`/`supersample` | integer | 否 | 1600/1300/2 | 参考预览尺寸 |
| `maxBlocks` | integer | 否 | 300000 | 参考预览安全上限 |

输出：每个参考的 JSON + Markdown（主方块、形态/材料比例、竖向计数、功能信号、方块实体、观察、作者/哈希）；`render=true` 时图片在 `<outDir>/renders/<样式卡名>/`。`ok` 要求所有学习成功且所有渲染成功；若仅样式卡成功、渲染因无 jar 失败，仍会返回已产出的样式卡，并将 `ok=false` 和失败原因写明。

```json
{"files":["refs\\a.litematic","refs\\b.litematic"],"render":true,"clientJar":"C:\\mc\\client.jar","outDir":"studies","views":["exterior","back"]}
```

这是参考学习，不是复制工具：样式卡不提供坐标图，也不会把参考的坐标/平面/屋顶/房间布局带进脚手架。**作者的 Metadata 可能为空，来源要另行确认。** 已知边界：样式分类按方块 ID 启发式，可能把屋面楼梯也归为 stairs，把模组/新方块归为 other；不要用它替代实际阅读参考或验证。

## 5. `mc_learn_library`

增量扫描并学习本地库。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `libraryDirs` | string[] | 否 | 配置/env，否则当前会话工作区 | 本次扫描根；覆盖配置。传入目录只允许在会话工作区内，或位于已配置 libraryDirs 之下 |
| `knowledgeDir` | string | 否 | 配置/env，否则 `.mcdesign/knowledge` | 知识输出目录；传入时须在工作区内或已配置 knowledgeDir 下 |
| `maxFiles` | integer | 否 | `200` | 1–5000；按目录/文件名排序的前 N 个，截断时报告 `truncated` |
| `rescan` | boolean | 否 | `false` | `false`：大小+mtime+样式卡存在则跳过；`true`：重新读取内容并核 hash |

扫描默认跳过隐藏目录（`.minecraft` 例外）、`.mcdesign`、`.git`、`node_modules`、`venv`/`.venv`、`dist`、`build`、`__pycache__` 等。只收集 `.litematic`，源文件只读。首次会创建：

```text
<knowledgeDir>/
  index.json          条目、当前版本、历次版本/来源、last_scan
  CATALOG.md          人类可读目录（链接到样式卡）
  profiles/v-<sha16>.json / .md
```

版本逻辑：路径未变→跳过；同一路径内容变化→把旧当前记录放入该条目的 `history`，写入新 SHA 样式卡，旧版本仍保留在 `index.versions`；同内容出现在不同路径→共享样式卡但保留各自路径记录；`rescan=true` 且内容相同→不新增版本。`rescan` 同时核对内容，避免仅凭 mtime/size 漏检。

输出/摘要给出：扫描数量、截断状态、learned/updated/unchanged/failed、知识索引/CATALOG/目录、本次项目（最多 12 条完整显示）、失败文件。`ok` 为所有处理文件无失败；被截断不等于失败，但应分批继续。默认无参数时扫描会话工作区；如果这不是你的库，请显式传 `libraryDirs` 或配置。不要指向含大量磁盘/大投影的根目录。

```json
{"libraryDirs":["D:\\minecraft\\my-builds","D:\\minecraft\\old-versions"],"maxFiles":200}
{"rescan":true}
```

如果提示某目录越界：把它放进工作区，或在插件配置/libraryDirs 环境变量中登记。这是为了避免模型临时扫描任意磁盘路径。索引不是备份：删除知识目录会丢失样式卡和版本历史。

## 6. `mc_research_plan`

输出联网决策与规则，**不执行网络访问**。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `request` | string | 是 | — | 客户需求原文/摘要 |
| `webPermission` | string | 是 | — | `allowed` / `forbidden` / `unclear`；强制明确 |
| `localEvidence` | string | 否 | `none` | `none` / `partial` / `sufficient` |
| `needsCurrentInfo` | boolean | 否 | `false` | 是否必须核对当前版本/趋势等时效信息 |
| `researchBenefit` | string | 否 | `some` | `none` / `some` / `strong`（本地证据不足时外部研究的边际价值） |
| `referenceCount` | integer | 否 | `0` | 已检查参考数量，用于记录 |
| `focus` | string | 否 | 由 request 生成 | 短主题，用于生成更干净的查询 |
| `record` | string | 否 | — | 工作区内决策记录 Markdown 路径；已有文件只有带本插件标记才覆盖 |

决策逻辑（`need = needsCurrentInfo || (localEvidence != sufficient && researchBenefit != none)`）：

| 许可 | need | 决策 |
|---|---|---|
| forbidden / unclear | true | `blocked`（`client_forbidden_web` / `web_permission_unclear`） |
| forbidden / unclear | false | `local_only` |
| allowed | true | `search` |
| allowed | false | `local_only` |

`blocked` 只阻止**外部研究**，不阻止继续本地/提示词设计；要说明缺口并（若 unclear）先问客户。`search` 时返回 3–4 条建议查询（围绕设计原则/材料/构造，不是下载蓝图）、下一步与防抄袭/外部不可信规则。`networkUsed=false` 始终为真：返回 `search` 后需要 agent 用 DSH 内置 `web_search` / `web_fetch` 执行，并把实际采用来源补入记录的“实际执行记录”。本工具不会自动把 `request` 发出。

```json
{"request":"双层樱花木小屋，深檐、白石英檐口、石砖基座","webPermission":"allowed","localEvidence":"partial","researchBenefit":"strong","focus":"cherry wood cottage deep eaves","record":"research-decision.md"}
{"request":"两居室小屋","webPermission":"forbidden","localEvidence":"none","researchBenefit":"strong"}
```

`record` 写入 `<!-- mcdesign:research-plan -->` 标记、决策、理由、查询、步骤、使用规则、待填实际执行记录。若目标已存在且不是本插件记录，会拒绝覆盖，避免破坏用户文档。

## 7. `mc_scaffold`

创建新的**建筑**项目脚手架。

| 参数 | 类型 | 必填 | 默认 | 说明 |
|---|---|---|---|---|
| `name` | string | 是 | — | 名称（写入 NBT/文档/默认文件名），≤120 字符 |
| `brief` | string | 是 | — | 客户需求原文/确认简报，≤60000 字符 |
| `directory` | string | 否 | `mc-<name ASCII slug>` | 工作区内子目录；必须不存在或为空；不能是工作区根 |
| `mode` | string | 否 | `prompt` | `reference` / `prompt` |
| `domain` | string | 否 | `building` | `building` / `tunnel` / `bridge` / `large_structure`；后三者目前拒绝 |
| `webPermission` | string | 否 | `unclear` | `allowed` / `forbidden` / `unclear`，只记录，不联网 |
| `author` | string | 否 | 空 | 写入 `build.py`/NBT 的默认 Author |
| `description` | string | 否 | `Scaffold for <name>` | 初始 NBT 简介（占位，完成后应改） |
| `referenceFiles` | string[] | 否 | `[]` | 登记参考路径；不存在会警告；不复制文件 |

目标非空/是文件/越界 → 无写入、返回 `target_not_empty` / `output_outside_workspace` 等。成功创建（暂存目录原子替换）后返回项目目录、artifact 文件名、文件列表、警告。

创建内容：

```text
<project>/
  README.md              项目流程与验证命令
  brief.md               客户原文、许可、参考、约束清单
  DESIGN.md              设计说明草稿（含“待填写”）
  build.py               BuildPlan 建筑生成器，仅一个占位方块
  .mcdesign.json         简报/模式/参考/许可/插件版本/时间
  references/README.md
  tools/                 codec/core/validate/render/study 与 README（自包含副本）
  out/ checks/ previews/ studies/
```

`domain` 不是 building 时返回 `domain_not_supported`，不创建任何文件；通用 Litematica 工具仍可用于任意有效投影。扩展领域需新模板、简报字段与领域指南（见 `docs/ARCHITECTURE.md`）。

`build.py` 模板的 `BuildPlan` API：

```python
plan.put(x, y, z, "minecraft:stone_bricks")
plan.set(x, y, z, "minecraft:cherry_stairs[facing=north,half=bottom]")
plan.box(x1, y1, z1, x2, y2, z2, "minecraft:stone_bricks")
plan.set(x, y, z, "minecraft:air")            # carve
plan.tile_entity(x, y, z, "minecraft:furnace", {"BurnTime": 0})
root, info = plan.finalize(name=..., author=..., description=..., time_ms=...)
```

`finalize` 自动紧裁占用方块、平移坐标、平移 TileEntity 坐标并写出摘要。`build.py --time-ms <ms>` 可固定写入时间。默认输出 `out/<name ASCII slug>.litematic` 和 `checks/build_summary.json`。**占位方块不是成品；不要交付未替换的脚手架。**

## 8. 典型工作流（工具级）

```text
1. mc_research_plan(request, webPermission, ...)
      ├─ search → agent 用 web_search/web_fetch，记录来源 → 设计
      ├─ local_only → 跳过搜索
      └─ blocked → 不搜索；本地/提示词设计，写明缺口
2. mc_learn_library(...)  / mc_study(files, render=true)
3. mc_scaffold(...)
4. 阅读项目 brief.md/DESIGN.md，编辑 build.py
5. python build.py；python tools/validate_litematic.py ...；python tools/render_litematic.py ...
6. 查看预览/报告 → 修复 → 重跑 4–5 → 更新交付文档
```

插件工具与项目内工具共用同一套 Python 脚本；项目 `tools/` 是创建时的副本，升级插件不会自动更新旧项目（这是为了项目可复现，不是漏洞）。

## 9. 排错

| 现象 | 检查 |
|---|---|
| `python_not_found` | 配置 `python` 或 `MC_DESIGN_PYTHON`；确认 Python ≥3.9；渲染环境还装 numpy、Pillow |
| `spawn EPERM`（手动调用 Node 时） | Windows 沙箱可能禁止管道；插件会自动尝试文件重定向回退。若仍失败，通常是环境限制，不是投影问题 |
| `client_jar_required` / `client_jar_not_found` | 传入 `clientJar`，或设置配置/env；渲染必需，校验可用 verifyResources=false 跳过 |
| `Numpy/Pillow` 导入错误 | 换用带这两个包的 Python（DSH 自带 Python 通常有）；解析/校验/学习不需要它们 |
| `client_jar_not_found` 但路径确实存在 | JSON 中反斜杠需转义，或改用 `/`；变量展开 `~` 支持；确认是文件而不是目录 |
| 校验报未命中但方块看似合法 | 客户端 jar 版本与目标游戏/状态不一致、属性拼写错误，或该属性在资源模型未建模（报告会标注 `unchecked_properties`）；用真实注册表/匹配版本复查 |
| 风格卡全归 other | 模组/新方块/自定义方块命名，或参考确实非建筑；检查 ID 并人工阅读参考 |
| `target_not_empty` | 脚手架不覆盖非空目录；换一个新目录，或先手工备份/移走旧项目（插件不会自动覆盖） |
| `library_outside_workspace` / `knowledge_outside_workspace` | 把目录移到工作区内，或写入插件配置 `libraryDirs`/`knowledgeDir` 后调用 |
| `remote_workspace_unsupported` | 会话选择了远端执行主机；本插件目前只在本地 Host 运行 |
| 输出 `ok:false` 但调用本身没抛异常 | 按 summary 中的 code/错误/警告处理；这是插件把预期失败结构化返回 |
| 当前会话看不到工具 | 完成安装/重载后开新会话；用插件管理器确认插件 live；技能同样可能需要新会话目录刷新 |
| 渲染跳过一堆状态 | 查看 `render-report.json`；实体/流体/箱子/潜影盒等是已知限制；不要误报成方块无效 |
| 官方资源“通过”但游戏有问题 | 资源检查不是 Java 注册表探针/实机测试；检查游戏版本、模组兼容、方块实体数据、红石/实体行为 |

## 10. 资源与路径

- Python 子进程脚本目录：`<插件包>/scripts/`。工具会优先 `config.python`、`MC_DESIGN_PYTHON`、`DSH_PYTHON`，再尝试 `$DSH_HOME/dsh-runtimes/dsh-primary-runtime/dependencies/python/python.exe`（Windows）或 PATH 的 Python，最后是 Windows `py -3`。只有通过 3.9+ 探针才会采用。
- 客户端 jar 仅被读取，不上传、不写入、不自动下载。可以用官方启动器版本目录里的客户端 jar，或自己玩过该版本的 Minecraft 目录中找到的客户端 jar；请确认其内容包含 `assets/minecraft/blockstates`。
- 渲染器只读其中的 `assets/minecraft/{blockstates,models,textures}`。
- `.mcdesign/`、脚手架项目中的 `out`/`checks`/`previews`/`studies`、报告与知识文件都是可重建的派生产物；源 `.litematic` 才是参考/源输入。清理派生产物前确认不再需要其中历史版本。
