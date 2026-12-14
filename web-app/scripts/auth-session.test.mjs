// Run with: node --test scripts/auth-session.test.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const { NextRequest } = require('next/server');
const src = path.resolve(import.meta.dirname, '../src');

function setup(pathname = '/profile', search = '', {
  fetch = async () => new Response(null, { status: 401 }),
  persistedToken = null,
  visibilityState = 'hidden',
} = {}) {
  const modules = new Map();
  const storage = new Map();
  if (persistedToken) {
    storage.set('auth-storage', JSON.stringify({
      state: { token: persistedToken, user: { id: '1', role: 'USER' }, isAuthenticated: true },
      version: 0,
    }));
  }
  const timers = new Map();
  const intervals = new Set();
  const listeners = new Map();
  const redirects = [];
  const effects = [];
  let timerId = 0;
  let now = Date.now();
  const eventTarget = {
    addEventListener(name, callback) {
      if (!listeners.has(name)) listeners.set(name, new Set());
      listeners.get(name).add(callback);
    },
    removeEventListener(name, callback) {
      const callbacks = listeners.get(name);
      callbacks.delete(callback);
      if (!callbacks.size) listeners.delete(name);
    },
  };
  const sandbox = {
    atob, AbortSignal, Headers, Response, URL, URLSearchParams, fetch,
    Date: class extends Date { static now() { return now; } },
    process: { env: { NEXT_PUBLIC_API_BASE_URL: 'https://api.smile.test' } },
    localStorage: {
      getItem: key => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
      removeItem: key => storage.delete(key),
    },
    window: {
      location: { pathname, search, replace: url => redirects.push(url) },
      ...eventTarget,
    },
    document: {
      visibilityState,
      ...eventTarget,
    },
    setInterval: () => { intervals.add(++timerId); return timerId; },
    clearInterval: id => intervals.delete(id),
    setTimeout: (callback, delay) => { timers.set(++timerId, { callback, delay }); return timerId; },
    clearTimeout: id => timers.delete(id),
  };
  function load(file) {
    if (modules.has(file)) return modules.get(file).exports;
    const module = { exports: {} };
    modules.set(file, module);
    const output = ts.transpileModule(readFileSync(file, 'utf8'), {
      compilerOptions: {
        module: ts.ModuleKind.CommonJS,
        target: ts.ScriptTarget.ES2022,
        jsx: ts.JsxEmit.ReactJSX,
        esModuleInterop: true,
      },
    }).outputText;
    const localRequire = name => {
      if (name === 'react') return { useEffect: callback => effects.push(callback) };
      if (name === 'next/navigation') return { usePathname: () => pathname, useRouter: () => ({ replace() {} }) };
      if (name === 'zustand') {
        return { create: () => initializer => {
          const api = require('zustand/vanilla').createStore(initializer);
          return Object.assign(selector => selector(api.getState()), api);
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
  const monitor = load(path.join(src, 'components/auth/AuthSessionMonitor.tsx')).default;
  return {
    store, session, client, timers, intervals, listeners, redirects, storage, load,
    advance: ms => { now += ms; },
    dispatch: name => { for (const callback of listeners.get(name)) callback(); },
    mount: () => {
      monitor();
      const cleanups = effects.map(effect => effect());
      return () => { for (const cleanup of cleanups) cleanup?.(); };
    },
  };
}

const token = (exp, sub = 'user') => `e30.${Buffer.from(JSON.stringify({ exp, sub })).toString('base64url')}.signature`;
const login = (app, jwt) => app.store.getState().login({ id: '1', role: 'USER' }, jwt);
const settle = () => new Promise(resolve => setImmediate(resolve));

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

test('restored expired access logs out after refresh rejects the session', async () => {
  const refreshes = [];
  const app = setup('/profile', '', {
    persistedToken: token(1),
    fetch: async (url, { credentials }) => {
      refreshes.push([url, credentials]);
      return new Response(null, { status: 401 });
    },
  });
  assert.equal(app.store.getState().isAuthenticated, true);
  const cleanup = app.mount();
  await settle();
  assert.deepEqual(refreshes, [['/api/auth/refresh', 'same-origin']]);
  assert.equal(app.store.getState().isAuthenticated, false);
  assert.equal(JSON.parse(app.storage.get('auth-storage')).state.token, null);
  assert.deepEqual(app.redirects, ['/login']);
  cleanup();
});

test('the monitor refreshes on wakeup and removes its timer and listeners on cleanup', async () => {
  const app = setup();
  login(app, token(Math.floor(Date.now() / 1000) + 120));
  const cleanup = app.mount();
  assert.equal(app.timers.size, 1);
  assert.ok([...app.timers.values()][0].delay <= 60000);
  app.dispatch('focus');
  app.dispatch('visibilitychange');
  assert.equal(app.timers.size, 1);
  app.advance(120000);
  app.dispatch('visibilitychange');
  await settle();
  assert.equal(app.store.getState().token, null);
  login(app, token(Math.floor(Date.now() / 1000) + 360));
  assert.equal(app.timers.size, 1);
  cleanup();
  assert.equal(app.timers.size, 0);
  assert.equal(app.listeners.size, 0);
});

test('the monitor checks the session on focus and refreshes before idle expiry', async () => {
  const heartbeats = [];
  const app = setup('/profile', '', { visibilityState: 'visible' });
  const expires = Math.floor(Date.now() / 1000) + 120;
  login(app, token(expires));
  app.client.defaults.adapter = async config => {
    heartbeats.push(config.url);
    return { status: 200, data: {}, headers: {}, config };
  };
  const cleanup = app.mount();
  assert.equal(app.intervals.size, 1);
  app.dispatch('focus');
  app.dispatch('visibilitychange');
  await settle();
  assert.deepEqual(heartbeats, ['/api/auth/me']);

  app.advance(61000);
  const [refreshTimer] = app.timers.values();
  refreshTimer.callback();
  await settle();
  assert.equal(app.store.getState().token, null);
  cleanup();
  assert.equal(app.intervals.size, 0);
});

test('an expired access token is refreshed once for concurrent API requests', async () => {
  const nextToken = token(Math.floor(Date.now() / 1000) + 3600);
  const refreshes = [];
  const app = setup('/profile', '', {
    fetch: async (url, config) => {
      refreshes.push([url, config]);
      return Response.json({ id: '1', role: 'USER', accessToken: nextToken });
    },
  });
  login(app, token(1));
  const adapter = async config => {
    assert.equal(config.headers.get('Authorization'), `Bearer ${nextToken}`);
    assert.equal(app.client.getUri(config), 'https://api.smile.test/api/v1/resumes');
    return { status: 200, data: [], headers: {}, config };
  };
  await Promise.all([app.client.get('/api/v1/resumes', { adapter }), app.client.get('/api/v1/resumes', { adapter })]);
  assert.equal(refreshes.length, 1);
  assert.equal(refreshes[0][0], '/api/auth/refresh');
  assert.equal(refreshes[0][1].credentials, 'same-origin');
  assert.equal(refreshes[0][1].headers['X-Smile-Session'], '1');
  assert.equal(JSON.parse(app.storage.get('auth-storage')).state.token, nextToken);
  assert.deepEqual(app.redirects, []);
});

test('a protected API returning 401 is retried with the refreshed access token', async () => {
  const expires = Math.floor(Date.now() / 1000) + 3600;
  const oldToken = token(expires);
  const newToken = token(expires + 60);
  const app = setup('/profile', '', {
    fetch: async () => Response.json({ id: '1', role: 'USER', accessToken: newToken }),
  });
  login(app, oldToken);
  const sent = [];
  await app.client.get('/api/v1/resumes', { adapter: async config => {
    const authorization = config.headers.get('Authorization');
    sent.push(authorization);
    if (authorization === `Bearer ${oldToken}`) throw { config, response: { status: 401 } };
    return { status: 200, data: [], headers: {}, config };
  } });
  assert.deepEqual(sent, [`Bearer ${oldToken}`, `Bearer ${newToken}`]);
  assert.deepEqual(app.redirects, []);
});

test('cookie-setting auth calls use the frontend origin and preserve bearer requirements', async () => {
  const app = setup();
  const jwt = token(Math.floor(Date.now() / 1000) + 3600);
  login(app, jwt);
  for (const [action, needsBearer] of [['login', false], ['register', false], ['register-otp', false], ['change-password', true], ['logout-all', true]]) {
    const path = '/api/auth/' + action;
    await app.client.post(path, {}, { adapter: async config => {
      assert.equal(app.client.getUri(config), path);
      assert.equal(config.headers.get('X-Smile-Session'), '1');
      assert.equal(config.headers.get('Authorization'), needsBearer ? `Bearer ${jwt}` : undefined);
      return { status: 200, data: {}, headers: {}, config };
    } });
  }
});

test('the auth proxy forwards the refresh cookie and returns its rotation or removal', async () => {
  const requests = [];
  const rotated = 'smile_refresh_token=rotated; Path=/api/auth; HttpOnly; SameSite=Lax';
  const removed = 'smile_refresh_token=; Path=/api/auth; Max-Age=0; HttpOnly; SameSite=Lax';
  const app = setup('/profile', '', {
    fetch: async (url, config) => {
      requests.push([url.href, config.headers.get('Cookie')]);
      const response = Response.json({}, { status: requests.length === 1 ? 200 : 401 });
      response.headers.append('Set-Cookie', requests.length === 1 ? rotated : removed);
      response.headers.append('Set-Cookie', 'other=ignored');
      return response;
    },
  });
  const { POST } = app.load(path.join(src, 'app/api/auth/[action]/route.ts'));
  const context = { params: Promise.resolve({ action: 'refresh' }) };
  const url = 'https://frontend.smile.test/api/auth/refresh';
  const headers = { 'X-Smile-Session': '1', Cookie: 'theme=dark; smile_refresh_token=old' };
  assert.equal((await POST(new NextRequest(url, { method: 'POST' }), context)).status, 403);
  for (const [status, cookie] of [[200, rotated], [401, removed]]) {
    const response = await POST(new NextRequest(url, { method: 'POST', headers }), context);
    assert.equal(response.status, status);
    assert.deepEqual(response.headers.getSetCookie(), [cookie]);
  }
  assert.deepEqual(requests, Array(2).fill(['https://api.smile.test/api/auth/refresh', 'smile_refresh_token=old']));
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
