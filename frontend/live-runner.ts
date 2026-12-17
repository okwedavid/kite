import { spawn, type ChildProcess } from 'node:child_process'
import { randomBytes } from 'node:crypto'
import { access, mkdtemp, rm } from 'node:fs/promises'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { isAbsolute, join, resolve } from 'node:path'
import { setTimeout as sleep } from 'node:timers/promises'
import { regionalCenter } from './region.ts'

const backend = resolve('../backend')
const localPython = join(backend, process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python')
const python = process.env.KITE_E2E_PYTHON || await access(localPython).then(() => localPython, () => process.platform === 'win32' ? 'python' : 'python3')
const artifactRoot = process.env.KITE_E2E_TMP || tmpdir()
const port = 8180
const target = `http://127.0.0.1:${port}`
const probe = createServer()
await new Promise<void>((accept, reject) => {
  probe.once('error', reject)
  probe.listen(port, '127.0.0.1', () => probe.close(error => error ? reject(error) : accept()))
})
const temporary = await mkdtemp(join(artifactRoot, 'kite-live-'))
const env = {
  ...process.env,
  KITE_E2E_SUITE: 'live',
  KITE_DEMO: 'true',
  KITE_DATABASE_URL: `sqlite:///${join(temporary, 'e2e.db').replaceAll('\\', '/')}`,
  KITE_ADMIN_TOKEN: randomBytes(24).toString('hex'),
  KITE_INGESTION_INTERVAL: '0',
  KITE_REPORT_LIMIT: '20',
  KITE_AREA: regionalCenter.name,
  KITE_LAT: String(regionalCenter.lat),
  KITE_LON: String(regionalCenter.lon),
  KITE_API_TARGET: target,
}
const pythonCommand = isAbsolute(python) || !/[\\/]/.test(python) ? python : resolve(python)
let api: ChildProcess | undefined
let foreground: ChildProcess | undefined
let interrupted = false
const wait = (child: ChildProcess) => new Promise<number>((accept, reject) => {
  child.once('error', reject)
  child.once('exit', code => accept(code ?? 1))
})
const terminate = () => { interrupted = true; foreground?.kill(); api?.kill() }
process.once('SIGINT', terminate)
process.once('SIGTERM', terminate)
try {
  foreground = spawn(pythonCommand, ['-m', 'app.ml', 'train', '--demo', '--artifacts', join(temporary, 'model')], { cwd: backend, env, stdio: ['ignore', 'ignore', 'inherit'] })
  if (await wait(foreground)) throw new Error('Synthetic model training failed.')
  api = spawn(pythonCommand, ['-m', 'uvicorn', 'app.main:app', '--host', '127.0.0.1', '--port', String(port)], { cwd: backend, env, stdio: 'inherit' })
  const stopped = wait(api).catch(() => 1)
  let ready = false
  for (let attempt = 0; attempt < 120 && !interrupted; attempt++) {
    if (api.exitCode !== null) break
    const response = await fetch(`${target}/api/v1/ready`, { signal: AbortSignal.timeout(1000) }).catch(() => undefined)
    if (response && !response.ok && response.status !== 503) throw new Error(`Synthetic FastAPI readiness returned HTTP ${response.status}.`)
    if (response?.ok) {
      const readiness = await response.json()
      if (readiness.demo !== true) throw new Error('Refusing to run against a non-synthetic API.')
      ready = true
      break
    }
    if (await Promise.race([stopped.then(() => true), sleep(500, false)])) break
  }
  if (!ready) throw new Error('Synthetic FastAPI did not become ready.')
  foreground = spawn(process.execPath, ['node_modules/@playwright/test/cli.js', 'test', ...process.argv.slice(2)], { env, stdio: 'inherit' })
  process.exitCode = await wait(foreground)
} finally {
  process.removeListener('SIGINT', terminate)
  process.removeListener('SIGTERM', terminate)
  if (api && api.exitCode === null && api.signalCode === null && api.pid) {
    const stopped = new Promise(resolveExit => api?.once('exit', resolveExit))
    api.kill()
    await stopped
  }
  await rm(temporary, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 })
}
