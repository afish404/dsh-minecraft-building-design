# 项目内工具

这些脚本是 DeepSeek Harness 插件 `dsh-minecraft-building-design` 在创建脚手架时的自包含副本，便于项目离线校验、渲染和学习参考，不依赖插件保持启用。

| 文件 | 作用 |
|---|---|
| `litematic_codec.py` | 零依赖的 NBT / Litematica v7 编解码与位流打包 |
| `litematic_core.py` | 通用投影读取（多区域）、统计与 `BuildPlan` 建筑生成辅助 |
| `validate_litematic.py` | 结构/索引/元数据/TileEntity 校验，可选官方 blockstate 资源核对 |
| `render_litematic.py` | 通用方块模型渲染 CLI |
| `render_engine.py` | 软件光栅渲染核心；仅作近似预览 |
| `study_litematic.py` | 参考投影的样式卡（JSON + Markdown） |

## 注意

- 仅用标准库即可运行解析、校验和样式学习；`render_*` 需要 `numpy`、`Pillow` 以及官方客户端 jar。
- 校验报告写的“通过”只表示该工具定义的检查范围；它不等价于启动 Java 注册表探针，也不等于图形客户端试玩。
- 渲染是近似预览：模组方块、实体、流体、特殊渲染层或部分新方块可能跳过；跳过情况在 `render-report.json` 中列出。
- 需要项目专用的室内剖视时，在项目源文件中写预览专用函数，不要把它写进交付蓝图。
- 保持这些工具与生成器/文档处于同一项目中，便于其他人复现构建。
