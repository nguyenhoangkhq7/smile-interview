// Real browser + real React/Web Audio; synthetic microphone/camera frames and HTTP fixtures.
import assert from 'node:assert/strict';
import puppeteer from 'puppeteer';

const base = process.argv[2] || 'http://localhost:3217';
const codingPicker = process.argv.includes('--coding-picker');
const unconfigured = process.argv.includes('--unconfigured');
const tokenUnavailable = process.argv.includes('--avatar-token-failure');
const startupFailure = process.argv.includes('--avatar-startup-failure');
const disconnect = process.argv.includes('--avatar-disconnect');
const disconnectDuringStt = process.argv.includes('--avatar-disconnect-during-stt');
const browserFallback = unconfigured || tokenUnavailable || startupFailure || disconnect || disconnectDuringStt;
const id = 'voice-smoke';
const report = { objectives: [{ objective_id: 'o1', skill_id: 'postgresql', claim: 'SQL', jd_evidence_spans: [],
  assessment: 'NOT_ASSESSED', stop_reason: null, strengths: [], weaknesses: [], evidence: [] }], termination_reason: null };
const firstSession = { schema_version: 2, session_id: id, state_version: 1, is_finished: false,
  deadline_at: new Date(Date.now() + 900000).toISOString(), config: { interaction_mode: 'VOICE', mode: 'MIXED', max_questions: 10, duration_seconds: 900 },
  pending_turn: { turn_id: 't1', objective_id: 'o1', mode: 'TECHNICAL_EXPLANATION',
    question: 'Bạn xử lý transaction như thế nào?' }, turns: [], report };
