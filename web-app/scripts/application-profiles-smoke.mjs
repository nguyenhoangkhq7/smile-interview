// Production UI smoke test with controlled API fixtures; no real user data is written.
import assert from 'node:assert/strict';
import puppeteer from 'puppeteer';

const base = process.argv[2] || 'http://localhost:3217';
const profileId = 'c4b168e3-6888-4686-855b-e9cdc4a1a524';
const errors = [];
let profile = null;
let creationPayload;
let analysisCalls = 0;
let jobReady = false;
let jobStatus = 'PENDING';
let jobPhase = null;
let jobStep = null;
let subscribedJob;
const states = new Map();
const skills = [{ jd_skill_id: 'postgresql', semantic_alignment: 'MATCH',
  required_proficiency: 4, priority: 0, importance_weight: 0.9,
  cv_evidence_spans: ['SQL'], jd_evidence_spans: ['Tối ưu truy vấn SQL'], job_tasks: [] }];
const analysis = { matching_score: 0.8, scoring: { method: 'GNN' }, degraded: false };
const emptyReport = { termination_reason: null,
  objectives: [{ objective_id: 'objective', skill_id: 'postgresql', claim: 'Chẩn đoán truy vấn SQL chậm',
    jd_evidence_spans: ['SQL'], assessment: 'NOT_ASSESSED', stop_reason: null, strengths: [], weaknesses: [], evidence: [] }] };
const attempt = number => ({ id: number === 1 ? 'prepared' : `attempt-${number}`, number,
  status: 'Not started', startedAt: new Date().toISOString(), endedAt: null, answeredCount: 0, terminationReason: null });
const metadata = id => ({ id, roleTitle: 'Backend Developer', resumeFileName: 'Backend CV.pdf', jdTitle: 'Backend Developer',
  skillGapJson: JSON.stringify(skills), gapReportJson: JSON.stringify(analysis), turns: [],
  status: profile?.attempts.find(a => a.id === id)?.status || 'Not started',
  ...(profile ? { applicationProfileId: profileId, applicationProfileTitle: profile.title,
    attemptNumber: profile.attempts.find(a => a.id === id)?.number } : {}) });
