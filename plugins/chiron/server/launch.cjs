'use strict';

// Host adapters share this one launcher. It does not load plugin hooks or shell commands.
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { spawn } = require('node:child_process');
const MANAGER = 'org.project-chiron.installer/1';
// Windows 설치기는 8.3 별칭을 긴 경로로 풀어 영수증에 저장한다.
const resolveOnDisk = process.platform === 'win32' ? fs.realpathSync.native : fs.realpathSync;

function runtimePrefix(platform, home, environment) {
  const paths = platform === 'win32' ? path.win32 : path.posix;
  let prefix = environment.CHIRON_RUNTIME_PREFIX;
  if (prefix) {
    if (!paths.isAbsolute(prefix)) {
      throw new Error('CHIRON_RUNTIME_PREFIX must be an absolute directory.');
    }
  } else if (platform === 'darwin') {
    prefix = paths.join(home, 'Library', 'Application Support', 'CHIRON-runtime');
  } else if (platform === 'win32') {
    const local = environment.LOCALAPPDATA;
    const base = local && paths.isAbsolute(local) ? local : paths.join(home, 'AppData', 'Local');
    prefix = paths.join(base, 'CHIRON-runtime');
  } else if (platform === 'linux') {
    const xdg = environment.XDG_DATA_HOME;
    const base = xdg && paths.isAbsolute(xdg) ? xdg : paths.join(home, '.local', 'share');
    prefix = paths.join(base, 'chiron-runtime');
  } else {
    throw new Error('This operating system does not have a CHIRON runtime location.');
  }
  return prefix;
}

function pythonPath(platform, prefix) {
  const paths = platform === 'win32' ? path.win32 : path.posix;
  return platform === 'win32'
    ? paths.join(prefix, 'venv', 'Scripts', 'python.exe')
    : paths.join(prefix, 'venv', 'bin', 'python');
}

function readReceipt(prefix, name, limit) {
  const file = path.join(prefix, name);
  try {
    if (!fs.lstatSync(file).isFile()) throw new Error();
    const fd = fs.openSync(file, fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW || 0));
    try {
      const stat = fs.fstatSync(fd);
      if (!stat.isFile() || stat.size === 0 || stat.size > limit) throw new Error();
      const body = Buffer.alloc(stat.size);
      let count = 0;
      while (count < body.length) {
        const read = fs.readSync(fd, body, count, body.length - count, null);
        if (read === 0) throw new Error();
        count += read;
      }
      if (fs.readSync(fd, Buffer.alloc(1), 0, 1, null) !== 0) throw new Error();
      return JSON.parse(body.toString('utf8'));
    } finally {
      fs.closeSync(fd);
    }
  } catch {
    throw new Error(`CHIRON has no readable managed ${name}; check the runtime installation.`);
  }
}

function contains(parent, child) {
  const rel = path.relative(parent, child);
  return rel === '' || (!path.isAbsolute(rel) && rel !== '..' && !rel.startsWith(`..${path.sep}`));
}

function absoluteLocation(value) {
  return typeof value === 'string' && path.isAbsolute(value) && !/[\x00-\x1f]/.test(value);
}

function managedDataDirectory(prefix, configured) {
  let root;
  try {
    if (!fs.lstatSync(prefix).isDirectory()) throw new Error();
    root = resolveOnDisk(prefix);
  } catch {
    throw new Error('Install the CHIRON MCP runtime first or check CHIRON_RUNTIME_PREFIX.');
  }
  const owner = readReceipt(root, 'owner.json', 16384);
  const state = readReceipt(root, 'current.json', 32 * 1024 * 1024);
  if (owner?.manager !== MANAGER || !absoluteLocation(owner.prefix) || path.relative(root, owner.prefix) !== '' ||
      state?.manager !== MANAGER || !absoluteLocation(state.data_dir)) {
    throw new Error('CHIRON runtime ownership or data settings are inconsistent; check the installation.');
  }
  let data;
  try {
    if (!fs.lstatSync(state.data_dir).isDirectory()) throw new Error();
    data = resolveOnDisk(state.data_dir);
    if (contains(root, data) || contains(data, root) || !fs.lstatSync(path.join(data, 'public.sqlite3')).isFile()) {
      throw new Error();
    }
  } catch {
    throw new Error('The managed CHIRON public database is unavailable; check the data directory.');
  }
  if (configured) {
    try {
      if (!absoluteLocation(configured) || path.relative(data, resolveOnDisk(configured)) !== '') {
        throw new Error();
      }
    } catch {
      throw new Error('CHIRON_DATA_DIR differs from the managed installation data directory.');
    }
  }
  return data;
}

function publicEnvironment(source) {
  // Pass only process/runtime settings. In particular, private account tokens are not inherited.
  const result = {};
  const keys = new Set([
    'PATH', 'HOME', 'USERPROFILE', 'LOCALAPPDATA', 'APPDATA', 'SYSTEMROOT', 'WINDIR',
    'TEMP', 'TMP', 'TMPDIR', 'LANG', 'LC_ALL', 'LC_CTYPE', 'TZ', 'XDG_DATA_HOME',
    'CHIRON_DATA_DIR', 'CHIRON_FREEZE',
  ]);
  for (const [key, value] of Object.entries(source)) {
    const name = process.platform === 'win32' ? key.toUpperCase() : key;
    if (keys.has(name)) result[name] = value;
  }
  if (result.CHIRON_DATA_DIR && !path.isAbsolute(result.CHIRON_DATA_DIR)) {
    throw new Error('For client plugins CHIRON_DATA_DIR must be absolute.');
  }
  return result;
}

function start() {
  const prefix = runtimePrefix(process.platform, os.homedir(), process.env);
  const executable = pythonPath(process.platform, prefix);
  const environment = publicEnvironment(process.env);
  try {
    fs.accessSync(executable, process.platform === 'win32' ? fs.constants.F_OK : fs.constants.X_OK);
  } catch {
    throw new Error('Install the CHIRON MCP runtime first or set CHIRON_RUNTIME_PREFIX to its directory.');
  }
  environment.CHIRON_DATA_DIR = managedDataDirectory(prefix, environment.CHIRON_DATA_DIR);
  const child = spawn(executable, ['-I', '-m', 'chiron', 'mcp', '--collection'], {
    env: environment, stdio: 'inherit', shell: false, windowsHide: true,
  });
  const terminate = () => child.kill('SIGTERM');
  process.once('SIGTERM', terminate);
  process.once('SIGINT', terminate);
  child.once('error', () => {
    process.stderr.write('CHIRON could not start its managed Python interpreter.\n');
    process.exitCode = 1;
  });
  child.once('close', (code, signal) => {
    process.removeListener('SIGTERM', terminate);
    process.removeListener('SIGINT', terminate);
    process.exitCode = code ?? (signal ? 1 : 0);
  });
}

if (require.main === module) {
  try {
    start();
  } catch (error) {
    process.stderr.write(`CHIRON: ${error.message}\n`);
    process.exitCode = 1;
  }
}
module.exports = { runtimePrefix, pythonPath, publicEnvironment, managedDataDirectory };
