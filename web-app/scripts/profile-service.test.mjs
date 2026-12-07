// Run with: node --test scripts/profile-service.test.mjs
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const require = createRequire(import.meta.url);
const src = path.resolve(import.meta.dirname, '../src');

function loadModule(relativePath, stubs = {}) {
  const file = path.join(src, relativePath);
  const compiled = ts.transpileModule(readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  }).outputText;

  const mod = { exports: {} };
  const localRequire = (id) => {
    if (id in stubs) return stubs[id];
    return require(id);
  };

  vm.runInNewContext(
    `(function(require, module, exports) { ${compiled}\n})`,
    { URL, TextEncoder, process, Promise }
  )(localRequire, mod, mod.exports);

  return mod.exports;
}

function setupProfileService(responses = {}) {
  const calls = [];
  const accessTokens = [];
  const axiosStub = {
    __esModule: true,
    API_BASE_URL: 'http://localhost:8081',
    default: {
      get: async (url) => {
        calls.push(['GET', url]);
        if (url in responses) {
          const val = responses[url];
          if (val instanceof Error) throw val;
          return { data: val };
        }
        return { data: [] };
      },
      put: async (url, body) => {
        calls.push(['PUT', url, body]);
        return { data: responses[url] ?? body };
      },
      post: async (url, body) => {
        calls.push(['POST', url, body]);
        return { data: responses[url] ?? {} };
      },
      postForm: async (url, formData) => {
        calls.push(['POST_FORM', url, formData]);
        return { data: responses[url] ?? {} };
      },
      delete: async (url) => {
        calls.push(['DELETE', url]);
        return { data: {} };
      },
    },
  };

  const serviceMod = loadModule('services/profileService.ts', {
    '@/lib/axiosClient': axiosStub,
    '@/store/authStore': {
      useAuthStore: { getState: () => ({ setAccessToken: token => accessTokens.push(token) }) },
    },
    '@/services/cvJdMatching': {
      documentUploadError: (err) => {
        if (err?.response?.status === 422 && err.response.data?.message) {
          return { field: err.response.data.field ?? 'cv', message: err.response.data.message };
        }
        return null;
      },
    },
  });

  return { ...serviceMod, calls, accessTokens };
}

test('resolveAvatarUrl resolves relative backend paths and ignores empty values', () => {
  const { resolveAvatarUrl } = setupProfileService();
  assert.equal(resolveAvatarUrl(null), null);
  assert.equal(resolveAvatarUrl('   '), null);
  assert.equal(resolveAvatarUrl('/uploads/avatars/a.png'), 'http://localhost:8081/uploads/avatars/a.png');
  assert.equal(resolveAvatarUrl('uploads/avatars/a.png'), 'http://localhost:8081/uploads/avatars/a.png');
  assert.equal(resolveAvatarUrl('https://cdn.example.com/a.png'), 'https://cdn.example.com/a.png');
});

test('externalResumePdfUrl excludes placeholder /uploads/resumes paths and accepts real HTTP(S) URLs', () => {
  const { externalResumePdfUrl } = setupProfileService();
  assert.equal(externalResumePdfUrl(null), null);
  assert.equal(externalResumePdfUrl('/uploads/resumes/cv.pdf'), null);
  assert.equal(
    externalResumePdfUrl('https://bucket.s3.ap-southeast-1.amazonaws.com/resumes/managed/123'),
    'https://bucket.s3.ap-southeast-1.amazonaws.com/resumes/managed/123'
  );
});

test('userInitials and exceedsPasswordByteLimit handle edge cases accurately', () => {
  const { userInitials, exceedsPasswordByteLimit } = setupProfileService();
  assert.equal(userInitials(''), 'U');
  assert.equal(userInitials('Khang'), 'KH');
  assert.equal(userInitials('Nguyễn Hoàng Khang'), 'NK');
  assert.equal(exceedsPasswordByteLimit('a'.repeat(72)), false);
  assert.equal(exceedsPasswordByteLimit('a'.repeat(73)), true);
  assert.equal(exceedsPasswordByteLimit('mậ'.repeat(25)), true); // multi-byte UTF-8
});

test('apiErrorMessage extracts 422 document validation and API error messages', () => {
  const { apiErrorMessage } = setupProfileService();
  assert.equal(
    apiErrorMessage({ response: { status: 422, data: { field: 'cv', message: 'Nội dung này có vẻ là JD.' } } }, 'fallback'),
    'Nội dung này có vẻ là JD.'
  );
  assert.equal(
    apiErrorMessage({ response: { status: 400, data: { message: 'Mật khẩu hiện tại không chính xác.' } } }, 'fallback'),
    'Mật khẩu hiện tại không chính xác.'
  );
  assert.equal(apiErrorMessage(new Error('network'), 'fallback'), 'fallback');
});

test('changePassword saves the access token issued for the new session', async () => {
  const path = '/api/auth/change-password';
  const { profileService, calls, accessTokens } = setupProfileService({ [path]: { accessToken: 'new-access' } });
  const payload = { currentPassword: 'existing-password', newPassword: 'new-password', confirmPassword: 'new-password' };
  await profileService.changePassword(payload);
  assert.deepEqual(calls, [['POST', path, payload]]);
  assert.deepEqual(accessTokens, ['new-access']);
});
