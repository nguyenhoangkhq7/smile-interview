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
const {
  effectiveAlignment,
  formatCvQuote,
  hasDemonstratedTaskEvidence,
  taskVerificationPoints,
  unifiedCvQuotes,
} = sandbox.exports;

test('formatCvQuote strips leading CV header/contact noise, preserves pipe tech stacks, and unwraps PDF line breaks', () => {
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

  const techStackWithPipes = 'Tech Stack: Java | Spring Boot | MySQL | PostgreSQL\n• Description: Productivity app.';
  assert.equal(
    formatCvQuote(techStackWithPipes),
    'Tech Stack: Java | Spring Boot | MySQL | PostgreSQL\n• Description: Productivity app.',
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

test('unifiedCvQuotes merges and deduplicates skill spans with demonstrated task quotes', () => {
  const skill = {
    jd_skill_id: 'postgresql',
    semantic_alignment: 'MATCH',
    cv_evidence_spans: ['• Databases: MySQL, PostgreSQL, MongoDB'],
    job_tasks: [{
      task_id: 'pg-1',
      evidence_spans: ['Work with PostgreSQL and support schema changes.'],
      cv_review: {
        status: 'PARTIAL',
        evidence: [
          {
            kind: 'DEMONSTRATED',
            statement: 'Làm việc với MySQL và PostgreSQL.',
            cv_quote: '• Databases: MySQL, PostgreSQL, MongoDB',
          },
          {
            kind: 'DEMONSTRATED',
            statement: 'Thảo luận về database schema.',
            cv_quote: '• Contributed to system architecture and\ndatabase schema discussions.',
          },
          {
            kind: 'LIMITATION',
            statement: 'Chưa có kinh nghiệm production.',
            cv_quote: 'Academic project only.',
          },
        ],
        needs_verification: [
          'Khả năng viết các truy vấn cơ bản một cách độc lập.',
          'Khả năng viết các truy vấn cơ bản một cách độc lập.',
          'Kinh nghiệm thay đổi schema trong môi trường sản xuất.',
        ],
      },
    }],
  };

  assert.deepEqual([...unifiedCvQuotes(skill)], [
    '• Databases: MySQL, PostgreSQL, MongoDB',
    '• Contributed to system architecture and database schema discussions.',
  ]);
  assert.deepEqual([...taskVerificationPoints(skill.job_tasks)], [
    'Khả năng viết các truy vấn cơ bản một cách độc lập.',
    'Kinh nghiệm thay đổi schema trong môi trường sản xuất.',
  ]);
});
