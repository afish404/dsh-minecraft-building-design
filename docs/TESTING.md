# 验证记录

验证日期：**2026-12-28**（Asia/Shanghai）  
环境：Windows 10.0.26300；DSH **0.4.0-rc.1**（desktop profile）；Electron/Node v24.22.3；Python **3.12.14**（DSH 自带的 primary runtime）；客户端资源 jar 为 Minecraft **26.4.1** 官方客户端，42,629,497 字节，SHA-1 `c51ee711a01fe08367403248f57ab6be85b372ac`。

> 这是版本 1.0.0 发布前的验证记录，不是第三方认证。自包含的 `tests/smoke.mjs`（`npm test`）覆盖可离线复现的路径；本文件另外记录在作者机器上使用真实 DSH、真实客户端 jar 和真实参考投影做过的验证。临时工作区路径已脱敏，测试 jar 和参考投影不随仓库分发。

## 0. 自包含 smoke tests（`tests/smoke.mjs`）

在作者机器上分别用 DSH Electron Node v24.22.3 与独立 Node v26.14.0 执行 `node tests/smoke.mjs` 通过；`npm.cmd test` 也通过（DSH 自带 Python 3.12.14）。测试注册真实入口后得到 7 个工具、1 个 runtime 技能和 1 个提示词段；用真实 `litematic_codec`/`BuildPlan` 生成合成投影 v1/v2，并覆盖以下路径：

- `mc_analyze`（125 非空气方块、6×6×5、1 个熔炉方块实体）；
- `mc_validate` 在 `verifyResources=false` 下的结构校验和报告落盘；
- `mc_study` 样式卡（作者/哈希、主方块、无坐标图）；
- `mc_learn_library` 首次学习、未变跳过、同路径内容替换后的新版本/旧版本保留、第三次跳过；
- `mc_research_plan` 的 search / local_only / blocked 分支、记录写入及普通文档不覆盖；
- `mc_scaffold` 建项目、插件名/版本写入 `.mcdesign.json`、生成自包含工具、构建占位 1×1、自包含校验器通过、非空目录拒绝、bridge 领域拒绝；
- 缺失文件、无客户端 jar 渲染、越界库目录等失败路径。

该测试不下载/分发 Mojang 资产，因此不覆盖渲染成功和官方资源命中；这两项由下面的真实资产验证补充。GitHub Actions CI 在 Ubuntu 和 Windows 上运行同一测试，结果以仓库 Actions 页面为准。

## 1. 已通过插件管理器真实安装并在线调用

以最终的公开包名 `dsh-minecraft-building-design` 在作者机器上实际执行：

```text
plugin_manager action=install_bundle
target=<发布前本地仓库的绝对路径>
→ application: applied, enabled: true, changed: true,
  bundle: dsh-minecraft-building-design, version: 1.0.0,
  warnings: [], packageResult.exitCode: 0
```

最终 profile 的依赖与激活列表均显示新包名；工具、技能与提示词段也在同一会话重新出现：

```text
source: link:<本地仓库的绝对路径>
enabled: true, installed: true, removable: true
rowId: minecraft-building-design, moduleName: dsh-minecraft-building-design
```

安装/重装后，当前会话的工具 schema 已实际出现 7 个工具，系统技能目录出现 `minecraft-building-design`，并且系统提示中出现了插件注册的策略段。随后**直接用最终安装的 7 个工具**（不是 mock）调用了各自的可用路径：

