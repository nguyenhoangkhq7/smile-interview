// Real UI/Web Audio with isolated HTTP and avatar fixtures; no live interview writes.
import assert from 'node:assert/strict';
import puppeteer from 'puppeteer';

const base = process.argv[2] || 'http://localhost:3220';
const browser = await puppeteer.launch({ headless: true, args: ['--autoplay-policy=no-user-gesture-required'] });
const question = 'Bạn kiểm tra truy vấn SQL chậm như thế nào?';
const clarificationQuestion = 'Dữ liệu đầu vào có thể trùng lặp không ạ?';
const clarificationReply = 'Có, dữ liệu đầu vào có thể trùng lặp.';
const offTopicQuestion = 'Cho em hỏi bây giờ mấy giờ rồi?';
const offTopicReply = 'Mình vẫn đang ở câu hỏi hiện tại.';
const uncertainText = 'Đoạn đó ấy ạ';
const uncertainReply = 'Bạn muốn hỏi làm rõ đề bài hay gửi câu trả lời?';
const followUp = 'Bạn chọn chỉ mục nào cho truy vấn trên?';
const openingText = 'Chào bạn, mình là Minh, người phỏng vấn AI tại Smile. Hôm nay chúng ta trao đổi về Backend Developer. Bạn có thể giới thiệu bản thân được không?';
const intro = 'Em tên Nam, em đã làm backend bằng Spring Boot.';
const future = seconds => new Date(Date.now() + seconds * 1000).toISOString();

