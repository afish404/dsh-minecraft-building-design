import crypto from 'node:crypto'
import fs from 'node:fs'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

import { getDomainAdapter, supportedDomainIds } from './domains.js'

const MODES = {
  reference: '参考设计驱动',
  prompt: '提示词直接设计（无指定参考或仅借鉴风格）',
}

const WEB_LABELS = {
  allowed: 'allowed（已获联网许可；是否实际检索由需求决定，工具本身不会联网）',
  forbidden: 'forbidden（禁止联网研究）',
  unclear: 'unclear（未确认；必须先向客户确认，不得联网）',
}

const TOOL_FILES = [
  'litematic_codec.py',
  'litematic_core.py',
  'validate_litematic.py',
  'render_engine.py',
  'render_litematic.py',
  'study_litematic.py',
]

function slugify(name) {
  let slug = String(name || '')
    .normalize('NFKD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 42)
  if (!slug) {
    const hash = crypto.createHash('sha1').update(String(name || 'building')).digest('hex').slice(0, 6)
    slug = `building-${hash}`
  }
  return slug
}

function fenceFor(text) {
  let max = 2
  for (const run of String(text).matchAll(/`+/g)) max = Math.max(max, run[0].length)
  const fence = '`'.repeat(max + 1)
  return `${fence}text\n${String(text).replace(/\r\n/g, '\n')}\n${fence}`
}

function inlineCode(value) {
  return '`' + String(value).replace(/`/g, "'") + '`'
}

export function referenceListMarkdown(referenceFiles, targetDir) {
  if (!referenceFiles.length) {
    return '- 未指定项目专用参考文件；可以用本地知识库学习，或按提示词直接设计。'
  }
  return referenceFiles.map((ref, index) => {
    let display = ref
    if (targetDir) {
      try {
        const rel = path.relative(targetDir, ref)
        if (rel && !rel.startsWith('..') && !path.isAbsolute(rel)) display = rel
      } catch {
        // keep absolute
      }
    }
    return `${index + 1}. ${inlineCode(display)} — 作者/来源待核对`
  }).join('\n')
}

function fillTemplate(text, values) {
  return text.replace(/__[A-Z][A-Z0-9_]*__/g, (token) => (
    Object.prototype.hasOwnProperty.call(values, token) ? values[token] : token
  ))
}

function ensureReadableFile(p) {
  const st = fs.statSync(p)
  if (!st.isFile()) throw new Error(`not a file: ${p}`)
}

export function createScaffold(runtime, args, exec) {
  const cwd = runtime.cwdFor(exec)
  const domainKey = args.domain || 'building'
  const domain = getDomainAdapter(domainKey)
  if (!domain) {
    return {
      ok: false, code: 'invalid_domain',
      summary: `未知设计范围 ${domainKey}。当前支持：${supportedDomainIds().join(', ')}。`,
    }
  }
  if (!domain.supported) {
    return {
      ok: false, code: 'domain_not_supported',
      domain: domainKey,
      summary: `当前版本不生成 ${domain.label} 的项目脚手架：${domain.notes} ` +
        '这一步没有创建任何文件。通用 mc_analyze / mc_validate / mc_render / mc_study / mc_learn 仍可用于任意有效 Litematica。',
      supportedDomains: ['building'],
    }
  }

  const name = String(args.name || '').trim()
  const brief = String(args.brief || '').trim()
  if (!name) return { ok: false, code: 'missing_name', summary: '必须提供项目或建筑名称 name。' }
  if (!brief) return { ok: false, code: 'missing_brief', summary: '必须提供客户需求 brief；联网决策和设计都要以此为准。' }
  if (name.length > 120) return { ok: false, code: 'invalid_name', summary: '项目名称过长（最多 120 字符）。' }
  if (brief.length > 60000) return { ok: false, code: 'brief_too_long', summary: '需求原文过长（最多 60000 字符）；请先整理为可核对的需求简报。' }
  const mode = args.mode || 'prompt'
  if (!MODES[mode]) return { ok: false, code: 'invalid_mode', summary: `未知设计模式 ${mode}。可选：${Object.keys(MODES).join(', ')}。` }
  const webPermission = args.webPermission || 'unclear'
  if (!WEB_LABELS[webPermission]) {
    return { ok: false, code: 'invalid_web_permission', summary: 'webPermission 必须是 allowed、forbidden 或 unclear。' }
  }
  const slug = slugify(name)
  const artifact = `${slug}.litematic`
  const directoryRaw = args.directory ? String(args.directory) : `mc-${slug}`
  const target = runtime.resolve(cwd, directoryRaw)
  if (!runtime.isInside(cwd, target)) {
    return {
      ok: false, code: 'output_outside_workspace',
      summary: `项目只能创建在当前会话工作区 ${cwd} 内；收到 ${target}。`,
    }
  }
  if (target === path.resolve(cwd)) {
    return {
      ok: false, code: 'target_is_workspace',
      summary: '不能把脚手架直接写进会话工作区根目录；请指定子目录（例如 mc-sakura-house）。',
    }
  }

  let references = []
  if (args.referenceFiles !== undefined) {
    if (!Array.isArray(args.referenceFiles)) {
      return { ok: false, code: 'invalid_references', summary: 'referenceFiles 必须是路径字符串数组。' }
    }
    references = args.referenceFiles
      .filter((x) => typeof x === 'string' && x.trim())
      .map((raw) => runtime.resolve(cwd, raw))
  }
  const missingReferences = references.filter((ref) => !fs.existsSync(ref))

  if (fs.existsSync(target)) {
    const st = fs.statSync(target)
    if (!st.isDirectory() || fs.readdirSync(target).length > 0) {
      return {
        ok: false, code: 'target_not_empty',
        summary: `目标目录已存在且不是空目录：${target}。为避免覆盖已有设计，本次没有写入任何文件。请换一个目录。`,
      }
    }
  }

  const here = path.dirname(fileURLToPath(import.meta.url))
  const root = path.resolve(here, '..')
  const templatesDir = path.join(root, 'templates', domain.projectTemplate)
  const scriptsDir = path.join(root, 'scripts')
  const createdAt = new Date()
  const pluginVersion = (() => {
    try {
      return JSON.parse(fs.readFileSync(path.join(root, 'package.json'), 'utf8')).version || '0.0.0'
    } catch {
      return '0.0.0'
    }
  })()

  const refSummary = referenceListMarkdown(references, target)
  const values = {
    __NAME__: name,
    __MODE__: mode,
    __MODE_LABEL__: MODES[mode],
    __DOMAIN__: domainKey,
    __DOMAIN_LABEL__: domain.label,
    __ARTIFACT_FILENAME__: artifact,
    __WEB_PERMISSION__: WEB_LABELS[webPermission],
    __CREATED_AT__: createdAt.toISOString(),
    __REFERENCE_COUNT__: String(references.length),
    __REFERENCE_SUMMARY__: refSummary,
    __BRIEF_FENCE__: fenceFor(brief),
    __BRIEF__: brief,
    // Python literals use JSON string syntax (also valid Python string syntax).
    __NAME_LITERAL__: JSON.stringify(name),
    __AUTHOR_LITERAL__: JSON.stringify(args.author || ''),
    __DESCRIPTION_LITERAL__: JSON.stringify(args.description || `Scaffold for ${name}`),
    __ARTIFACT_LITERAL__: JSON.stringify(artifact),
  }

  function template(nameInTemplates) {
    return fs.readFileSync(path.join(templatesDir, nameInTemplates), 'utf8')
  }

  const parent = path.dirname(target)
  fs.mkdirSync(parent, { recursive: true })
  const staging = path.join(parent, `.${path.basename(target)}.mcdesign-stage-${process.pid}-${crypto.randomBytes(4).toString('hex')}`)
  fs.mkdirSync(staging, { recursive: false })

  try {
    for (const dir of ['out', 'checks', 'previews', 'studies', 'references', 'tools']) {
      fs.mkdirSync(path.join(staging, dir), { recursive: true })
    }
    const writes = [
      ['README.md', template('README.md')],
      ['brief.md', template('brief.md')],
      ['DESIGN.md', template('DESIGN.md')],
      ['build.py', template('build.py')],
      ['references/README.md', template('references/README.md')],
      ['tools/README.md', template('tools/README.md')],
    ]
    for (const [rel, body] of writes) {
      fs.writeFileSync(path.join(staging, rel), fillTemplate(body, values), 'utf8')
    }
    for (const tool of TOOL_FILES) {
      const src = path.join(scriptsDir, tool)
      ensureReadableFile(src)
      fs.copyFileSync(src, path.join(staging, 'tools', tool))
    }
    const metadata = {
      schema: 'mcdesign/project-v1',
      name,
      slug,
      artifact,
      domain: domainKey,
      designMode: mode,
      author: args.author || '',
      description: args.description || `Scaffold for ${name}`,
      webPermission,
      brief,
      referenceFiles: references,
      missingReferenceFiles: missingReferences,
      plugin: { name: 'dsh-minecraft-building-design', version: pluginVersion },
      createdAt: createdAt.toISOString(),
      createdAtMs: createdAt.getTime(),
      note: 'Scaffold only. build.py starts with a single placeholder block. Replace it, validate, and render before delivery.',
    }
    fs.writeFileSync(path.join(staging, '.mcdesign.json'), JSON.stringify(metadata, null, 2) + '\n', 'utf8')
    if (fs.existsSync(target)) fs.rmdirSync(target)
    fs.renameSync(staging, target)
  } catch (error) {
    try { fs.rmSync(staging, { recursive: true, force: true }) } catch { /* best effort cleanup */ }
    throw error
  }

  const lines = [
    `已在 ${target} 创建建筑物设计项目脚手架（设计模式：${MODES[mode]}）。`,
    `创建了 build.py、README.md、brief.md、DESIGN.md、.mcdesign.json、tools/ 和空的 out/、checks/、previews/、studies/、references/。`,
    '注意：build.py 目前只有一个占位方块；它不是可交付的成品。',
    '建议下一步：',
    `1. 读取 brief.md；如尚未决定联网，先调用 mc_research_plan（本次记录的网络许可：${webPermission}）。`,
    '2. 有参考设计就调用 mc_study 或 mc_learn_library；不要复制参考布局。',
    '3. 在 DESIGN.md 确定尺寸、层高、结构、屋顶、开口与功能，再编辑 build.py。',
    `4. 运行 python build.py，然后 python tools/validate_litematic.py 与 tools/render_litematic.py 检查结果。`,
  ]
  if (missingReferences.length) {
    lines.push(`警告：以下参考文件在创建时不存在，已被记录但未读取：${missingReferences.join('；')}`)
  }
  return {
    ok: true,
    summary: lines.join('\n'),
    projectDir: target,
    artifact,
    artifactPath: path.join(target, 'out', artifact),
    name, slug, domain: domainKey, designMode: mode, webPermission,
    referenceFiles: references,
    missingReferenceFiles: missingReferences,
    files: ['README.md', 'brief.md', 'DESIGN.md', 'build.py', '.mcdesign.json',
      'references/README.md', 'tools/README.md', ...TOOL_FILES.map((t) => `tools/${t}`)],
    warnings: missingReferences.length
      ? [`${missingReferences.length} reference file(s) did not exist at scaffold time`]
      : [],
  }
}