| 实时工具调用 | 结果 |
|---|---|
| `mc_analyze` | 成功；一份两层建筑投影 20×17×16、1384 非空气、27 种方块、45 个非空气状态、1 个方块实体 |
| `mc_validate`（带 jar） | 成功；0 错误、0 警告；读取 1313 个官方 blockstate 文件 |
| `mc_validate`（不带 jar） | 成功；0 错误、1 条“官方资源核对未执行”警告，摘要明确只做结构校验 |
| `mc_validate`（`verifyResources=false`） | 成功；0 错误、1 条“未请求资源核对”警告；报告目录独立 |
| `mc_validate`（一份含彩色收纳方块的参考投影，带 jar） | 成功；0 错误、0 警告；10 条 TileEntity、1 条 Entity；共享型 `minecraft:shulker_box` 与 `pink_shulker_box` 的匹配通过 |
| `mc_render` | 成功生成 800×700 exterior.png，实际读取图片检查；台座标记为预览专用 |
| `mc_render`（`views=["custom"]`、az=120、el=25） | 成功生成 600×500 custom.png，实际读取图片检查；确认自定义视角参数生效 |
| `mc_render`（未给 jar 且配置为空） | 结构化失败 `client_jar_required`，明确提示如何提供 jar，不崩溃 |
| `mc_study`（不渲染） | 成功生成样式卡 JSON/MD；主方块 cherry_planks 446（32.2%）等 |
| `mc_learn_library` | 成功扫描作者本地样本目录下 6 个 `.litematic`，新增 6、更新 0、失败 0；写 index/CATALOG/样式卡 |
| `mc_research_plan`（allowed/partial/strong） | 成功返回 `decision=search`、3 条查询、规则与决策记录路径；networkUsed=false |
| `mc_scaffold`（building/prompt） | 成功创建临时测试工作区的 `scaffold` 项目；随后独立运行 `build.py`、校验、预览均成功 |

> 工具服务在安装后被即时组合，无需重启；已对真实调用结果（而非只有安装返回）做了确认。

另外，实际调用 `skill(name="minecraft-building-design")` 成功加载了技能正文，返回的资源基目录为发布前的插件根目录；技能中的相对文档路径可按该目录解析。

发布前审计还发现并修正了 `cordis.patch.yml` 中残留的旧内部包名（否则新用户从 Git 安装会无法解析）。修正后再次从干净的安装状态移除并以 `dsh-minecraft-building-design` 重装：`application=applied`，工具 schema、技能和策略段重新出现，`mc_analyze` 等真实调用继续成功。自包含 smoke test 也断言了 patch 中的包名与 `package.json` 一致。

## 2. 模拟上下文 + 真 Python 的回归测试

除了上面的实时工具调用，开发期还在一个 mock Cordis `ctx` 中导入真实 `index.js`、注册真实工具定义，并调用其 `execute`。这样可以注入边界情况和故意错误的参数，同时仍走真实 Python、文件系统和渲染器。mock 没有替代实际安装测试。

### 2.1 现有 6 个投影

对作者本地样本目录下全部 6 个 `.litematic` 逐个做结构校验与官方 jar 资源核对（均于修复共享 TileEntity 类型映射后重跑）：

- 6 个文件全部通过，错误/警告均为 0；
- 其中一份含 10 条 TileEntity、1 条 Entity、85 个非空气状态和彩色潜影盒；其余 5 份不依赖 Entity，其中一份含 1 个熔炉 TileEntity。

为避免把作者或他人的具体作品信息带进公开仓库，样本名称和本地路径不在此列出；它们也不随仓库分发。

注意：这是用**同一个** 26.4.1 客户端 jar 做的，因此“通过”仅说明这些状态在该版本资源中命中，不是跨版本兼容证明。

### 2.2 结构/解析边界

- 合成一个双区域文件（将一个投影的区域复制为第二个 `Position=(20,0,0)` 区域，并更新 Metadata 汇总）：`mc_analyze` 读到 `region_count=2`、`non_air=2768`、占用包络 40×17×16；`mc_validate` 0 错误/0 警告。多区域转换逻辑通过。
- 样例覆盖了 gzip/NBT、palette 含 air 与非空气状态、LSB-first 位流、TileEntities、Entities、Metadata 计数。
- 缺失文件：`mc_analyze` 返回 `file_not_found`（摘要清楚），不产生构建/渲染垃圾。
- `mc_validate` 支持 `verifyResources=false` 的纯结构路径（mock 与真实均验证了不带 jar 的行为）。

### 2.3 自动学习与版本历史

- 初次扫描本地 6 个文件：learned=6、updated=0、failed=0；再次扫描：learned=0、updated=0、unchanged=6。
- 受控版本测试：复制样本 A 到临时库路径并学习（learned=1），随后替换为样本 B 的内容再学习：
  - 得到 updated=1、entries 当前 SHA 等于新文件 SHA；`versions` 从 1 变 2；该路径 `history` 长度 1，旧样式卡文件仍存在；
  - 第三次扫描：unchanged=1、updated=0。
