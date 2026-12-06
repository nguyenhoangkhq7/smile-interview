import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import path from 'node:path';
import test from 'node:test';
import vm from 'node:vm';
import ts from 'typescript';

const src = path.resolve(import.meta.dirname, '../src');

function loadModule() {
  const file = path.join(src, 'components/features/interview/voiceChatMessages.ts');
  const compiled = ts.transpileModule(readFileSync(file, 'utf8'), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  }).outputText;

  const mocks = {
    '@/components/features/applications/applicationUi': {
      skillLabel: (id) => (id ? id.toUpperCase() : ''),
    },
    '@/services/evidenceInterview': {
      conversationPhase: (session) => session?.conversation?.phase ?? (session?.is_finished ? 'FINISHED' : 'INTERVIEW'),
      turnSkillId: (session, turn) =>
        session.report.objectives.find((objective) => objective.objective_id === turn.objective_id)?.skill_id ?? '',
    },
    './EvidenceSetup': {
      modeLabels: {
        CODING: 'Lập trình',
        DEBUGGING: 'Gỡ lỗi',
        DESIGN: 'Thiết kế hệ thống',
        TECHNICAL_EXPLANATION: 'Giải thích kỹ thuật',
        BEHAVIORAL: 'Hành vi',
      },
    },
  };

  const mod = { exports: {} };
  vm.runInNewContext(`(function(require, module, exports) { ${compiled}\n})`, {})(
    (specifier) => mocks[specifier] ?? {},
    mod,
    mod.exports,
  );
  return mod.exports;
}

const { buildVoiceChatMessages } = loadModule();

const baseReport = {
  termination_reason: null,
  objectives: [{ objective_id: 'o1', skill_id: 'postgresql' }],
};

test('keeps the clarification exchange with its question when the answer is graded', () => {
  const pending = {
    turn_id: 't1', objective_id: 'o1', mode: 'CODING', question: 'Viết hàm xử lý mảng.',
    clarifications: [{ kind: 'CLARIFY_PROMPT', question: 'Mảng có thể rỗng không?', answer: 'Có, mảng có thể rỗng.' }],
  };
  const active = { is_finished: false, turns: [], pending_turn: pending, report: baseReport };
  const history = { ...active, pending_turn: null, turns: [{ ...pending, answer: 'Em kiểm tra độ dài mảng.' }] };
  const activeMessages = buildVoiceChatMessages(active);
  const historyMessages = buildVoiceChatMessages(history);
  assert.equal(activeMessages[1].body, pending.clarifications[0].question);
  assert.equal(activeMessages[2].body, pending.clarifications[0].answer);
  assert.equal(historyMessages[1].id, activeMessages[1].id);
  assert.equal(historyMessages[2].id, activeMessages[2].id);
  assert.equal(historyMessages[3].body, history.turns[0].answer);
});

test('returns opening message as current question during OPENING and SELF_INTRODUCTION', () => {
  const session = {
    is_finished: false,
    turns: [],
    pending_turn: null,
    report: baseReport,
    conversation: {
      phase: 'OPENING',
      message: { message_id: 'm1', text: 'Chào bạn, mình là Minh.' },
      opening: { interviewer_name: 'Minh', company: 'Smile' },
      opening_text: 'Chào bạn, mình là Minh.',
      introduction: '',
      expires_at: new Date().toISOString(),
    },
  };

  const messages = buildVoiceChatMessages(session);
  assert.equal(messages.length, 1);
  assert.equal(messages[0].sender, 'AI');
  assert.equal(messages[0].body, 'Chào bạn, mình là Minh.');
  assert.equal(messages[0].isCurrentQuestion, true);
});

