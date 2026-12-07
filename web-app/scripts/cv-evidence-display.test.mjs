import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const source = readFileSync(
  new URL('../src/components/features/applications/cvEvidenceDisplay.ts', import.meta.url),
  'utf8',
);
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 },
});
const sandbox = { exports: {} };
vm.runInNewContext(compiled.outputText, sandbox);
const { effectiveAlignment, formatCvQuote, hasDemonstratedTaskEvidence } = sandbox.exports;

test('formatCvQuote strips leading CV header/contact noise and unwraps PDF line breaks', () => {
  const headerPolluted = [
    'NGUYỄN HOÀNG KHANG',
    'FULLSTACK DEVELOPER (INTERN)',
    'Github | LinkedIn',
    'Ho Chi Minh City, Vietnam | nguyenhoangkhq7@gmail.com | +84 385 309 242',
    'SUMMARY',
    'Aspiring Backend/Fullstack Developer with hands-on experience in Java (Spring Boot) and growing exposure to JavaScript.',
  ].join('\n');
  assert.equal(
    formatCvQuote(headerPolluted),
    'Aspiring Backend/Fullstack Developer with hands-on experience in Java (Spring Boot) and growing exposure to JavaScript.',
  );

  const wrappedProse = 'Comfortable\nreading and applying technical documentation in English, with a solid grasp of OOP.';
  assert.equal(
    formatCvQuote(wrappedProse),
    'Comfortable reading and applying technical documentation in English, with a solid grasp of OOP.',
  );

  const bullets = '- Built REST APIs\n- Optimized SQL queries';
  assert.equal(formatCvQuote(bullets), '- Built REST APIs\n- Optimized SQL queries');
});

test('effectiveAlignment reconciles MISSING skills that have demonstrated task evidence', () => {
  const contradicted = {
    jd_skill_id: 'oop',
    semantic_alignment: 'MISSING',
    job_tasks: [{
      task_id: 'oop-1',
      evidence_spans: ['Basic to intermediate knowledge of Java and object-oriented programming (OOP).'],
      cv_review: {
        status: 'SUPPORTED',
        evidence: [{
          kind: 'DEMONSTRATED',
          statement: 'Ứng viên nêu kiến thức OOP trong phần Summary.',
          cv_quote: 'Comfortable\nreading technical docs, with a solid grasp of OOP.',
        }],
        needs_verification: [],
      },
    }],
  };
  assert.equal(hasDemonstratedTaskEvidence(contradicted.job_tasks), true);
  assert.equal(effectiveAlignment(contradicted), 'PARTIAL');

  const unverified = {
    jd_skill_id: 'kafka',
    semantic_alignment: 'MISSING',
    job_tasks: [{
      task_id: 'kafka-1',
      evidence_spans: ['Build Kafka consumers.'],
      cv_review: {
        status: 'NEEDS_VERIFICATION',
        evidence: [],
        needs_verification: ['Xác minh kinh nghiệm Kafka'],
      },
    }],
  };
  assert.equal(hasDemonstratedTaskEvidence(unverified.job_tasks), false);
  assert.equal(effectiveAlignment(unverified), 'MISSING');
});