async function scenario(mode, action) {
  const id = `lifecycle-${mode}-${action}`;
  const browserSpeech = action === 'avatar-unavailable' || action === 'clarification';
  const page = await browser.newPage();
  const errors = [], commands = [], answers = [], transcriptions = [], speeches = [], questionLoads = [], clarifications = [];
  const intents = [];
  let session = null, failedIntro = false, failedSpeech = false;
  let queuedSubmission = null, releaseGrade = false;
  page.on('pageerror', error => errors.push(error.message));
  await page.setViewport({ width: 1280, height: 900 });
  await page.evaluateOnNewDocument(() => {
    localStorage.setItem('auth-storage', JSON.stringify({ state: {
      user: { id: 'test', username: 'Test', role: 'USER' }, isAuthenticated: true,
      token: `e30.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }))}.fixture`,
    }, version: 0 }));
    const context = new AudioContext({ sampleRate: 16000 });
    navigator.mediaDevices.enumerateDevices = async () => [{ kind: 'audioinput', deviceId: 'mic-1', groupId: 'g1', label: 'Mic' }];
    navigator.mediaDevices.getUserMedia = async (constraints) => {
      if (constraints?.video && !constraints?.audio) {
        const canvas = document.createElement('canvas'); canvas.width = 160; canvas.height = 100;
        return canvas.captureStream(1);
      }
      const stream = context.createMediaStreamDestination().stream; window.__voiceStream = stream; return stream;
    };
    Object.getPrototypeOf(context.audioWorklet).addModule = async () => {};
    window.AudioWorkletNode = class extends GainNode {
      constructor(ctx) { super(ctx); this.port = { onmessage: null }; window.__capture = this.port; window.__captureRate = ctx.sampleRate; }
    };
  });
  const finish = reason => {
    session.is_finished = true; session.pending_turn = null; session.awaiting_question = false;
    session.conversation.phase = 'CLOSING'; session.conversation.expires_at = future(120);
    session.conversation.message = { message_id: 'farewell', text: 'Cảm ơn bạn đã tham gia. Chúc bạn một ngày tốt lành, chào bạn!' };
    session.report = { ...session.report, termination_reason: reason };
  };
  await page.setRequestInterception(true);
  page.on('request', async request => {
    const url = new URL(request.url());
    const headers = { 'content-type': 'application/json', 'access-control-allow-origin': base,
      'access-control-allow-headers': 'authorization,content-type', 'access-control-allow-methods': 'GET, POST, OPTIONS',
      'access-control-allow-credentials': 'true',
      'access-control-expose-headers': 'X-Audio-Sample-Rate, X-Audio-Format' };
    const send = (body, status = 200) => request.respond({ status, headers, body: JSON.stringify(body) });
    if (request.method() === 'OPTIONS') return send({});
    if (!url.pathname.startsWith('/api/')) return url.origin === base || url.protocol === 'data:' ? request.continue() : request.abort();
    if (url.pathname === `/api/v1/sessions/${id}`) return send({ id, status: 'In progress', turns: [] });
    if (url.pathname.endsWith('/interview/limits')) {
      return send({ maxQuestions: 40, durationSeconds: 7200, maxQuestionsPerObjective: 8, voiceEnabled: true });
    }
    if (url.pathname.endsWith('/interview/start')) {
      session = { schema_version: 2, session_id: id, state_version: 1, is_finished: false,
        deadline_at: future(900), config: JSON.parse(request.postData()), pending_turn: null, turns: [],
        report: { termination_reason: null,
          objectives: [{ objective_id: 'o1', skill_id: 'postgresql', claim: 'SQL', jd_evidence_spans: [],
            assessment: 'NOT_ASSESSED', stop_reason: null, strengths: [], weaknesses: [], evidence: [] }] },
        conversation: { phase: 'OPENING', message: { message_id: 'greeting', text: openingText },
          opening: { interviewer_name: 'Minh', company: 'Smile' },
          opening_text: openingText, introduction: '', expires_at: future(180) } };
      return send(session);
    }
    if (url.pathname.endsWith('/interview/conversation')) {
      const command = JSON.parse(request.postData()); commands.push({ ...command, phase: session.conversation.phase, at: Date.now() });
      assert.equal(command.expected_state_version, session.state_version);
      assert.equal(command.message_id, session.conversation.message.message_id);
      if (action === 'retry' && command.action === 'SUBMIT_INTRODUCTION' && !failedIntro) {
        failedIntro = true; return send({ message: 'Lỗi tạm thời, hãy gửi lại giới thiệu.' }, 503);
      }
      const c = session.conversation;
      if (command.action === 'NEXT') {
        c.phase = c.phase === 'OPENING' ? 'SELF_INTRODUCTION' : 'FINISHED';
        c.expires_at = future(action === 'timeout' ? 1 : 120);
      } else {
        assert.equal(session.turns.length, 0);
        c.introduction = command.action === 'SKIP_INTRODUCTION' ? '' : command.introduction;
        c.phase = 'INTERVIEW'; session.deadline_at = future(900);
        session.awaiting_question = true;
      }
      session.state_version++; return send(session);
    }
    if (url.pathname.endsWith('/interview/next-question')) {
      const command = JSON.parse(request.postData()); questionLoads.push(command);
      assert.equal(command.expected_state_version, session.state_version);
      assert.ok(session.awaiting_question);
      const retries = questionLoads.filter(load => load.expected_state_version === session.state_version);
      if (action === 'question-retry' && session.turns.length === 1 && retries.length <= (mode === 'TEXT' ? 4 : 1)) {
        return send({ message: 'AI chưa tạo được câu hỏi, hãy thử lại.' }, 503);
      }
      const first = session.turns.length === 0;
      session.pending_turn = { turn_id: `technical-${session.turns.length + 1}`, objective_id: 'o1', mode: 'DEBUGGING',
        question: first ? question : followUp, introduction: first ? 'Cảm ơn bạn. Mình bắt đầu phần chuyên môn nhé.' : '' };
      session.awaiting_question = false; session.state_version++; return send(session);
    }
    if (url.pathname.endsWith('/interview/candidate-intent')) {
      const command = JSON.parse(request.postData());
      assert.equal(command.turn_id, session.pending_turn.turn_id);
      assert.equal(command.expected_state_version, session.state_version);
      if (command.candidate_response === 'Lỗi phân loại thử nghiệm') return send({ message: 'Chưa xác định được ý của bạn.' }, 503);
      const intent = command.candidate_response === offTopicQuestion ? 'OFF_TOPIC'
        : command.candidate_response === uncertainText ? 'UNCERTAIN'
        : command.candidate_response === clarificationQuestion ? 'CLARIFICATION' : 'ANSWER';
      intents.push(intent);
      if (mode === 'VOICE' && action === 'clarification') {
        await new Promise(resolve => setTimeout(resolve, intent === 'CLARIFICATION' ? 1100 : 350));
      }
      return send({ intent });
    }
    if (url.pathname.endsWith('/interview/respond')) {
      const command = JSON.parse(request.postData()); answers.push(command);
      assert.equal(session.conversation.phase, 'INTERVIEW');
      assert.equal(command.turn_id, session.pending_turn.turn_id);
      if ((mode === 'VOICE' && action === 'question-retry' && !session.turns.length) || action === 'provider-outage') {
        session.state_version++;
        queuedSubmission = { ...structuredClone(session), pending_turn: null, paused_remaining_seconds: 10,
          submission: { status: 'QUEUED', turn_id: command.turn_id, candidate_response: command.candidate_response,
            received_at: new Date().toISOString() } };
      }
      session.turns.push({ turn_id: session.pending_turn.turn_id, objective_id: session.pending_turn.objective_id,
        mode: session.pending_turn.mode, question: session.pending_turn.question,
        answer: command.candidate_response, feedback: 'Đã ghi nhận.' });
      session.state_version++;
      if (action === 'provider-outage') {
        session.pending_evaluations = session.turns.length;
        session.turns.at(-1).feedback = null;
        releaseGrade = true;
      }
      if (['provider-outage', 'question-retry'].includes(action) && session.turns.length === 1) {
        session.pending_turn = null; session.awaiting_question = true;
      } else finish('PLAN_COMPLETE');
      return send(queuedSubmission || session);
    }
    if (url.pathname.endsWith('/interview/clarify')) {
      const command = JSON.parse(request.postData());
      clarifications.push(command);
      assert.equal(command.kind, 'CLARIFY_PROMPT');
      assert.equal(command.turn_id, session.pending_turn.turn_id);
      assert.equal(command.expected_state_version, session.state_version);
      assert.equal(command.candidate_question, clarificationQuestion);
      session.pending_turn.clarifications = [{ kind: command.kind, question: command.candidate_question, answer: clarificationReply }];
      session.state_version++;
      return send(session);
    }
    if (url.pathname.endsWith('/interview/stop')) {
      session.state_version++; finish('USER_STOP'); return send(session);
    }
    if (url.pathname.endsWith('/voice/config')) return send({ enabled: true, format: 'pcm', sample_rate: 24000,
      avatar: { provider: 'simli', configured: !browserSpeech, sample_rate: 16000 } });
    if (url.pathname.endsWith('/voice/avatar-session')) return send({ session_token: 'fixture-token' });
    if (action === 'clarification' && url.pathname.endsWith('/voice/ack')) {
      assert.equal(JSON.parse(request.postData()).kind, 'OFF_TOPIC');
      return request.respond({ status: 200, headers: { ...headers, 'content-type': 'audio/pcm',
        'X-Audio-Format': 'pcm', 'X-Audio-Sample-Rate': '24000' }, body: Buffer.alloc(4800, 1) });
    }
    if (url.pathname.endsWith('/voice/speech')) {
      speeches.push({ ...JSON.parse(request.postData()), phase: session.conversation.phase, at: Date.now() });
      if (action === 'speech-error' && session.conversation.phase === 'OPENING' && !failedSpeech) {
        failedSpeech = true; return send({ message: 'Không thể phát lời mở đầu. Hãy thử lại.' }, 503);
      }
      return request.respond({ status: 200, headers: { ...headers, 'content-type': 'audio/pcm',
        'X-Audio-Format': 'pcm', 'X-Audio-Sample-Rate': '24000' }, body: Buffer.alloc(browserSpeech ? 24000 : 4800, 1) });
    }
    if (url.pathname.endsWith('/voice/transcribe')) {
      const command = JSON.parse(request.postData()); transcriptions.push({ ...command, stage: session.conversation.phase });
      assert.ok(['SELF_INTRODUCTION', 'INTERVIEW'].includes(session.conversation.phase));
      const technicalText = action !== 'clarification' ? 'Em dùng EXPLAIN ANALYZE.'
        : !intents.includes('OFF_TOPIC') ? offTopicQuestion
        : !clarifications.length ? clarificationQuestion : 'Em dùng EXPLAIN ANALYZE.';
      return send({ phase: command.phase, verification: 'not_requested', review_required: false,
        text: session.conversation.phase === 'SELF_INTRODUCTION' ? intro : technicalText });
    }
    if (url.pathname.endsWith('/interview')) {
      if (releaseGrade) queuedSubmission = null;
      return send(queuedSubmission || session || {}, session ? 200 : 404);
    }
    return send({});
  });
  const click = async label => { const button = await page.waitForFunction(text => [...document.querySelectorAll('button')].find(node => node.textContent.includes(text) || node.getAttribute('aria-label') === text), {}, label); await button.asElement().click(); };
  const waitPhase = phase => page.waitForSelector(`[data-conversation-phase="${phase}"]`);
  const failedQuestionLoad = () => page.waitForResponse(response => response.status() === 503 && response.url().endsWith('/next-question'));
  const feed = () => page.evaluate(() => {
    for (let i = 0; i < 6; i++) window.__capture.onmessage({ data: new Float32Array(1600).fill(0.12) });
    for (let i = 0; i < 16; i++) window.__capture.onmessage({ data: new Float32Array(1600) });
  });
  const assertClarification = async () => {
    await page.waitForFunction(text => document.body.innerText.includes(text), {}, clarificationReply);
    assert.equal(clarifications.length, 1);
    assert.equal(answers.length, 0, 'The clarification never enters the answer endpoint');
    assert.equal(session.pending_turn.turn_id, 'technical-1');
    assert.equal(session.turns.length, 0);
  };
  try {
    await page.goto(`${base}/interview/session/${id}`, { waitUntil: 'networkidle0' });
    await page.click(`input[name="interaction-mode"][value="${mode}"]`);
    await click('Bắt đầu phỏng vấn'); await waitPhase(mode === 'VOICE' ? 'OPENING' : 'SELF_INTRODUCTION');
    assert.equal(answers.length, 0); assert.equal(session.pending_turn, null);
    await page.setViewport({ width: 320, height: 740 });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await page.screenshot({ path: `.next/lifecycle-${mode}-opening.png`, fullPage: true });
    await page.setViewport({ width: 1280, height: 900 });
    if (mode === 'VOICE') {
      assert.equal(await page.$('button::-p-text(Tiếp tục giới thiệu bản thân)'), null);
      assert.equal(await page.$('button::-p-text(Xem kết quả)'), null);
      await click('Hiện đoạn chat');
      assert.equal(await page.$eval('[aria-label="Nội dung câu hỏi"]', node => node.textContent), openingText, 'Chat sidebar displays what AI is saying');
      await click('Bắt đầu trò chuyện');
      await page.waitForFunction(() => window.__capture?.onmessage);
      await feed();
      assert.equal(transcriptions.length, 0, 'Opening cannot become a candidate answer');
      if (action === 'speech-error') {
        await page.waitForSelector('[role="alert"]');
        assert.ok(await page.$('button::-p-text(Tiếp tục trò chuyện)'), 'Manual transition is only a recovery action');
        await click('Thử lại giọng đọc');
      }
      await waitPhase('SELF_INTRODUCTION');
      assert.ok(commands[0].at - speeches[0].at >= 300, 'Wait for speech playback, beyond download completion');
      const spoken = speeches.length;
      await page.reload({ waitUntil: 'networkidle0' }); await waitPhase('SELF_INTRODUCTION');
      await click('Bắt đầu trò chuyện');
      await page.waitForSelector(browserSpeech ? '::-p-text(Phát giọng đọc trên trình duyệt)' : 'video[data-ready="true"]');
      assert.equal(speeches.length, spoken, 'Reload resumes introduction without repeating the greeting');
      await page.evaluate(() => { window.__room = document.querySelector('[data-interview-mode="VOICE"]'); window.__avatar = document.querySelector('video'); });
      await feed(); await waitPhase('INTERVIEW');
      assert.ok(await page.evaluate(() => window.__room === document.querySelector('[data-interview-mode="VOICE"]') && window.__avatar === document.querySelector('video')), 'One room and avatar persist across conversation phases');
      assert.equal(answers.length, 0); assert.equal(session.conversation.introduction, intro);
      if (!browserSpeech) await page.waitForFunction(() => window.__simliMock.packets > 0);
      if (action === 'paused-stop') {
        await click('Tắt micro'); await click('Kết thúc phiên'); await click('Kết thúc lượt');
      } else if (action === 'question-retry') {
        await click('Hiện đoạn chat');
        const failed = failedQuestionLoad();
        await feed();
        await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes('Đang chấm câu trả lời'));
        assert.equal(await page.$('[role="dialog"]'), null, 'Voice grading uses inline status instead of a blocking loading dialog');
        await page.waitForSelector('[data-interview-mode="VOICE"]', { visible: true });
        assert.equal(await page.$('summary::-p-text(Xem bài đã nộp)'), null);
        await page.waitForFunction(() => !window.__voiceStream.getAudioTracks()[0].enabled);
        assert.ok(await page.evaluate(() => window.__avatar === document.querySelector('video')
          && window.__simliMock.stops === 0), 'Grading keeps the active avatar connected');
        releaseGrade = true;
        await failed;
        await page.waitForFunction(() => !window.__voiceStream.getAudioTracks()[0].enabled);
        assert.equal(answers.length, 1);
        await page.waitForFunction(text => document.body.innerText.includes(text), {}, followUp);
        assert.equal(questionLoads[1].request_id, questionLoads[2].request_id, 'Automatic retry reuses the request ID');
        await page.waitForFunction(() => window.__voiceStream.getAudioTracks()[0].enabled);
        assert.ok(await page.evaluate(() => window.__avatar === document.querySelector('video')));
        assert.equal(answers.length, 1, 'Question recovery does not regrade the voice answer');
        await feed();
      } else if (action === 'clarification') {
        await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes('Đến lượt bạn trả lời'));
        const offTopicSpeech = page.waitForResponse(response => response.url().endsWith('/voice/ack') && response.request().method() === 'POST');
        const intentRequest = page.waitForRequest(request => request.url().endsWith('/candidate-intent') && request.method() === 'POST');
        await feed();
        await intentRequest;
        await page.waitForSelector('button::-p-text(Chờ thêm)', { timeout: 500 });
        await offTopicSpeech;
        assert.equal(answers.length, 0);
        assert.equal(clarifications.length, 0);
        await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes('Đến lượt bạn trả lời'));
        const clarificationSpeech = page.waitForResponse(response => response.url().endsWith('/voice/speech')
          && response.request().method() === 'POST' && JSON.parse(response.request().postData() ?? '{}').clarification === true);
        await feed();
        await clarificationSpeech;
        await click('Hiện đoạn chat');
        await assertClarification();
        await page.waitForFunction(() => document.querySelector('[role="status"]')?.textContent?.includes('Đến lượt bạn trả lời'));
        await feed();
      } else await feed();
      await waitPhase('CLOSING');
      assert.equal(await page.$('button::-p-text(Xem kết quả)'), null, 'Farewell needs no navigation action');
      if (!(await page.$('[aria-label="Đoạn chat buổi phỏng vấn"]'))) await click('Hiện đoạn chat');
      assert.match(await page.$eval('[aria-label="Nội dung câu hỏi"]', node => node.textContent), /chào bạn!/, 'The chat sidebar displays the farewell');
      assert.equal(await page.$eval('h1', node => node.textContent), 'Phỏng vấn giọng nói');
      await page.waitForFunction(() => !document.querySelector('[data-interview-mode="VOICE"]'), { timeout: 10000 });
      const closing = speeches.find(item => item.phase === 'CLOSING');
      assert.ok(closing, 'Farewell is spoken');
      assert.ok(commands.at(-1).at - closing.at >= 300, 'Results wait for farewell playback');
      assert.equal(session.conversation.phase, 'FINISHED');
      assert.equal(answers.length, action === 'paused-stop' ? 0 : action === 'question-retry' ? 2 : 1);
    } else {
      await waitPhase('SELF_INTRODUCTION');
      assert.equal(await page.$('button::-p-text(Giới thiệu bản thân)'), null, 'Reading the greeting requires no next-step button');
      if (action === 'stop') {
        await click('Kết thúc phiên'); await click('Kết thúc lượt');
      } else {
        if (action === 'skip') await click('Bỏ qua giới thiệu');
        else if (action !== 'timeout') {
          await page.reload({ waitUntil: 'networkidle0' }); await waitPhase('SELF_INTRODUCTION');
          await page.type('#interview-answer', intro);
          await click('Gửi câu trả lời');
          if (action === 'retry') {
            await page.waitForSelector('[role="alert"]');
            assert.equal(await page.$eval('#interview-answer', node => node.value), intro);
            await click('Gửi câu trả lời');
            await waitPhase('INTERVIEW');
            const submitted = commands.filter(item => item.action === 'SUBMIT_INTRODUCTION');
            assert.equal(submitted[0].request_id, submitted[1].request_id);
          }
        }
        await waitPhase('INTERVIEW');
        await page.waitForFunction(text => document.body.innerText.includes(text), {}, question);
        assert.equal(session.turns.length, 0, 'Introduction does not spend a technical question');
        if (action === 'skip' || action === 'timeout') assert.equal(session.conversation.introduction, '');
        await click('Lịch sử');
        assert.match(await page.$eval('[role="dialog"]', node => node.textContent), /Mở đầu và giới thiệu bản thân/);
        await click('Đóng lịch sử');
        if (action === 'clarification') {
          await page.locator('#interview-answer').fill(offTopicQuestion);
          await click('Gửi câu trả lời');
          await page.waitForFunction(text => document.body.innerText.includes(text), {}, offTopicReply);
          assert.equal(answers.length, 0);
          assert.equal(clarifications.length, 0);
          await page.locator('#interview-answer').fill(uncertainText);
          await click('Gửi câu trả lời');
          await page.waitForFunction(text => document.body.innerText.includes(text), {}, uncertainReply);
          assert.equal(await page.$eval('#interview-answer', node => node.value), uncertainText);
          await page.locator('#interview-answer').fill('Lỗi phân loại thử nghiệm');
          await click('Gửi câu trả lời');
          await page.waitForFunction(() => document.body.innerText.includes('Chưa xác định được ý của bạn.'));
          assert.equal(await page.$eval('#interview-answer', node => node.value), 'Lỗi phân loại thử nghiệm');
          assert.equal(answers.length, 0);
          await page.locator('#interview-answer').fill(clarificationQuestion);
          await click('Gửi câu trả lời');
          await assertClarification();
          assert.equal(await page.$eval('#interview-answer', node => node.value), '');
        }
        const firstFailure = action === 'question-retry' ? failedQuestionLoad() : null;
        if (action === 'clarification') await page.locator('#interview-answer').fill('Em dùng EXPLAIN ANALYZE.');
        else await page.type('#interview-answer', 'Em dùng EXPLAIN ANALYZE.');
        await click('Gửi câu trả lời');
        if (action === 'provider-outage') {
          await page.waitForFunction(text => document.body.innerText.includes(text), {}, followUp);
          assert.match(await page.$eval('body', node => node.innerText), /hệ thống sẽ chấm sau/);
          await page.reload({ waitUntil: 'networkidle0' });
          await page.waitForFunction(text => document.body.innerText.includes(text), {}, followUp);
          await page.locator('#interview-answer').fill('Em chọn chỉ mục theo cột lọc.');
          await click('Gửi câu trả lời');
        }
        if (action === 'question-retry') {
          await firstFailure;
          await page.waitForSelector('button::-p-text(Thử tải lại câu hỏi)');
          const reloadFailure = failedQuestionLoad();
          await page.reload({ waitUntil: 'networkidle0' });
          await reloadFailure;
          await page.waitForSelector('button::-p-text(Thử tải lại câu hỏi)');
          assert.equal(await page.$eval('#interview-answer', node => node.value), 'Em dùng EXPLAIN ANALYZE.');
          assert.equal(await page.$('button::-p-text(Gửi câu trả lời)'), null);
          await click('Lịch sử');
          assert.match(await page.$eval('[role="dialog"]', node => node.textContent), /Em dùng EXPLAIN ANALYZE/);
          await click('Đóng lịch sử');
          await click('Thử tải lại câu hỏi');
          await page.waitForFunction(text => document.body.innerText.includes(text), {}, followUp);
          assert.equal(answers.length, 1, 'A failed question load must never resubmit the previous answer');
          assert.equal(questionLoads[3].request_id, questionLoads[5].request_id, 'Manual retry reuses the request ID after reload');
          await page.type('#interview-answer', 'Em chọn chỉ mục theo thứ tự cột lọc và sắp xếp.');
          await click('Gửi câu trả lời');
        }
      }
      await waitPhase('CLOSING');
      assert.match(await page.$eval('body', node => node.innerText), /chào bạn/);
      await page.reload({ waitUntil: 'networkidle0' }); await waitPhase('CLOSING');
      await page.setViewport({ width: 320, height: 740 });
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.screenshot({ path: `.next/lifecycle-${mode}-${action}.png`, fullPage: true });
      await click('Xem kết quả');
      await page.waitForFunction(() => !document.querySelector('[data-conversation-phase]'));
      assert.equal(session.conversation.phase, 'FINISHED');
      if (action === 'provider-outage') {
        await page.waitForFunction(() => document.body.innerText.includes('Còn 2 câu đang chờ chấm'));
        assert.equal(answers.length, 2);
        assert.equal(questionLoads.length, 2);
        session.pending_evaluations = 0;
        session.state_version += 2;
        await page.waitForFunction(() => document.querySelector('h1')?.textContent === 'Kết quả phỏng vấn');
        assert.equal(answers.length, 2);
      }
      assert.equal(speeches.length, 0, 'Text mode never calls TTS');
    }
    if (action === 'clarification') {
      assert.equal(answers[0].candidate_response, 'Em dùng EXPLAIN ANALYZE.');
      assert.deepEqual(intents, mode === 'VOICE'
        ? ['OFF_TOPIC', 'CLARIFICATION', 'ANSWER'] : ['OFF_TOPIC', 'UNCERTAIN', 'CLARIFICATION', 'ANSWER']);
    }
    assert.deepEqual(errors, []);
    console.log(`PASS: ${mode} ${action}, separate introduction, reload and farewell before results`);
  } catch (error) {
    console.error(mode, action, await page.evaluate(() => document.querySelector('[role="alert"]')?.textContent || document.body.innerText.slice(0, 450)));
    throw error;
  } finally { await page.close(); }
}
try {
  if (process.argv.includes('--provider-outage')) {
    await scenario('TEXT', 'provider-outage');
  } else if (process.argv.includes('--clarification')) {
    await scenario('TEXT', 'clarification');
    await scenario('VOICE', 'clarification');
  } else if (process.argv.includes('--avatar-unavailable')) {
    await scenario('VOICE', 'avatar-unavailable');
  } else {
    for (const action of ['retry', 'skip', 'timeout', 'stop', 'question-retry']) await scenario('TEXT', action);
    for (const action of ['success', 'paused-stop', 'speech-error', 'question-retry', 'avatar-unavailable']) {
      await scenario('VOICE', action);
    }
  }
} finally { await browser.close(); }
