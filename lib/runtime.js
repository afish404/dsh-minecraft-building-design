import { execFile, spawn } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { promisify } from 'node:util'

const execFileAsync = promisify(execFile)

export const CONFIG_DEFAULTS = Object.freeze({
  python: '',
  clientJar: '',
  knowledgeDir: '',
  libraryDirs: [],
  defaultTimeoutMs: 300000,
  renderTimeoutMs: 900000,
})

export class PythonNotFoundError extends Error {
  constructor(message) {
    super(message)
    this.name = 'PythonNotFoundError'
    this.code = 'python_not_found'
  }
}

export class ToolCommandError extends Error {
  constructor(message, details = {}) {
    super(message)
    this.name = 'ToolCommandError'
    this.code = details.code || 'python_command_failed'
    this.status = details.status
    this.stderr = details.stderr || ''
    this.stdout = details.stdout || ''
  }
}

export function normalizeConfig(raw) {
  const config = { ...CONFIG_DEFAULTS, ...(raw && typeof raw === 'object' ? raw : {}) }
  if (typeof config.python !== 'string') config.python = ''
  if (typeof config.clientJar !== 'string') config.clientJar = ''
  if (typeof config.knowledgeDir !== 'string') config.knowledgeDir = ''
  if (!Array.isArray(config.libraryDirs)) config.libraryDirs = []
  config.libraryDirs = config.libraryDirs.filter((x) => typeof x === 'string' && x.trim())
  config.defaultTimeoutMs = Number.isFinite(config.defaultTimeoutMs) ? Math.max(1000, config.defaultTimeoutMs) : 300000
  config.renderTimeoutMs = Number.isFinite(config.renderTimeoutMs) ? Math.max(1000, config.renderTimeoutMs) : 900000
  return config
}

function expandHome(value) {
  if (typeof value !== 'string') return value
  if (value === '~') return os.homedir()
  if (value.startsWith('~/') || value.startsWith('~\\')) return path.join(os.homedir(), value.slice(2))
  return value
}

/** Resolve a user/model path against the session cwd. */
export function resolvePath(cwd, value) {
  return path.resolve(cwd, expandHome(String(value)))
}

function realOrNearest(target) {
  let current = target
  while (!fs.existsSync(current)) {
    const parent = path.dirname(current)
    if (parent === current) break
    current = parent
  }
  try {
    return fs.realpathSync.native(current)
  } catch {
    return path.resolve(current)
  }
}

export function isInside(root, candidate) {
  const rel = path.relative(fs.realpathSync.native(root), realOrNearest(candidate))
  return rel === '' || (!rel.startsWith('..' + path.sep) && rel !== '..' && !path.isAbsolute(rel))
}

function errorText(error) {
  if (!error) return ''
  if (error.code === 'ENOENT') return 'executable not found'
  if (error.killed || error.code === 'ETIMEDOUT') return 'process timed out or was terminated'
  return String(error.stderr || error.stdout || error.message || error).trim()
}

function truncate(text, max = 3000) {
  text = String(text || '')
  return text.length > max ? text.slice(0, max) + `\n… (${text.length - max} more characters; truncated)` : text
}

