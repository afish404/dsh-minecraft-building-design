# 架构与领域扩展

## 1. 包结构

```text
dsh-minecraft-building-design (public, MIT-licensed, Host-only bundle)
├─ package.json              DSH bundle 声明、engines、exports、files
├─ cordis.patch.yml          插入 id=minecraft-building-design 的 Host 行与默认 config
├─ index.js                  apply(): 注册 tools + runtime skill + systemPrompt 段
├─ lib/
│  ├─ runtime.js             Python 发现/调用、EPERM 回退、路径/输出边界、工作目录
│  ├─ tools.js               7 个 ToolDefinition；JSON 参数、摘要渲染、错误包装
│  ├─ research.js            联网决策纯逻辑 + Markdown 记录
│  ├─ scaffold.js            脚手架目录、模板替换、自包含 tools 复制
│  ├─ domains.js             领域适配器表（building 启用，其余显式未支持）
│  └─ ...
├─ scripts/                  领域无关的投影处理 Python
│  ├─ litematic_codec.py     NBT / Litematica v7 编解码与位流
│  ├─ litematic_core.py      通用多区域解码、汇总、BuildPlan
│  ├─ analyze_litematic.py   mc_analyze 的 CLI
│  ├─ validate_litematic.py  结构/资源校验 CLI
│  ├─ render_engine.py       官方模型/贴图的软件光栅核心
│  ├─ render_litematic.py    通用渲染 CLI
│  ├─ study_litematic.py     样式卡 CLI
│  └─ learn_library.py       增量库/历史索引 CLI
├─ skills/minecraft-building-design/SKILL.md
├─ templates/project/        building 项目脚手架模板
├─ locale/{zh,en}.json       插件管理器标题/描述/详情页声明
├─ docs/                     手册、工具、架构、测试、DETAIL、预览图
├─ tests/                    自包含 smoke tests + 合成 fixture 生成器
├─ .github/                  CI、issue/PR 模板
├─ LICENSE                   MIT
├─ CONTRIBUTING.md / SECURITY.md / CHANGELOG.md
└─ icon.svg                  原创图标
```

没有 npm 运行时依赖；JavaScript 仅用 Node 内置模块（Node 20+）。Python 解析/校验/学习只依赖标准库（Python 3.9+）；预览依赖 `numpy` 和 `Pillow`。

## 2. 运行时数据流

```text
模型调用工具
   │
   ▼
lib/tools.js (参数校验/默认值/输出摘要)
   │   ├─ mc_research_plan → lib/research.js（纯本地，不联网）
   │   ├─ mc_scaffold → lib/scaffold.js + templates/project + scripts 副本
   │   └─ 其余 → lib/runtime.js.runScript(script, args, exec)
   │                         │
   │                         ▼
   │              Python 3.9+ 子进程（会话工作区 cwd）
   │                         │
   │              stdout: 单个 JSON 结果；stderr: 诊断/进度
   │                         ▼
   │              工具把摘要渲染为 text（output.render）
   ▼
模型/用户看到摘要；文件落到 .mcdesign 或项目/报告目录
```

- `index.js` 用 `fileURLToPath(import.meta.url)` 定位包目录；工具/技能读取包内文件，不依赖当前工作目录。
- 注册的 `tools`、`skills`、`systemPrompt` 都是 Cordis effect：插件卸载/禁用时自动移除；项目里的 `tools/` 副本和知识目录保留。
- `ctx.workingDirectory.get(exec.agent.session)` 决定 cwd；远程执行主机（`workingDirectory.host(session)` 非空）会被工具拒绝，避免在本地误操作。
- 工具定义直接使用完整 JSON Schema 参数与 canonical output `{schema, render}`；没有依赖 `@deepseek-ai/*` 的导入，因此无需安装依赖或构建。
- 技能通过 `ctx.skills.register` 注册为 runtime 技能，`resourceBase` 指向插件根；技能文档引用 `docs/*.md`。

### 子进程桥

`lib/runtime.js` 负责：

1. 发现 Python：`config.python` → `MC_DESIGN_PYTHON` → `DSH_PYTHON` → DSH 自带运行时 → PATH `python`/`python3` → Windows `py -3`，并运行版本探针（≥3.9）。
2. 以 `execFile` 捕获 stdout/stderr，注入 `PYTHONIOENCODING=utf-8`、`PYTHONUTF8=1`，默认超时 300s（渲染 900s），输出缓冲上限 64 MiB。
3. 如果 `execFile` 因 Windows 沙箱以 `EPERM` 拒绝管道，则回退为 `spawn` + 真实文件描述符捕获 stdout/stderr，再读文件；临时目录优先系统临时目录、其次 `<cwd>/.mcdesign/.tmp`，用后删除。这使受沙箱限制的 Host 也能跑通。
4. 解析 stdout 的最后一行 JSON；非零退出/超时/取消/缺失脚本转换为 `ToolCommandError`，对外给短摘要，不把整段 traceback 当正常输出。
5. 支持 `exec.signal` 取消并终止子进程（常规管道和文件回退路径都处理）。

