import assert from 'node:assert/strict';
import puppeteer from 'puppeteer';

const base = process.argv[2] || 'http://127.0.0.1:3238';
const profileId = 'study-queue-fixture';
const attempts = [];
const runs = new Map();
const results = new Map();
const started = [];
const statusWrites = [];
let regression = false;
let newRound;
const baseline = { sessionId: 'baseline', attemptNumber: 8, assessedAt: '2026-11-12T10:00:00Z' };
const recent = { sessionId: 'regression', attemptNumber: 11, assessedAt: '2026-11-14T10:00:00Z' };
const interviewStudy = 'button::-p-text(Ôn theo kết quả phỏng vấn)';
const createSelfStudy = 'button::-p-text(Tạo thẻ tự ôn)';
const progressSummary = 'section[aria-label="Tiến độ Kanban"]';
const gapDialog = '[role="dialog"]:has(section[aria-label="Tiêu chí cần ôn"])';
const selfTab = '[role="tab"]::-p-text(Tự ôn)';
const interviewTab = '[role="tab"]::-p-text(Theo kết quả phỏng vấn)';
const queueTrigger = 'button[aria-label^="Hàng đợi kiểm chứng"]';
const queueDialog = '[role="dialog"]:has([aria-label="Đóng hàng đợi kiểm chứng"])';
const startQueue = `${queueDialog} button::-p-text(Kiểm chứng lần lượt)`;
const board = 'section[aria-label="Bảng đầu việc"]';
const boardCard = (column, id) => `${board} section[aria-label="${column}"] [data-task-card-id="${id}"]`;

function card(id, title, recheckState) {
  return {
    task: { id, title, status: 'TODO', sortOrder: id, skillId: 'sql', gapSourceObjectiveId: recheckState ? 'objective' : undefined },
    checklist: recheckState ? [{ id: id * 10, content: `Tiêu chí ${title}`, sourceCriterionId: `criterion-${id}`,
      sortOrder: 0, isCompleted: false, recheckState }] : [],
    resources: [],
  };
}

