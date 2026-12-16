import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import ts from 'typescript';
import vm from 'node:vm';

const source = readFileSync(new URL('../src/components/features/practice/criterionTask.ts', import.meta.url), 'utf8');
const context = { exports: {} };
vm.runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText, context);
const { criterionTaskFields, studyTitle, suggestedSteps } = context.exports;

test('attach exactly one recheck source and keep distinct review actions', () => {
  const item = { criterionId: 'c', source: { sessionId: 's' }, goal: 'Route', studySteps: ['Route', 'Method', 'Method ', ' ', 'Errors'] };
  assert.deepEqual([...suggestedSteps(item, 'Edited')], ['Method', 'Errors']);
  const origins = criterionTaskFields({ skillId: 'api', objectiveId: 'o' }, item).checklistOrigins;
  assert.equal(origins.length, 1);
  assert.equal(origins[0].sourceSessionId, 's');
  assert.equal(suggestedSteps({ goal: 'Legacy' }, 'Legacy').length, 0);
});
test('shorten the task caption without truncating the saved criterion', () => {
  const caption = studyTitle('REST API', 'Hãy đặc tả ' + 'cấu trúc phản hồi '.repeat(20));
  assert.ok(caption.length <= 96 && caption.endsWith('…'));
  assert.ok(caption.startsWith('Ôn luyện REST API · đặc tả'));
});
