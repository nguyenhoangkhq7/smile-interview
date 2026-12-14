import assert from 'node:assert/strict';
import puppeteer from 'puppeteer';

const base = process.argv[2] || 'http://127.0.0.1:3217';
const profileId = 'study-objective-profile';
const source = number => ({ sessionId: `s${number}`, attemptNumber: number, assessedAt: '2026-11-12T10:00:00' });
let phase = 1;
let failNext = false;
const requests = [];
const tasks = [];
const errors = [];
function objective() {
  return { skillId: 'sql', objectiveId: 'objective-a', claim: 'Phân tích truy vấn SQL chậm',
    source: source(phase),
    criteria: Array.from({ length: 5 }, (_, i) => {
      const number = i + 1;
      const kind = number === 1 || (phase > 1 && number === 2) || (phase === 3 && number === 3) ? 'MET'
        : number <= 3 ? 'REVIEW' : 'UNASSESSED';
      const assessed = kind !== 'UNASSESSED';
      return { criterionId: `c${number}`, description: `Tiêu chí ${number}`,
        assessment: kind === 'MET' ? 'DEMONSTRATED_AT_TARGET' : kind === 'REVIEW' ? 'DEMONSTRATED_BELOW_TARGET' : 'NOT_ASSESSED',
        kind, studySteps: number === 2 ? ['Đọc kế hoạch thực thi', 'So sánh chi phí'] : [],
        goal: `Kết quả cần đạt ${number}`, source: assessed ? source(phase) : null, lastAssessment: assessed ? source(phase) : null };
    }) };
}
const browser = await puppeteer.launch({ headless: true });
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1365, height: 1000 });
  page.on('pageerror', error => errors.push(error.message));
  await page.evaluateOnNewDocument(() => localStorage.setItem('auth-storage', JSON.stringify({
    state: { user: { id: 'test', username: 'Test', role: 'USER' },
      token: `e30.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }))}.fixture`, isAuthenticated: true }, version: 0,
  })));
  await page.setRequestInterception(true);
  page.on('request', async request => {
    const url = new URL(request.url());
    if (!url.pathname.startsWith('/api/')) return url.origin === base || url.protocol === 'data:' ? request.continue() : request.abort();
    const send = (body, status = 200) => request.respond({ status, headers: { 'content-type': 'application/json',
      'access-control-allow-origin': base, 'access-control-allow-credentials': 'true',
      'access-control-allow-headers': 'authorization,content-type,x-smile-session', 'access-control-allow-methods': 'POST,GET,OPTIONS' }, body: JSON.stringify(body) });
    if (request.method() === 'OPTIONS') return send({});
    if (url.pathname === '/api/auth/me') return send({ id: 'test', username: 'Test', role: 'USER' });
    if (url.pathname.endsWith('/rechecks')) return send([]);
    if (url.pathname.endsWith('/limits')) return send({ voiceEnabled: true });
    if (url.pathname.endsWith('/knowledge-gaps')) return send({ completedAttempts: phase, weak: [], needsVerification: [],
      notAssessedSkillIds: [], objectiveSuggestions: [objective()] });
    if (url.pathname.endsWith('/tasks') && request.method() === 'POST') {
      const input = JSON.parse(request.postData()); requests.push(input);
      if (failNext) { failNext = false; return send({ message: 'Không lưu được dữ liệu thử nghiệm.' }, 503); }
      const id = tasks.length + 1;
      const task = { id, ...input, gapSourceSkillId: input.gapOrigin.skillId,
        gapSourceObjectiveId: input.gapOrigin.objectiveId, gapSourceSessionId: input.gapOrigin.sessionId,
        gapSourceAttemptNumber: input.gapOrigin.attemptNumber };
      tasks.push({ task, checklist: input.checklist.map((item, index) => ({ id: id * 10 + index,
        ...item, isCompleted: false })), resources: [] });
      return send(task, 201);
    }
    if (url.pathname.endsWith('/study-plan')) return send({ plan: { title: 'Kế hoạch SQL', description: null,
      targetCompletionPercent: 80, targetDate: null, sourceSessionId: null },
      progress: { done: 0, total: tasks.length, percent: tasks.length ? 0 : null, meetsTarget: false }, tasks });
    return send({ id: profileId, title: 'Kế hoạch SQL', roleTitle: 'Backend Developer', jdOnly: false,
      createdAt: '2026-11-12T09:00:00', skills: [{ id: 'sql', name: 'SQL' }],
      attempts: Array.from({ length: phase }, (_, i) => ({ id: `s${i + 1}`, number: i + 1, status: 'Completed', answeredCount: 3 })) });
  });
  const waitText = text => page.waitForFunction(text => document.body.innerText.includes(text), {}, text);
  const clickText = async (selector, text) => {
    await page.waitForFunction(({ selector, text }) => [...document.querySelectorAll(selector)].some(el => el.textContent.trim() === text), {}, { selector, text });
    await page.evaluate(({ selector, text }) => [...document.querySelectorAll(selector)].find(el => el.textContent.trim() === text).click(), { selector, text });
  };
  const openDraft = async () => {
    if (!await page.$('[role="dialog"]')) {
      await waitText('Gợi ý ôn tập');
      await page.evaluate(() => [...document.querySelectorAll('button')].find(el => el.innerText.includes('Gợi ý ôn tập')).click());
    }
    await clickText('article button', 'Thêm đầu việc');
    await page.waitForSelector('input[name="criterion"]', { visible: true });
  };
  const checked = () => page.$$eval('input[name="criterion"]', els => els.map(el => el.checked));
  await page.goto(`${base}/practice/${profileId}`, { waitUntil: 'networkidle0' });
  await openDraft();
  assert.deepEqual(await checked(), [false, true, false, false, false]);
  await waitText('Đọc kế hoạch thực thi');
  assert.equal(await page.$eval('[role="dialog"] textarea', el => el.checkVisibility()), false);
  await page.click('input[aria-label="Ôn Kết quả cần đạt 4"]');
  assert.deepEqual(await checked(), [false, false, false, true, false]);
  await clickText('[role="dialog"] button', 'Hủy');
  await page.waitForFunction(() => !document.querySelector('input[name="criterion"]'));
  assert.equal(requests.length, 0);

  await openDraft();
  assert.deepEqual(await checked(), [false, true, false, false, false]);
  await page.click('[aria-label="Sửa nội dung Kết quả cần đạt 2"]');
  const editor = '[aria-label="Nội dung checklist Kết quả cần đạt 2"]';
  await page.focus(editor);
  await page.keyboard.down('Control');
  await page.keyboard.press('KeyA');
  await page.keyboard.up('Control');
  await page.keyboard.press('Backspace');
  await page.type(editor, 'Tiêu chí 2 đã chỉnh');
  await page.click('[aria-label="Sửa nội dung Kết quả cần đạt 2"]');
  await clickText('[role="dialog"] summary', 'Thông tin thêm');
  await waitText('Kết quả cần đạt 2');
  failNext = true;
  await clickText('[role="dialog"] button', 'Tạo đầu việc');
  await waitText('Không tạo được đầu việc. Hãy thử lại.');
  assert.deepEqual(await checked(), [false, true, false, false, false]);
  await clickText('[role="dialog"] button', 'Tạo đầu việc');
  await page.waitForFunction(() => !document.querySelector('[role="dialog"]'));
  assert.equal(tasks.length, 1);
  const saved = requests.at(-1);
  assert.deepEqual(saved.checklist.map(item => item.sourceCriterionId), ['c2', undefined, undefined]);
  assert.deepEqual(saved.checklist.map(item => item.content), ['Tiêu chí 2 đã chỉnh', 'Đọc kế hoạch thực thi', 'So sánh chi phí']);
  assert.equal(saved.gapOrigin.objectiveId, 'objective-a');
  assert.equal(saved.checklist[0].sourceSessionId, 's1');
  assert.equal(saved.referenceUrl, undefined);
  assert.ok(saved.resource.url.includes('/s1/result'));

  phase = 2;
  await page.setViewport({ width: 390, height: 844 });
  await page.reload({ waitUntil: 'networkidle0' });
  await openDraft();
  assert.equal(await page.$('input[aria-label="Ôn Kết quả cần đạt 2"]'), null);
  assert.equal(await page.$eval('input[aria-label="Ôn Kết quả cần đạt 3"]', el => el.checked), true);
  assert.ok(await page.$eval('input[name="criterion"]', el => el.closest('[role="dialog"]').getBoundingClientRect().width <= window.innerWidth));
  await clickText('[role="dialog"] button', 'Hủy');
  assert.deepEqual(errors, []);
  console.log('PASS: single criterion, study steps, optional review, cancellation, retry, provenance and mobile dialog');
} finally {
  await browser.close();
}
