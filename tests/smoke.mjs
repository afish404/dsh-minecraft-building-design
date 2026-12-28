#!/usr/bin/env node
/**
 * Self-contained smoke tests for dsh-minecraft-building-design.
 *
 * These tests do not need DeepSeek Harness itself, a Minecraft client jar, or
 * private sample schematics.  They import the real plugin entry point with a
 * mock Cordis context, generate synthetic fixtures with the real codec, and
 * call the tools through their real Python bridge.  Rendering success and
 * official blockstate-resource matching require non-redistributable external
 * assets and are intentionally outside this no-network CI path.
 */

import assert from 'node:assert/strict'
import { spawnSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath, pathToFileURL } from 'node:url'

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const PYTHON = process.env.MC_DESIGN_PYTHON || process.env.PYTHON || (process.platform === 'win32' ? 'python' : 'python3')
const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'package.json'), 'utf8'))

// Make the test deterministic even if the caller's shell has these set.
delete process.env.MC_CLIENT_JAR
delete process.env.MC_LIBRARY_DIRS
delete process.env.MC_DESIGN_KNOWLEDGE

function runPython(argv, cwd, { quietStdout = true } = {}) {
  const result = spawnSync(PYTHON, argv, {
    cwd,
    env: { ...process.env, PYTHONIOENCODING: 'utf-8', PYTHONUTF8: '1' },
    stdio: ['ignore', quietStdout ? 'ignore' : 'inherit', 'inherit'],
    timeout: 180_000,
  })
  assert.equal(result.error, undefined, `Python could not start (${PYTHON}): ${result.error?.message}`)
  assert.equal(result.status, 0, `Python command failed with status ${result.status}: ${argv.join(' ')}`)
}

function findUndefined(value, trail = '$', out = []) {
  if (value === undefined) out.push(trail)
  else if (Array.isArray(value)) value.forEach((v, i) => findUndefined(v, `${trail}[${i}]`, out))
  else if (value && typeof value === 'object') {
    for (const [key, child] of Object.entries(value)) findUndefined(child, `${trail}.${key}`, out)
  }
  return out
}

let workspace = ''
let keepWorkspace = false

