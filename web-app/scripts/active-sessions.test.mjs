import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const src = path.resolve(import.meta.dirname, '../src');

function loadTs(relativePath) {
  const file = path.join(src, relativePath);
  const compiled = ts.transpileModule(readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  }).outputText;
  const mod = { exports: {} };
  vm.runInNewContext(`(function(require, module, exports) { ${compiled}\n})`, { URL })(() => ({}), mod, mod.exports);
  return mod.exports;
}

const {
  classifyActiveSessions,
  hasDistinctJdLabel,
  filterSessionsByTime,
  formatSessionDate,
} = loadTs('components/features/interview/NewInterview/activeSessions.ts');

test('classifyActiveSessions separates unsaved drafts, hides unstarted profile attempts, and keeps real active interviews', () => {
  const items = [
    {
      id: 'draft-assessed-stale-in-progress',
      date: '2026-12-01T07:36:42Z',
      interviewType: 'Technical',
      roleTitle: 'FullStack Developer (Junior, Senior)',
      cvFilename: 'CV_Khang.pdf',
      jdFilename: 'FullStack Developer (Junior, Senior)',
      status: 'In progress',
      hasInterviewRun: false,
      questions: [],
      skillGapResults: [{ jd_skill_id: 'react' }],
      skillGapReport: { degraded: false },
    },
    {
      id: 'draft-uploaded-only',
      date: '2026-12-01T08:00:00Z',
      interviewType: 'Technical',
      roleTitle: 'Backend Developer',
      cvFilename: 'CV_Backend.pdf',
      jdFilename: 'Backend_JD.pdf',
      status: 'Not started',
      hasInterviewRun: false,
      questions: [],
    },
    {
      id: 'profile-attempt-not-started',
      applicationProfileId: 'profile-1',
      applicationProfileTitle: 'Java Backend · VNG',
      applicationProfileCompany: 'VNG',
      attemptNumber: 2,
      date: '2026-12-01T09:00:00Z',
      interviewType: 'Technical',
      roleTitle: 'Java Backend',
      cvFilename: 'CV.pdf',
      jdFilename: 'JD.pdf',
      status: 'Not started',
      hasInterviewRun: false,
      questions: [],
      skillGapResults: [{ jd_skill_id: 'java' }],
      skillGapReport: { degraded: false },
    },
    {
      id: 'profile-attempt-intro-in-progress',
      applicationProfileId: 'profile-1',
      applicationProfileTitle: 'Java Backend · VNG',
      applicationProfileCompany: 'VNG',
      attemptNumber: 1,
      date: '2026-12-01T10:00:00Z',
      interviewType: 'Technical',
      roleTitle: 'Java Backend',
      cvFilename: 'CV.pdf',
      jdFilename: 'JD.pdf',
      status: 'In progress',
      hasInterviewRun: true,
      questions: [{ question: 'Q1', answer: 'A1' }, { question: 'Q2', answer: '' }],
      skillGapResults: [{ jd_skill_id: 'java' }],
      skillGapReport: { degraded: false },
    },
    {
      id: 'completed-session',
      date: '2026-12-01T11:00:00Z',
      interviewType: 'Technical',
      roleTitle: 'DevOps',
      cvFilename: 'CV.pdf',
      jdFilename: 'JD.pdf',
      status: 'Completed',
      hasInterviewRun: true,
      questions: [{ question: 'Q1', answer: 'A1' }],
    },
  ];

  const classified = classifyActiveSessions(items);
  assert.equal(classified.length, 3);
  assert.deepEqual(
    classified.map((item) => [item.sessionId, item.kind, item.stage, item.canDelete, item.answeredCount]),
    [
      ['profile-attempt-intro-in-progress', 'interview', 'INTERVIEWING', false, 1],
      ['draft-uploaded-only', 'draft', 'UPLOADED', true, 0],
      ['draft-assessed-stale-in-progress', 'draft', 'ASSESSED', true, 0],
    ],
  );
  assert.equal(classified[0].applicationProfileCompany, 'VNG');
  assert.equal(classified[0].attemptNumber, 1);
});

test('hasDistinctJdLabel avoids repeating identical roleTitle/jdTitle or fallback placeholders', () => {
  assert.equal(hasDistinctJdLabel('FullStack Developer', 'Fullstack Developer'), false);
  assert.equal(hasDistinctJdLabel('Backend Engineer', '  backend   engineer '), false);
  assert.equal(hasDistinctJdLabel('Backend Engineer', 'jd_text.txt'), false);
  assert.equal(hasDistinctJdLabel('Backend Engineer', ''), false);
  assert.equal(hasDistinctJdLabel('Backend Engineer', 'Backend_JD_CompanyA.pdf'), true);
});

test('filterSessionsByTime filters accurately without counting future dates or rounding errors', () => {
  const now = new Date('2026-12-01T14:00:00+07:00');
  const sessions = [
    { sessionId: 'today', date: '2026-12-01T08:00:00+07:00' },
    { sessionId: 'three-days-ago', date: '2026-11-28T10:00:00+07:00' },
    { sessionId: 'ten-days-ago', date: '2026-11-21T10:00:00+07:00' },
    { sessionId: 'two-months-ago', date: '2026-09-15T10:00:00+07:00' },
    { sessionId: 'future-invalid', date: '2026-12-05T10:00:00+07:00' },
  ];

  assert.deepEqual(filterSessionsByTime(sessions, 'today', now).map((s) => s.sessionId), ['today']);
  assert.deepEqual(filterSessionsByTime(sessions, 'week', now).map((s) => s.sessionId), ['today', 'three-days-ago']);
  assert.deepEqual(
    filterSessionsByTime(sessions, 'month', now).map((s) => s.sessionId),
    ['today', 'three-days-ago', 'ten-days-ago'],
  );
  assert.equal(filterSessionsByTime(sessions, 'all', now).length, 5);
  assert.equal(formatSessionDate('not-a-date'), 'Chưa rõ thời gian');
});
