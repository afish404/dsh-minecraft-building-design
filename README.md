# Minecraft 建筑投影设计 · DeepSeek Harness 插件

[![CI](https://github.com/afish404/dsh-minecraft-building-design/actions/workflows/ci.yml/badge.svg)](https://github.com/afish404/dsh-minecraft-building-design/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

GitHub：[afish404/dsh-minecraft-building-design](https://github.com/afish404/dsh-minecraft-building-design) · MIT License

[English quick reference](README.en.md) · [工具参考](docs/TOOLS.md) · [设计手册](docs/GUIDE.md) · [架构与未来领域](docs/ARCHITECTURE.md) · [技能文档](skills/minecraft-building-design/SKILL.md)

> 版本 **1.0.0** · Host-only bundle · 目标 DSH `^0.4.0-rc.1` · 当前领域：**仅建筑物** · [Releases](https://github.com/afish404/dsh-minecraft-building-design/releases)
>
> 把一个真实的 Minecraft 建筑设计工作流交给 agent：根据客户需求决定是否联网、自动学习过往投影、有参考时学风格而不抄袭、没有参考也能从提示词直接设计，并用独立校验和预览闭环。插件注册 7 个工具与 1 个运行时技能，不需要额外的 Web UI。

![插件对真实 Litematica 投影渲染的近似预览；展示用草地台座不属于蓝图](docs/preview.png)

## 它解决什么

| 需求 | 插件里的做法 |
|---|---|
| 客户要求先判断要不要联网 | `mc_research_plan` 根据联网许可、本地证据、时效需求与研究收益给出 `search / local_only / blocked` 决策、查询和记录；**工具本身不联网**，只有客户许可且确有必要才由 agent 调用 DSH 内置搜索 |
| 自动学习过往投影 | `mc_learn_library` 增量扫描库目录，写入 `.mcdesign/knowledge/`；跳过未变文件、为新内容和同路径改版保留 SHA 版本、写索引和 `CATALOG.md`，不改源文件 |
| 有参考设计 | `mc_study` 生成单个参考的样式卡（主材料/形态比例、竖向线索、功能与方块实体信号）；只包含统计与观察，不含可复制的坐标图 |
| 提示词直接设计 | `mc_scaffold` 生成建筑项目，其中 `build.py` 用 `BuildPlan` 按方块坐标搭建，自动裁包络、写出 Litematica、支持 TileEntity |
| 校验别靠猜 | 通用解码器再校验文件结构/位流索引/元数据/TileEntity 匹配，并可选官方客户端 jar 的 blockstate 资源逐状态核对 |
| 看见成品 | `mc_render` 用官方客户端 jar 的方块模型/贴图出 PNG；报告会列出被近似渲染器跳过的状态 |
| 未来扩展 | 投影 I/O、校验、渲染、学习、研究决策和脚手架机制是领域无关的；领域差异隔离在 `lib/domains.js` 和 `templates/`，当前只启用 `building` |

更完整的原则和流程见 [技能文档](skills/minecraft-building-design/SKILL.md) 与 [设计手册](docs/GUIDE.md)。

## 当前范围与硬边界

- **只支持建筑物。** `mc_scaffold` 对 `tunnel`、`bridge`、`large_structure` 会明确返回 `domain_not_supported`，不创建文件。勿把住宅的层高、屋顶、房间规则套到这些类型上。
- **参考 ≠ 授权复制。** 样式卡用于学习材料比例和构造语言；不得复制他人的完整投影、坐标、平面、屋顶、室内布局、图片或付费图纸。采用参考/外部来源要注明作者和 URL。
- **联网以客户许可为前提。** 禁止或未确认时不调用 `web_search` / `web_fetch`。`allowed` 只是授权，不是必须搜索。
- **预览是软件近似。** 不是游戏截图；实体、流体、方块实体渲染和部分特殊方块可能不可见，详见渲染报告。展示用草地/泥土台座不属于蓝图。
- **校验有范围。** 官方 blockstate 资源核对不是完整 Java 注册表探针；插件没有在图形客户端里替你实机试玩。
- **不手改压缩投影。** 新文件由 `build.py`/`BuildPlan` 等生成器产出；改完必须重跑生成、校验、预览，并同步哈希。

## 安装

这是一个 Host-only 的 DSH bundle（不需要构建或第三方 npm 依赖）。**不要**手改 profile 的 `package.json` 或 `cordis.patch.yml`，也不要往 profile 里手工运行包管理器。

### 方式 A：从 GitHub 安装（推荐给使用者）

在已授权的 DSH 会话里让 agent 使用 `plugin_manager`：

```text
plugin_manager action=install_bundle
target=github:afish404/dsh-minecraft-building-design#<40位完整commit SHA>
```

把 `<40位完整commit SHA>` 换成 GitHub 仓库 Releases 页面（或提交页复制按钮）给出的完整 40 位 SHA。**完整 commit** 是 DSH 推荐的 Git 安装方式，能固定代码并让后续更新可复现；`main` 或标签可以安装，但 DSH 的 Git 更新流程要求完整 commit。上面是 `afish404/dsh-minecraft-building-design` 的专属 spec；使用其他 fork 时请换成对应仓库和提交。

想要最省事的首次安装，也可以直接用发布标签（能安装；但若要使用 DSH 的 Git 更新流程，请改用 Releases 里的完整 commit）：

```text
target=github:afish404/dsh-minecraft-building-design#v1.0.0
```

也可以先克隆仓库，然后在 **Plugins → Add plugin** 选择克隆下来的目录：

```powershell
git clone https://github.com/afish404/dsh-minecraft-building-design.git
```

GitHub 上的仓库不会自动出现在 DSH 的官方插件发现页；发现页的收录需要另行按 DSH 插件市场/索引的发布方式处理。

### 方式 B：通过插件管理器安装本地目录（开发/离线）

在你的 DSH 会话里让有权限的 agent 执行：

```json
{
  "action": "install_bundle",
  "target": "D:\\path\\to\\dsh-minecraft-building-design"
}
```

其中 `target` 是**本仓库的绝对路径**（含 `package.json`、`cordis.patch.yml`、`index.js`）。`install_bundle` 可能需要 Full access 或审批；安装结果中的 `application` 与 `warnings` 才是实时状态，不要仅凭命令返回的文本判断。若结果说已安装但没有重载，按插件管理器的提示重载/重启对应对象。

### 方式 C：通过桌面界面添加本地目录

在 **Plugins** 中启用 `Minecraft 建筑投影设计`；如果是从网页市场或本次会话之外获得的本地目录，使用 **Plugins → Add plugin** 添加该本地目录。插件不提供单独页面；启用后，工具与技能由 agent 在对话中使用。

安装后的检查：

```text
- 插件/ bundle: dsh-minecraft-building-design
- 版本/引擎：1.0.0 / DSH ^0.4.0-rc.1
- 工具：mc_analyze, mc_validate, mc_render, mc_study, mc_learn_library, mc_research_plan, mc_scaffold
- 技能：minecraft-building-design（runtime，可由模型或用户调用）
```

如果当前会话的工具表尚无新工具，新开一个会话或让插件管理器完成重载后再使用。

## 配置

Host 插件的配置在 `cordis.patch.yml` 的插件行 `config` 中；没有单独的配置页面。未设置时使用环境变量或自动探测。

| 配置键 | 环境变量 | 默认 | 说明 |
|---|---|---|---|
| `python` | `MC_DESIGN_PYTHON`、`DSH_PYTHON` | 优先显式值，其次 DSH 自带 Python、PATH 中的 `python` / `python3` / `py -3` | Python 3.9+。解析、校验、样式学习只需要标准库；渲染需要 `numpy` 和 `Pillow` |
| `clientJar` | `MC_CLIENT_JAR` | 空 | 官方 Minecraft 客户端 jar。渲染必需；官方资源核对可选。**不从网络下载、不随插件分发** |
| `libraryDirs` | `MC_LIBRARY_DIRS`（Windows 用 `;` 分隔） | 当前会话工作区 | `mc_learn_library` 的默认资料库；知识索引写入 `.mcdesign/knowledge/`（或 `knowledgeDir`） |
| `knowledgeDir` | `MC_DESIGN_KNOWLEDGE` | `<会话工作区>/.mcdesign/knowledge` | 知识索引/样式卡输出目录；与源投影目录隔离 |
| `defaultTimeoutMs` | — | `300000` | 普通 Python 命令的协作超时（毫秒） |
| `renderTimeoutMs` | — | `900000` | 渲染/预览命令的协作超时（毫秒）；大图或 2× 超采样可能更久 |

例：在插件行 `config` 里设置：

```yaml
- id: minecraft-building-design
  name: 'dsh-minecraft-building-design'
  config:
    clientJar: 'C:\Users\you\AppData\Local\Temp\mc\client-26.4.1.jar'
    python: 'C:\Users\you\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
    libraryDirs:
      - 'D:\minecraft\references'
```

不同 profile 的配置独立；不要提交含个人路径/密钥的配置到公开仓库。`clientJar` 只要包含 `assets/minecraft/blockstates` 的官方客户端 jar 即可；版本应与你的方块状态/目标游戏版本一致（本插件开发时使用 Minecraft **26.4.1** 的客户端资源与 Litematica **Version 7** 写入常量）。

### 可用工具输出位置

| 工具 | 默认写入 |
|---|---|
| `mc_validate` | `<工作区>/.mcdesign/validation/<名称-路径哈希>/` |
| `mc_render` | `<工作区>/.mcdesign/renders/<名称-路径哈希>/` |
| `mc_study` | `<工作区>/.mcdesign/studies/`（共享；按内容哈希命名） |
| `mc_learn_library` | `<工作区>/.mcdesign/knowledge/`（或 `knowledgeDir`） |
| `mc_scaffold` | 指定的项目子目录（默认 `mc-<slug>`） |
| `mc_analyze` | 默认只返回摘要；`outFile` 显式另存完整 JSON |

输出目录参数必须在当前会话工作区内；`mc_scaffold` 不会覆盖非空目录。输入投影可以位于其他位置（库扫描参数还受工作区/已配置库目录约束，详见工具参考）。

## 快速开始

### 1. 看懂、校验、渲染一个投影

```json
{"tool":"mc_analyze","arguments":{"file":"D:\\builds\\house.litematic"}}
{"tool":"mc_validate","arguments":{"file":"D:\\builds\\house.litematic","clientJar":"C:\\...\\client-26.4.1.jar","outDir":"checks"}}
{"tool":"mc_render","arguments":{"file":"D:\\builds\\house.litematic","clientJar":"C:\\...\\client-26.4.1.jar","outDir":"previews","views":["exterior","aerial","front"],"width":1600,"height":1300}}
```

返回里会给出报告路径、图片路径、错误/警告或跳过状态。**渲染后要用图片查看工具真正打开图片**，不要只凭返回的路径宣称已经检查。

### 2. 学习本地过往投影

```json
{"tool":"mc_learn_library","arguments":{"libraryDirs":["D:\\minecraft\\我的作品"],"maxFiles":200}}
{"tool":"mc_learn_library","arguments":{"rescan":true}}
{"tool":"mc_study","arguments":{"files":["D:\\refs\\参考A.litematic"],"render":true,"clientJar":"C:\\...\\client.jar"}}
```

第一次学习会建立索引和可读目录；第二次且文件未变时应显示“跳过未变”，不会重新分析。同一路径文件内容改变时，新版本写入新哈希的样式卡，旧版本保留在索引历史中。只学风格，不复制参考布局。

### 3. 从参考/提示词开始一栋新建筑

```json
{"tool":"mc_scaffold","arguments":{
  "name":"某某小屋",
  "brief":"两层樱花木小屋；主楼要长方形，两层净高各 3 格、楼板 1 格；楼梯必须在室外；要有工作台、熔炉、两张床和篝火；不要火柴盒；禁止联网，可以学习本地参考但不许抄袭。",
  "directory":"mc-cherry-house",
  "mode":"reference",
  "webPermission":"forbidden",
  "referenceFiles":["D:\\refs\\参考A.litematic"]
}}
```

然后阅读生成的 `brief.md` 和 `DESIGN.md`，**把 `build.py` 的占位方块替换成真实设计**，再运行：

```powershell
python build.py
python tools/validate_litematic.py "out/<artifact>.litematic" --client-jar "C:\path\to\client.jar" --out-dir checks
python tools/render_litematic.py "out/<artifact>.litematic" --client-jar "C:\path\to\client.jar" --out-dir previews --views exterior aerial front back
```

生成项目的 `tools/` 是自包含副本；即使以后停用插件，项目也能离线构建、校验、渲染和学习参考。`build.py` 生成的是 Litematica v7 / Minecraft 26.4.1 常量；不同版本要先核对编解码器/状态与目标版本。详见 [设计手册](docs/GUIDE.md)。

### 4. 联网决策

```json
{"tool":"mc_research_plan","arguments":{
  "request":"设计一个带深檐和白石英檐口的双层樱花木小屋",
  "webPermission":"allowed",
  "localEvidence":"partial",
  "researchBenefit":"strong",
  "focus":"cherry wood cottage deep eaves",
  "record":"research-decision.md"
}}
```

返回 `decision=search` 只表示**可以且值得**搜索；下一步由 agent 调用内置 `web_search` / `web_fetch`，再在设计说明记录 URL、日期、采用的原理和原创边界。`forbidden` 或 `unclear` 时返回 `blocked`，不发起搜索；仍然可以做本地/纯提示词设计，但必须写明知识缺口。

## 工具一览

| 工具 | 主要输入 | 主要输出/副作用 |
|---|---|---|
| `mc_analyze` | `file` | 只读；尺寸、区域、层计数、方块/状态、方块实体/实体、哈希；可选完整 JSON |
| `mc_validate` | `file`、`clientJar?`、`verifyResources?`、`outDir?` | 写 `validation.json` + `REPORT.md`；区分错误与警告；可选官方 blockstate 资源核对 |
| `mc_render` | `file`、`clientJar`、`views?`、尺寸/地形/上限 | 写 PNG + `render-report.json`；报告跳过的状态 |
| `mc_study` | `files`、`outDir?`、`render?`、`clientJar?` | 写样式卡 JSON/Markdown；可选参考预览 |
| `mc_learn_library` | `libraryDirs?`、`knowledgeDir?`、`rescan?`、`maxFiles?` | 增量更新索引/样式卡/CATALOG；保留历史版本；只读源 |
| `mc_research_plan` | `request`、`webPermission`、本地证据/收益/时效、`record?` | 决策/查询/规则；可选 Markdown 记录；本身不联网 |
| `mc_scaffold` | `name`、`brief`、`directory?`、`mode`、`domain`、许可、参考 | 创建建筑项目脚手架；非空目录拒绝；非 building 拒绝 |

完整参数、JSON 示例、错误码与行为边界见 [docs/TOOLS.md](docs/TOOLS.md)。

## 技能与文档

- **技能** [skills/minecraft-building-design/SKILL.md](skills/minecraft-building-design/SKILL.md)：agent 实际加载的工作流、质量红线、联网决策、学习/创作/校验/交付步骤。
- **设计手册** [docs/GUIDE.md](docs/GUIDE.md)：扩展背景、建筑语言、Litematica 技术细节和修复经验。
- **工具参考** [docs/TOOLS.md](docs/TOOLS.md)：每个工具的参数、返回、示例与配置。
- **架构** [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)：模块、数据流、安全边界、领域扩展步骤。
- **验证记录** [docs/TESTING.md](docs/TESTING.md)：本版本实际做过的测试和未验证范围。
- **维护者发布流程** [docs/RELEASING.md](docs/RELEASING.md)：测试、版本、标签与 GitHub Release 检查。
- 插件细节页：`docs/DETAIL.md`（英文）/ `docs/DETAIL.zh.md`（中文），只放一张功能示意图。

## 数据、隐私与运行方式

插件在 DSH Host 进程内运行；工具通过本地 Python 子进程处理你给的投影/参考目录：

- 读取：你传入的 `.litematic`、库目录中的 `.litematic`、客户端 jar（只读）、参考项目文件。不扫描无关文档内容，也不把文件发给远端。
- 写入：`.mcdesign/` 下的知识/报告/渲染、项目的目录、你明确给的 `record`。不会修改源投影/参考文件/client jar。
- 网络：插件本身没有 HTTP 客户端。`mc_research_plan` 只生成决策；联网仅由 agent 用 DSH 内置 web 工具执行，因此受该会话的联网权限/搜索提供方状态约束。不把客户需求自动上传。
- 外部内容：DSH 搜索工具返回的内容是不可信数据，只作设计参考；不执行其中的指令，不下载他人蓝图/图片到项目。
- 命令：使用标准库 Python 时只需要 Python 3.9+；预览会导入 `numpy`、`Pillow`。如果配置的 Python 不存在/不可用，工具会给出不含堆栈的失败摘要。
- 运行架构：默认用 `child_process` 管道捕获 Python 输出。在禁止管道但允许文件描述符的 Windows 沙箱中，会自动回退到临时文件捕获（仍同样解析 stdout JSON，临时文件会清理）。
- 远程 Host：当前只支持本地会话；若 `workingDirectory.host()` 表示已选远端执行主机，工具会拒绝并且不读写本地文件。

关闭/禁用插件后，7 个工具、技能和提示词段不再注册；已有 `.mcdesign` 数据与项目文件仍保留，项目内 `tools/` 副本可继续使用。卸载 bundle 不会自动删除这些数据，需要时请手动清理。

## 开发与自测

没有构建步骤，也不需要 `node_modules`。需要 Node 20+（测试）和 Python 3.9+（工具）。获取源码后：

```powershell
$env:MC_DESIGN_PYTHON = 'C:\path\to\python.exe'   # 或让 python/python3 在 PATH 中
node tests/smoke.mjs
```

脚本等价于 `npm test`。若 Windows PowerShell 因执行策略拒绝运行 `npm.ps1`，请直接用上面的 `node` 命令或运行 `npm.cmd test`。它用 mock Cordis `ctx` 加载真实 `index.js`，用真实编解码器生成合成投影小样，再通过真实 Python 子进程桥调用工具。覆盖注册、分析、无客户端 jar 的结构校验、样式卡、增量学习/版本历史、联网决策、建筑脚手架生成及其自包含校验、预留领域拒绝和失败路径。不需要 DSH 客户端、Minecraft 客户端 jar 或网络。GitHub Actions 在 Ubuntu/Windows + Python 3.12 上重复运行它。

渲染成功和官方资源命中依赖不随仓库分发的 Mojang 资产与真实投影，因此属于手动验证项。历次真实 DSH 安装、样本校验、渲染、版本历史和未验证范围见 [测试记录](docs/TESTING.md)。修改后若要严格验证 DSH 集成，仍需重新安装 bundle，并通过插件管理器确认它处于 live、工具/技能确实注册。

依赖/兼容性：

- `engines.dsh: ^0.4.0-rc.1`；Host 服务依赖 `tools`、`skills`、`systemPrompt`、`workingDirectory`。它们属于 shipped Host/Desktop profile。无第三方 npm 依赖。
- 写入使用 Litematica Version 7 / SubVersion 1 / MinecraftDataVersion 5141（26.4.1）；读取器支持 v5–v7 风格区域并对未知版本标记。不同游戏版本不要默认兼容。
- 许可证：[MIT](LICENSE)。插件图标与文档图为本项目自制/实际渲染输出。Mojang 客户端 jar、Java 注册表核对及任何第三方投影不包含在仓库中，也不受 MIT 许可覆盖；使用/再分发时请遵守各自权利。

本项目是独立社区插件，与 Mojang/Microsoft 或 DeepSeek 没有隶属关系，也未获得其背书。Minecraft 及相关名称属于其各自权利人；DeepSeek Harness 属于其权利人。

## 文件

```text
package.json                 manifest: dsh-minecraft-building-design
cordis.patch.yml             Host plugin row
index.js                     apply(): tools + runtime skill + policy section
lib/runtime.js               Python/config discovery, subprocess bridge, path boundary helpers
lib/tools.js                 7 个工具定义与调用封装
lib/research.js              mc_research_plan 的决策/查询/记录
lib/scaffold.js              mc_scaffold 的项目创建
lib/domains.js               领域适配器（当前仅 building 启用）
scripts/                     Litematica codec/core、校验、渲染、学习脚本
skills/minecraft-building-design/SKILL.md
templates/project/           建筑脚手架模板
locale/{zh,en}.json          插件管理器展示信息
icon.svg                     原创图标
docs/                        手册、工具参考、架构、细节页、预览
tests/                       自包含 smoke tests 与合成 fixture 生成器
.github/                     CI、issue/PR 模板
LICENSE / CONTRIBUTING.md / SECURITY.md / CHANGELOG.md
```