- 结论：同路径改版保留旧版本；未变内容跳过；源投影未被修改（测试仅在复制的临时文件上做替换）。

### 2.4 渲染

- 示例建筑（800×700 与 1600×1300）实际生成并打开查看，能辨认屋顶、外楼梯/阳台、烟囱、花圃与预览台座；1600×1300 图用作 `docs/preview.png`。
- 一份含实体/彩色收纳方块的参考投影（800×700）实际渲染，报告 3 种跳过状态：`chest[facing=north,type=left/right]`（各 2 块）与 `pink_shulker_box[facing=up]`（1 块）；原因是专用方块实体模型没有几何。图像仍生成，报告明确列出；没有把跳过说成不存在。
- 用 `views=["exterior","aerial"]` 与 `custom`（实时工具）验证了多视角/自定义参数路径。人工查看覆盖了 exterior、front（mock 回归）和 custom（实时）；未逐一人工审美评审所有预设角度。

### 2.5 脚手架

- mock 创建的建筑项目（测试小屋）与实时创建的项目（Live Test Cottage）都成功；模板生成的 `build.py` 初始只有 1 个占位方块。
- 构建结果：`EnclosingSize = 1 × 1 × 1`、`non-air = 1`、`palette = 2 states (air + stone_bricks)`、`bits = 2`、`longs = 1`；独立校验通过（0 错误/0 警告）；独立渲染成功。证明脚手架的 `tools/` 自包含副本和 build 模板可运行。
- 已有内容的目标目录：拒绝且不写文件（返回 `target_not_empty`）；空目录可安全使用。
- `domain=tunnel`、`domain=bridge`：返回 `domain_not_supported`，未创建任何文件；错误摘要包含领域规则尚未支持的说明。
- 模板占位符在生成后均由实际值替换（检查 brief/README/DESIGN/build.py 的 `__TOKEN__` 集合；Python 自带 `__name__`/`__future__` 不是模板 token）。

### 2.6 联网决策分支

`mc_research_plan` 的真实/模拟调用覆盖：

| 输入 | 实际 decision |
|---|---|
| allowed + none + some | search |
| allowed + partial + strong | search |
| allowed + none + none | local_only |
| allowed + sufficient + strong | local_only |
| forbidden + partial + strong | blocked（client_forbidden_web） |
| forbidden + sufficient + strong | local_only |
| unclear + needsCurrentInfo | blocked（web_permission_unclear） |

本插件没有在这些测试中执行实际网络搜索；这里只验证决策、查询生成和规则/记录写入。联网检索仍由 DSH 内置 `web_search`/`web_fetch` 按客户许可执行。

### 2.7 失败路径与安全边界

- 输出目录指向 `C:\Windows\Temp\...`：`mc_render` 返回 `output_outside_workspace`，没有写入。
- `libraryDirs=["C:\\Windows"]`：`mc_learn_library` 拒绝并说明只能在会话工作区或已配置库目录。
- 没有 Python/客户端 jar 的失败：项目运行 Python 在 PATH 上没有 `python`（Windows 商店占位）时，工具通过 DSH 自带 Python 自动发现；缺少 jar 给出 `client_jar_required`，不是未处理异常。
- Node `child_process` 管道在测试沙箱里报 `EPERM`：代码自动回退为文件描述符捕获并成功运行全部 Python 工具；测试后确认 PIPE_FAIL 与 FILE_SPAWN_RESULT 的两条路径。真实 DSH Host 中常规工具调用也成功。
- 研究记录目标是已有普通用户文档：`mc_research_plan` 拒绝覆盖并保持原文件不变；只有带 `<!-- mcdesign:research-plan -->` 标记的文件才允许重写（本测试用未标记文件）。
- 输出/证据中未发现工具返回 `undefined` 字段；mock harness 对工具 canonical 值做了递归检查，未发现不合格值。
- 研究决策 `blocked` 不阻止本地/提示词设计，摘要明确这一点。

## 3. 图标、详情文档与资源约束