test('builds chronological chat history across intro, turns, code answers, and deduplicates pending intro feedback', () => {
  const session = {
    is_finished: false,
    report: baseReport,
    conversation: {
      phase: 'INTERVIEW',
      message: { message_id: 'm1', text: 'Chào bạn!' },
      opening: { interviewer_name: 'Minh', company: 'Smile' },
      opening_text: 'Chào bạn, hãy giới thiệu bản thân.',
      introduction: 'Em tên Nam, làm backend 3 năm.',
      expires_at: new Date().toISOString(),
    },
    turns: [
      {
        turn_id: 't1',
        objective_id: 'o1',
        mode: 'CODING',
        question: 'Viết truy vấn SQL.',
        answer: 'Em lọc theo user_id.',
        submitted_code: 'SELECT id FROM users;',
        feedback: 'Truy vấn gọn gàng.',
      },
    ],
    pending_turn: {
      turn_id: 't2',
      objective_id: 'o1',
      mode: 'TECHNICAL_EXPLANATION',
      introduction: 'Truy vấn gọn gàng. Giờ mình hỏi thêm về index nhé.',
      question: 'Khi nào cần composite index?',
    },
  };

  const messages = buildVoiceChatMessages(session);
  assert.deepEqual(
    Array.from(messages, (item) => [item.sender, item.label, Boolean(item.isCurrentQuestion)]),
    [
      ['AI', 'Mở đầu', false],
      ['CANDIDATE', 'Giới thiệu bản thân', false],
      ['AI', 'Câu 1 · POSTGRESQL · Lập trình', false],
      ['CANDIDATE', 'Câu trả lời 1', false],
      ['AI', 'Nhận xét', false],
      ['AI', 'Câu 2 · POSTGRESQL · Giải thích kỹ thuật', true],
    ],
  );
  assert.equal(messages[3].code, 'SELECT id FROM users;');
  assert.equal(messages[4].body, 'Truy vấn gọn gàng.');
  assert.equal(messages[5].intro, 'Giờ mình hỏi thêm về index nhé.');
});

test('includes queued submission and closing farewell appropriately', () => {
  const queuedSession = {
    is_finished: false,
    turns: [],
    pending_turn: null,
    submission: {
      status: 'QUEUED',
      turn_id: 't1',
      received_at: new Date().toISOString(),
      candidate_response: 'Em dùng transaction ACID.',
    },
    report: baseReport,
  };
  const queuedMessages = buildVoiceChatMessages(queuedSession);
  assert.equal(queuedMessages.length, 1);
  assert.equal(queuedMessages[0].sender, 'CANDIDATE');
  assert.equal(queuedMessages[0].statusTag, 'Đang chấm…');

  const closingSession = {
    is_finished: true,
    turns: [],
    pending_turn: null,
    report: baseReport,
    conversation: {
      phase: 'CLOSING',
      message: { message_id: 'farewell', text: 'Cảm ơn bạn, chào bạn!' },
      opening: { interviewer_name: 'Minh', company: 'Smile' },
      opening_text: 'Chào mừng bạn.',
      introduction: '',
      expires_at: new Date().toISOString(),
    },
  };
  const closingMessages = buildVoiceChatMessages(closingSession);
  assert.equal(closingMessages.at(-1).label, 'Kết thúc buổi phỏng vấn');
  assert.equal(closingMessages.at(-1).isCurrentQuestion, true);
});