export function createRuntime({ ctx, config, pluginRoot }) {
  const cfg = normalizeConfig(config)
  const scriptsDir = path.join(pluginRoot, 'scripts')
  let pythonPromise = null

  function sessionOf(exec) {
    return exec && exec.agent ? exec.agent.session : undefined
  }

  function cwdFor(exec) {
    const session = sessionOf(exec)
    try {
      if (session && ctx.workingDirectory && typeof ctx.workingDirectory.get === 'function') {
        const cwd = ctx.workingDirectory.get(session)
        if (typeof cwd === 'string' && cwd) return cwd
      }
    } catch {
      // Fall through to the Host process directory for non-session callers.
    }
    return process.cwd()
  }

  function assertLocalSession(exec) {
    const session = sessionOf(exec)
    try {
      const host = session && ctx.workingDirectory && typeof ctx.workingDirectory.host === 'function'
        ? ctx.workingDirectory.host(session) : undefined
      if (host) {
        throw new ToolCommandError(
          'This tool currently runs only on the local Host for a local session. ' +
          'The session has a remote execution host selected; no local files were read or written.',
          { code: 'remote_workspace_unsupported' })
      }
    } catch (error) {
      if (error instanceof ToolCommandError) throw error
      // A service shape difference should not make local-only operation fail.
    }
  }

  function pythonCandidates() {
    const candidates = []
    const add = (command, prefix = []) => {
      const key = command + '\u0000' + prefix.join(' ')
      if (!candidates.some((c) => c.key === key)) candidates.push({ command, prefix, key })
    }
    if (cfg.python) add(cfg.python)
    if (process.env.MC_DESIGN_PYTHON) add(process.env.MC_DESIGN_PYTHON)
    if (process.env.DSH_PYTHON) add(process.env.DSH_PYTHON)
    const dshHome = process.env.DSH_HOME || path.join(os.homedir(), '.dsh')
    const bundled = process.platform === 'win32'
      ? path.join(dshHome, 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python', 'python.exe')
      : path.join(dshHome, 'dsh-runtimes', 'dsh-primary-runtime', 'dependencies', 'python', 'bin', 'python3')
    add(bundled)
    add('python')
    add('python3')
    if (process.platform === 'win32') add('py', ['-3'])
    return candidates
  }

  async function captureFileBacked(command, argv, options) {
    // Some Windows sandboxes deny named-pipe stdio for child processes while
    // allowing ordinary file descriptors.  Fall back to real files instead of
    // breaking every Python tool when the Host is launched in such a window.
    const bases = [path.join(os.tmpdir(), 'mcdesign-python'), path.join(options.cwd || process.cwd(), '.mcdesign', '.tmp')]
    let tempDir = null
    let openError = null
    for (const base of bases) {
      try {
        fs.mkdirSync(base, { recursive: true })
        tempDir = fs.mkdtempSync(path.join(base, 'run-'))
        break
      } catch (error) {
        openError = error
      }
    }
    if (!tempDir) throw openError || new Error('could not create a temporary capture directory')
    const outFile = path.join(tempDir, 'stdout.txt')
    const errFile = path.join(tempDir, 'stderr.txt')
    let fdOut
    let fdErr
    try {
      fdOut = fs.openSync(outFile, 'w')
      fdErr = fs.openSync(errFile, 'w')
    } catch (error) {
      if (fdOut !== undefined) fs.closeSync(fdOut)
      if (fdErr !== undefined) fs.closeSync(fdErr)
      try { fs.rmSync(tempDir, { recursive: true, force: true }) } catch { /* ignore */ }
      throw error
    }

    let timer = null
    let timedOut = false
    let aborted = false
    let onAbort = null
    try {
      const outcome = await new Promise((resolve, reject) => {
        const child = spawn(command, argv, {
          cwd: options.cwd,
          env: options.env,
          windowsHide: true,
          stdio: ['ignore', fdOut, fdErr],
        })
        child.once('error', reject)
        child.once('close', (code, signal) => resolve({ code, signal }))
        if (options.timeout && options.timeout > 0) {
          timer = setTimeout(() => {
            timedOut = true
            try { child.kill() } catch { /* already gone */ }
          }, options.timeout)
        }
        if (options.signal) {
          onAbort = () => {
            aborted = true
            try { child.kill() } catch { /* already gone */ }
          }
          if (options.signal.aborted) onAbort()
          else options.signal.addEventListener('abort', onAbort, { once: true })
        }
      })
      const stdout = fs.readFileSync(outFile, 'utf8')
      const stderr = fs.readFileSync(errFile, 'utf8')
      if (outcome.code === 0 && !timedOut && !aborted) return { stdout, stderr }
      const error = new Error(
        timedOut ? 'process timed out' : aborted ? 'process aborted' : `process exited with code ${outcome.code}`)
      error.name = aborted ? 'AbortError' : 'Error'
      error.code = timedOut ? 'ETIMEDOUT' : aborted ? 'ABORT_ERR' : outcome.code
      error.killed = timedOut
      error.status = outcome.code
      error.stdout = stdout
      error.stderr = stderr
      throw error
    } finally {
      if (timer) clearTimeout(timer)
      if (options.signal && onAbort) options.signal.removeEventListener('abort', onAbort)
      try { fs.closeSync(fdOut) } catch { /* ignore */ }
      try { fs.closeSync(fdErr) } catch { /* ignore */ }
      try { fs.rmSync(tempDir, { recursive: true, force: true }) } catch { /* ignore */ }
    }
  }

  async function captureOutput(command, argv, options) {
    try {
      return await execFileAsync(command, argv, options)
    } catch (error) {
      if (error && error.code === 'EPERM') {
        return captureFileBacked(command, argv, options)
      }
      throw error
    }
  }

  async function probePython(candidate, cwd) {
    const probe = 'import sys;sys.stdout.write("%d.%d" % sys.version_info[:2])'
    const { stdout } = await captureOutput(
      candidate.command,
      [...candidate.prefix, '-c', probe],
      { cwd, timeout: 8000, windowsHide: true, encoding: 'utf8', maxBuffer: 1024 * 1024 },
    )
    const match = String(stdout).match(/(\d+)\.(\d+)/)
    if (!match) throw new Error('no Python version in probe output')
    const major = Number(match[1])
    const minor = Number(match[2])
    if (major < 3 || (major === 3 && minor < 9)) throw new Error(`Python ${major}.${minor} is too old; require 3.9+`)
    return `${major}.${minor}`
  }

  async function findPython(exec) {
    if (pythonPromise) return pythonPromise
    const cwd = cwdFor(exec)
    const chosen = async () => {
      const attempts = []
      for (const candidate of pythonCandidates()) {
        try {
          const version = await probePython(candidate, cwd)
          return {
            command: candidate.command, prefix: candidate.prefix, version,
            attempts,
          }
        } catch (error) {
          attempts.push(`${candidate.command}: ${errorText(error).slice(0, 160)}`)
        }
      }
      throw new PythonNotFoundError(
        'No usable Python 3.9+ interpreter was found. Configure "python" in the plugin configuration ' +
        '(or set MC_DESIGN_PYTHON) to an absolute python.exe path. Attempts: ' + attempts.join('; '))
    }
    pythonPromise = chosen().catch((error) => {
      pythonPromise = null
      throw error
    })
    return pythonPromise
  }

  async function runScript(scriptName, args, exec, options = {}) {
    assertLocalSession(exec)
    const cwd = options.cwd || cwdFor(exec)
    const python = await findPython(exec)
    const scriptPath = path.join(scriptsDir, scriptName)
    if (!fs.existsSync(scriptPath)) {
      throw new ToolCommandError(`plugin script is missing: ${scriptPath}`, { code: 'plugin_script_missing' })
    }
    const timeout = options.timeoutMs || cfg.defaultTimeoutMs
    const signal = options.signal || (exec && exec.signal)
    try {
      const { stdout, stderr } = await captureOutput(
        python.command,
        [...python.prefix, scriptPath, ...args.map((x) => String(x))],
        {
          cwd, timeout, signal, windowsHide: true, encoding: 'utf8',
          maxBuffer: 64 * 1024 * 1024,
          env: {
            ...process.env,
            PYTHONIOENCODING: 'utf-8',
            PYTHONUTF8: '1',
          },
        },
      )
      const text = String(stdout || '')
      let value
      try {
        const trimmed = text.trim()
        value = JSON.parse(trimmed)
      } catch {
        // Tolerate a final JSON line after harmless diagnostics, but fail
        // loudly if there is no usable JSON object.
        const lines = text.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
        try {
          value = JSON.parse(lines[lines.length - 1])
        } catch {
          throw new ToolCommandError(
            `${scriptName} did not return JSON. Output: ${truncate(text, 1200)}` +
            (stderr ? `\nStderr: ${truncate(stderr, 1200)}` : ''),
            { code: 'invalid_python_output', stdout: text, stderr })
        }
      }
      if (!value || typeof value !== 'object' || Array.isArray(value)) {
        throw new ToolCommandError(
          `${scriptName} returned a non-object JSON value.`, { code: 'invalid_python_output', stdout: text, stderr })
      }
      return { value, stderr: String(stderr || ''), python: `${python.command} (${python.version})` }
    } catch (error) {
      if (error instanceof ToolCommandError) throw error
      if (error && error.name === 'AbortError') {
        throw new ToolCommandError('Cancelled.', { code: 'cancelled', stderr: error.stderr, stdout: error.stdout })
      }
      const stdoutText = String(error && error.stdout || '')
      const stderrText = String(error && error.stderr || '')
      const detail = stderrText.trim() || stdoutText.trim() || error.message || errorText(error)
      const code = error && error.killed ? 'python_timeout' : 'python_command_failed'
      throw new ToolCommandError(
        truncate(detail, 3500), { code, status: error && error.code, stdout: stdoutText, stderr: stderrText })
    }
  }

  async function runFailure(error) {
    if (error instanceof PythonNotFoundError) {
      return { ok: false, code: error.code, message: error.message }
    }
    if (error instanceof ToolCommandError) {
      return { ok: false, code: error.code, message: error.message }
    }
    if (error && typeof error.code === 'string' && error.code) {
      return {
        ok: false, code: error.code,
        message: `${error.name ? error.name + ': ' : ''}${error.message ? error.message : String(error)}`,
      }
    }
    return { ok: false, code: 'internal_error', message: `${error && error.name ? error.name + ': ' : ''}${error && error.message ? error.message : String(error)}` }
  }

  function envLibraryDirs() {
    const raw = process.env.MC_LIBRARY_DIRS
    if (!raw) return []
    return raw.split(path.delimiter).map((x) => x.trim()).filter(Boolean)
  }

  function configuredLibraryDirsRaw() {
    return cfg.libraryDirs.length ? cfg.libraryDirs : envLibraryDirs()
  }

  function knowledgeDirRaw() {
    return cfg.knowledgeDir || process.env.MC_DESIGN_KNOWLEDGE || ''
  }

  function clientJarRaw(arg) {
    if (typeof arg === 'string' && arg.trim()) return arg.trim()
    if (cfg.clientJar) return cfg.clientJar
    if (process.env.MC_CLIENT_JAR) return process.env.MC_CLIENT_JAR
    return ''
  }

  return {
    cfg, scriptsDir, cwdFor, findPython, runScript, runFailure, assertLocalSession,
    resolve: (cwd, value) => resolvePath(cwd, value),
    isInside,
    pythonCandidates,
    configuredLibraryDirsRaw, envLibraryDirs, knowledgeDirRaw, clientJarRaw,
  }
}
