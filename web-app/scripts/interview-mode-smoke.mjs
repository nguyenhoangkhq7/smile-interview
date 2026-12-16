// Run against a local dev server. All session and profile requests use fixtures.
import assert from 'node:assert/strict';
import puppeteer from 'puppeteer';

const base = process.argv[2] || 'http://127.0.0.1:3239';
const browser = await puppeteer.launch({ headless: true });
const skill = (skillId, ...questionModes) => ({ skillId, objectives: [{ criteria: [
  { essential: true, assessment: 'NOT_ASSESSED', questionModes },
  { essential: false, assessment: 'NOT_ASSESSED', questionModes: ['DESIGN'] },
] }] });
const startLabel = 'Bắt đầu phỏng vấn';

try {
  for (const scenario of ['no-coding', 'skill-filter', 'clear-filter', 'pending', 'mixed-retry', 'auto-ready', 'stale']) {
    const page = await browser.newPage();
    const starts = [], errors = [];
    let blueprintReady = !['pending', 'mixed-retry', 'auto-ready'].includes(scenario);
    page.on('pageerror', error => errors.push(error.message));
    await page.setViewport({ width: scenario === 'skill-filter' ? 390 : 1280, height: 900 });
    await page.evaluateOnNewDocument(() => localStorage.setItem('auth-storage', JSON.stringify({
      state: { user: { id: 'test', username: 'Test', role: 'USER' }, isAuthenticated: true,
        token: `e30.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }))}.fixture` }, version: 0,
    })));
    await page.setRequestInterception(true);
    page.on('request', request => {
      const url = new URL(request.url());
      if (!url.pathname.startsWith('/api/')) return url.origin === base || url.protocol === 'data:'
        ? request.continue() : request.abort();
      const send = (body, status = 200) => request.respond({ status, body: JSON.stringify(body),
        headers: { 'content-type': 'application/json', 'access-control-allow-origin': base,
          'access-control-allow-credentials': 'true', 'access-control-allow-methods': 'GET, POST, OPTIONS',
          'access-control-allow-headers': 'authorization,content-type' } });
      if (request.method() === 'OPTIONS') return send({});
      if (url.pathname === `/api/v1/sessions/${scenario}`) return send({
        id: scenario, applicationProfileId: 'profile', applicationProfileTitle: 'Backend Developer',
        attemptNumber: 1, status: 'Not started', turns: [],
      });
      if (url.pathname.endsWith('/interview/limits')) return send({
        maxQuestions: 40, durationSeconds: 7200, maxQuestionsPerObjective: 8, voiceEnabled: true,
      });
      if (url.pathname.endsWith('/interview/presets')) return send([{
        preset: 'custom-design', label: 'Vòng kiến trúc', custom: true,
        config: { focused_question_mode: 'DESIGN', max_questions: 5, duration_seconds: 1800,
          max_questions_per_objective: 3, interaction_mode: 'TEXT' },
      }, {
        preset: 'custom-debug', label: 'Vòng sửa lỗi', custom: true,
        config: { focused_question_mode: 'DEBUGGING', max_questions: 5, duration_seconds: 1800,
          max_questions_per_objective: 3, interaction_mode: 'TEXT' },
      }]);
      if (url.pathname.endsWith('/profile')) return send({ skills: [
        { jd_skill_id: 'sql', jd_skill_name: 'SQL' }, { jd_skill_id: 'java', jd_skill_name: 'Java' },
        { jd_skill_id: 'git', jd_skill_name: 'Git' },
        { jd_skill_id: 'docker', jd_skill_name: 'Docker', importance_weight: 1 },
        { jd_skill_id: 'redis', jd_skill_name: 'Redis' },
        { jd_skill_id: 'kafka', jd_skill_name: 'Kafka' },
      ] });
      if (url.pathname.endsWith('/competency') && scenario === 'mixed-retry' && !blueprintReady) {
        return send({ message: 'Tạm thời chưa tải được hồ sơ.' }, 503);
      }
      if (url.pathname.endsWith('/competency')) return send({
        completedAttempts: 0, skills: !blueprintReady ? [{ skillId: 'java', objectives: [] }] : [
          skill('sql', 'DEBUGGING'), skill('java', ['no-coding', 'pending'].includes(scenario) ? 'TECHNICAL_EXPLANATION' : 'CODING'),
          skill('git', 'DEBUGGING', 'TECHNICAL_EXPLANATION'),
          // Docker is JD-only, Redis has no objective, Kafka only covers an optional criterion.
          { skillId: 'redis', objectives: [] }, skill('kafka'),
        ],
      });
      if (url.pathname.endsWith('/interview/start')) {
        starts.push(JSON.parse(request.postData()));
        return send({ message: scenario === 'stale' && starts.at(-1).focused_question_mode
          ? 'Không có mục tiêu phù hợp dạng phỏng vấn đã chọn. Các dạng có trong bộ tiêu chí đang chọn: DESIGN.'
          : 'Lỗi cấu hình khác.' }, 422);
      }
      return send({}, 404);
    });
    await page.goto(`${base}/interview/session/${scenario}`, { waitUntil: 'domcontentloaded', timeout: 60000 });
    const button = (label, click = false) => page.evaluate((label, click) => {
      const el = [...document.querySelectorAll('button')].find(b => b.textContent.trim().startsWith(label));
      if (click) el.click();
      return { disabled: el.disabled, text: el.textContent };
    }, label, click);
    const skills = () => page.$$eval('[aria-label="Chọn kỹ năng muốn tập trung"] button',
      buttons => buttons.map(b => b.textContent.trim()));
    if (!blueprintReady) {
      const message = scenario === 'mixed-retry' ? 'Chưa tải được nội dung phỏng vấn' : 'Đang chuẩn bị nội dung phỏng vấn';
      await page.waitForFunction(text => document.body.innerText.includes(text), {}, message);
      assert.equal(await page.$('input[name="interaction-mode"], select'), null);
      assert.doesNotMatch(await page.$eval('body', el => el.innerText), /Luyện Coding|Hành vi STAR|Bắt đầu phỏng vấn/);
      assert.deepEqual(starts, []);
      blueprintReady = true;
      if (scenario === 'mixed-retry') await button('Thử lại', true);
    }
    await page.waitForFunction(() => [...document.querySelectorAll('button')]
      .some(b => b.textContent.includes('Hành vi STAR') && !b.disabled));
    await page.waitForSelector('[aria-label="Chọn kỹ năng muốn tập trung"]');
    assert.deepEqual(starts, []);
    assert.deepEqual(await skills(), ['Git', 'Java', 'SQL']);
    assert.equal((await button('Thiết kế hệ thống')).disabled, true);
    assert.equal((await button('Vòng kiến trúc')).disabled, true);
    assert.equal((await button('Sàng lọc nhanh')).disabled, false);
    if (scenario === 'mixed-retry' || scenario === 'auto-ready') {
      await button('Git', true);
      await button('Sàng lọc nhanh', true);
      assert.deepEqual(await skills(), ['Git', 'Java', 'SQL']);
      await button('Phỏng vấn đầy đủ', true);
      assert.deepEqual(await skills(), ['Git', 'Java', 'SQL']);
      await button(startLabel, true);
      await page.waitForSelector('[role="alert"]');
      assert.equal(starts.at(-1).focused_question_mode, null);
      assert.deepEqual(starts.at(-1).focus_skill_ids, ['git']);
    } else if (scenario === 'no-coding' || scenario === 'pending') {
      const coding = await button('Luyện Coding', true);
      assert.equal(coding.disabled, true);
      assert.match(coding.text, /Hồ sơ chưa có câu hỏi/);
      assert.equal(await page.$eval('option[value="CODING"]', o => o.disabled), true);
      assert.equal(await page.$eval('select', el => el.value), 'MIXED');
      assert.equal((await button(startLabel)).disabled, false);
      assert.deepEqual(starts, []);
    } else if (scenario === 'skill-filter') {
      await button('SQL', true);
      await button('Java', true);
      await button('Luyện Coding', true);
      assert.deepEqual(await skills(), ['Java']);
      assert.match((await button('Đặt lại tất cả')).text, /\(1\)/);
      await page.select('select', 'MIXED');
      assert.deepEqual(await skills(), ['Git', 'Java', 'SQL']);
      await page.select('select', 'CODING');
      assert.deepEqual(await skills(), ['Java']);
      await button(startLabel, true);
      await page.waitForSelector('[role="alert"]');
      assert.deepEqual(starts.at(-1).focus_skill_ids, ['java']);
      assert.equal(starts.at(-1).focused_question_mode, 'CODING');
    } else if (scenario === 'clear-filter') {
      await button('SQL', true);
      await page.select('select', 'CODING');
      assert.deepEqual(await skills(), ['Java']);
      await button('Java', true);
      await button('Vòng sửa lỗi', true);
      assert.deepEqual(await skills(), ['Git', 'SQL']);
      await button('Git', true);
      await page.select('select', 'TECHNICAL_EXPLANATION');
      assert.deepEqual(await skills(), ['Git']);
      assert.match((await button('Đặt lại tất cả')).text, /\(1\)/);
      await button('Hành vi STAR', true);
      assert.deepEqual(await skills(), []);
      await button(startLabel, true);
      await page.waitForSelector('[role="alert"]');
      assert.equal(starts.at(-1).focused_question_mode, 'BEHAVIORAL');
      assert.equal(starts.at(-1).focus_skill_ids, undefined);
    } else {
      assert.equal((await button('Luyện Coding', true)).disabled, false);
      await button(startLabel, true);
      await page.waitForFunction(() => document.body.innerText.includes('Chuyển sang Tổng hợp'));
      assert.equal((await button(startLabel, true)).disabled, true);
      assert.equal(starts.length, 1);
      assert.equal(await page.$('[role="alert"], [data-type="error"]'), null);
      await button('Chuyển sang Tổng hợp', true);
      assert.deepEqual(await skills(), ['Git', 'Java', 'SQL']);
      await button(startLabel, true);
      await page.waitForSelector('[role="alert"]');
      assert.equal(starts.at(-1).focused_question_mode, null);
      assert.equal(starts.at(-1).duration_seconds, 1800);
      assert.equal(starts.at(-1).max_questions, 4);
    }
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));
    assert.deepEqual(errors, []);
    console.log('PASS', scenario);
    await page.close();
  }
} finally { await browser.close(); }
