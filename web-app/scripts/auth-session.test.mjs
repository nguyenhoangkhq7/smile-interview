// Run with: node --test scripts/auth-session.test.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const src = path.resolve(import.meta.dirname, '../src');

function setup(pathname = '/profile', search = '', persistedToken = null) {
  const modules = new Map();
  const storage = new Map();
  if (persistedToken) {
    storage.set('auth-storage', JSON.stringify({
      state: { token: persistedToken, user: { id: '1', role: 'USER' }, isAuthenticated: true }, version: 0,
    }));
  }
  const timers = new Map();
  const intervals = new Map();
  const listeners = new Map();
  const redirects = [];
  const effects = [];
  const refreshCalls = [];
  const heartbeatCalls = [];
  let now = Date.now();
  let timerId = 0;
  const events = {
    addEventListener(name, callback) {
      const callbacks = listeners.get(name) ?? new Set();
      callbacks.add(callback);
      listeners.set(name, callbacks);
    },
    removeEventListener(name, callback) {
      const callbacks = listeners.get(name);
      callbacks?.delete(callback);
      if (!callbacks?.size) listeners.delete(name);
    },
  };
  const sandbox = {
    atob, process, URLSearchParams,
    Date: class extends Date { static now() { return now; } },
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
    window: {
      location: { pathname, search, replace: url => redirects.push(url) },
      ...events,
    },
    document: { visibilityState: 'visible', ...events },
    fetch: async (url, options) => {
      refreshCalls.push({ url, options });
      return { ok: false, status: 401 };
    },
    setTimeout: (callback, delay) => { timers.set(++timerId, { callback, delay }); return timerId; },
    clearTimeout: id => timers.delete(id),
    setInterval: (callback, delay) => { intervals.set(++timerId, { callback, delay }); return timerId; },
    clearInterval: id => intervals.delete(id),
  };
  function load(file) {
    if (modules.has(file)) return modules.get(file).exports;
    const module = { exports: {} };
    modules.set(file, module);
    const output = ts.transpileModule(readFileSync(file, 'utf8'), {
      compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true },
    }).outputText;
    const localRequire = name => {
      if (name === 'react') return { useEffect: callback => { effects.push(callback); } };
      if (name === 'next/navigation') {
        return { usePathname: () => pathname, useRouter: () => ({ replace: url => redirects.push(url) }) };
      }
      if (name === 'zustand') {
        const { createStore } = require('zustand/vanilla');
        return { create: () => initializer => {
          const store = createStore(initializer);
          return Object.assign(selector => selector(store.getState()), store);
        } };
      }
      if (name.startsWith('.') || name.startsWith('@/')) {
        const base = name.startsWith('@/') ? path.join(src, name.slice(2)) : path.resolve(path.dirname(file), name);
        return load(base + '.ts');
      }
      // Ensure Zustand persistence uses this isolated localStorage as well.
      if (name === 'zustand/middleware') {
        const middleware = require(name);
        return { ...middleware, createJSONStorage: () => middleware.createJSONStorage(() => sandbox.localStorage) };
      }
      return require(name);
    };
    vm.runInNewContext(`(function(require, module, exports) { ${output}\n})`, sandbox)(localRequire, module, module.exports);
    return module.exports;
  }
  const store = load(path.join(src, 'store/authStore.ts')).useAuthStore;
  const session = load(path.join(src, 'lib/authSession.ts'));
  const client = load(path.join(src, 'lib/axiosClient.ts')).default;
  client.defaults.adapter = async config => {
    heartbeatCalls.push(config.url);
    return { data: {}, status: 200, config };
  };
  const monitor = load(path.join(src, 'components/auth/AuthSessionMonitor.tsx')).default;
  return { store, session, client, timers, intervals, listeners, redirects, storage, refreshCalls, heartbeatCalls,
    now: () => now,
    advance: ms => { now += ms; },
    trigger: name => listeners.get(name)?.forEach(callback => callback()),
    mount: () => {
      monitor();
      const unmount = effects.map(callback => callback());
      return () => unmount.forEach(cleanup => cleanup?.());
    },
  };
}