const cards = [card(1, 'Đọc kế hoạch', 'STUDYING'), card(2, 'Chọn chỉ mục', 'READY'), card(3, 'Tóm tắt tài liệu'), card(4, 'Chuẩn bị môi trường')];
cards[1].task.status = 'IN_PROGRESS';
Object.assign(cards[0].checklist[0], { sourceSessionId: 'baseline', sourceAttemptNumber: 8 });
cards[0].checklist.push({ id: 11, content: 'Đọc tài liệu execution plan', sortOrder: 1, isCompleted: false });
const legacy = card(5, 'Thẻ từ kế hoạch cũ', 'STUDYING');
legacy.task.status = 'DONE';
legacy.checklist = [
  { id: 50, sourceCriterionId: 'criterion-1', isCompleted: true, completedAt: '2026-11-11T10:00:00Z',
    sortOrder: 0, content: 'Đọc kế hoạch' },
  { id: 51, sourceCriterionId: 'criterion-3', isCompleted: true, sortOrder: 1, content: 'Giải thích chi phí' },
];
cards[3].task.status = 'DONE';
cards.push(legacy);
const profile = { id: profileId, title: 'SQL', roleTitle: 'Developer', skills: [{ id: 'sql', name: 'SQL' }], attempts };
const browser = await puppeteer.launch({ headless: true, pipe: true, args: ['--no-sandbox', '--disable-gpu'] });
try {
  const page = await browser.newPage();
  await page.evaluateOnNewDocument(() => localStorage.setItem('auth-storage', JSON.stringify({ version: 0, state: {
    user: { id: 'fixture', username: 'SV', role: 'USER' },
    token: 'e30.' + btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 })) + '.fixture', isAuthenticated: true,
  } })));
  await page.setRequestInterception(true);
  page.on('request', async request => {
    const url = new URL(request.url()), path = url.pathname;
    if (!path.startsWith('/api/')) return url.origin === base || url.protocol === 'data:' ? request.continue() : request.abort();
    const headers = { 'access-control-allow-origin': base, 'access-control-allow-headers': '*', 'access-control-allow-methods': '*' };
    const send = (data, status = 200) => request.respond({ status, headers, contentType: 'application/json', body: JSON.stringify(data) });
    if (request.method() === 'OPTIONS') return send({});
    if (path.endsWith('/limits')) return send({ voiceEnabled: false, maxQuestions: 10, durationSeconds: 900, maxQuestionsPerObjective: 8 });
    if (path.endsWith('/knowledge-gaps')) return send({ completedAttempts: attempts.filter(attempt => attempt.status === 'Completed').length,
      weak: [], needsVerification: [], notAssessedSkillIds: [], objectiveSuggestions: [{
        objectiveId: 'objective', skillId: 'sql', claim: 'Tối ưu truy vấn', source: baseline, criteria: [regression ? {
          criterionId: 'criterion-1', description: 'Đọc kế hoạch thực thi', assessment: 'NEEDS_VERIFICATION',
          kind: 'VERIFY', source: baseline, lastAssessment: recent, goal: 'Giải thích cách truy vấn chọn chỉ mục',
        } : {
          criterionId: 'criterion-4', description: 'So sánh hai truy vấn', assessment: 'NOT_ASSESSED', kind: 'VERIFY',
        }, {
          criterionId: 'criterion-extra', description: 'Đọc thống kê truy vấn', assessment: 'NOT_ASSESSED',
          kind: 'UNASSESSED',
        }],
      }] });
    if (path.endsWith('/tasks') && request.method() === 'POST') {
      newRound = JSON.parse(request.postData());
      const created = card(6, newRound.title, 'STUDYING');
      created.task.status = newRound.status;
      Object.assign(created.checklist[0], newRound.checklist[0]);
      cards.push(created);
      return send(created.task, 201);
    }
    if (path.endsWith('/study-plan')) return send({ plan: {
      title: 'Kế hoạch ôn phỏng vấn Backend', targetCompletionPercent: 80,
      description: 'Tập trung vào SQL và cách chẩn đoán truy vấn chậm.',
    }, tasks: cards,
      progress: { done: cards.filter(({ task }) => task.status === 'DONE').length, total: cards.length, percent: 0 } });
    const studyTask = path.match(/\/tasks\/(\d+)/)?.[1];
    if (studyTask) {
      const current = cards.find(({ task }) => task.id === Number(studyTask));
      if (path.endsWith('/rechecks')) return send(results.get(current.task.id) ?? []);
      if (path.endsWith('/recheck')) return send({ description: current.checklist[0].content, before: null });
      if (request.method() === 'PUT') {
        const body = JSON.parse(request.postData());
        if (path.endsWith(`/tasks/${studyTask}`) || path.endsWith('/position')) {
          statusWrites.push({ taskId: current.task.id, status: body.status });
          current.task.status = body.status;
          return send(current.task);
        }
        if (path.endsWith('/checklist/11')) {
          current.checklist[1].isCompleted = body.isCompleted;
          return send(current.checklist[1]);
        }
        assert.equal(typeof body.recheckReady, 'boolean');
        current.checklist[0].recheckState = body.recheckReady ? 'READY' : 'STUDYING';
        if (body.recheckReady && current.task.status === 'TODO') current.task.status = 'IN_PROGRESS';
        return send(current.checklist[0]);
      }
    }
    if (path.endsWith('/attempts')) {
      const attempt = { id: `recheck-${attempts.length + 1}`, number: attempts.length + 1, status: 'Not started' };
      attempts.push(attempt);
      return send(attempt);
    }
    if (path.endsWith('/practice/plans/' + profileId) || path.endsWith('/application-profiles/' + profileId)) return send(profile);
    const sessionId = path.match(/\/sessions\/([^/]+)/)?.[1];
    if (sessionId && path.endsWith('/' + sessionId)) return send({ id: sessionId, applicationProfileId: profileId, turns: [] });
    if (path.endsWith('/interview')) return runs.has(sessionId) ? send(runs.get(sessionId)) : send({}, 404);
    if (path.endsWith('/start')) {
      const config = JSON.parse(request.postData());
      started.push(config.recheck);
      const current = cards.find(({ task }) => task.id === config.recheck.taskId);
      const item = current.checklist[0];
      const failed = current.task.id === 2 && item.recheckState === 'FOLLOW_UP';
      const assessment = failed ? 'DEMONSTRATED_BELOW_TARGET' : 'DEMONSTRATED_AT_TARGET';
      item.recheckState = failed ? 'STUDYING' : current.task.id === 1 ? 'VERIFIED' : 'FOLLOW_UP';
      item.isCompleted = item.recheckState === 'VERIFIED';
      if (item.isCompleted) {
        current.task.status = 'DONE';
        item.completedAt = '2026-11-13T10:00:00Z';
      }
      attempts.find(attempt => attempt.id === sessionId).status = 'Completed';
      results.set(current.task.id, [{ checklistItemId: item.id, before: null, after: { sessionId, assessment,
        turns: [{ question: 'Tình huống mới', answer: 'Bằng chứng đạt' }] } }]);
      const run = { session_id: sessionId, schema_version: 2, state_version: 1, is_finished: true, config,
        turns: [], report: { objectives: [], recheck_criterion: { assessment }, termination_reason: 'SUFFICIENT_EVIDENCE' } };
      runs.set(sessionId, run);
      return send(run);
    }
    return send([]);
  });

  async function clickText(text) {
    await page.locator(`button::-p-text(${text})`).click();
  }

  async function assertProgress(selfStudy, verification) {
    await clickText('Tiến độ');
    await page.waitForFunction((selector, expected) => {
      const read = name => document.querySelector(`${selector} [role="progressbar"][aria-label="${name}"]`)?.getAttribute('aria-valuetext');
      return read('Việc tự học đã xong') === expected[0] && read('Tiêu chí đã kiểm chứng đạt') === expected[1];
    }, {}, progressSummary, [selfStudy.replace('/', ' trên '), verification.replace('/', ' trên ')]);
    await page.keyboard.press('Escape');
    await page.waitForSelector(progressSummary, { hidden: true });
  }

  await page.setViewport({ width: 1720, height: 900 });
  await page.goto(`${base}/practice/${profileId}`);
  await page.waitForSelector(board);
  assert.equal(await page.$(progressSummary), null);
  const boardFillsViewport = await page.$eval(board, element => {
    const { left, right, top, height } = element.getBoundingClientRect();
    return left < 32 && innerWidth - right < 32 && top < 205 && height > innerHeight * 0.75;
  });
  assert.equal(boardFillsViewport, true, 'The board uses the available width and most of the viewport height');
  await assertProgress('1/2', '0/3');
  await page.waitForSelector(boardCard('Cần làm', 3));
  assert.equal(await page.$eval(selfTab, tab => tab.getAttribute('aria-selected')), 'true');
  assert.equal(await page.$(`${board} [data-task-card-id="1"]`), null);
  await page.waitForSelector('button::-p-text(Xem cách bắt đầu phỏng vấn)');
  assert.equal(await page.$(interviewStudy), null);
  assert.equal(await page.$eval(createSelfStudy, button => button.classList.contains('bg-primary')), true);
  await clickText('Mind Map');
  await page.waitForSelector('section[aria-label="Mind Map"]', { visible: true });
  await clickText('Bảng');
  await page.waitForSelector(boardCard('Cần làm', 3), { visible: true });
  await page.goto(`${base}/practice/${profileId}?task=1`);
  const inspector = '[data-task-inspector]';
  const criterion = `${inspector} section[aria-label="Tiêu chí cần đạt"]`;
  const checklist = `${inspector} section[aria-label="Checklist"]`;
  const markReady = `${inspector} footer button::-p-text(Đã ôn, sẵn sàng kiểm chứng)`;
  await page.waitForSelector(criterion);
  assert.equal(await page.$eval(interviewTab, tab => tab.getAttribute('aria-selected')), 'true');
  const interviewCard = await page.$eval(boardCard('Cần ôn', 1), card => card.textContent);
  assert.match(interviewCard, /Đọc kế hoạch.*SQL/s);
  assert.doesNotMatch(interviewCard, /Ôn theo tiêu chí|Cần ôn|Nguồn · Lượt/);
  assert.match(await page.$eval(criterion, section => section.textContent), /Tiêu chí Đọc kế hoạch.*Nguồn · Lượt 8/s);
  assert.match(await page.$eval(`${inspector} header`, header => header.textContent), /Đọc kế hoạch.*SQL/s);
  assert.equal(await page.$(`${inspector} select`), null);
  assert.equal(await page.$(`${inspector} section[aria-label="Bài luyện"]`), null);
  const sectionOrder = await page.$eval(inspector, element => Array.from(element.querySelectorAll('section[aria-label]'),
    section => section.getAttribute('aria-label')));
  assert.deepEqual(sectionOrder.slice(0, 2), ['Tiêu chí cần đạt', 'Checklist']);
  assert.equal(await page.$eval(`${checklist} [role="progressbar"]`, bar => bar.getAttribute('aria-valuetext')), '0/1 mục hoàn thành');
  assert.equal(await page.$$eval(`${checklist} input[type="checkbox"]`, inputs => inputs.length), 1);
  assert.equal(await page.$eval(markReady, button => button.disabled), true);
  await page.setViewport({ width: 390, height: 844 });
  assert.equal(await page.$eval(markReady, button => {
    const bounds = button.getBoundingClientRect();
    return bounds.left >= 0 && bounds.right <= innerWidth && bounds.bottom <= innerHeight;
  }), true);
  assert.equal(attempts.length, 0);
  await page.locator(`${inspector} footer button::-p-text(Bắt đầu ôn)`).click();
  await page.waitForSelector(boardCard('Đang ôn', 1));
  await page.locator(`${checklist} label::-p-text(Đọc tài liệu execution plan)`).click();
  await page.locator(markReady).click();
  await page.waitForSelector(`${inspector} footer button::-p-text(Phỏng vấn kiểm chứng)`, { visible: true });
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await page.setViewport({ width: 1365, height: 900 });
  assert.match(await page.$eval(boardCard('Chờ kiểm chứng', 1), card => card.textContent), /Chờ kiểm chứng/);
  assert.equal(await page.$eval(`${boardCard('Chờ kiểm chứng', 1)} button[aria-label="Đọc kế hoạch"]`, card => card.draggable), false);
  assert.equal(await page.$(boardCard('Đã kiểm chứng đạt', 1)), null);
  assert.equal(await page.$(`${board} [data-task-card-id="3"]`), null);
  assert.equal(await page.$('button::-p-text(Kiểm chứng lần lượt)'), null);
  await page.locator(queueTrigger).click();
  await page.waitForSelector(queueDialog, { visible: true });
  assert.equal(await page.$eval(startQueue, button => button.disabled), true);
  await page.keyboard.press('Escape');
  await page.waitForSelector(queueDialog, { hidden: true });
  await page.waitForFunction(selector => document.activeElement?.matches(selector), {}, queueTrigger);

  await page.locator('[aria-label="Chọn kiểm chứng Đọc kế hoạch"]').click();
  await page.locator('[aria-label="Chọn kiểm chứng Chọn chỉ mục"]').click();
  await clickText('Mind Map');
  await page.waitForSelector('section[aria-label="Mind Map"]', { visible: true });
  assert.equal(await page.$eval(queueTrigger, button => button.getAttribute('aria-label')), 'Hàng đợi kiểm chứng, 2 thẻ đã chọn');
  await page.locator(queueTrigger).click();
  await page.waitForSelector(queueDialog, { visible: true });
  assert.equal(await page.$$eval(`${queueDialog} input:checked`, inputs => inputs.length), 2);
  assert.equal(await page.$eval(`${queueDialog} [role="status"]`, status => status.textContent), 'Đã chọn 2 thẻ');
  await page.locator(`${queueDialog} [aria-label="Chọn kiểm chứng Chọn chỉ mục"]`).click();
  assert.equal(await page.$eval(`${queueDialog} [role="status"]`, status => status.textContent), 'Đã chọn 1 thẻ');
  await page.locator(`${queueDialog} [aria-label="Chọn kiểm chứng Chọn chỉ mục"]`).click();
  await page.setViewport({ width: 320, height: 844 });
  assert.equal(await page.$eval(startQueue, button => {
    const bounds = button.getBoundingClientRect();
    return bounds.left >= 0 && bounds.right <= innerWidth && bounds.bottom <= innerHeight;
  }), true, 'The mobile queue action is visible without scrolling the list');
  await page.setViewport({ width: 1365, height: 900 });
  await page.locator(`${queueDialog} [aria-label="Mở đầu việc Chọn chỉ mục"]`).click();
  await page.waitForSelector(queueDialog, { hidden: true });
  await page.waitForSelector(inspector, { visible: true });
  assert.match(await page.$eval(`${inspector} header`, header => header.textContent), /Chọn chỉ mục/);
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await page.locator(queueTrigger).click();
  await page.locator(startQueue).click();
  await page.waitForFunction(() => location.pathname.endsWith('/recheck-1'));
  await page.goto(`${base}/practice/${profileId}?task=1`);
  await page.waitForSelector(inspector, { visible: true });
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  assert.match(await page.$eval(queueTrigger, button => button.getAttribute('aria-label')), /có phiên đang mở/);
  await page.locator(queueTrigger).click();
  await page.waitForSelector(`${queueDialog} button::-p-text(Bỏ lượt chưa bắt đầu)`, { visible: true });
  await page.locator(`${queueDialog} button::-p-text(Tiếp tục phiên đang mở)`).click();
  await page.waitForFunction(() => location.pathname.endsWith('/recheck-1'));
  await page.reload();
  await clickText('Bắt đầu kiểm chứng');
  await page.waitForFunction(() => location.search.includes('recheck=recheck-1'));
  await page.waitForFunction(() => document.activeElement?.id === 'checklist-10');
  assert.equal(await page.$eval(`${criterion} details`, details => details.open), true);
  await clickText('Kiểm chứng thẻ tiếp theo');
  await page.waitForFunction(() => location.pathname.endsWith('/recheck-2'));
  await clickText('Bắt đầu kiểm chứng');
  await page.waitForFunction(() => location.search.includes('recheck=recheck-2'));
  await page.waitForSelector(`${inspector} footer button::-p-text(Kiểm chứng thêm)`, { visible: true });
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await assertProgress('1/2', '1/3');
  await page.waitForSelector(boardCard('Đã kiểm chứng đạt', 1));
  assert.match(await page.$eval(boardCard('Chờ kiểm chứng', 2), card => card.textContent), /Cần xác nhận thêm/);
  await page.locator(selfTab).click();
  assert.match(await page.$eval(boardCard('Cần làm', 3), card => card.textContent), /Tự học/);
  assert.equal(await page.$(queueTrigger), null);
  await page.locator('[aria-label="Tóm tắt tài liệu"]').click();
  assert.equal(await page.$eval(`${inspector} select`, select => select.disabled), false);
  await page.locator(`${inspector} footer button::-p-text(Đánh dấu hoàn thành)`).click();
  await page.waitForSelector(boardCard('Đã hoàn thành', 3));
  assert.equal(await page.$(criterion), null);
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await assertProgress('2/2', '1/3');
  await page.waitForSelector(interviewStudy, { visible: true });
  assert.equal(await page.$eval(interviewStudy, button => button.classList.contains('bg-primary')), true);
  assert.equal(await page.$eval(createSelfStudy, button => button.classList.contains('bg-primary')), false);
  await page.locator(createSelfStudy).click();
  await page.waitForSelector('[role="dialog"] select[name="skill"]');
  assert.equal(await page.$('[role="dialog"] select[name="criterion"]'), null);
  await clickText('Hủy');
  await page.locator(interviewStudy).click();
  assert.equal(await page.$eval(interviewTab, tab => tab.getAttribute('aria-selected')), 'true');
  await page.waitForSelector(gapDialog, { visible: true });
  await page.waitForSelector('section[aria-label="Tiêu chí cần ôn"] article', { visible: true });
  assert.equal(await page.$('section[aria-label="Tiêu chí cần ôn"] button[aria-label^="Mở đầu việc"]'), null);
  await page.locator('button::-p-text(Chọn tiêu chí khác)').click();
  await page.waitForSelector('[role="dialog"] select[name="criterion"]');
  assert.equal(await page.$('[role="dialog"] select[name="skill"]'), null);
  assert.match(await page.$eval('[role="dialog"] select[name="criterion"]', select => select.textContent), /Đọc thống kê truy vấn/);
  await clickText('Hủy');
  await page.locator(`${gapDialog} button[aria-label="Đóng"]`).click();
  await page.waitForSelector(gapDialog, { hidden: true });
  assert.ok(await page.$(boardCard('Đã kiểm chứng đạt', 1)));
  assert.equal(await page.$(`${board} [data-task-card-id="3"]`), null);
  assert.ok(await page.$('[aria-label="Chọn kiểm chứng Chọn chỉ mục"]'));
  assert.deepEqual(started, [{ taskId: 1, checklistItemId: 10 }, { taskId: 2, checklistItemId: 20 }]);
  regression = true;
  await page.setViewport({ width: 320, height: 844 });
  await page.goto(`${base}/practice/${profileId}`);
  await page.waitForSelector(interviewStudy, { visible: true });
  for (const selector of [interviewStudy, createSelfStudy]) {
    assert.equal(await page.$eval(selector, control => {
      const bounds = control.getBoundingClientRect();
      return bounds.left >= 0 && bounds.right <= innerWidth;
    }), true, 'Both actions fit on a narrow screen');
  }
  assert.equal(await page.$eval(interviewTab, tab => tab.getAttribute('aria-selected')), 'true');
  const columnPositions = await page.$$eval(`${board} > section`,
    columns => columns.map(column => ({ left: column.offsetLeft, top: column.offsetTop })));
  assert.equal(columnPositions.length, 4);
  assert.ok(columnPositions.every((column, index) => column.left === columnPositions[0].left
    && (index === 0 || column.top > columnPositions[index - 1].top)), 'Columns stack vertically on mobile');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
  const boardTop = await page.$eval(board, element => element.getBoundingClientRect().top + scrollY);
  await page.focus(interviewStudy);
  await page.keyboard.press('Enter');
  await page.waitForSelector('section[aria-label="Tiêu chí cần ôn"] article', { visible: true });
  assert.match(await page.$eval('section[aria-label="Tiêu chí cần ôn"]', el => el.innerText),
    /Cần kiểm chứng thêm.*Có đánh giá mới.*Giải thích cách truy vấn chọn chỉ mục.*Xem kết quả lượt 11/s);
  assert.equal(await page.$eval('[aria-label="Mở đầu việc Đọc kế hoạch"]', button => button.textContent.trim()), 'Mở đợt trước');
  assert.equal(await page.$eval(gapDialog, dialog => {
    const bounds = dialog.getBoundingClientRect();
    return bounds.left >= 0 && bounds.right <= innerWidth && bounds.top >= 0 && bounds.bottom <= innerHeight;
  }), true, 'The recommendations dialog fits the mobile viewport');
  assert.equal(await page.$eval(board, element => element.getBoundingClientRect().top + scrollY), boardTop,
    'Opening recommendations does not move the board');
  await page.locator('[aria-label="Tạo đợt ôn mới cho Tối ưu truy vấn"]').click();
  await page.locator('[role="dialog"] select::-p-aria(Cột trên bảng)').fill('IN_PROGRESS');
  await page.locator('[role="dialog"] button::-p-text(Tạo đầu việc)').click();
  await page.waitForSelector(boardCard('Đang ôn', 6));
  await page.waitForSelector(gapDialog, { hidden: true });
  assert.equal(newRound.checklist[0].sourceCriterionId, 'criterion-1');
  assert.equal(newRound.checklist[0].sourceSessionId, 'regression');
  assert.equal(newRound.gapOrigin.sessionId, 'regression');
  await assertProgress('2/2', '0/3');
  await page.waitForSelector(boardCard('Đã kiểm chứng đạt', 1));
  await page.locator(interviewStudy).click();
  await page.waitForSelector('article::-p-text(Đã thêm đầu việc)');
  assert.equal(await page.$('[aria-label="Tạo đợt ôn mới cho Tối ưu truy vấn"]'), null);
  await page.locator(`${gapDialog} button[aria-label="Đóng"]`).click();
  await page.waitForSelector(gapDialog, { hidden: true });
  await page.locator('[aria-label="Chọn kiểm chứng Chọn chỉ mục"]').click();
  await page.locator(queueTrigger).click();
  await page.locator(startQueue).click();
  await page.waitForFunction(() => location.pathname.endsWith('/recheck-3'));
  await clickText('Bắt đầu kiểm chứng');
  await page.waitForFunction(() => location.search.includes('recheck=recheck-3'));
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await page.waitForSelector(boardCard('Đang ôn', 2));
  assert.equal(await page.$(boardCard('Đã kiểm chứng đạt', 2)), null);
  const acceptsDrop = await page.evaluate(async (sourceSelector, destinationSelector) => {
    const source = document.querySelector(sourceSelector);
    const destination = document.querySelector(destinationSelector);
    const dataTransfer = new DataTransfer();
    const drag = (element, type) => element.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer }));
    drag(source, 'dragstart');
    await new Promise(resolve => requestAnimationFrame(resolve));
    const accepted = !drag(destination, 'dragover');
    drag(destination, 'drop');
    drag(source, 'dragend');
    return accepted;
  }, `${boardCard('Đang ôn', 2)} button[draggable="true"]`, `${board} section[aria-label="Đã kiểm chứng đạt"]`);
  assert.equal(acceptsDrop, false, 'A card cannot be dragged into the verified column');
  assert.deepEqual(statusWrites, [{ taskId: 1, status: 'IN_PROGRESS' }, { taskId: 3, status: 'DONE' }]);
  await page.locator('summary::-p-text(Thẻ cũ đã đóng)').click();
  await page.locator('a::-p-text(Thẻ từ kế hoạch cũ)').click();
  await page.waitForSelector(criterion);
  assert.equal(await page.$$eval(`${criterion} li`, items => items.length), 2);
  assert.equal(await page.$$eval(`${criterion} button`, buttons => buttons.filter(button => button.textContent === 'Kiểm chứng').length), 2);
  await page.locator(`${criterion} #checklist-51 button::-p-text(Kiểm chứng)`).click();
  await page.waitForFunction(() => location.pathname.endsWith('/recheck-4'));
  assert.equal(new URL(page.url()).search, '?task=5&item=51');
  console.log('PASS full-width desktop board, mobile layout, progress and recommendation dialogs, separate tracks, recheck, and history');
} finally {
  await browser.close();
}
