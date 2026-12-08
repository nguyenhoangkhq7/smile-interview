import { randomBytes } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { expect, test, type APIRequestContext, type Page, type Request, type TestInfo } from '@playwright/test';

const backendUrl = process.env.SMILE_E2E_BACKEND_URL ?? 'http://127.0.0.1:8081';
const fixturePath = process.env.SMILE_E2E_FIXTURE_COLLECTION
  ?? resolve(__dirname, '../api/Smile-Interview.postman_collection.json');
const fixtureCollection: { variable: { key: string; value: string }[] } = JSON.parse(readFileSync(fixturePath, 'utf8'));
const analysisTimeout = 240_000;
const aiRequestTimeout = 185_000;
const interviewPath = /^\/interview\/session\/([0-9a-f-]+)$/;
const roleTitle = 'Backend Developer';
const candidateAnswer = 'Tôi sẽ dùng JOIN để ghép các bảng theo khóa liên kết, GROUP BY theo đối tượng cần thống kê và SUM để tính tổng. Sau đó, tôi dùng ORDER BY DESC để sắp xếp kết quả giảm dần.';

interface Account { email: string; password: string }
interface PendingQuestion { turn_id: string; question: string; objective_id: string; mode: string }
interface InterviewSession {
  session_id: string;
  state_version: number;
  pending_turn?: PendingQuestion | null;
  report?: { objectives?: { objective_id: string; skill_id: string }[] };
  submission?: { status: string; turn_id: string; candidate_response: string };
  turns?: { turn_id: string; answer?: string | null; transcript?: string | null }[];
}

function fixtureValue(key: string) {
  const text = fixtureCollection.variable.find(variable => variable.key === key)?.value;
  if (!text?.trim()) throw new Error(`Thiếu dữ liệu CV–JD dùng chung trong biến ${key}.`);
  return text;
}

async function createTestAccount(request: APIRequestContext): Promise<Account> {
  const account = {
    email: `smile-e2e-${randomBytes(6).toString('hex')}@example.com`,
    password: randomBytes(24).toString('base64url'),
  };
  const response = await request.post(`${backendUrl}/api/auth/register`, {
    data: { username: 'Smile E2E Test', ...account },
  });
  expect(response.status(), 'Tạo tài khoản kiểm thử local').toBe(201);
  return account;
}

async function makeCvPdf(page: Page) {
  await page.setContent('<!doctype html><body style="font: 13px Arial; white-space: pre-wrap; margin: 0"></body>');
  await page.locator('body').evaluate((body, text) => { body.textContent = text; }, fixtureValue('sample_cv_text'));
  return page.pdf({ format: 'A4', margin: { top: '18mm', right: '18mm', bottom: '18mm', left: '18mm' } });
}

async function signIn(page: Page, account: Account) {
  await page.goto('/login');
  await page.getByLabel('Email', { exact: true }).fill(account.email);
  await page.getByLabel('Mật khẩu', { exact: true }).fill(account.password);
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
  await expect(page).toHaveURL(url => url.pathname === '/');
}

async function submitDocuments(page: Page, cv: Buffer) {
  await page.goto('/interview/new');
  await page.getByRole('heading', { name: 'Tạo hồ sơ ứng tuyển', exact: true }).waitFor();
  await page.getByRole('button', { name: 'Tải CV mới', exact: true }).click();
  const chooser = page.waitForEvent('filechooser');
  await page.getByRole('button', { name: 'Chọn tệp CV', exact: true }).click();
  await (await chooser).setFiles({ name: 'alex-tran-cv.pdf', mimeType: 'application/pdf', buffer: cv });
  await expect(page.getByText('alex-tran-cv.pdf', { exact: true })).toBeVisible({ timeout: 90_000 });
  await page.getByRole('button', { name: 'Dán văn bản', exact: true }).click();
  await page.getByLabel('Tiêu đề JD / Vị trí ứng tuyển').fill(roleTitle);
  await page.getByLabel('Nội dung chi tiết JD').fill(fixtureValue('sample_jd_text'));
  const upload = page.getByRole('button', { name: 'Tải lên CV & JD', exact: true });
  await expect(upload).toBeEnabled({ timeout: 90_000 });
  await upload.click();
}

async function runMatching(page: Page, info: TestInfo) {
  const result = page.locator('[aria-label="Kết quả đối chiếu CV và mô tả công việc"]');
  await expect(result).toBeVisible({ timeout: analysisTimeout });
  await expect(result.getByText('Mức phù hợp CV–JD', { exact: true })).toBeVisible();
  const percentage = result.getByText(/^(?:100|[0-9]{1,2})%$/);
  await expect(percentage).toBeVisible();
  await expect(result.getByRole('button', { name: /^SQL\b.*CV chưa thể hiện/i })).toBeVisible();
  const displayedScore = (await percentage.innerText()).trim();
  await page.screenshot({ path: info.outputPath('matching-result.png'), fullPage: true });
  return displayedScore;
}

async function openSqlInterview(page: Page) {
  await page.getByRole('button', { name: 'Lưu hồ sơ ứng tuyển', exact: true }).click();
  await expect(page).toHaveURL(url => /^\/applications\/[0-9a-f-]+$/.test(url.pathname));
  await page.getByRole('link', { name: 'Bắt đầu lượt 1', exact: true }).click();
  await expect(page).toHaveURL(url => interviewPath.test(url.pathname));
  const sessionId = interviewPath.exec(new URL(page.url()).pathname)?.[1];
  if (!sessionId) throw new Error('Không xác định được mã phiên từ URL.');
  await page.getByRole('combobox', { name: 'Dạng phỏng vấn', exact: true }).selectOption('CODING');
  await page.getByLabel('Thời lượng', { exact: true }).fill('10');
  await page.getByLabel('Số câu hỏi', { exact: true }).fill('3');
  const sql = page.getByRole('group', { name: 'Chọn kỹ năng muốn tập trung' })
    .getByRole('button', { name: /^SQL\b/i });
  await sql.click();
  await expect(sql).toHaveAttribute('aria-pressed', 'true');
  await page.getByRole('button', { name: 'Bắt đầu phỏng vấn', exact: true }).click();
  return sessionId;
}

