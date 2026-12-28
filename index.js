import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { normalizeConfig, createRuntime } from './lib/runtime.js'
import { createTools } from './lib/tools.js'

export const name = 'minecraft-building-design'

// All four services are present in the shipped Host profile. The plugin is
// Host-only: it adds model tools, a runtime skill, and a small policy section.
export const inject = ['tools', 'skills', 'systemPrompt', 'workingDirectory']

const PROMPT_SECTION = [
  '## Minecraft 投影设计（本地插件）',
  '当用户要求设计/修改 Minecraft 建筑、分析或学习 Litematica 投影、或复用过往建筑作品时，先加载 `minecraft-building-design` 技能并按其流程工作。当前领域只支持建筑物；隧道、桥梁、大型结构是架构预留，不要声称已支持。',
  '核心顺序：需求简报 → 联网决策 → 本地/参考样式学习 → 约束与空间设计 → 生成或修改 `.litematic` → 独立校验与预览 → 交付与如实说明。',
  '- 是否联网必须由客户需求决定：只有客户明确允许且本地证据不足或需要时效信息时才可调用 web_search/web_fetch；禁止或未确认时不要联网。用 `mc_research_plan` 留下决策记录。工具本身不会联网。',
  '- 过往投影用 `mc_learn_library` 增量学习；单个参考用 `mc_study`。只学习风格、材料比例与构造语言，不复制参考的坐标、平面、屋顶或房间布局。',
  '- 新设计用 `mc_scaffold` 建项目并替换其占位 `build.py`；不要手改压缩的 NBT。检查用 `mc_validate`，预览用 `mc_render` 并真正查看生成的图片；没看过的图不评价，未实机试玩就明确说明。',
  '- 重要约束：`.litematic` 是二进制投影；所有坐标/状态/BlockEntity 必须由工具或生成器产出。不能交付未经校验的猜测文件。',
].join('\n')

export function apply(ctx, config) {
  const pluginRoot = path.dirname(fileURLToPath(import.meta.url))
  const resolvedConfig = normalizeConfig(config)
  const runtime = createRuntime({ ctx, config: resolvedConfig, pluginRoot })

  for (const tool of createTools(runtime)) {
    ctx.tools.register(tool)
  }

  const skillDir = path.join(pluginRoot, 'skills', 'minecraft-building-design')
  const skillContent = fs.readFileSync(path.join(skillDir, 'SKILL.md'), 'utf8')
  ctx.skills.register({
    name: 'minecraft-building-design',
    description: '设计、生成、校验和分析 Minecraft 建筑 Litematica 投影；按客户需求决定是否联网；增量学习过往投影与参考设计的风格（不抄袭）；支持参考驱动与提示词直接设计。当前范围仅建筑物。',
    whenToUse: '用户要求设计/改版 Minecraft 建筑，分析或校验 .litematic，学习参考投影风格，或从本地作品库提取建筑语言时；也适用于需要判断是否联网研究的建筑需求。',
    content: skillContent,
    source: 'runtime',
    invocation: { modelInvocable: true, userInvocable: true },
    resourceBase: { kind: 'directory', path: pluginRoot },
  })

  ctx.systemPrompt.section({
    name: 'plugin:minecraft-building-design',
    order: ctx.systemPrompt.getSectionOrder('TOOLS_SDK'),
    text: PROMPT_SECTION,
    interpolate: false,
  })
}
