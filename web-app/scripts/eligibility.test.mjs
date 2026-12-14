import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { createRequire } from 'node:module';
import test from 'node:test';
import vm from 'node:vm';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/components/features/applications/eligibility/EligibilityPanel.tsx', import.meta.url), 'utf8',
);
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, jsx: ts.JsxEmit.ReactJSX },
});
const sandbox = { exports: {}, require: createRequire(import.meta.url) };
vm.runInNewContext(compiled.outputText, sandbox);
const render = (results, state = 'complete') =>
  renderToStaticMarkup(createElement(sandbox.exports.EligibilityPanel, { report: { state, results } }));

test('shows new categories, group details, escaped evidence and all three outcomes', () => {
  const results = ['group', 'language', 'academic_status', 'certification'].map((type, i) => ({
    type, condition_id: 'C' + i, priority: 'required', jd_quote: 'JD ' + i, cv_quotes: ['<CV>'],
    status: ['met', 'not_met', 'insufficient_evidence', 'met'][i],
    reason: 'Cần đáp ứng ít nhất một điều kiện\n• CKA — Đạt.',
  }));
  const html = render(results);
  for (const label of ['Nhóm điều kiện', 'Ngoại ngữ', 'Tình trạng học tập', 'Chứng chỉ',
    'Không đạt', 'Chưa đủ thông tin', '• CKA — Đạt.', '&lt;CV&gt;']) assert.ok(html.includes(label));
  assert.equal((html.match(/<details/g) ?? []).length, 4);
  assert.doesNotMatch(html, /<CV>|undefined/);
});

test('distinguishes empty, partial and unavailable reports', () => {
  assert.match(render([]), /Các kỹ năng được đối chiếu/);
  assert.match(render([], 'partial'), /chưa được xác minh/);
  assert.match(render([], 'unavailable'), /Chưa thể kiểm tra/);
});