try {
  workspace = fs.mkdtempSync(path.join(os.tmpdir(), 'mcdesign-smoke-'))
  const fixtureScript = path.join(ROOT, 'tests', 'build_fixture.py')
  const v1 = path.join(workspace, 'fixture-v1.litematic')
  const v2 = path.join(workspace, 'fixture-v2.litematic')
  runPython([fixtureScript, 'v1', v1], workspace)
  runPython([fixtureScript, 'v2', v2], workspace)
  assert.ok(fs.statSync(v1).size > 100)

  // Compile every Python source in memory so renderer syntax is checked even
  // though CI intentionally does not install numpy/Pillow or Mojang assets.
  const pythonFiles = [
    ...fs.readdirSync(path.join(ROOT, 'scripts')).filter((name) => name.endsWith('.py'))
      .map((name) => path.join(ROOT, 'scripts', name)),
    fixtureScript,
    path.join(ROOT, 'templates', 'project', 'build.py'),
  ]
  const syntaxCheck = [
    'import ast, pathlib, sys',
    'for filename in sys.argv[1:]:',
    '    ast.parse(pathlib.Path(filename).read_text(encoding="utf-8"), filename=filename)',
  ].join('\n')
  runPython(['-c', syntaxCheck, ...pythonFiles], workspace)

  // ---- Public package metadata -------------------------------------------------
  assert.equal(pkg.name, 'dsh-minecraft-building-design')
  assert.equal(pkg.license, 'MIT')
  assert.equal(pkg.private, undefined)
  assert.equal(pkg.dsh?.bundle?.patch, './cordis.patch.yml')
  const patchText = fs.readFileSync(path.join(ROOT, 'cordis.patch.yml'), 'utf8')
  assert.match(patchText, new RegExp(`name:\\s*['"]${pkg.name.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')}['"]`))
  assert.ok(fs.existsSync(path.join(ROOT, 'LICENSE')))
  assert.ok(fs.existsSync(path.join(ROOT, 'README.md')))
  assert.ok(fs.existsSync(path.join(ROOT, 'README.en.md')))

  // ---- Register the real plugin entry point with a mock Host context -----------
  const mod = await import(pathToFileURL(path.join(ROOT, 'index.js')).href)
  assert.equal(mod.name, 'minecraft-building-design')
  assert.ok(mod.inject.includes('tools'))
  const registeredTools = new Map()
  const registeredSkills = []
  const promptSections = []
  const ctx = {
    tools: {
      register(tool) {
        assert.ok(!registeredTools.has(tool.name), `duplicate tool registration: ${tool.name}`)
        registeredTools.set(tool.name, tool)
        return () => registeredTools.delete(tool.name)
      },
    },
    skills: {
      register(skill) {
        registeredSkills.push(skill)
        return () => {}
      },
    },
    systemPrompt: {
      getSectionOrder(name) {
        assert.equal(name, 'TOOLS_SDK')
        return 5000
      },
      section(section) {
        promptSections.push(section)
        return () => {}
      },
    },
    workingDirectory: {
      get(session) {
        assert.ok(session)
        return workspace
      },
      host() {
        return undefined
      },
    },
  }
  mod.apply(ctx, { python: PYTHON, clientJar: '', knowledgeDir: '', libraryDirs: [] })

  assert.deepEqual(
    [...registeredTools.keys()].sort(),
    ['mc_analyze', 'mc_learn_library', 'mc_render', 'mc_research_plan', 'mc_scaffold', 'mc_study', 'mc_validate'],
  )
  assert.equal(registeredSkills.length, 1)
  assert.equal(registeredSkills[0].name, 'minecraft-building-design')
  assert.match(registeredSkills[0].content, /只支持建筑物/)
  assert.equal(promptSections.length, 1)
  assert.equal(promptSections[0].name, 'plugin:minecraft-building-design')
  assert.match(promptSections[0].text, /minecraft-building-design/)
  assert.match(promptSections[0].text, /不要联网/)

  const exec = { agent: { session: { id: 'smoke-session' } }, signal: new AbortController().signal }
  async function call(name, args) {
    const tool = registeredTools.get(name)
    assert.ok(tool, `tool not registered: ${name}`)
    const value = await tool.execute(args, exec)
    const undefinedFields = findUndefined(value)
    assert.deepEqual(undefinedFields, [], `${name} returned undefined fields`)
    assert.equal(typeof value.ok, 'boolean')
    assert.equal(typeof value.summary, 'string')
    assert.ok(typeof tool.output?.render === 'function')
    const content = tool.output.render(args, value)
    assert.ok(Array.isArray(content) && content[0]?.type === 'text' && content[0].text.length > 0)
    return value
  }

  // ---- Analysis ---------------------------------------------------------------
  let result = await call('mc_analyze', { file: v1, outFile: path.join(workspace, 'analysis.json') })
  assert.equal(result.ok, true)
  assert.equal(result.non_air_blocks, 125)
  assert.deepEqual(result.occupied_size, { x: 6, y: 6, z: 5 })
  assert.equal(result.block_entity_entries, 1)
  assert.equal(result.entity_entries, 0)
  assert.ok(fs.existsSync(path.join(workspace, 'analysis.json')))

  // ---- Structure validation (no client jar in CI) -----------------------------
  result = await call('mc_validate', {
    file: v1, verifyResources: false, outDir: path.join(workspace, 'checks'),
  })
  assert.equal(result.ok, true)
  assert.equal(result.error_count, 0)
  assert.equal(result.warning_count, 1)
  assert.equal(fs.existsSync(result.reportPath), true)
  assert.equal(fs.existsSync(result.reportMarkdownPath), true)

  result = await call('mc_validate', {
    file: v1, verifyResources: false, outDir: path.join(workspace, 'checks-2'),
  })
  assert.equal(result.ok, true)
  assert.equal(result.counts.block_entity_entries, 1)

  // ---- Reference style cards ---------------------------------------------------
  result = await call('mc_study', {
    files: [v1], outDir: path.join(workspace, 'studies'), render: false,
  })
  assert.equal(result.ok, true)
  assert.equal(result.profiles.length, 1)
  assert.equal(result.profiles[0].author, 'Test Fixture')
  assert.ok(fs.existsSync(result.profiles[0].profile_json))
  assert.ok(fs.existsSync(result.profiles[0].profile_markdown))
  const profile = JSON.parse(fs.readFileSync(result.profiles[0].profile_json, 'utf8'))
  assert.equal(profile.source.sha256.length, 64)
  assert.ok(profile.palette.top_blocks.some((row) => row.id === 'minecraft:cherry_planks'))
  assert.equal(Object.prototype.hasOwnProperty.call(profile, 'blocks'), false)
  assert.equal(Object.prototype.hasOwnProperty.call(profile, 'coordinates'), false)
  assert.ok(profile.features.bed_count_est >= 1)
  assert.ok(profile.observations.length >= 1)

  // ---- Incremental learning + per-path history ---------------------------------
  const libraryDir = path.join(workspace, 'library')
  const knowledgeDir = path.join(workspace, 'knowledge')
  fs.mkdirSync(libraryDir)
  const houseFile = path.join(libraryDir, 'house.litematic')
  fs.copyFileSync(v1, houseFile)

  result = await call('mc_learn_library', { libraryDirs: [libraryDir], knowledgeDir, maxFiles: 20 })
  assert.equal(result.ok, true)
  assert.equal(result.learned, 1)
  assert.equal(result.updated, 0)
  assert.equal(result.failed, 0)

  result = await call('mc_learn_library', { libraryDirs: [libraryDir], knowledgeDir, maxFiles: 20 })
  assert.equal(result.ok, true)
  assert.equal(result.learned, 0)
  assert.equal(result.updated, 0)
  assert.equal(result.unchanged, 1)

  fs.copyFileSync(v2, houseFile)
  result = await call('mc_learn_library', { libraryDirs: [libraryDir], knowledgeDir, maxFiles: 20 })
  assert.equal(result.ok, true)
  assert.equal(result.learned, 0)
  assert.equal(result.updated, 1)
  assert.equal(result.failed, 0)
  const index = JSON.parse(fs.readFileSync(result.indexPath, 'utf8'))
  const entry = index.entries[houseFile]
  assert.equal(entry.sha256, result.items[0].sha256)
  assert.equal(entry.history.length, 1)
  assert.equal(Object.keys(index.versions).length, 2)
  assert.ok(fs.existsSync(entry.history[0].profile_markdown), 'old version profile should be preserved')

  result = await call('mc_learn_library', { libraryDirs: [libraryDir], knowledgeDir, maxFiles: 20 })
  assert.equal(result.ok, true)
  assert.equal(result.unchanged, 1)
  assert.equal(result.updated, 0)
  assert.ok(fs.existsSync(path.join(knowledgeDir, 'CATALOG.md')))

  // ---- Research decisions (pure local planning; no network) --------------------
  let decision = await call('mc_research_plan', {
    request: 'a small cherry cottage with deep eaves', webPermission: 'allowed',
    localEvidence: 'none', researchBenefit: 'some', focus: 'cherry cottage deep eaves',
  })
  assert.equal(decision.ok, true)
  assert.equal(decision.decision, 'search')
  assert.equal(decision.shouldSearch, true)
  assert.equal(decision.networkUsed, false)
  assert.ok(decision.queries.length >= 3)
  assert.ok(decision.queries.every((query) => /Minecraft/.test(query)))
  assert.ok(decision.guardrails.some((rule) => /不复制|不下载/.test(rule)))

  decision = await call('mc_research_plan', {
    request: 'a small cottage', webPermission: 'forbidden', localEvidence: 'partial', researchBenefit: 'strong',
  })
  assert.equal(decision.decision, 'blocked')
  assert.equal(decision.blockedBy, 'client_forbidden_web')
  assert.equal(decision.shouldSearch, false)

  decision = await call('mc_research_plan', {
    request: 'a small cottage', webPermission: 'allowed', localEvidence: 'sufficient', researchBenefit: 'strong',
  })
  assert.equal(decision.decision, 'local_only')

  decision = await call('mc_research_plan', {
    request: 'a small cottage', webPermission: 'allowed', localEvidence: 'none', researchBenefit: 'none',
  })
  assert.equal(decision.decision, 'local_only')

  decision = await call('mc_research_plan', {
    request: 'a cottage using currently available blocks', webPermission: 'unclear',
    localEvidence: 'none', needsCurrentInfo: true,
  })
  assert.equal(decision.decision, 'blocked')
  assert.equal(decision.blockedBy, 'web_permission_unclear')

  const researchRecord = path.join(workspace, 'research', 'decision.md')
  decision = await call('mc_research_plan', {
    request: 'cottage research record', webPermission: 'allowed', localEvidence: 'partial',
    researchBenefit: 'strong', record: researchRecord,
  })
  assert.equal(decision.ok, true)
  assert.ok(fs.readFileSync(researchRecord, 'utf8').includes('<!-- mcdesign:research-plan -->'))
  assert.ok(fs.readFileSync(researchRecord, 'utf8').includes(decision.queries[0]))

  // A user document without our marker must never be overwritten.
  const protectedFile = path.join(workspace, 'protected.md')
  fs.writeFileSync(protectedFile, 'user-owned notes\n', 'utf8')
  decision = await call('mc_research_plan', {
    request: 'cottage', webPermission: 'allowed', localEvidence: 'none', researchBenefit: 'some',
    record: protectedFile,
  })
  assert.equal(decision.ok, false)
  assert.equal(fs.readFileSync(protectedFile, 'utf8'), 'user-owned notes\n')

  // ---- Building project scaffold ------------------------------------------------
  result = await call('mc_scaffold', {
    name: 'Smoke Cottage Project',
    brief: 'A small one-storey test cottage. No web research; original design.',
    mode: 'prompt', domain: 'building', webPermission: 'forbidden', author: 'Test Fixture',
  })
  assert.equal(result.ok, true)
  const projectDir = result.projectDir
  assert.ok(path.isAbsolute(projectDir) && fs.existsSync(projectDir))
  for (const rel of ['README.md', 'brief.md', 'DESIGN.md', 'build.py', '.mcdesign.json',
    'tools/litematic_codec.py', 'tools/litematic_core.py', 'tools/validate_litematic.py',
    'tools/render_engine.py', 'tools/render_litematic.py', 'tools/study_litematic.py']) {
    assert.ok(fs.existsSync(path.join(projectDir, rel)), `missing scaffold file: ${rel}`)
  }
  const projectMeta = JSON.parse(fs.readFileSync(path.join(projectDir, '.mcdesign.json'), 'utf8'))
  assert.equal(projectMeta.name, 'Smoke Cottage Project')
  assert.equal(projectMeta.domain, 'building')
  assert.equal(projectMeta.designMode, 'prompt')
  assert.equal(projectMeta.webPermission, 'forbidden')
  assert.equal(projectMeta.plugin.name, pkg.name)
  assert.equal(projectMeta.plugin.version, pkg.version)
  const generatedBrief = fs.readFileSync(path.join(projectDir, 'brief.md'), 'utf8')
  assert.match(generatedBrief, /Smoke Cottage Project/)
  assert.match(generatedBrief, /forbidden/)
  assert.match(fs.readFileSync(path.join(projectDir, 'README.md'), 'utf8'), /dsh-minecraft-building-design/)
  assert.ok(!/__[A-Z][A-Z0-9_]*__/.test(fs.readFileSync(path.join(projectDir, 'build.py'), 'utf8')))

  // Run the generated project exactly as a user would.
  runPython([path.join(projectDir, 'build.py')], projectDir)
  const generatedArtifact = result.artifactPath
  assert.ok(fs.existsSync(generatedArtifact))
  const buildSummary = JSON.parse(fs.readFileSync(path.join(projectDir, 'checks', 'build_summary.json'), 'utf8'))
  assert.deepEqual(buildSummary.size, { x: 1, y: 1, z: 1 })
  assert.equal(buildSummary.non_air_blocks, 1)

  result = await call('mc_validate', {
    file: generatedArtifact, verifyResources: false, outDir: path.join(projectDir, 'checks'),
  })
  assert.equal(result.ok, true)
  assert.equal(result.error_count, 0)

  // Also run the project's self-contained validation copy, proving generated
  // projects keep working without the plugin being loaded.
  const selfChecks = path.join(projectDir, 'checks', 'self-contained')
  runPython([path.join(projectDir, 'tools', 'validate_litematic.py'), generatedArtifact,
    '--out-dir', selfChecks], projectDir)
  const selfReport = JSON.parse(fs.readFileSync(path.join(selfChecks, 'validation.json'), 'utf8'))
  assert.equal(selfReport.ok, true)
  assert.equal(selfReport.error_count, 0)

  // Scaffold never overwrites a non-empty directory.
  result = await call('mc_scaffold', {
    name: 'Again', brief: 'must not overwrite', directory: path.relative(workspace, projectDir),
    mode: 'prompt', webPermission: 'forbidden',
  })
  assert.equal(result.ok, false)
  assert.equal(result.code, 'target_not_empty')

  // Reserved domains are rejected and do not create a directory.
  result = await call('mc_scaffold', {
    name: 'Bridge Attempt', brief: 'A bridge', domain: 'bridge', mode: 'prompt', webPermission: 'forbidden',
  })
  assert.equal(result.ok, false)
  assert.equal(result.code, 'domain_not_supported')

  // ---- Failure paths and boundaries -------------------------------------------
  result = await call('mc_analyze', { file: path.join(workspace, 'missing.litematic') })
  assert.equal(result.ok, false)
  assert.equal(result.code, 'file_not_found')

  result = await call('mc_render', { file: v1, outDir: path.join(workspace, 'renders') })
  assert.equal(result.ok, false)
  assert.equal(result.code, 'client_jar_required')

  result = await call('mc_learn_library', { libraryDirs: [path.parse(workspace).root] })
  assert.equal(result.ok, false)
  assert.equal(result.code, 'library_outside_workspace')

  result = await call('mc_validate', {
    file: path.join(workspace, 'missing.litematic'), verifyResources: false,
  })
  assert.equal(result.ok, false)
  assert.equal(result.code, 'file_not_found')

  console.log(`SMOKE_OK — registered ${registeredTools.size} tools, skill and prompt; all seven tools exercised`)
  console.log(`Workspace: ${workspace}`)
} catch (error) {
  keepWorkspace = true
  console.error(error)
  console.error(`Smoke test failed. Workspace kept for inspection: ${workspace}`)
  process.exitCode = 1
} finally {
  if (!keepWorkspace && workspace && process.env.KEEP_SMOKE !== '1') {
    fs.rmSync(workspace, { recursive: true, force: true })
  }
}
