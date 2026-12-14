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
let nextSelfStudyId = 7;
const baseline = { sessionId: 'baseline', attemptNumber: 8, assessedAt: '2026-11-12T10:00:00Z' };
const recent = { sessionId: 'regression', attemptNumber: 11, assessedAt: '2026-11-14T10:00:00Z' };
const interviewStudy = 'button::-p-text(Gợi ý ôn tập)';
const createSelfStudy = 'button::-p-text(Tạo thẻ tự ôn)';
const taskForm = 'form:has(input[placeholder="Nhập tên thẻ"])';
const progressSummary = 'section[aria-label="Tiến độ Kanban"]';
const gapDialog = '[role="dialog"]:has(section[aria-label="Tiêu chí cần ôn"])';
const queueTrigger = 'button[aria-label="Kiểm chứng"], button[aria-label^="Kiểm chứng,"]';
const queueDialog = '[role="dialog"]:has([aria-label="Đóng kiểm chứng"])';
const startQueue = `${queueDialog} button::-p-text(Chuẩn bị kiểm chứng)`;
const board = 'section[aria-label="Bảng đầu việc"]';
const mindMap = 'section[aria-label="Mind Map"]';
const coverage = 'section[aria-label="Phạm vi đánh giá"]';
const mapCard = id => `${mindMap} [data-task-id="${id}"] > button:first-child`;
const boardCard = (column, id) => `${board} section[aria-label="${column}"] [data-task-card-id="${id}"]`;
const readyColumn = `${board} section[aria-label="Chờ kiểm chứng"]`;
const verifyButton = `${readyColumn} button[aria-expanded="false"][aria-controls]`;
const cancelSelection = `${readyColumn} button[aria-expanded="true"][aria-controls]`;
const startBoard = `${readyColumn} button::-p-text(Chuẩn bị kiểm chứng)`;
const resumeBoard = `${readyColumn} button::-p-text(Tiếp tục phiên đang mở)`;
const boardSelection = `${readyColumn} input[type="checkbox"]`;
const selectBoardCard = title => `${boardSelection}[aria-label="Chọn kiểm chứng ${title}"]`;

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
const assessedSkills = new Map([['sql', 'DEMONSTRATED_BELOW_TARGET'], ['java', 'DEMONSTRATED_AT_TARGET'], ['git', 'INSUFFICIENT_EVIDENCE']]);
const unassessedSkills = ['docker', 'react', 'redis', 'kubernetes', 'python', 'postgresql', 'mongodb', 'spring_boot', 'typescript', 'linux', 'aws', 'nginx'];
const skillIds = [...assessedSkills.keys(), ...unassessedSkills];
const profile = { id: profileId, title: 'SQL', roleTitle: 'Developer', createdAt: baseline.assessedAt,
  skills: skillIds.map(id => ({ id, name: id })), attempts };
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
    const headers = { 'access-control-allow-origin': base, 'access-control-allow-credentials': 'true', 'access-control-allow-headers': 'authorization,content-type', 'access-control-allow-methods': 'GET,POST,PUT,DELETE,OPTIONS' };
    const send = (data, status = 200) => request.respond({ status, headers, contentType: 'application/json', body: JSON.stringify(data) });
    if (request.method() === 'OPTIONS') return send({});
    const completedAttempts = attempts.filter(attempt => attempt.status === 'Completed').length;
    if (path.endsWith('/limits')) return send({ voiceEnabled: false, maxQuestions: 10, durationSeconds: 900, maxQuestionsPerObjective: 8 });
    if (path.endsWith('/knowledge-gaps')) return send({ completedAttempts,
      weak: [], needsVerification: [], notAssessedSkillIds: completedAttempts ? unassessedSkills : skillIds, objectiveSuggestions: [{
        objectiveId: 'objective', skillId: 'sql', claim: 'Tối ưu truy vấn', source: baseline, criteria: [regression ? {
          criterionId: 'criterion-1', description: 'Đọc kế hoạch thực thi', assessment: 'NEEDS_VERIFICATION',
          kind: 'VERIFY', source: baseline, lastAssessment: recent, goal: 'Giải thích cách truy vấn chọn chỉ mục',
        } : {
          criterionId: 'criterion-4', description: 'So sánh hai truy vấn', goal: 'So sánh hai truy vấn', assessment: 'NOT_ASSESSED', kind: 'VERIFY',
        }, {
          criterionId: 'criterion-extra', description: 'Đọc thống kê truy vấn', goal: 'Đọc thống kê truy vấn', assessment: 'NOT_ASSESSED',
          kind: 'UNASSESSED',
        }],
      }] });
    if (path.endsWith('/tasks') && request.method() === 'POST') {
      const input = JSON.parse(request.postData());
      const created = card(input.gapOrigin ? 6 : nextSelfStudyId++, input.title, input.gapOrigin ? 'STUDYING' : undefined);
      Object.assign(created.task, { status: input.status, skillId: input.skillId, parentTaskId: input.parentTaskId });
      if (input.gapOrigin) {
        newRound = input;
        Object.assign(created.checklist[0], input.checklist[0]);
      }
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
      if (path.endsWith('/recheck')) return send({ description: current.checklist[0].content, goal: current.checklist[0].content, before: null });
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
    if (path.endsWith('/practice/plans/' + profileId)) return send(profile);
    if (path.endsWith('/application-profiles/' + profileId)) return send({ ...profile, analysis: {},
      skills: skillIds.map(id => ({ jd_skill_id: id, semantic_alignment: 'MATCH' })) });
    if (path.endsWith('/competency')) return send({ completedAttempts, incompatibleAssessments: 0,
      skills: skillIds.map(skillId => {
        const assessment = completedAttempts && assessedSkills.get(skillId) || 'NOT_ASSESSED';
        const objectives = assessment === 'NOT_ASSESSED' ? [] : [{ id: `${skillId}-task`, claim: skillId, assessment,
          lastChecked: baseline, lastAssessment: baseline, criteria: [] }];
        return { skillId, assessment, baselineAlignment: 'MATCH', objectives };
      }) });
    const sessionId = path.match(/\/sessions\/([^/]+)/)?.[1];
    if (sessionId && path.endsWith('/' + sessionId)) return send({ id: sessionId, applicationProfileId: profileId, turns: [] });
    if (path.endsWith('/interview')) return runs.has(sessionId) ? send(runs.get(sessionId)) : send({}, 404);
    if (path.endsWith('/candidate-intent')) return send({ intent: 'ANSWER' });
    if (path.endsWith('/start') || path.endsWith('/respond')) {
      const run = runs.get(sessionId);
      const config = run?.config ?? JSON.parse(request.postData());
      const attempt = attempts.find(attempt => attempt.id === sessionId);
      if (path.endsWith('/start')) {
        started.push(config.recheck);
        attempt.recheck = config.recheck;
        if (sessionId === 'recheck-1') {
          attempt.status = 'In progress';
          const active = { session_id: sessionId, schema_version: 2, state_version: 1, is_finished: false, config,
            deadline_at: new Date(Date.now() + 300_000).toISOString(), turns: [],
            pending_turn: { turn_id: 'first', objective_id: 'objective', mode: 'DEBUGGING', question: 'Bạn đọc kế hoạch truy vấn ra sao?' },
            report: { objectives: [], termination_reason: null } };
          runs.set(sessionId, active);
          return send(active);
        }
      }
      const current = cards.find(({ task }) => task.id === config.recheck.taskId);
      const item = current.checklist[0];
      const failed = current.task.id === 2 && item.recheckState === 'FOLLOW_UP';
      const assessment = failed ? 'DEMONSTRATED_BELOW_TARGET' : 'DEMONSTRATED_AT_TARGET';
      item.recheckState = failed ? 'STUDYING' : current.task.id === 1 ? 'VERIFIED' : 'FOLLOW_UP';
      if (failed) current.task.status = 'TODO';
      item.isCompleted = item.recheckState === 'VERIFIED';
      if (item.isCompleted) {
        current.task.status = 'DONE';
        item.completedAt = '2026-11-13T10:00:00Z';
      }
      attempt.status = 'Completed';
      const before = current.task.id === 2 ? { sessionId: 'baseline', assessment: 'DEMONSTRATED_BELOW_TARGET',
        turns: [{ question: 'Tình huống ban đầu', answer: 'Tạo chỉ mục cho cột lọc' }] } : null;
      results.set(current.task.id, [{ checklistItemId: item.id, before, after: { sessionId, assessment,
        turns: [{ question: 'Tình huống mới', answer: 'Bằng chứng đạt', code: 'SELECT 1;' }] } }, ...(results.get(current.task.id) ?? [])]);
      const finished = { session_id: sessionId, schema_version: 2, state_version: run ? 2 : 1, is_finished: true, config,
        turns: [], report: { objectives: [], recheck_criterion: { assessment }, termination_reason: 'SUFFICIENT_EVIDENCE' } };
      runs.set(sessionId, finished);
      return send(finished);
    }
    return send([]);
  });

  async function clickText(text) {
    await page.locator(`button::-p-text(${text})`).click();
  }

  async function acceptsCardDrop(source, destination) {
    return page.evaluate(async (sourceSelector, destinationSelector) => {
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
    }, source, destination);
  }

  async function waitForSetup(taskId, itemId) {
    await page.waitForFunction((id, task, item) => location.pathname === `/interview/recheck/${id}`
      && location.search === `?task=${task}&item=${item}`, {}, profileId, taskId, itemId);
    await page.waitForSelector('h1::-p-text(Kiểm chứng lại tiêu chí)');
  }

  async function assertProgress(selfStudy, verification) {
    await clickText('Tiến độ');
    await page.waitForSelector('[role="progressbar"][aria-label="Tổng tiến độ kế hoạch"]');
    assert.equal(await page.$eval('[role="progressbar"][aria-label="Tổng tiến độ kế hoạch"]',
      element => element.getAttribute('aria-valuenow')), String(cards.filter(card => card.task.status === 'DONE').length));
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
  await page.waitForSelector('[data-task-card-id="3"]');
  assert.equal(await page.$('[aria-label="Luồng ôn luyện"]'), null);
  const stage = value => board + ' [data-stage="' + value + '"]';
  const source = id => '[data-task-card-id="' + id + '"] > button[draggable="true"]';
  async function checkGhosts(id, expected) {
    const selector = source(id);
    const targets = await page.evaluate(async selector => {
      const button = document.querySelector(selector);
      const dataTransfer = new DataTransfer();
      const dispatch = type => button.dispatchEvent(new DragEvent(type, { bubbles: true, cancelable: true, dataTransfer }));
      dispatch('dragstart');
      await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)));
      const columns = Array.from(document.querySelectorAll('[data-ghost]'), ghost => ghost.closest('[data-stage]').dataset.stage);
      dispatch('dragend');
      return columns;
    }, selector);
    assert.deepEqual(targets, expected);
    await page.waitForSelector('[data-ghost]', { hidden: true });
  }
  await checkGhosts(3, ['IN_PROGRESS', 'DONE']);
  await checkGhosts(1, ['IN_PROGRESS']);
  await checkGhosts(2, ['IN_PROGRESS']);
  assert.equal(await acceptsCardDrop(source(3), stage('READY')), false);
  assert.equal(await acceptsCardDrop(source(1), stage('READY')), false);
  assert.equal(await acceptsCardDrop(source(1), stage('DONE')), false);
  assert.equal(await acceptsCardDrop(source(2), stage('IN_PROGRESS')), true);
  await page.waitForSelector(boardCard('Đang ôn', 2));
  await checkGhosts(2, ['TODO', 'READY']);
  assert.equal(await acceptsCardDrop(source(2), stage('READY')), true);
  await page.waitForSelector(boardCard('Chờ kiểm chứng', 2));
  await page.locator('summary::-p-text(Lọc)').click();
  await page.select('select[aria-label="Loại thẻ"]', 'self');
  await page.waitForSelector(boardCard('Cần ôn', 1), { hidden: true });
  assert.ok(await page.$(boardCard('Cần ôn', 3)));
  await page.keyboard.press('Escape');
  await clickText('Xóa lọc');
  await page.waitForSelector(boardCard('Cần ôn', 1));
  assert.equal(await page.$(progressSummary), null);
  const boardFillsViewport = await page.$eval(board, element => {
    const { left, right, top, height } = element.getBoundingClientRect();
    return left < 32 && innerWidth - right < 32 && top < 205 && height > innerHeight * 0.75;
  });
  assert.equal(boardFillsViewport, true, 'The board uses the available width and most of the viewport height');
  await assertProgress('1/2', '0/3');
  await page.waitForSelector(boardCard('Cần ôn', 3));
  assert.ok(await page.$(`${board} [data-task-card-id="1"]`));
  await page.waitForSelector('button::-p-text(Xem cách bắt đầu phỏng vấn)');
  assert.equal(await page.$(interviewStudy), null);
  assert.equal(await page.$eval(createSelfStudy, button => button.classList.contains('bg-primary')), true);
  await clickText('Mind Map');
  await page.waitForSelector(mapCard(3), { visible: true });
  assert.ok(await page.$(mapCard(1)));
  assert.equal(await page.$(`${mindMap} button[aria-label^="Thêm đầu việc"]`), null);
  await page.locator(createSelfStudy).click();
  await page.locator(`${taskForm} input[name="title"]`).fill('Tự ôn SQL trên sơ đồ');
  await page.locator(`${taskForm} select[name="skill"]`).fill('sql');
  await page.locator(`${taskForm} button[type="submit"]`).click();
  await page.waitForSelector(mapCard(7), { visible: true });
  await page.locator(mapCard(7)).click();
  await clickText('Thêm thẻ con');
  await page.locator(`${taskForm} input[name="title"]`).fill('Làm ví dụ SQL');
  assert.equal(await page.$eval(`${taskForm} select[name="skill"]`, select => select.value), 'sql');
  await page.locator(`${taskForm} button[type="submit"]`).click();
  await page.waitForSelector(mapCard(8), { visible: true });
  assert.equal(cards.find(({ task }) => task.id === 8).task.parentTaskId, 7);
  await page.waitForSelector(mapCard(1), { visible: true });
  assert.equal(await acceptsCardDrop(mapCard(1), mapCard(7)), false);
  assert.equal(await acceptsCardDrop(mapCard(7), mapCard(1)), false);
  assert.equal(await acceptsCardDrop(mapCard(1), mindMap + ' button[aria-label^="Lọc task trạng thái Đã hoàn thành"]'), false);
  assert.equal(await page.$(coverage), null);
  assert.ok(await page.$(mapCard(7)));
  assert.ok(await page.$(createSelfStudy));
  assert.equal(await acceptsCardDrop(mapCard(1), mapCard(2)), false, 'Interview cards cannot be nested in the Mind Map');
  await page.locator(mapCard(1)).click();
  await page.waitForSelector('[data-task-inspector]');
  assert.equal(await page.$('button::-p-text(Thêm thẻ con)'), null);
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await clickText('Bảng');
  await page.waitForSelector(boardCard('Cần ôn', 3), { visible: true });
  cards.splice(-2);
  await page.goto(`${base}/practice/${profileId}?task=1`);
  const inspector = '[data-task-inspector]';
  const criterion = `${inspector} section[aria-label="Tiêu chí cần đạt"]`;
  const recheckResult = `${criterion} [aria-label="Kết quả kiểm chứng gần nhất"]`;
  const checklist = `${inspector} section[aria-label="Checklist"]`;
  const markReady = `${inspector} footer button::-p-text(Đã ôn, sẵn sàng kiểm chứng)`;
  await page.waitForSelector(criterion);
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
  assert.equal(await page.$(`${criterion} [data-recheck-result]`), null, 'A card waiting for its first check has no result');
  await page.locator(`${inspector} footer button::-p-text(Phỏng vấn kiểm chứng)`).click();
  await waitForSetup(1, 10);
  assert.equal(attempts.length, 0, 'Opening a card preview does not create an attempt');
  await page.goBack();
  await page.waitForSelector(`${inspector} footer button::-p-text(Phỏng vấn kiểm chứng)`, { visible: true });
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await page.setViewport({ width: 1365, height: 900 });
  assert.match(await page.$eval(boardCard('Chờ kiểm chứng', 1), card => card.textContent), /Chờ kiểm chứng/);
  assert.equal(await page.$eval(`${boardCard('Chờ kiểm chứng', 1)} button[aria-label="Đọc kế hoạch"]`, card => card.draggable), true);
  assert.equal(await page.$(boardCard('Đã hoàn thành', 1)), null);
  assert.ok(await page.$(`${board} [data-task-card-id="3"]`));
  assert.equal(await page.$(queueTrigger), null);
  assert.equal(await page.$(boardSelection), null);
  assert.equal(await page.$(startBoard), null);
  assert.equal(await page.$eval(verifyButton, button => button.textContent.trim()), 'Kiểm chứng');
  await page.locator(verifyButton).click();
  assert.equal(await page.$(queueDialog), null);
  assert.equal(await page.$eval(startBoard, button => button.disabled), true);
  await page.locator(selectBoardCard('Đọc kế hoạch')).click();
  assert.equal(await page.$eval(startBoard, button => button.disabled), false);
  assert.equal(await page.$eval(`${readyColumn} [role="status"]`, status => status.textContent.trim()), 'Đã chọn 1 thẻ');
  await page.locator(cancelSelection).click();
  await page.waitForSelector(boardSelection, { hidden: true });
  await page.waitForFunction(selector => document.activeElement?.matches(selector), {}, verifyButton);

  await page.locator(verifyButton).click();
  assert.equal(await page.$eval(startBoard, button => button.disabled), true);
  await page.locator(selectBoardCard('Đọc kế hoạch')).click();
  await page.locator(selectBoardCard('Chọn chỉ mục')).click();
  await page.locator('#practice-task-search').fill('Đọc kế hoạch');
  await page.waitForSelector(selectBoardCard('Chọn chỉ mục'), { hidden: true });
  assert.match(await page.$eval(`${readyColumn} [role="status"]`, status => status.textContent), /1 thẻ ngoài kết quả lọc/);
  await page.locator('#practice-task-search').fill('');
  await clickText('Mind Map');
  await page.waitForSelector('section[aria-label="Mind Map"]', { visible: true });
  assert.equal(await page.$eval(queueTrigger, button => button.getAttribute('aria-label')), 'Kiểm chứng, 2 thẻ đã chọn');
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
  await clickText('Bảng');
  await page.locator(verifyButton).click();
  await page.locator(startBoard).click();
  await waitForSetup(1, 10);
  await page.reload();
  await waitForSetup(1, 10);
  assert.equal(attempts.length, 0, 'Opening or refreshing a queue preview does not create an attempt');
  await page.locator('a::-p-text(Về checklist)').click();
  await page.waitForSelector(inspector, { visible: true });
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  assert.doesNotMatch(await page.$eval(boardCard('Chờ kiểm chứng', 1), card => card.textContent), /Đang kiểm chứng/);
  assert.equal(await page.$(resumeBoard), null);
  await page.locator(verifyButton).click();
  assert.equal(await page.$eval(selectBoardCard('Đọc kế hoạch'), input => input.checked), true);
  await page.locator(startBoard).click();
  await waitForSetup(1, 10);
  await clickText('Bắt đầu kiểm chứng');
  await page.waitForFunction(() => location.pathname === '/interview/session/recheck-1');
  await page.waitForSelector('textarea[aria-label="Câu trả lời"]');
  assert.equal(attempts.length, 1);
  assert.equal(attempts[0].status, 'In progress');
  await page.locator('a::-p-text(Về checklist)').click();
  await page.waitForSelector(inspector, { visible: true });
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await page.waitForSelector(resumeBoard, { visible: true });
  assert.match(await page.$eval(boardCard('Chờ kiểm chứng', 1), card => card.textContent), /Đang kiểm chứng/);
  assert.equal(await page.$(source(1)), null, 'An active verification cannot be dragged');
  await page.locator(resumeBoard).click();
  await page.waitForFunction(() => location.pathname === '/interview/session/recheck-1');
  await page.locator('textarea[aria-label="Câu trả lời"]').fill('Tôi dùng EXPLAIN ANALYZE để đọc kế hoạch truy vấn.');
  await clickText('Gửi câu trả lời');
  await page.waitForFunction(() => location.search.includes('recheck=recheck-1'));
  assert.equal(attempts.length, 1, 'Resuming uses the existing attempt');
  const resultDetails = `${recheckResult} > details`;
  const beforeTab = `${resultDetails} [role="tab"]::-p-text(Trước khi ôn)`;
  const afterTab = `${resultDetails} [role="tab"]::-p-text(Sau khi ôn)`;
  await page.waitForFunction(() => document.activeElement?.matches('#checklist-10 [data-recheck-result]'));
  assert.equal(await page.$eval(resultDetails, details => details.open), false);
  assert.equal(await page.$eval(`${recheckResult} h4`, heading => heading.textContent), 'Kết quả kiểm chứng gần nhất');
  assert.match(await page.$eval(recheckResult, section => section.firstElementChild.textContent), /Trước khi ôn\s*Chưa có kết quả.*Sau khi ôn\s*Đạt yêu cầu/s);
  await clickText('Kiểm chứng thẻ tiếp theo');
  await waitForSetup(2, 20);
  assert.equal(attempts.length, 1);
  await clickText('Bắt đầu kiểm chứng');
  await page.waitForFunction(() => location.search.includes('recheck=recheck-2'));
  await page.waitForSelector(`${inspector} footer button::-p-text(Kiểm chứng thêm)`, { visible: true });
  await page.waitForSelector(resultDetails);
  assert.match(await page.$eval(recheckResult, section => section.firstElementChild.textContent), /Trước khi ôn\s*Dưới yêu cầu.*Sau khi ôn\s*Đạt yêu cầu/s);
  await page.setViewport({ width: 320, height: 844 });
  await page.locator(`${resultDetails} > summary`).click();
  assert.equal(await page.$eval(afterTab, tab => tab.getAttribute('aria-selected')), 'true');
  const turnDetails = `${resultDetails} [role="tabpanel"] ol details`;
  assert.equal(await page.$eval(turnDetails, details => details.open), false);
  await page.locator(`${turnDetails} > summary`).click();
  assert.match(await page.$eval(turnDetails, details => details.innerText), /Tình huống mới.*SELECT 1;.*Bằng chứng đạt/s);
  assert.ok(await page.$(`${resultDetails} a[href="/interview/session/recheck-2/result"]`));
  await page.locator(beforeTab).click();
  assert.equal(await page.$eval(beforeTab, tab => tab.getAttribute('aria-selected')), 'true');
  const beforePanel = await page.$eval(beforeTab, tab => tab.getAttribute('aria-controls'));
  assert.ok(beforePanel);
  await page.waitForFunction(id => document.getElementById(id)?.querySelector('ol details > summary')?.checkVisibility(), {}, beforePanel);
  assert.match(await page.evaluate(id => document.getElementById(id).querySelector('ol details > summary').textContent, beforePanel),
    /Tình huống ban đầu/);
  assert.ok(await page.$(`${resultDetails} a[href="/interview/session/baseline/result"]`));
  assert.equal(await page.$eval(recheckResult, element => element.scrollWidth <= element.clientWidth), true);
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await page.setViewport({ width: 1365, height: 900 });
  await assertProgress('1/2', '1/3');
  await page.waitForSelector(boardCard('Đã hoàn thành', 1));
  assert.match(await page.$eval(boardCard('Chờ kiểm chứng', 2), card => card.textContent), /Cần xác nhận thêm/);
  assert.match(await page.$eval(boardCard('Cần ôn', 3), card => card.textContent), /Tự ôn/);
  assert.equal(await page.$(queueTrigger), null);
  assert.ok(await page.$(verifyButton));
  await page.locator('[aria-label="Tóm tắt tài liệu"]').click();
  assert.equal(await page.$eval(`${inspector} select`, select => select.disabled), false);
  await page.locator(`${inspector} footer button::-p-text(Đánh dấu hoàn thành)`).click();
  await page.waitForSelector(boardCard('Đã hoàn thành', 3));
  assert.equal(await page.$(criterion), null);
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await assertProgress('2/2', '1/3');
  assert.ok(await page.$(interviewStudy));
  assert.equal(await page.$eval(createSelfStudy, button => button.classList.contains('bg-primary')), true);
  await page.locator(createSelfStudy).click();
  await page.waitForSelector('[role="dialog"] select[name="skill"]');
  assert.equal(await page.$('[role="dialog"] select[name="criterion"]'), null);
  await clickText('Hủy');
  assert.match(await page.$eval(coverage, section => section.textContent), /Đã kiểm tra 3\/15 kỹ năng/);
  assert.deepEqual(await page.$$eval(`${board} [data-task-card-id]`, nodes => nodes.map(node => node.dataset.taskCardId).sort()), ['1', '2', '3', '4']);
  await clickText('Mind Map');
  await page.waitForSelector(mapCard(2), { visible: true });
  assert.deepEqual(await page.$$eval(`${mindMap} [data-task-id]`, nodes => nodes.map(node => node.dataset.taskId).sort()), ['1', '2', '3', '4']);
  assert.match(await page.$eval(coverage, section => section.textContent), /Đã kiểm tra 3\/15 kỹ năng/);
  await page.locator(`${coverage} a`).click();
  const activeSkillGroup = '#competency [aria-label="Lọc đánh giá kỹ năng"] button[aria-pressed="true"]';
  await page.waitForSelector(activeSkillGroup, { visible: true });
  assert.match(await page.$eval(activeSkillGroup, button => button.textContent), /Chưa đánh giá\s+12/);
  assert.equal(await page.$eval('#competency [role="meter"]', meter => meter.getAttribute('aria-valuetext')), '3 trên 15 kỹ năng');
  await clickText('Xem thêm kỹ năng');
  assert.deepEqual(await page.$$eval('#competency [data-skill]', nodes => nodes.map(node => node.dataset.skill).sort()), [...unassessedSkills].sort());
  const profilePlanLink = `header:has(h1) a[href="/practice/${profileId}"]`;
  assert.equal(await page.$eval(profilePlanLink, link => {
    const title = link.closest('header').querySelector('h1').getBoundingClientRect();
    const bounds = link.getBoundingClientRect();
    return bounds.left >= title.right && bounds.top < title.bottom;
  }), true, 'The study plan action sits beside the profile heading on desktop');
  await page.setViewport({ width: 320, height: 844 });
  assert.equal(await page.$eval(profilePlanLink, link => {
    const title = link.closest('header').querySelector('h1').getBoundingClientRect();
    const bounds = link.getBoundingClientRect();
    return bounds.left >= 0 && bounds.right <= innerWidth && bounds.top >= title.bottom && bounds.height >= 44;
  }), true, 'The study plan action fits under the profile heading on mobile');
  await page.locator(profilePlanLink).click();
  await page.waitForFunction(id => location.pathname === `/practice/${id}`, {}, profileId);
  await page.setViewport({ width: 1365, height: 900 });
  await clickText('Bảng');
  await page.waitForSelector(boardCard('Đã hoàn thành', 1), { visible: true });
  await page.locator(interviewStudy).click();
  assert.ok(await page.$(createSelfStudy), 'Both actions remain available on a shared board');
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
  assert.ok(await page.$(boardCard('Đã hoàn thành', 1)));
  assert.ok(await page.$(`${board} [data-task-card-id="3"]`));
  assert.ok(await page.$(verifyButton));
  assert.equal(await page.$(selectBoardCard('Chọn chỉ mục')), null);
  assert.deepEqual(started, [{ taskId: 1, checklistItemId: 10 }, { taskId: 2, checklistItemId: 20 }]);
  regression = true;
  await page.setViewport({ width: 320, height: 844 });
  await page.goto(`${base}/practice/${profileId}`);
  await page.waitForSelector(interviewStudy, { visible: true });
  async function assertActionFits(selector) {
    assert.equal(await page.$eval(selector, control => {
      const bounds = control.getBoundingClientRect();
      return bounds.left >= 0 && bounds.right <= innerWidth;
    }), true, 'The plan action fits on a narrow screen');
  }
  await assertActionFits(interviewStudy);
  await assertActionFits(createSelfStudy);
  const columnPositions = await page.$$eval(`${board} > section`,
    columns => columns.map(column => ({ left: column.offsetLeft, top: column.offsetTop })));
  assert.equal(columnPositions.length, 4);
  assert.ok(columnPositions.every((column, index) => column.left === columnPositions[0].left
    && (index === 0 || column.top > columnPositions[index - 1].top)), 'Columns stack vertically on mobile');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 320);
  await page.locator(verifyButton).click();
  assert.equal(await page.$eval(startBoard, (button, selector) => {
    const bounds = button.getBoundingClientRect();
    const cards = document.querySelector(`${selector} > ul`).getBoundingClientRect();
    return bounds.left >= 0 && bounds.right <= innerWidth && bounds.bottom <= cards.top;
  }, readyColumn), true, 'The start action fits above the cards on mobile');
  await page.locator(cancelSelection).click();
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
  await page.waitForSelector(boardCard('Đã hoàn thành', 1));
  await page.locator(interviewStudy).click();
  await page.waitForSelector('article::-p-text(Đã thêm đầu việc)');
  assert.equal(await page.$('[aria-label="Tạo đợt ôn mới cho Tối ưu truy vấn"]'), null);
  await page.locator(`${gapDialog} button[aria-label="Đóng"]`).click();
  await page.waitForSelector(gapDialog, { hidden: true });
  await page.locator(verifyButton).click();
  await page.locator(selectBoardCard('Chọn chỉ mục')).click();
  await page.locator(startBoard).click();
  await waitForSetup(2, 20);
  await clickText('Bắt đầu kiểm chứng');
  await page.waitForFunction(() => location.search.includes('recheck=recheck-3'));
  await page.waitForSelector(`${recheckResult}[data-recheck-result="recheck-3"]`);
  await page.goto(`${base}/practice/${profileId}?task=2&recheck=recheck-2#checklist-20`);
  await page.waitForFunction(() => document.activeElement?.matches('[data-recheck-result="recheck-2"]'));
  assert.equal(await page.$eval(recheckResult, section => section.dataset.recheckResult), 'recheck-3');
  assert.equal(await page.$eval('[data-recheck-result="recheck-2"]', section => section.closest('details')?.open), true);
  await page.waitForSelector(`${inspector} footer button::-p-text(Bắt đầu ôn)`, { visible: true });
  await page.locator('[aria-label="Đóng chi tiết đầu việc"]').click();
  await page.waitForSelector(boardCard('Cần ôn', 2));
  assert.equal(await page.$(boardCard('Chờ kiểm chứng', 2)), null);
  assert.equal(await page.$(boardCard('Đã hoàn thành', 2)), null);
  const acceptsDrop = await acceptsCardDrop(`${boardCard('Cần ôn', 2)} button[draggable="true"]`, `${board} section[aria-label="Đã hoàn thành"]`);
  assert.equal(acceptsDrop, false, 'A card cannot be dragged into the verified column');
  assert.deepEqual(statusWrites, [{ taskId: 1, status: 'IN_PROGRESS' }, { taskId: 3, status: 'DONE' }]);
  await page.locator('summary::-p-text(Thẻ cũ đã đóng)').click();
  await page.locator('a::-p-text(Thẻ từ kế hoạch cũ)').click();
  await page.waitForSelector(criterion);
  assert.equal(await page.$$eval(`${criterion} li`, items => items.length), 2);
  assert.equal(await page.$$eval(`${criterion} button`, buttons => buttons.filter(button => button.textContent === 'Kiểm chứng').length), 2);
  await page.locator(`${criterion} #checklist-51 button::-p-text(Kiểm chứng)`).click();
  await waitForSetup(5, 51);
  assert.equal(attempts.length, 3, 'Opening a legacy checklist preview does not create an attempt either');
  console.log('PASS study coverage and unassessed skills, board and Mind Map, progress, recommendations, recheck, and history');
} finally {
  await browser.close();
}