const browser = await puppeteer.launch({ headless: true });
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1365, height: 1000 });
  page.on('pageerror', error => errors.push(error.message));
  await page.evaluateOnNewDocument(() => {
    Object.defineProperty(Notification, 'requestPermission', { value: async () => {
      Object.defineProperty(Notification, 'permission', { configurable: true, value: 'granted' });
      return 'granted';
    } });
    PushManager.prototype.subscribe = async () => ({ toJSON: () => ({ endpoint: 'https://example.test/device' }) });
  });
  await page.evaluateOnNewDocument(() => localStorage.setItem('auth-storage', JSON.stringify({
    state: { user: { id: 'test', username: 'Test', role: 'USER' },
      token: `e30.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }))}.fixture`,
      isAuthenticated: true }, version: 0,
  })));
  await page.setRequestInterception(true);
  page.on('request', async request => {
    const url = new URL(request.url());
    if (!url.pathname.startsWith('/api/')) return url.origin === base || url.protocol === 'data:' ? request.continue() : request.abort();
    const send = (body, status = 200) => request.respond({ status,
      headers: { 'access-control-allow-origin': base, 'access-control-allow-credentials': 'true',
        'access-control-allow-headers': 'authorization,content-type',
        'access-control-allow-methods': 'GET, POST, PUT, DELETE, OPTIONS', 'content-type': 'application/json' },
      body: JSON.stringify(body) });
    if (request.method() === 'OPTIONS') return send({});
    const path = url.pathname;
    if (path === '/api/v1/analysis-push/config') return send({ publicKey: 'fixture' });
    if (path === '/api/v1/analysis-push' && request.method() === 'PUT') {
      subscribedJob = JSON.parse(request.postData()).jobId;
      return send({});
    }
    if (path.endsWith('/analysis')) {
      if (url.searchParams.get('forceRefresh') !== 'true')
        return send({ analysis_id: 'prepared', analysis_version: 'fixture-cached-version', skills, report: analysis });
      analysisCalls++;
      return send({ job_id: 'fixture-job', status: 'PENDING', result: null }, 202);
    }
    if (path.endsWith('/analysis/fixture-job')) return send({
      job_id: 'fixture-job', status: jobReady ? 'SUCCEEDED' : jobStatus, phase: jobPhase, step: jobStep,
      result: jobReady ? { analysis_id: 'prepared', analysis_version: 'fixture-job', skills, report: analysis } : null,
    });
    if (path === '/api/v1/application-profiles/drafts') return send([]);
    if (path === '/api/v1/application-profiles/prepared/seniority') return send({
      enabled: true, seniority: { targetSeniority: 'MIDDLE', source: 'JD', evidence: ['3 năm kinh nghiệm'] },
    });
    if (path.endsWith('/activate') && request.method() === 'POST') {
      creationPayload = JSON.parse(request.postData());
      profile = { id: profileId, title: creationPayload.title, company: creationPayload.company,
        seniority: { targetSeniority: creationPayload.targetSeniority, source: 'USER_CONFIRMED', evidence: [] },
        calibrationEnabled: true, analysisVersion: creationPayload.analysisVersion, blueprintRevision: 1,
        roleTitle: 'Backend Developer', cvFilename: 'Backend CV.pdf', jdTitle: 'Backend Developer',
        createdAt: new Date().toISOString(), skills, analysis, attempts: [attempt(1)] };
      return send(profile);
    }
    if (path === '/api/v1/application-profiles') return send(profile ? [profile] : []);
    if (path === `/api/v1/application-profiles/${profileId}`) return send(profile);
    if (path === `/api/v1/application-profiles/${profileId}/competency`) {
      const completed = profile.attempts.filter(a => a.answeredCount && !['Not started', 'In progress'].includes(a.status));
      return send({ completedAttempts: completed.length, incompatibleAssessments: 0,
        skills: [{ skillId: 'postgresql', baselineAlignment: 'MATCH', assessment: completed.length ? 'INSUFFICIENT_EVIDENCE' : 'NOT_ASSESSED',
          objectives: [{ id: 'sql-task', claim: 'Phân tích truy vấn', assessment: 'NOT_ASSESSED',
            criteria: [{ id: 'sql-c1', essential: true, assessment: 'NOT_ASSESSED', evidence: [], questionModes: ['DEBUGGING'] }] }] }] });
    }
    if (path.endsWith('/attempts')) {
      const fresh = profile.attempts.find(a => a.status === 'Not started') || attempt(profile.attempts.length + 1);
      if (!profile.attempts.includes(fresh)) profile.attempts.unshift(fresh);
      return send(fresh);
    }
    if (path === '/api/v1/sessions/user') return send(profile ? profile.attempts.map(a => metadata(a.id)) : [metadata('prepared')]);
    if (path.startsWith('/api/v1/sessions/')) return send(metadata(path.split('/')[4]));
    if (path === '/api/v1/resumes' || path === '/api/v1/job-descriptions') return send([]);
    if (path === '/api/v2/interview/limits') return send({
      maxQuestions: 40, durationSeconds: 7200, maxQuestionsPerObjective: 8, voiceEnabled: false,
    });
    const match = path.match(/^\/api\/v2\/sessions\/([^/]+)\/interview(?:\/([\w-]+))?$/);
    if (match) {
      const [, id, operation] = match;
      const item = profile?.attempts.find(a => a.id === id);
      let state = states.get(id);
      if (!operation) return send(state || {}, state ? 200 : 404);
      if (operation === 'start') {
        item.status = 'In progress';
        state = { schema_version: 2, session_id: id, state_version: 1, is_finished: false,
          config: JSON.parse(request.postData()), deadline_at: new Date(Date.now() + 900000).toISOString(),
          turns: [], pending_turn: { turn_id: `${id}-turn`, objective_id: 'objective', mode: 'DEBUGGING',
            question: 'Bạn sẽ chẩn đoán một truy vấn SQL chậm như thế nào?' }, report: { ...emptyReport } };
      }
      if (operation === 'candidate-intent') return send({ intent: 'ANSWER' });
      if (operation === 'respond') {
        const payload = JSON.parse(request.postData());
        state.turns.push({ turn_id: state.pending_turn.turn_id, objective_id: state.pending_turn.objective_id,
          mode: state.pending_turn.mode, question: state.pending_turn.question,
          answer: payload.candidate_response, feedback: 'Đã ghi nhận cách kiểm chứng.' });
        state.pending_turn = { ...state.pending_turn, turn_id: `${id}-followup`, question: 'Bạn sẽ kiểm chứng kết quả tối ưu như thế nào?' };
        state.state_version++; item.answeredCount++;
      }
      if (operation === 'stop') {
        state.is_finished = true; state.state_version++; state.pending_turn = null;
        state.report = { ...emptyReport, termination_reason: 'USER_STOP' };
        item.status = state.turns.length ? 'Stopped early' : 'Cancelled';
        item.endedAt = new Date().toISOString(); item.terminationReason = 'USER_STOP';
      }
      states.set(id, state); return send(state);
    }
    return send({});
  });
  const visit = path => page.goto(`${base}${path}`, { waitUntil: 'networkidle0' });
  const text = value => page.waitForFunction(value => document.body.innerText.includes(value), {}, value);
  const click = async label => {
    await page.waitForFunction(label => [...document.querySelectorAll('button,a')].some(e => e.textContent.trim() === label && !e.disabled), {}, label);
    await page.evaluate(label => [...document.querySelectorAll('button,a')].find(e => e.textContent.trim() === label && !e.disabled).click(), label);
  };
  const historyTab = () => page.evaluate(() => [...document.querySelectorAll('[role="tab"]')].find(e => e.textContent.includes('Lịch sử phỏng vấn')).click());
  await visit('/applications'); await text('Bạn đang chuẩn bị ứng tuyển ở đâu?');
  await visit('/interview/new?profileId=prepared'); await text('Đặt tên hồ sơ ứng tuyển');
  await click('Phân tích lại');
  await text('Đã nhận hồ sơ');
  await text('Nhận thông báo khi phân tích xong?');
  await click('Bỏ qua');
  await text('Đang chờ xử lý');
  assert.equal(await page.$('li[aria-current="step"]'), null);
  jobStatus = 'RUNNING';
  await text('Đang xử lý hồ sơ');
  jobPhase = 'MATCHING';
  jobStep = 'RETRIEVE_SKILLS';
  await text('Đang đối sánh CV và JD');
  assert.match(await page.$eval('li[aria-current="step"]', node => node.textContent), /SBERT/);
  assert.match(await page.$eval('section[aria-label="Đối sánh CV và JD"] li', node => node.textContent), /Đã hoàn tất/);
  jobStep = 'BUILD_GRAPH';
  await page.waitForFunction(() => document.querySelector('li[aria-current="step"]')?.textContent.includes('Dựng và kiểm tra đồ thị'));
  jobPhase = 'SKILL_GAPS';
  jobStep = 'PREPARE_EVIDENCE';
  await text('Đang đánh giá khoảng trống kỹ năng');
  assert.match(await page.$eval('li[aria-current="step"]', node => node.textContent), /Tách CV thành các đoạn bằng chứng/);
  assert.equal(await page.$$eval('section[aria-label="Đánh giá khoảng trống kỹ năng"] li', rows => rows.filter(row => row.textContent.includes('Đang xử lý')).length), 2);
  jobStep = 'ESTIMATE_PROFICIENCY';
  await page.waitForFunction(() => document.querySelector('li[aria-current="step"]')?.textContent.includes('Ước tính năng lực'));
  await page.setViewport({ width: 390, height: 844 });
  assert.ok(await page.$eval('[aria-labelledby="analysis-workflow-title"]', panel => panel.scrollWidth <= panel.clientWidth));
  await page.setViewport({ width: 1365, height: 1000 });
  await page.reload({ waitUntil: 'networkidle0' });
  await text('Đang đánh giá khoảng trống kỹ năng');
  assert.match(await page.$eval('li[aria-current="step"]', node => node.textContent), /Ước tính năng lực/);
  await text('Đã nhận hồ sơ');
  await text('Báo cho tôi khi phân tích xong');
  assert.equal(await page.$('[role="dialog"]'), null, 'Dismissed prompt stays hidden while the job runs');
  assert.equal(new URL(page.url()).searchParams.get('jobId'), 'fixture-job');
  await page.evaluate(() => localStorage.removeItem('analysis-push-prompt:test'));
  await page.reload({ waitUntil: 'networkidle0' });
  await text('Nhận thông báo khi phân tích xong?');
  await page.evaluate(() => { window.documentBeforeConsent = document; });
  await click('Bật thông báo');
  await text('Tắt thông báo kết quả trên thiết bị này');
  assert.equal(subscribedJob, 'fixture-job');
  assert.ok(await page.evaluate(() => window.documentBeforeConsent === document), 'Consent must keep the same page');
  assert.equal(new URL(page.url()).searchParams.get('jobId'), 'fixture-job');
  await text('Đã nhận hồ sơ');
  await visit('/interview/new');
  await text('Đã nhận hồ sơ');
  assert.equal(new URL(page.url()).searchParams.get('jobId'), 'fixture-job');
  jobReady = true;
  await text('Đặt tên hồ sơ ứng tuyển');
  await text('Gợi ý Middle dựa trên “3 năm kinh nghiệm” trong JD');
  await text('Sau khi lưu, mọi lượt phỏng vấn của hồ sơ này sẽ dùng cùng cấp độ.');
  const level = 'select[name="targetSeniority"]';
  assert.equal(await page.$eval(level, field => field.value), 'MIDDLE');
  await page.select(level, 'JUNIOR');
  await text('Hồ sơ sẽ dùng cấp độ bạn chọn là Junior');
  await page.$$eval('summary', summaries => summaries.find(summary => summary.textContent.includes('Xem các bước phân tích')).click());
  assert.equal(await page.$$eval('details[open] section li', rows => rows.filter(row => row.textContent.includes('Đã hoàn tất')).length), 11);
  await page.$$eval('summary', summaries => summaries.find(summary => summary.textContent.includes('Thuật toán tính điểm')).click());
  await text('Mạng nơ-ron đồ thị (GNN)');
  await page.$eval('[data-cv-skill="postgresql"]', row => row.click());
  await text('Tối ưu truy vấn SQL');
  await text('Mức JD yêu cầu 4/5');
  await page.keyboard.press('Escape');
  await click('(Đổi tên vị trí)');
  await page.waitForSelector('input[maxlength="200"]:focus');
  await page.$eval('input[maxlength="200"]:focus', input => input.select());
  await page.keyboard.type('Backend Developer');
  await click('Xong');
  await page.type('input[placeholder="Ví dụ: Công ty A"]', 'Công ty A');
  await click('Lưu hồ sơ ứng tuyển'); await text('Năng lực hiện tại theo JD');
  assert.equal(creationPayload.title, 'Backend Developer');
  assert.equal(creationPayload.company, 'Công ty A');
  assert.equal(creationPayload.analysisVersion, 'fixture-job');
  assert.equal(creationPayload.targetSeniority, 'JUNIOR');
  await text('Cấp độ · Junior');
  assert.equal(await page.$(level), null);
  assert.ok(!await page.evaluate(() => document.body.innerText.includes('Áp dụng cho lượt mới')));
  await click('Bắt đầu lượt 1'); await text('Chuẩn bị phỏng vấn');
  await click('Bắt đầu phỏng vấn'); await page.waitForSelector('textarea');
  await click('Kết thúc phiên'); await text('Kết thúc lượt phỏng vấn?');
  assert.equal(states.get('prepared').is_finished, false, 'Confirmation must precede stop');
  await click('Kết thúc lượt'); await text('Chưa có dữ liệu để đánh giá năng lực.');
  assert.equal(profile.attempts[0].status, 'Cancelled');
  await click('Phỏng vấn lượt mới'); await text('Chuẩn bị phỏng vấn');
  await click('Bắt đầu phỏng vấn'); await page.waitForSelector('textarea');
  await page.type('textarea', 'EXPLAIN ANALYZE để đối chiếu estimated rows và actual rows.');
  await click('Gửi câu trả lời'); await text('Bạn sẽ kiểm chứng kết quả tối ưu như thế nào?');
  await page.reload({ waitUntil: 'networkidle0' });
  await click('Lịch sử (1 câu)');
  await text('EXPLAIN ANALYZE');
  await click('Đóng lịch sử');
  await click('Kết thúc phiên'); await click('Kết thúc lượt');
  await click('Về hồ sơ ứng tuyển');
  assert.equal(profile.attempts.find(item => item.number === 2)?.status, 'Stopped early');
  await text('Năng lực hiện tại theo JD'); await historyTab(); await text('Kết thúc sớm'); await text('Kết thúc trước khi trả lời');
  await page.screenshot({ path: '.next/application-profile-desktop.png', fullPage: true });
  await click('Phỏng vấn lượt mới'); await text('Chuẩn bị phỏng vấn');
  await click('Bắt đầu phỏng vấn'); await page.waitForSelector('textarea');
  await click('← Về hồ sơ ứng tuyển'); await text('Tiếp tục lượt 3');
  await click('Bắt đầu lại'); await text('Kết thúc lượt hiện tại và bắt đầu lại?');
  await click('Kết thúc và tạo lượt mới'); await text('Chuẩn bị phỏng vấn');
  assert.equal(profile.attempts.length, 4);
  assert.equal(states.get('attempt-3').is_finished, true);
  assert.equal(states.has('attempt-4'), false, 'New attempt starts without copied answers');
  await visit(`/applications/${profileId}`);
  await text('Cấp độ · Junior');
  assert.equal(await page.$(level), null);
  await historyTab(); await page.setViewport({ width: 390, height: 844 }); await text('Các lượt phỏng vấn');
  await page.screenshot({ path: '.next/application-profile-mobile.png', fullPage: true });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'Mobile must not overflow horizontally');
  assert.equal(analysisCalls, 1, 'Reload and repeat interviews must reuse the submitted analysis');
  assert.deepEqual(errors, []);
  console.log('PASS: analysis phases, score explanation, document evidence, profile lifecycle, reload and mobile layout.');
} finally { await browser.close(); }