每个工具的 Python 调用失败一般被 `guarded()` 转成 `{ok:false, error:{code,message}, summary}`，便于模型按错误修正。

## 3. 路径与安全边界

| 行为 | 边界 |
|---|---|
| 读取输入投影/参考 | 接受工作区外路径（工具不返回原始文件内容，仅统计/图像） |
| 扫描库目录 | 参数目录须在工作区内，或在已配置 `libraryDirs` 下；配置/env 的库目录可位于外部 |
| 知识目录参数 | 须在工作区内或已配置 `knowledgeDir` 下；配置/env 自身可指定外部位置 |
| 输出：verify/render/study/analyze out | 必须在当前会话工作区内；`isInside()` 对最近存在的父级做 realpath，防符号链接逃逸 |
| 脚手架 | 必须在工作区内，不能是工作区根；目标存在且非空则拒绝；构建先在兄弟暂存目录，再原子改名 |
| 研究记录 | 工作区内；已有文件除非包含 `<!-- mcdesign:research-plan -->` 否则拒绝覆盖 |
| 客户端 jar | 只读；不自动下载/分发/写入 |
| 源 `.litematic` | 学习/分析/校验只读；渲染写独立输出目录 |
| 远程 Host | 目前明确拒绝 |
| 网络 | 插件没有 HTTP 客户端。`mc_research_plan` 只计算。DSH 内置搜索是单独工具，受会话权限/provider 控制 |

输入路径放宽、输出收紧，是因为输出会给模型/用户带来持久副作用；读取投影统计并不等于读取任意文本内容。`mc_scaffold` 的参考路径只登记不复制；`mc_learn_library` 默认跳过 `.mcdesign` 及常见构建/隐藏目录。

## 4. 知识索引格式（`mcdesign/library-index-v1`）

```json
{
  "schema": "mcdesign/library-index-v1",
  "generator": "minecraft-building-design",
  "created_at": "…Z",
  "updated_at": "…Z",
  "entries": {
    "<绝对路径>": {
      "path": "…", "library_root": "…", "relative_path": "…",
      "size": 1234, "mtime_ns": 123, "sha256": "…",
      "version_id": "v-<sha16>",
      "profile_json": "…/profiles/v-….json",
      "profile_markdown": "…/profiles/v-….md",
      "name": "…", "author": "…",
      "occupied_size": {"x": 20, "y": 17, "z": 16},
      "non_air_blocks": 1384, "distinct_block_ids": 27,
      "top_blocks": [ … ], "learned_at": "…Z",
      "history": [
        {"sha256": "旧…", "version_id": "v-旧…", "profile_json": "…", "learned_at": "…Z"}
      ]
    }
  },
  "versions": {
    "v-<sha16>": {
      "version_id": "v-<sha16>", "sha256": "…",
      "profile_json": "…", "profile_markdown": "…",
      "first_learned_at": "…Z",
      "sources": [{"path": "…", "learned_at": "…Z"}]
    }
  },
  "last_scan": {"at": "…Z", "libraries": ["…"], "max_files": 200, "truncated": false,
                "considered": 6, "learned": 0, "updated": 0, "unchanged": 6, "failed": 0}
}
```

- 一个路径的当前条目指向最新版本；历史版本留在 `history` 和 `versions`。
- `version_id` 由 SHA-256 前 16 位生成；完整 SHA 在条目/版本中保存。
- 样式卡 JSON 的 `schema` 是 `mcdesign/style-profile-v1`，带来源路径、作者/哈希和用途声明；不保存坐标。
- 同路径内容变化在缓存文件存在时跳过重算；`rescan=true` 强制重读内容；未变或相同哈希不新增版本。
- 读取损坏/非本生成器写的 `index.json` 会在 Python 中拒绝覆盖（报错退出）；`CATALOG.md` 由索引重生成。
- 索引是派生物，不是源投影的备份；删除知识目录会丢失样式卡和历史。需要保留请备份 `.mcdesign/knowledge/`。

## 5. 校验/渲染的具体分层

### 通用层

- `litematic_codec.py` 的 NBT 读写与 `build_litematic_tag`：写出用固定版本常量；不针对某个建筑做硬编码状态/坐标。
- `litematic_core.py`：**读**支持 `Regions` 多区域、任意 `Position`、共享状态映射与宽松 metadata；`BuildPlan` 是领域无关的方块画布/写出 helper（紧裁、TE 平移）。
- `validate_litematic.py`：通用结构校验；建房专用限制（例如固定 22 格包络/必须含熔炉）没有进入通用工具。
- `render_engine.py` / `render_litematic.py`：任意投影的近似模型渲染，不导入任何建筑生成器。
- `study_litematic.py`：统计型样式卡，不含坐标；分类规则不会改变源文件。
- 研究决策只依赖传入结构化判断，不把“建筑”硬编码成必须搜索。

### 领域层（building）