- `icon.svg` 是原创的“左半实体小屋 + 右半蓝图投影”图标：36×36/viewBox 0 0 36 36、透明背景、单主体、无 `<text>`/`<style>`/`<script>`、自包含，2,202 字节（限制 256 KiB）。
- 用 Edge headless 在浅色与深色背景渲染 216/72/36/24 px（副本见 `docs/icon-preview.png`）。**实际查看**了 72px 卡片尺度与 36px 行尺度：粉色屋顶/奶白墙与蓝色蓝图半边可辨，深色背景也能读取。未在真实 Plugins 页面中截图比对相邻插件。
- `docs/DETAIL.md`（英文）与 `docs/DETAIL.zh.md`（中文）都只包含一张图 `preview.png`，符合插件详情文档规则；`locale/zh.json` 的 `meta.detail=docs/DETAIL.zh.md`、`locale/en.json` 的 `meta.detail=docs/DETAIL.md`。`meta.description` 写明了能力、启用/触发、配置/数据/联网/关闭效果与限制。
- `docs/preview.png` 是由本插件通用渲染 CLI 从真实投影生成的 1600×1300 图，实际打开查看了内容；不是游戏截图。
- JSON（package、locale）、icon XML、Python 语法、JS 模块导入（mock harness 导入了真实入口和全部 lib）均检查成功。

## 4. 没做的 / 不能声称的

1. **没有在图形 Minecraft 客户端中加载、放置或试玩**这些投影；没有做物品栏、熔炉烧炼、实体行为或红石函数测试。校验通过不等于游戏内实测。
2. **没有运行 Java 注册表探针**。官方资源核对只读客户端 jar 的 blockstate JSON；对于资源未建模的属性（如部分 waterlogged、distance、persistent 等）只能标注 unchecked，不能证明全部真实状态组合。
3. **预览不是完整渲染**：实体、流体、箱子/潜影盒等专用方块实体渲染、部分特殊模型/渲染层会跳过；没有与原版截图逐像素比对。没有逐一检查所有视角、所有示例投影的截图。
4. **没有实际发起联网搜索**来验证检索质量/来源；只验证了决策与规则。DSH 搜索取决于会话 provider 与权限。
5. **没有跨 Minecraft/DSH 版本的兼容测试**。只测了 DSH 0.4.0-rc.1、Litematica v7 写入常量/26.4.1 数据版本和给定 jar 下的输入；其他版本需要重新验证资源/状态/格式。
6. **没有测试远程执行主机**。工具明确拒绝，属于设计边界。
7. **没有在真实 Plugins 页面逐项截图确认标题/描述排版和图标相邻显示**；安装后的 bundle 已列出为 enabled/installed，工具与技能已经 live，但视觉 UI 细节仍留给人工打开 Plugins 检查。
8. **没有大规模性能/压力测试**：解码器每区域 25,000,000 格位、渲染默认 300,000 方块的安全上限只由代码检查；未用大文件实测峰值内存/时间。
9. **多区域测试是合成复制同一内容**，不覆盖复杂负坐标/重叠/冲突方块实体的真实外部文件；区域重叠/非紧密等情况只有代码路径和单磁盘样本，未全部做端到端验证。
10. **没有把非建筑领域作为功能交付**：tunnel/bridge/large_structure 只验证了“拒绝”和通用投影工具可用，不代表具备领域设计/校验能力。

## 5. 复现要点

```powershell
# 语法/模块（使用 DSH 自带 Electron 的 Node 模式，或在有 node 的机器上用 node）
$env:ELECTRON_RUN_AS_NODE='1'
& $env:DSH_NODE_EXECUTABLE --check 'index.js'
& $env:DSH_NODE_EXECUTABLE --check 'lib\tools.js'

# 独立解析/校验（Python 3.9+，标准库即可）
python scripts\analyze_litematic.py 'D:\path\house.litematic'
python scripts\validate_litematic.py 'D:\path\house.litematic' --client-jar 'C:\path\client.jar' --out-dir checks

# 独立预览（需 numpy/Pillow 与客户端 jar）
python scripts\render_litematic.py 'D:\path\house.litematic' --client-jar 'C:\path\client.jar' --out-dir previews --views exterior aerial
```

正式使用时优先通过 DSH 的 `mc_*` 工具或项目内 `tools/` 副本调用；以上 CLI 只是同一脚本的直接调用方式。安装/实时状态以 `plugin_manager` 和真实工具/技能可用性为准。