let session = null;
const errors = [], answers = [], transcriptions = [], speeches = [], requests = [], avatarRequests = [];
const questionLoads = [];
let failRecognition = false;
let releaseRecording;
const recordingGate = new Promise(resolve => { releaseRecording = resolve; });
const browser = await puppeteer.launch({ headless: true, args: ['--autoplay-policy=no-user-gesture-required', '--enable-unsafe-swiftshader'] });
let testPage;
try {
  const page = await browser.newPage();
  await page.setViewport({ width: 1440, height: 900 });
  testPage = page;
  page.on('pageerror', error => errors.push(error.message));
  page.on('console', message => {
    if (message.type() === 'error' && /Maximum update depth|Cannot update a component|Unhandled/.test(message.text())) errors.push(message.text());
  });
  await page.evaluateOnNewDocument(() => {
    localStorage.setItem('auth-storage', JSON.stringify({ state: { user: { id: 'test', username: 'Test', role: 'USER' },
      token: `e30.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }))}.fixture`, isAuthenticated: true }, version: 0 }));
    const context = new AudioContext();
    window.__browserSpeech = [];
    let microphoneStarts = 0;
    let cameraStarts = 0;
    navigator.mediaDevices.enumerateDevices = async () => [
      { kind: 'audioinput', deviceId: 'mic-1', groupId: 'g1', label: 'Mic' },
      { kind: 'videoinput', deviceId: 'cam-1', groupId: 'g1', label: 'Cam' },
    ];
    navigator.mediaDevices.getUserMedia = async (constraints) => {
      if (constraints?.video && !constraints?.audio) {
        const canvas = document.createElement('canvas');
        canvas.width = 320; canvas.height = 200;
        const ctx = canvas.getContext('2d');
        ctx.fillStyle = '#1e293b'; ctx.fillRect(0, 0, 320, 200);
        ctx.fillStyle = '#e2e8f0'; ctx.font = '16px sans-serif'; ctx.textAlign = 'center';
        ctx.fillText('USER WEBCAM', 160, 105);
        const stream = canvas.captureStream(5);
        window.__cameraStream = stream;
        window.__cameraStarts = ++cameraStarts;
        return stream;
      }
      const stream = context.createMediaStreamDestination().stream;
      window.__voiceStream = stream;
      window.__microphoneStarts = ++microphoneStarts;
      return stream;
    };
    const startAudio = AudioBufferSourceNode.prototype.start;
    AudioBufferSourceNode.prototype.start = function (...args) {
      if (this.buffer) window.__browserSpeech.push({ sampleRate: this.buffer.sampleRate, duration: this.buffer.duration });
      return startAudio.apply(this, args);
    };
    Object.getPrototypeOf(context.audioWorklet).addModule = async () => {};
    window.AudioWorkletNode = class extends GainNode {
      constructor(ctx) { super(ctx); this.port = { onmessage: null }; window.__capture = this.port; window.__captureRate = ctx.sampleRate; }
    };
  });
  await page.setRequestInterception(true);
  page.on('request', request => {
    const url = new URL(request.url()); requests.push(url.href);
    const headers = { 'access-control-allow-origin': base, 'access-control-allow-headers': '*', 'access-control-allow-methods': '*',
      'access-control-expose-headers': 'X-Audio-Sample-Rate, X-Audio-Format', 'content-type': 'application/json' };
    const send = (body, status = 200) => request.respond({ status, headers, body: JSON.stringify(body) });
    if (request.method() === 'OPTIONS') return send({});
    if (!url.pathname.startsWith('/api/')) return url.origin === base || url.protocol === 'data:' ? request.continue() : request.abort();
    if (url.pathname === `/api/v1/sessions/${id}`) {
      return send({ id, status: 'In progress', roleTitle: 'Research Analyst', applicationProfileCompany: 'Smile Tech', turns: [] });
    }
    if (url.pathname.endsWith('/limits')) {
      return send({ voiceEnabled: true, maxQuestions: 10, durationSeconds: 900, maxQuestionsPerObjective: 8 });
    }
    if (url.pathname.endsWith('/interview/start')) {
      const config = JSON.parse(request.postData());
      assert.equal(config.interaction_mode, 'VOICE', 'The setup choice is sent to the server');
      session = { ...firstSession, config: { ...firstSession.config, ...config } };
      return send(session);
    }
    if (url.pathname.endsWith('/voice/config')) return send({ enabled: true, format: 'pcm', sample_rate: 24000,
      avatar: { provider: 'simli', configured: !unconfigured, sample_rate: 16000 } });
    if (url.pathname.endsWith('/voice/avatar-session')) {
      const payload = JSON.parse(request.postData()); avatarRequests.push(payload);
      assert.equal(payload.turn_id, session.pending_turn.turn_id);
      if (tokenUnavailable) return send({ message: 'Simli đang gián đoạn.' }, 503);
      return send({ session_token: startupFailure ? 'simli-fixture-unavailable' : 'simli-fixture-token' });
    }
    if (url.pathname.endsWith('/voice/speech')) {
      const payload = JSON.parse(request.postData()); speeches.push(payload);
      assert.equal(payload.turn_id, session.pending_turn.turn_id);
      assert.equal('text' in payload, false, 'The client cannot choose arbitrary paid TTS input');
      const sampleRate = browserFallback && payload.turn_id === 't2' ? 44100 : 24000;
      return request.respond({ status: 200, headers: { ...headers, 'content-type': 'audio/pcm', 'X-Audio-Format': 'pcm', 'X-Audio-Sample-Rate': String(sampleRate) }, body: Buffer.alloc(sampleRate * 2 * 3) });
    }
    if (url.pathname.endsWith('/voice/transcribe')) {
      const payload = JSON.parse(request.postData()); transcriptions.push(payload);
      assert.equal(Buffer.from(payload.audio, 'base64').toString('ascii', 0, 4), 'RIFF');
      if (failRecognition) { failRecognition = false; return send({ message: 'Dịch vụ giọng nói đang quá tải. Hãy thử lại sau.' }, 429); }
      assert.ok(['preview', 'final'].includes(payload.phase));
      const result = { phase: payload.phase, review_required: payload.phase === 'final' && payload.turn_id === 't3',
        verification: payload.phase === 'preview' ? 'not_requested' : payload.turn_id === 't3' ? 'disagreed' : 'agreed',
        alternative_text: payload.turn_id === 't3' ? 'Em dùng reduce để cộng các phần tử và kiểm tra mảng rỗng.' : undefined,
        text: payload.turn_id === 't3'
        ? 'Em duyệt từng phần tử, cộng vào tổng và kiểm tra mảng rỗng.'
        : 'Em dùng transaction để bảo đảm tính nhất quán.' };
      if (disconnectDuringStt && payload.turn_id === 't1' && payload.phase === 'final') {
        return recordingGate.then(() => send(result));
      }
      return send(result);
    }
    if (url.pathname.endsWith('/interview/candidate-intent')) return send({ intent: 'ANSWER' });
    if (url.pathname.endsWith('/interview/respond')) {
      const payload = JSON.parse(request.postData()); answers.push(payload);
      session = { ...session, state_version: session.state_version + 1,
        turns: [...session.turns, { ...session.pending_turn, answer: payload.candidate_response, feedback: 'Đã nhận.' }],
        pending_turn: { ...session.pending_turn, turn_id: `t${session.state_version + 1}`,
          mode: 'TECHNICAL_EXPLANATION',
          question: session.state_version === 2 ? 'Giải thích cách tính tổng mảng và độ phức tạp.' : 'Nếu giao dịch lỗi thì sao?' } };
      if (codingPicker && payload.turn_id === 't1') {
        session = { ...session, pending_turn: null, awaiting_question: true, coding_language_options: ['python', 'javascript'] };
      }
      return send(session);
    }
    if (codingPicker && url.pathname.endsWith('/interview/next-question')) {
      const payload = JSON.parse(request.postData()); questionLoads.push(payload);
      assert.equal(payload.expected_state_version, session.state_version);
      assert.equal(payload.coding_language, 'python');
      if (questionLoads.length === 1) return send({ message: 'Chưa tạo được câu hỏi. Hãy thử lại.' }, 422);
      session = { ...session, state_version: session.state_version + 1, awaiting_question: false, coding_language_options: [],
        pending_turn: { turn_id: 't2', objective_id: 'o1', mode: 'CODING', requires_code: true, coding_language: 'python',
          question: 'Viết hàm tính tổng các phần tử trong danh sách.',
          coding_spec: { language: 'python', starter_code: 'def total(items):\n    pass\n', sample_tests: [] } } };
      return send(session);
    }
    if (url.pathname.endsWith('/interview/stop')) {
      session = { ...session, state_version: session.state_version + 1, is_finished: true, pending_turn: null,
        report: { ...report, termination_reason: 'USER_STOP' } };
      return send(session);
    }
    if (url.pathname.endsWith('/interview')) return send(session || {}, session ? 200 : 404);
    return send({});
  });
  const click = async text => { const button = await page.waitForFunction(label => [...document.querySelectorAll('button')].find(node => node.textContent.includes(label) || node.getAttribute('aria-label') === label), {}, text); await button.asElement().click(); };
  const feed = async () => page.evaluate(() => {
    const rate = window.__captureRate;
    // Sustained speech + silence pass through the production local VAD.
    for (let i = 0; i < Math.ceil(rate * 0.5 / 2048); i++) window.__capture.onmessage({ data: new Float32Array(2048).fill(0.12) });
    for (let i = 0; i < Math.ceil(rate * 1.5 / 2048); i++) window.__capture.onmessage({ data: new Float32Array(2048) });
  });
  await page.goto(`${base}/interview/session/${id}`, { waitUntil: 'networkidle0' });
  assert.equal(transcriptions.length, 0); assert.equal(speeches.length, 0);
  await page.click('input[name="interaction-mode"][value="VOICE"]');
  await click('Bắt đầu phỏng vấn');
  await page.waitForSelector('[data-interview-mode="VOICE"]');
  assert.equal(await page.$('textarea'), null, 'Voice mode has no text answer box');
  assert.equal(await page.$('button::-p-text(Hỏi làm rõ đề bài)'), null, 'Voice mode has no clarify button');
  assert.equal(await page.$('button::-p-text(Xin gợi ý nhỏ)'), null, 'Voice mode has no hint button');
  assert.equal(await page.$('.animate-spin'), null, 'Voice mode has no spinning loader');

  // Verify video-call HUD overlays and default hidden Zoom-style chat
  assert.equal(await page.$eval('[data-interview-mode="VOICE"]', el => el.getAttribute('data-chat-open')), 'false', 'Chat sidebar is hidden by default');
  assert.equal(await page.$('[aria-label="Đoạn chat buổi phỏng vấn"]'), null, 'Chat drawer does not render until toggled');
  assert.ok(await page.$('[aria-label="Có tin nhắn mới"]'), 'Unread indicator signals available AI question');
  const stageText = await page.$eval('[aria-label="Người phỏng vấn"]', el => el.innerText);
  assert.match(stageText, /Minh/, 'Top-left overlay displays AI avatar name');
  assert.match(stageText, /Research Analyst/, 'Top-right overlay displays applied position');
  assert.match(stageText, /Smile Tech/, 'Top-right overlay displays company name');
  assert.ok(await page.$('[aria-label="Khung camera của bạn"]'), 'Bottom-right user camera PiP exists');

  await page.waitForNetworkIdle({ idleTime: 300 });
  await page.screenshot({ path: '.next/voice-room-ready.png', fullPage: true });
  await (await page.$('[aria-label="Người phỏng vấn"]')).screenshot({ path: '.next/simli-avatar-preview.png' });

  // Open Zoom-style chat sidebar, inspect current question, then hide it again
  await click('Hiện đoạn chat');
  await page.waitForSelector('[aria-label="Đoạn chat buổi phỏng vấn"]');
  assert.match(await page.$eval('[aria-label="Nội dung câu hỏi"]', node => node.textContent), /Bạn xử lý transaction như thế nào/);
  await click('Ẩn đoạn chat');
  await page.waitForFunction(() => !document.querySelector('[aria-label="Đoạn chat buổi phỏng vấn"]'));

  for (const viewport of [{ width: 800, height: 600 }, { width: 320, height: 740 }]) {
    await page.setViewport(viewport);
    assert.ok(await page.evaluate(() => {
      const button = [...document.querySelectorAll('button')].find(element => element.textContent.includes('Bắt đầu trò chuyện'));
      const box = button.getBoundingClientRect();
      return box.top >= 0 && box.bottom <= innerHeight && document.documentElement.scrollWidth <= innerWidth;
    }), 'The start action stays visible without horizontal scrolling on small screens');
  }
  await page.screenshot({ path: '.next/voice-room-ready-mobile.png', fullPage: true });
  await page.setViewport({ width: 1440, height: 900 });
  await page.reload({ waitUntil: 'networkidle0' });
  await page.waitForSelector('[data-interview-mode="VOICE"]');
  assert.equal(speeches.length, 0, 'Reload preserves the channel but never auto-opens the microphone');
  if (codingPicker) {
    const avatar = 'video[aria-label="Video người phỏng vấn Simli"]';
    const picker = '[role="dialog"]:has(select)';
    const panel = '[aria-label="Đoạn chat buổi phỏng vấn"]';
    await click('Bắt đầu trò chuyện');
    await page.waitForSelector(`${avatar}[data-ready="true"]`);
    await page.$eval(avatar, video => { window.__avatarVideo = video; });
    await click('Hiện đoạn chat');
    await feed();
    await page.waitForSelector(picker, { visible: true });
    assert.equal(questionLoads.length, 0, 'The candidate must pick the language before the next question is requested');
    assert.equal(await page.$('button::-p-text(Thử tải lại câu hỏi)'), null);
    assert.equal(await page.$eval(avatar, video => video === window.__avatarVideo), true);
    assert.equal(await page.evaluate(() => window.__voiceStream.getAudioTracks()[0].readyState), 'live');

    await page.setViewport({ width: 390, height: 844 });
    await page.keyboard.press('Escape');
    await page.mouse.click(8, 8);
    await page.select(`${picker} select`, 'python');
    await page.click(`${picker} button[type="button"]`);
    await click('Tiếp tục phỏng vấn');
    await page.waitForSelector('[role="dialog"]:not(:has(select))', { hidden: true });
    assert.equal(await page.$eval(`${picker} select`, select => select.value), 'python');
    await click('Tạo câu hỏi');
    await page.waitForSelector(`${picker} [role="alert"]`);
    assert.equal(await page.$eval(avatar, video => video === window.__avatarVideo), true);
    assert.equal(await page.$eval(`${picker} select`, select => select.value), 'python');
    await click('Tạo câu hỏi');
    await page.waitForSelector(picker, { hidden: true });
    await page.waitForSelector(`${panel} .cm-content`);
    await page.waitForFunction(() => window.__voiceStream.getAudioTracks()[0].enabled);
    assert.equal(questionLoads.length, 2);
    assert.equal(questionLoads[0].request_id, questionLoads[1].request_id);
    assert.equal(avatarRequests.length, 1);
    assert.deepEqual(await page.evaluate(() => [window.__simliMock.starts, window.__simliMock.stops, window.__microphoneStarts, window.__cameraStarts]), [1, 0, 1, 1]);
    assert.equal(await page.$eval(avatar, video => video === window.__avatarVideo), true);
    assert.match(await page.$eval('.cm-content', editor => editor.textContent), /def total\(items\):/);
    assert.ok(await page.$eval(panel, element => Math.abs(element.getBoundingClientRect().width - innerWidth) < 1));

    await page.setViewport({ width: 1440, height: 900 });
    assert.ok(await page.$eval(panel, element => element.clientWidth > innerWidth / 2));
    assert.ok(await page.$eval('.cm-editor', editor => editor.clientHeight > 300));
    assert.ok(await page.$eval(avatar, video => video.getBoundingClientRect().width > 0));
    assert.deepEqual(errors, []);
    console.log('PASS: in-call language selection, retry with the same media session, and larger desktop and mobile code workspace.');
  } else if (browserFallback) {
    await click('Bắt đầu trò chuyện');
    if (disconnect || disconnectDuringStt) {
      await page.waitForSelector('video[data-ready="true"]');
      await page.waitForSelector('::-p-text(Người phỏng vấn đang nói)');
      if (disconnectDuringStt) {
        await feed();
        await page.waitForSelector('::-p-text(Đang nhận diện lời nói…)');
        await page.$eval('video', video => {
          const stream = video.srcObject;
          const [track] = stream.getVideoTracks();
          stream.removeTrack(track);
          stream.dispatchEvent(new MediaStreamTrackEvent('removetrack', { track }));
        });
      } else {
        await page.evaluate(() => window.__simliDisconnect());
      }
    }
    await page.waitForSelector('::-p-text(Phát giọng đọc trên trình duyệt)');
    if (!disconnectDuringStt) {
      await page.waitForFunction(() => window.__browserSpeech.some(audio => audio.sampleRate === 24000 && audio.duration > 0));
    }
    assert.equal(await page.$('video[data-ready="true"]'), null);
    assert.equal(speeches.length, 1, 'Fallback reuses the active TTS request');
    assert.equal(avatarRequests.length, unconfigured ? 0 : 1);
    assert.equal(await page.evaluate(() => window.__microphoneStarts), 1);
    if (disconnectDuringStt) {
      await page.waitForSelector('::-p-text(Đang nhận diện lời nói…)');
      assert.equal(await page.evaluate(() => window.__voiceStream.getAudioTracks()[0].readyState), 'live');
      releaseRecording();
    } else await feed();
    await page.waitForSelector('[data-answered-count="1"]');
    assert.equal(answers.length, 1);
    assert.equal(answers[0].turn_id, 't1');
    assert.equal(answers[0].candidate_response, 'Em dùng transaction để bảo đảm tính nhất quán.');
    assert.equal(transcriptions.filter(item => item.turn_id === 't1' && item.phase === 'final').length, 1);
    await page.waitForFunction(() => window.__browserSpeech.some(audio => audio.sampleRate === 44100 && audio.duration > 0));
    assert.equal(speeches.filter(item => item.turn_id === 't1').length, 1);
    assert.equal(await page.evaluate(() => window.__microphoneStarts), 1, 'Fallback keeps the same microphone');
    await click('Kết thúc phiên');
    await click('Kết thúc lượt');
    await page.waitForFunction(() => window.__voiceStream.getAudioTracks()[0].readyState === 'ended');
    assert.deepEqual(errors, []);
    console.log('PASS: browser TTS, existing STT, and answer submission survive unavailable Simli.');
  } else {
    await click('Bắt đầu trò chuyện');
    await page.waitForSelector('video[data-ready="true"]');
    await page.waitForSelector('video[aria-label="Camera của bạn"][data-active="true"]');
    assert.equal(await page.$('.animate-spin'), null, 'Voice room never displays a spinning loader');
    assert.equal(await page.$('[role="dialog"]'), null, 'Voice room does not open a blocking loading dialog');
    await page.waitForSelector('::-p-text(Người phỏng vấn đang nói)');
    await page.screenshot({ path: '.next/voice-smoke-active-clean.png', fullPage: true });

    // Verify camera toggle off & back on cleanly without affecting voice stream
    await click('Tắt camera');
    await page.waitForSelector('video[aria-label="Camera của bạn"][data-active="false"]');
    assert.equal(await page.evaluate(() => window.__cameraStream.getVideoTracks()[0].readyState), 'ended', 'Turning camera off stops video tracks');
    await click('Bật camera');
    await page.waitForSelector('video[aria-label="Camera của bạn"][data-active="true"]');

    await feed();
    await page.waitForSelector('[data-answered-count="1"]');
    assert.equal(answers.length, 1, 'Silence automatically submits exactly one V2 answer');
    assert.equal(answers[0].turn_id, 't1');
    assert.ok(await page.$('[aria-label="Có tin nhắn mới"]'), 'New turn triggers unread badge when chat is closed');

    // Open Zoom-style chat and verify full history (Turn 1 Q + A + Turn 2 Q)
    await click('Hiện đoạn chat');
    await page.waitForSelector('[aria-label="Đoạn chat buổi phỏng vấn"]');
    assert.ok(await page.$eval('[aria-label="Lịch sử câu hỏi và câu trả lời"]', element => element.textContent.includes('Em dùng transaction')), 'Submitted answer appears in Zoom chat history');
    await page.screenshot({ path: '.next/voice-smoke-active-chat.png', fullPage: true });

    await page.waitForSelector('::-p-text(Người phỏng vấn đang nói)');
    await page.click('button[aria-label="Tùy chỉnh cuộc trò chuyện"]');
    await page.waitForSelector('[role="dialog"]');
    await page.screenshot({ path: '.next/voice-room-settings.png', fullPage: true });
    await page.click('input[type="checkbox"]'); // Keep subsequent speech for manual completion.
    await click('Xong');
    await page.waitForFunction(() => !document.querySelector('[role="dialog"]'));
    failRecognition = true;
    await feed();
    await page.waitForSelector('button::-p-text(Nhận diện lại bản ghi)');
    await click('Nghe lại câu hỏi');
    assert.match(await page.$eval('[role="alert"]', element => element.textContent), /Dịch vụ giọng nói đang quá tải/);
    await page.evaluate(() => window.__capture.onmessage({ data: new Float32Array(2048) }));
    await page.waitForSelector('button[aria-label="Bật micro"]');
    assert.match(await page.$eval('[role="alert"]', element => element.textContent), /Dịch vụ giọng nói đang quá tải/);
    assert.ok(!await page.$eval('[aria-label="Nội dung lời nói"]', element => element.textContent.includes('Em dùng transaction')), 'A failed new recording must not be presented as a live draft');
    await page.screenshot({ path: '.next/voice-room-recognition-error.png', fullPage: true });
    const failedAudio = transcriptions.at(-1).audio;
    await click('Nhận diện lại bản ghi');
    await page.waitForSelector('button::-p-text(Tôi đã trả lời xong)');
    await page.waitForFunction(() => !document.body.textContent.includes('Đang nhận diện lời nói…'));
    assert.equal(transcriptions.at(-1).audio, failedAudio, 'Recognition retry reuses the exact recording');
    assert.equal(answers.length, 1, 'Manual mode does not auto-grade the recovered recording');
    assert.ok(await page.$eval('[aria-label="Nội dung lời nói"]', element => element.textContent.includes('Em dùng transaction')), 'Recovered speech is shown as read-only captions');

    // Unmute then mute mic, verify AI still speaks next question when mic is muted
    await click('Bật micro');
    await click('Tắt micro');
    assert.equal(await page.evaluate(() => window.__voiceStream.getAudioTracks()[0].enabled), false);
    await page.click('button[aria-label="Tùy chỉnh cuộc trò chuyện"]');
    await page.waitForSelector('[role="dialog"]');
    await page.click('input[type="checkbox"]'); // Oral programming uses the same automatic turn flow.
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => !document.querySelector('[role="dialog"]'));
    assert.equal(await page.evaluate(() => document.activeElement?.getAttribute('aria-label')), 'Tùy chỉnh cuộc trò chuyện', 'Closing settings returns keyboard focus to its trigger');

    const speechesBeforeSubmit = speeches.length;
    await click('Tôi đã trả lời xong');
    await page.waitForSelector('[data-answered-count="2"]');
    await page.waitForFunction((prev) => window.__simliMock.packets > 0 && prev >= 0, {}, speechesBeforeSubmit);
    assert.equal(speeches.length, speechesBeforeSubmit + 1, 'AI Avatar continues speaking next question even when candidate mic is muted');
    assert.equal(await page.evaluate(() => window.__voiceStream.getAudioTracks()[0].enabled), false, 'Candidate mic stays muted while AI speaks');
    assert.equal(await page.$('textarea'), null, 'Oral programming must have no code or text editor');
    assert.equal(await page.$('button::-p-text(Mở editor coding)'), null);

    await click('Bật micro');
    assert.equal(await page.evaluate(() => window.__voiceStream.getAudioTracks()[0].enabled), true);
    const feedSpeech = async seconds => page.evaluate(seconds => {
      for (let i = 0; i < Math.ceil(window.__captureRate * seconds / 2048); i++) {
        window.__capture.onmessage({ data: new Float32Array(2048).fill(0.12) });
      }
    }, seconds);
    const oral = 'Em duyệt từng phần tử, cộng vào tổng và kiểm tra mảng rỗng.';
    await feedSpeech(4.5);
    await page.waitForFunction(text => document.querySelector('[aria-label="Nội dung lời nói"]')?.textContent.includes(text), {}, oral);
    assert.match(await page.$eval('[role="status"]', node => node.textContent), /Đang nghe bạn/, 'Microphone feedback stays active while captions arrive');
    assert.equal(answers.length, 2, 'A caption segment must not submit an unfinished answer');
    assert.equal(await page.$('textarea, [contenteditable="true"]'), null, 'Captions are read-only');
    await page.screenshot({ path: '.next/voice-captions-speaking.png', fullPage: true });
    await feedSpeech(4.2);
    await page.waitForFunction(text => document.querySelector('[aria-label="Nội dung lời nói"]')?.textContent.includes(`${text} ${text}`), {}, oral);
    assert.equal(answers.length, 2, 'Multiple caption segments still belong to one spoken answer');
    await page.evaluate(() => {
      for (let i = 0; i < Math.ceil(window.__captureRate * 1.5 / 2048); i++) {
        window.__capture.onmessage({ data: new Float32Array(2048) });
      }
    });
    await page.waitForSelector('[aria-label="Xác nhận lời nói"]');
    await new Promise(resolve => setTimeout(resolve, 1300));
    assert.equal(answers.length, 2, 'Disagreement blocks automatic grading even after silence');
    assert.equal(await page.$eval('button::-p-text(Tôi đã trả lời xong)', element => element.disabled), true);
    assert.ok(await page.$('[aria-label="Nghe lại đoạn cần xác nhận"]'), 'The original audio can be replayed');
    await page.screenshot({ path: '.next/voice-recognition-review.png', fullPage: true });
    await page.setViewport({ width: 320, height: 740 });
    assert.ok(await page.evaluate(() => {
      const box = document.querySelector('[aria-label="Xác nhận lời nói"]').getBoundingClientRect();
      return box.height <= innerHeight * 0.5 && document.documentElement.scrollWidth <= innerWidth;
    }), 'Long review content remains scrollable and fits the mobile viewport');
    await page.screenshot({ path: '.next/voice-recognition-review-mobile.png', fullPage: true });
    await page.setViewport({ width: 1440, height: 900 });
    const contextual = transcriptions.filter(item => item.turn_id === 't3' && item.phase === 'final').at(-1);
    assert.ok(Buffer.from(contextual.audio, 'base64').readUInt32LE(40) / 32000 > 9,
      'Final recognition receives the full contextual audio, not the last caption chunk');
    await page.keyboard.press('Escape');
    assert.ok(await page.$('[aria-label="Xác nhận lời nói"]'), 'Closing the review cannot silently discard recognized speech');
    await click('Dùng bản đối chiếu');
    await page.waitForSelector('[data-answered-count="3"]');
    assert.equal(answers[2].candidate_response, 'Em dùng reduce để cộng các phần tử và kiểm tra mảng rỗng.',
      'Only the selected final result is graded; preview captions are replaced, not appended');
    assert.ok(!answers[2].candidate_response.includes('BÀI LÀM'));
    await page.waitForSelector('::-p-text(Người phỏng vấn đang nói)');
    await page.screenshot({ path: '.next/voice-smoke-active.png', fullPage: true });
    await page.setViewport({ width: 390, height: 844 });
    await click('Đóng đoạn chat');
    await page.screenshot({ path: '.next/voice-smoke-mobile.png', fullPage: true });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1), 'Mobile voice controls must not overflow horizontally');
    await page.click('button[aria-label="Tùy chỉnh cuộc trò chuyện"]');
    await page.waitForSelector('[role="dialog"]');
    assert.ok(await page.evaluate(() => {
      const box = document.querySelector('[role="dialog"]').getBoundingClientRect();
      return box.left >= 0 && box.right <= innerWidth && box.top >= 0 && box.bottom <= innerHeight;
    }), 'Settings must fit the mobile viewport');
    await page.screenshot({ path: '.next/voice-room-settings-mobile.png', fullPage: true });
    await click('Xong');
    await page.waitForFunction(() => !document.querySelector('[role="dialog"]'));
    await click('Kết thúc phiên');
    await click('Kết thúc lượt');
    await page.waitForFunction(() => window.__voiceStream.getAudioTracks()[0].readyState === 'ended');
    assert.equal(await page.evaluate(() => window.__voiceStream.getAudioTracks()[0].readyState), 'ended');
    assert.equal(await page.evaluate(() => window.__cameraStream.getVideoTracks()[0].readyState), 'ended', 'Ending the interview stops the candidate webcam');
    await page.screenshot({ path: '.next/voice-smoke.png', fullPage: true });
    assert.equal(answers.length, 3);
    assert.equal(speeches.length, 4, 'Each new question is synthesized once; rerenders must not create paid requests');
    assert.ok(!requests.some(url => url.includes('localhost:8001')), 'Controlled avatar must not connect to the legacy streaming service');
    assert.ok(!requests.some(url => new URL(url).pathname.startsWith('/models/')), 'Simli must not load any old 3D avatar');
    const simli = await page.evaluate(() => window.__simliMock);
    assert.equal(simli.starts, 1, 'New questions reuse the same Simli session');
    assert.equal(simli.stops, 1, 'Ending the interview closes Simli');
    assert.ok(simli.clears > 0 && simli.bytes > 0, 'Interruption clears Simli audio, and TTS is sent as PCM');
    assert.deepEqual(errors, []);
    console.log('PASS: video-call layout, webcam PiP, mic-only mute, Zoom chat toggle, barge-in, retry, live read-only captions, and media cleanup.');
  }
} catch (error) {
  console.error('Browser errors:', errors);
  console.error('Voice requests:', { speeches, transcriptionCount: transcriptions.length, answers });
  if (testPage) {
    console.error((await testPage.$eval('body', element => element.innerText)).slice(-6500));
    await testPage.screenshot({ path: '.next/voice-smoke-failure.png', fullPage: true });
  }
  throw error;
} finally { await browser.close(); }