- 技能/设计手册把“避免火柴盒、层高 3+1+3、外部楼梯、屋顶/门窗/室内”等作为建筑指导，但不作为通用校验器的错误条件。
- 脚手架模板 `templates/project/` 是建筑专用：简报、DESIGN、build.py 起点、README 流程。
- `lib/domains.js` 的 building 项列出建筑领域需要的简报字段/指南；其他领域明确 `supported:false`。

## 6. 扩展隧道/桥梁/大型结构

不要直接把 building 指南改名。未来领域扩展建议按以下顺序：

1. **领域模型**：在 `lib/domains.js` 增加/实现适配器字段（supported、模板目录、简报字段、指南文档、可选规则/profile）。当前 `DOMAIN_ADAPTERS` 是静态表；bridge/tunnel/large_structure 已有 `supported:false` 的入口与说明。
2. **简报与规则**：为领域定义必须项、禁用项和验收准则。例如：
   - 隧道：净空/断面、线形/长度、衬砌/支护、通风/照明、洞门/逃生、功能方块；
   - 桥梁：跨径/支点、桥型/结构、桥面/坡度/栏杆、桥台/基础、通航/净空、上下桥交通；
   - 大型结构：总体分区、结构层级、尺度/施工阶段、性能/可通行性、模块化复用限制。
3. **模板**：新增 `templates/<domain>/`，提供相应 brief/DESIGN/build 模板/README；`scaffold.js` 已按 `domain.projectTemplate` 目录读取。为领域生成时再开启 `supported:true` 并更新工具参数/描述/文档。
4. **生成辅助**：`BuildPlan` 已可放任意方块状态和 TileEntity，但领域通常需要自己的参数化生成器（例如桥拱/桥墩阵列、隧道断面扫掠）；把它们做成独立模块/项目模板，不写死进通用 `BuildPlan`。
5. **校验 profile**：通用位流/方块状态校验继续适用；领域需要额外语义检查（例如桥梁支点连续、隧道净空、结构连通）时应作为独立领域检查层，默认不把领域惯例当通用错误。
6. **样式学习**：当前 roles/families 的启发式规则主要面向建筑；非建筑需要新的形态/性能特征提取器。可以复用统计底座，但不能声称建筑样式卡足以描述桥梁/隧道。
7. **技能/文档**：建立对应领域技能或明确 profile，不把建筑流程套给其他领域。工具层通用，但“怎么设计和验收”由领域负责。
8. **测试**：至少覆盖：合法/非法输入、空/单方块/大区域、多区域/负 Position、TE 共享 ID、资源 jar 缺失/错版本、渲染跳过、路径越界、非空目录、未知领域。构建一个领域时也应检查不会给其他领域误生成脚手架。

当前未实现的是一个正式的运行时适配器接口/注册器；`lib/domains.js` + templates 是既定的扩展点，未来需要把领域专用模板/校验逐步移出 building 路径。**在本版本中，非 building 领域不会生成脚手架，这是有意拒绝，不是故障。**

## 7. 兼容性与版本

- 当前 DSH 版本取自运行中 `Runtime.getVersion`：`0.4.0-rc.1`；`engines.dsh` 使用 `^0.4.0-rc.1`（包含预发布范围规则）。
- 写出的 Litematica 常量固定在 Version 7 / SubVersion 1 / MinecraftDataVersion 5141。读取器对 v5–v7 风格布局通用，但状态 ID/资源/语义随 Minecraft 版本变化；跨版本使用先验证。
- 工具 schema 只使用 JSON Schema 基础关键字；没有导出 Config schema。配置在插件行 `config` 和标准环境变量里。若以后要给 GUI 提供可编辑配置，需要先读当前 DSH 的配置规范，再添加合适的 Config 定义，而不是手写 profile 文件。
- 插件包 `exports` 暴露 `.`、`icon`、`locale`、`docs`、`skills`、`templates`、`scripts` 以便插件管理器和桌面读取/查看；运行时脚本通过文件系统路径读取，不依赖包名解析。
- `MIT` 许可，无 npm 依赖、无安装脚本（不需要 build approval）。`files` 字段覆盖运行所需的 JS/Python/技能/文档/模板/语言/图标与测试；仓库根是插件包，可由 DSH 直接按 Git spec 安装。`.github/` 属于源码仓库质量工具，不进入 npm 打包的 `files` 列表。

## 8. 未完成与明确的延后项

- 没有 Web UI/画布/图像节点；Host-only 是本版本的交付目标。
- 没有内置联网客户端；联网由 DSH 的 web 工具执行。
- 没有跨版本方块注册表 Java 探针；资源核对只读官方 blockstate JSON。需要更强验证时，应在本地用与目标版本匹配的官方资源/注册表探针，并把结果与通用报告区分。
- 没有自动室内剖切、实体/流体/模型渲染的完整支持；项目可写专用预览函数。
- 没有领域插件注册 API 的运行时实现（见第 6 节）；当前只是明确的适配器数据/模板接缝。
- 支持本地会话，不支持远程 Host。
- 不管理项目版本控制/归档/发布；交付物是本地项目产物。
