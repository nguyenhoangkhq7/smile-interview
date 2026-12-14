// Production Next build, mocked API responses and a disposable Chromium profile.
import assert from 'node:assert/strict';
import puppeteer from 'puppeteer';

const base = process.argv[2] ?? 'http://127.0.0.1:3217';
const id = 'calibration-result-smoke';
const axes = { question_depth: 3, question_difficulty: 4, evidence_role: 'DIAGNOSTIC', variant_id: 'given' };
const session = {
  schema_version: 2, session_id: id, state_version: 4, is_finished: true, pending_turn: null,
  config: { session_purpose: 'ASSESSMENT', interaction_mode: 'TEXT' }, deadline_at: new Date().toISOString(),
  turns: [{ turn_id: 't1', objective_id: 'java', mode: 'DEBUGGING', question: 'Vì sao bị mất cập nhật?',
    answer: 'Hai luồng đọc cùng giá trị cũ.', action: 'SIMPLIFY', ...axes }],
  report: { termination_reason: 'QUESTION_BUDGET', calibration_version: 'v1', target_seniority: 'SENIOR',
    objectives: [{ objective_id: 'java', skill_id: 'java', claim: 'Phân tích lỗi cập nhật đồng thời',
      target_depth: 3, target_difficulty: 5, assessment: 'INSUFFICIENT_EVIDENCE', jd_evidence_spans: [],
      strengths: [], weaknesses: [], criteria: [{ criterion_id: 'c1', essential: true,
        at_target: 'Giải thích tại sao mất cập nhật.', assessment: 'INSUFFICIENT_EVIDENCE' }],
      evidence: [{ turn_id: 't1', criterion_id: 'c1', observation: 'SUPPORTS', independent: true,
        response_excerpt: 'Hai luồng đọc cùng giá trị cũ.', rationale: 'Chỉ ra lỗi.', performance: 'AT_TARGET', ...axes }] }] },
};

const browser = await puppeteer.launch({ headless: true });
try {
  const page = await browser.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.evaluateOnNewDocument(() => localStorage.setItem('auth-storage', JSON.stringify({
    state: { user: { id: 'test', username: 'Test', role: 'USER' },
      token: `e30.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }))}.fixture`,
      isAuthenticated: true }, version: 0,
  })));
  await page.setRequestInterception(true);
  page.on('request', request => {
    const url = new URL(request.url());
    if (!url.pathname.startsWith('/api/')) return url.origin === base || url.protocol === 'data:'
      ? request.continue() : request.abort();
    return request.respond({ status: 200, contentType: 'application/json', headers: {
      'access-control-allow-origin': base, 'access-control-allow-headers': 'authorization,content-type',
      'access-control-allow-methods': 'GET, OPTIONS', 'access-control-allow-credentials': 'true',
    }, body: JSON.stringify(url.pathname.endsWith('/interview') ? session : { id, status: 'Completed' }) });
  });
  for (const width of [1280, 375]) {
    await page.setViewport({ width, height: 840 });
    await page.goto(`${base}/interview/session/${id}/result`, { waitUntil: 'networkidle0' });
    await page.waitForSelector('#questions', { timeout: 5000 }).catch(async error => {
      console.error(errors, await page.$eval('body', node => node.innerText.slice(0, 400)));
      throw error;
    });
    await page.click('#skills summary');
    const text = await page.$eval('body', node => node.innerText);
    assert.match(text, /L3 · D4 · Chẩn đoán · Mục tiêu L3 · D5/);
    assert.match(text, /Đúng ở lượt chẩn đoán/);
    assert.match(text, /Đạt 0\/1/);
    assert.match(text, /Cấp mục tiêu · SENIOR/);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
    await page.screenshot({ path: `.next/calibrated-result-${width}.png`, fullPage: true });
    await page.reload({ waitUntil: 'networkidle0' });
    await page.waitForSelector('#questions');
    assert.match(await page.$eval('#questions', node => node.innerText), /L3 · D4 · Chẩn đoán · Mục tiêu L3 · D5/);
  }
  assert.deepEqual(errors, []);
  console.log('Calibrated results passed on desktop and mobile.');
} finally {
  await browser.close();
}