function interviewRequest(sessionId: string, method: string, operation = '') {
  const path = `/api/v2/sessions/${sessionId}/interview${operation}`;
  return (request: Request) => request.method() === method && new URL(request.url()).pathname === path;
}

async function receiveQuestion(page: Page, sessionId: string) {
  const skipIntroduction = page.getByRole('button', { name: 'Bỏ qua giới thiệu', exact: true });
  await expect(skipIntroduction).toBeVisible({ timeout: aiRequestTimeout });
  const matchingRequest = interviewRequest(sessionId, 'POST', '/next-question');
  const questionResponse = page.waitForResponse(response => matchingRequest(response.request()), { timeout: aiRequestTimeout });
  await skipIntroduction.click();
  const response = await questionResponse;
  expect(response.status(), 'Backend sinh câu hỏi').toBe(200);
  const session: InterviewSession = await response.json();
  expect(session.session_id).toBe(sessionId);
  const question = session.pending_turn;
  if (!question) throw new Error('Phiên chưa có câu hỏi kỹ thuật đầu tiên.');
  expect(question.mode).toBe('CODING');
  expect(session.report?.objectives?.find(item => item.objective_id === question.objective_id)?.skill_id).toBe('sql');
  const questionRegion = page.getByRole('region', { name: 'Nội dung câu hỏi', exact: true });
  await expect(questionRegion).toContainText(/\bSQL\b|truy vấn|\bquer(?:y|ies)\b/i, { timeout: 30_000 });
  return question;
}

async function submitAnswer(page: Page, sessionId: string, turnId: string) {
  await page.getByRole('textbox', { name: 'Câu trả lời', exact: true }).fill(candidateAnswer);
  const matches = interviewRequest(sessionId, 'POST', '/respond');
  const submitted = page.waitForResponse(response => matches(response.request()), { timeout: aiRequestTimeout });
  await page.getByRole('button', { name: 'Gửi câu trả lời', exact: true }).click();
  const response = await submitted;
  expect(response.status(), 'Backend tiếp nhận câu trả lời').toBe(200);
  const session: InterviewSession = await response.json();
  expect(session.session_id).toBe(sessionId);
  expect(session.submission).toMatchObject({ turn_id: turnId, candidate_response: candidateAnswer, status: 'QUEUED' });
  return response.status();
}

async function confirmSavedAnswer(page: Page, sessionId: string, turnId: string) {
  const sessionUrl = page.url();
  const reopened = await page.context().newPage();
  await page.close();
  const matches = interviewRequest(sessionId, 'GET');
  const sessionRead = reopened.waitForResponse(response => matches(response.request()), { timeout: 30_000 });
  await reopened.goto(sessionUrl);
  const response = await sessionRead;
  expect(response.status(), 'Đọc lại phiên qua trang vừa mở').toBe(200);
  const session: InterviewSession = await response.json();
  expect(session.session_id).toBe(sessionId);
  const queued = session.submission;
  const savedTurn = session.turns?.find(turn => turn.turn_id === turnId);
  const savedAnswer = queued?.turn_id === turnId ? queued.candidate_response : savedTurn?.transcript ?? savedTurn?.answer;
  expect(savedAnswer, 'Câu trả lời của đúng lượt được lưu và truy xuất lại').toBe(candidateAnswer);
  const receipt = reopened.getByText(/Đang chấm câu trả lời|Đã ghi nhận câu trả lời|Bài đã được lưu|Bài đã nộp/)
    .or(reopened.getByRole('button', { name: 'Lịch sử (1 câu)', exact: true }));
  await expect(receipt.filter({ visible: true }).first()).toBeVisible({ timeout: 45_000 });
  return { reopened, persistedStatus: queued?.status ?? 'RECORDED' };
}

test('E2E01 - Đối sánh CV–JD, nhận câu hỏi và gửi câu trả lời', async ({ page, request }, info) => {
  const account = await test.step('Chuẩn bị tài khoản kiểm thử', () => createTestAccount(request));
  const cv = await makeCvPdf(page);
  await test.step('Đăng nhập trên giao diện', () => signIn(page, account));
  await test.step('Tải CV mẫu và dán JD mẫu', () => submitDocuments(page, cv));
  const score = await test.step('Đối sánh và xác minh SQL còn thiếu', () => runMatching(page, info));
  const sessionId = await test.step('Lưu hồ sơ và mở phiên phỏng vấn SQL', () => openSqlInterview(page));
  const question = await test.step('Nhận và xác minh câu hỏi kỹ thuật', () => receiveQuestion(page, sessionId));
  const answerStatus = await test.step('Gửi câu trả lời qua giao diện', () => submitAnswer(page, sessionId, question.turn_id));
  const { reopened, persistedStatus } = await test.step('Mở lại phiên và xác minh câu trả lời đã lưu',
    () => confirmSavedAnswer(page, sessionId, question.turn_id));
  await reopened.screenshot({ path: info.outputPath('answer-submitted.png'), fullPage: true });
  for (const name of ['matching-result.png', 'answer-submitted.png']) {
    await info.attach(name, { path: info.outputPath(name), contentType: 'image/png' });
  }
  await info.attach('e2e01-evidence', {
    body: JSON.stringify({ score, skill: 'SQL', question: question.question, answer: candidateAnswer, answerStatus, persistedStatus }),
    contentType: 'application/json',
  });
});