const token = (exp, sub = 'user') => `e30.${Buffer.from(JSON.stringify({ exp, sub })).toString('base64url')}.signature`;
const login = (app, jwt) => app.store.getState().login({ id: '1', role: 'USER' }, jwt);
const flush = () => new Promise(resolve => setImmediate(resolve));

test('a notification keeps its result link through login and discards unrelated URL parameters', () => {
  const app = setup('/interview/new', '?profileId=p&jobId=j&next=elsewhere');
  assert.equal(app.session.loginPath(), '/login?profileId=p&jobId=j');
  const loginPage = setup('/login', '?profileId=p&jobId=j');
  assert.equal('/interview/new' + loginPage.session.analysisResultSearch(), '/interview/new?profileId=p&jobId=j');
});

test('expiry decoding rejects malformed/missing expiry and honors the exact boundary', () => {
  const app = setup();
  for (const jwt of ['bad', 'a.@@.b', token(undefined), token('123')]) {
    assert.equal(app.session.getTokenExpiresAt(jwt), null);
  }
  assert.equal(app.session.getTokenExpiresAt(token(123)), 123000);
});

test('restored expired token clears persisted credentials when refresh is rejected', async () => {
  const app = setup('/profile', '', token(1));
  assert.equal(app.store.getState().isAuthenticated, true);
  const cleanup = app.mount();
  await flush();
  assert.equal(app.refreshCalls.length, 1);
  assert.match(app.refreshCalls[0].url, /\/api\/auth\/refresh$/);
  assert.equal(app.refreshCalls[0].options.credentials, 'include');
  assert.equal(app.store.getState().isAuthenticated, false);
  assert.equal(JSON.parse(app.storage.get('auth-storage')).state.token, null);
  assert.deepEqual(app.redirects, ['/login']);
  cleanup();
});

test('idle refresh, wakeup heartbeat, login changes and cleanup use the same session state', async () => {
  const app = setup();
  login(app, token(Math.floor(app.now() / 1000) + 120));
  const cleanup = app.mount();
  assert.equal(app.timers.size, 1);
  assert.equal(app.intervals.size, 1);
  assert.ok([...app.timers.values()][0].delay <= 60000);
  app.trigger('focus');
  app.trigger('visibilitychange');
  await flush();
  assert.deepEqual(app.heartbeatCalls, ['/api/auth/me']);
  assert.equal(app.timers.size, 1);
  app.advance(61000);
  [...app.timers.values()][0].callback();
  await flush();
  assert.equal(app.refreshCalls.length, 1);
  assert.equal(app.store.getState().token, null);
  login(app, token(Math.floor(app.now() / 1000) + 120));
  assert.equal(app.timers.size, 1);
  cleanup();
  assert.equal(app.timers.size, 0);
  assert.equal(app.intervals.size, 0);
  assert.equal(app.listeners.size, 0);
});

test('expired requests are canceled before reaching the server', async () => {
  const app = setup();
  login(app, token(1));
  let requests = 0;
  await assert.rejects(app.client.get('/api/v1/resumes', { adapter: async () => { requests++; } }));
  assert.equal(requests, 0);
  assert.equal(app.store.getState().token, null);
});

test('401 logs out, 403 preserves login, and a late 401 cannot clear a new login', async () => {
  const app = setup();
  const first = token(Math.floor(Date.now() / 1000) + 60);
  const second = token(Math.floor(Date.now() / 1000) + 120, 'other-user');
  const fail = status => config => Promise.reject({ config, response: { status } });
  login(app, first);
  await assert.rejects(app.client.get('/api/v1/sessions/test', { adapter: fail(403) }));
  assert.equal(app.store.getState().token, first);
  await assert.rejects(app.client.get('/api/v1/resumes', { adapter: fail(401) }));
  assert.equal(app.store.getState().token, null);
  login(app, first);
  await assert.rejects(app.client.get('/api/v1/resumes', { adapter: config => {
    login(app, second);
    return fail(401)(config);
  } }));
  assert.equal(app.store.getState().token, second);
  app.store.getState().logout();
  await assert.rejects(app.client.post('/api/auth/login', {}, { adapter: fail(401) }));
  assert.equal(app.redirects.length, 1);
});