test('never drops a question across pending -> queued -> graded -> next question across 3 turns', () => {
  const turnA = {
    turn_id: 'turn-a',
    objective_id: 'o1',
    mode: 'TECHNICAL_EXPLANATION',
    question: 'Hỏi A: State trong React hoạt động thế nào?',
  };
  const turnB = {
    turn_id: 'turn-b',
    objective_id: 'o1',
    mode: 'TECHNICAL_EXPLANATION',
    introduction: 'Nhận xét A. Tiếp theo mình hỏi sâu hơn nhé.',
    question: 'Hỏi B: Bạn lọc danh sách bằng state ra sao?',
    clarifications: [{ kind: 'CLARIFY_PROMPT', question: 'Lọc phía client phải không?', answer: 'Đúng rồi, lọc phía client.' }],
  };
  const turnC = {
    turn_id: 'turn-c',
    objective_id: 'o1',
    mode: 'DESIGN',
    introduction: 'Nhận xét B. Chuyển sang kiến trúc nhé.',
    question: 'Hỏi C: Thiết kế API phân trang như thế nào?',
  };
  const baseConversation = {
    phase: 'INTERVIEW',
    message: { message_id: 'm1', text: 'Chào bạn!' },
    opening: { interviewer_name: 'Minh', company: 'Smile' },
    opening_text: 'Chào bạn, hãy giới thiệu bản thân.',
    introduction: 'Em là lập trình viên web.',
    expires_at: new Date().toISOString(),
  };

  // Turn A pending -> Turn A queued (using fallbackPendingTurn when submission.turn is absent)
  const pendingAMsgs = buildVoiceChatMessages({
    is_finished: false, turns: [], pending_turn: turnA, report: baseReport, conversation: baseConversation,
  });
  const queuedAMsgs = buildVoiceChatMessages({
    is_finished: false,
    turns: [],
    pending_turn: null,
    submission: { status: 'QUEUED', turn_id: 'turn-a', received_at: new Date().toISOString(), candidate_response: 'Trả lời A1' },
    report: baseReport,
    conversation: baseConversation,
  }, turnA);
  assert.equal(pendingAMsgs.at(-1).id, 'turn-q-turn-a');
  assert.deepEqual(
    Array.from(queuedAMsgs.slice(-2), (m) => [m.id, m.sender, m.body, m.statusTag ?? '']),
    [
      ['turn-q-turn-a', 'AI', turnA.question, ''],
      ['turn-a-turn-a', 'CANDIDATE', 'Trả lời A1', 'Đang chấm…'],
    ],
  );

  // Turn B pending -> Turn B queued (using backend-preserved submission.turn) -> Turn B graded -> Turn C pending
  const gradedA = { ...turnA, answer: 'Trả lời A1', feedback: 'Nhận xét A.' };
  const queuedBMsgs = buildVoiceChatMessages({
    is_finished: false,
    turns: [gradedA],
    pending_turn: null,
    submission: {
      status: 'QUEUED',
      turn_id: 'turn-b',
      received_at: new Date().toISOString(),
      candidate_response: 'Trả lời B1',
      turn: turnB,
    },
    report: baseReport,
    conversation: baseConversation,
  });
  assert.deepEqual(
    Array.from(queuedBMsgs, (m) => [m.id, m.body]),
    [
      ['opening-greeting', baseConversation.opening_text],
      ['candidate-introduction', baseConversation.introduction],
      ['turn-q-turn-a', turnA.question],
      ['turn-a-turn-a', 'Trả lời A1'],
      ['turn-fb-turn-a', 'Nhận xét A.'],
      ['turn-q-turn-b', turnB.question],
      ['clarify-turn-b-0-question', 'Lọc phía client phải không?'],
      ['clarify-turn-b-0', 'Đúng rồi, lọc phía client.'],
      ['turn-a-turn-b', 'Trả lời B1'],
    ],
  );
  assert.equal(queuedBMsgs.find((m) => m.id === 'turn-q-turn-b').intro, 'Tiếp theo mình hỏi sâu hơn nhé.');

  const gradedB = { ...turnB, answer: 'Trả lời B1', feedback: 'Nhận xét B.' };
  const pendingCMsgs = buildVoiceChatMessages({
    is_finished: false,
    turns: [gradedA, gradedB],
    pending_turn: turnC,
    report: baseReport,
    conversation: baseConversation,
  });
  assert.ok(pendingCMsgs.some((m) => m.id === 'turn-q-turn-a' && m.body === turnA.question));
  assert.ok(pendingCMsgs.some((m) => m.id === 'turn-q-turn-b' && m.body === turnB.question));
  assert.ok(pendingCMsgs.some((m) => m.id === 'turn-q-turn-c' && m.body === turnC.question && m.isCurrentQuestion));

  const queuedCMsgs = buildVoiceChatMessages({
    is_finished: false,
    turns: [gradedA, gradedB],
    pending_turn: null,
    submission: {
      status: 'FAILED',
      turn_id: 'turn-c',
      received_at: new Date().toISOString(),
      candidate_response: 'Trả lời C1',
      turn: turnC,
    },
    report: baseReport,
    conversation: baseConversation,
  });
  assert.deepEqual(
    Array.from(queuedCMsgs.slice(-2), (m) => [m.id, m.body, m.statusTag ?? '']),
    [
      ['turn-q-turn-c', turnC.question, ''],
      ['turn-a-turn-c', 'Trả lời C1', 'Chưa chấm được'],
    ],
  );
});
