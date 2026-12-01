// Fixture-backed browser smoke check for /profile (desktop, mobile, dark mode, and all interactions).
import assert from 'node:assert/strict';
import puppeteer from 'puppeteer';

const base = process.argv[2] || 'http://localhost:3219';
const errors = [];

let userState = {
  id: 'user-1',
  username: 'Nguyễn Hoàng Khang',
  email: 'khang@smile.test',
  role: 'USER',
  phoneNumber: '0901234567',
  avatarUrl: null,
  defaultResumeId: 'res-1',
};

let resumesState = [
  {
    id: 'res-1',
    fileName: 'Nguyen_Hoang_Khang_Backend_CV.pdf',
    fileUrl: '/uploads/resumes/Nguyen_Hoang_Khang_Backend_CV.pdf',
    rawText: 'Nguyễn Hoàng Khang\nKinh nghiệm: Java 21, Spring Boot, PostgreSQL, Docker.\nHọc vấn: Đại học Công nghiệp TP.HCM.',
    createdAt: '2026-11-28T09:00:00',
  },
  {
    id: 'res-2',
    fileName: 'CV_Fullstack_Node_React_2026.pdf',
    fileUrl: 'https://example-bucket.s3.ap-southeast-1.amazonaws.com/resumes/managed/11111111-1111-1111-1111-111111111111',
    rawText: 'Fullstack Engineer\nNext.js, TypeScript, Spring Boot, REST APIs.',
    createdAt: '2026-11-20T09:00:00',
  },
];

const browser = await puppeteer.launch({ headless: true });
try {
  const page = await browser.newPage();
  page.on('pageerror', (err) => errors.push(err.message));

  await page.evaluateOnNewDocument((initialUser) => {
    localStorage.setItem(
      'auth-storage',
      JSON.stringify({
        state: {
          user: initialUser,
          token: `e30.${btoa(JSON.stringify({ exp: Math.floor(Date.now() / 1000) + 3600 }))}.fixture`,
          isAuthenticated: true,
        },
        version: 0,
      })
    );
  }, userState);

  await page.setRequestInterception(true);
  page.on('request', async (request) => {
    const url = new URL(request.url());
    if (!url.pathname.startsWith('/api/')) {
      return url.origin === base || url.protocol === 'data:' ? request.continue() : request.abort();
    }
    const send = (body, status = 200) =>
      request.respond({
        status,
        headers: {
          'content-type': 'application/json',
          'access-control-allow-origin': base,
          'access-control-allow-headers': '*',
          'access-control-allow-methods': '*',
        },
        body: JSON.stringify(body),
      });

    if (request.method() === 'OPTIONS') return send({});
    if (url.pathname === '/api/auth/me') return send(userState);
    if (url.pathname === '/api/auth/profile' && request.method() === 'PUT') {
      const payload = JSON.parse(request.postData() || '{}');
      if (payload.username !== undefined) userState.username = payload.username;
      if (payload.phoneNumber !== undefined) userState.phoneNumber = payload.phoneNumber || null;
      if (payload.avatarUrl !== undefined) userState.avatarUrl = payload.avatarUrl || null;
      if (payload.defaultResumeId !== undefined) userState.defaultResumeId = payload.defaultResumeId || null;
      return send(userState);
    }
    if (url.pathname === '/api/auth/change-password' && request.method() === 'POST') {
      const payload = JSON.parse(request.postData() || '{}');
      if (payload.currentPassword === 'wrong') {
        return send({ message: 'Mật khẩu hiện tại không chính xác.' }, 400);
      }
      return send({ message: 'Đổi mật khẩu thành công.' });
    }
    if (url.pathname === '/api/v1/resumes' && request.method() === 'GET') {
      return send(resumesState);
    }
    if (url.pathname.startsWith('/api/v1/resumes/') && request.method() === 'DELETE') {
      const id = url.pathname.split('/').pop();
      if (id === 'res-1') {
        return send({ message: 'CV đang được sử dụng bởi hồ sơ ứng tuyển và không thể xóa.' }, 409);
      }
      resumesState = resumesState.filter((r) => r.id !== id);
      if (userState.defaultResumeId === id) userState.defaultResumeId = null;
      return send({ success: true });
    }
    if (url.pathname === '/api/v1/application-profiles') {
      return send([{ id: 'p1' }, { id: 'p2' }]);
    }
    if (url.pathname === '/api/v1/sessions/user') {
      return send([{ status: 'Completed' }, { status: 'In progress' }]);
    }
    if (url.pathname === '/api/v1/application-profiles/study-plan-progress') {
      return send([{ applicationProfileId: 'p1', progress: { done: 3, total: 6 } }]);
    }
    return send({});
  });

  const clickButton = async (label) => {
    await page.waitForFunction(
      (txt) => [...document.querySelectorAll('button')].some((b) => b.textContent.trim() === txt && !b.disabled),
      {},
      label
    );
    await page.evaluate(
      (txt) => [...document.querySelectorAll('button')].find((b) => b.textContent.trim() === txt && !b.disabled).click(),
      label
    );
  };

  await page.setViewport({ width: 1365, height: 1000 });
  await page.goto(`${base}/profile`, { waitUntil: 'networkidle0' });
  await page.waitForFunction(() => document.body.innerText.includes('Nguyễn Hoàng Khang'));

  const bodyText = await page.$eval('body', (el) => el.innerText);
  assert.doesNotMatch(bodyText, /Sở thích công việc|Coach 1-1|Career Transition|JSON Resume|bảng candidates/i);
  assert.match(bodyText, /2 hồ sơ/);
  assert.match(bodyText, /2 phiên/);
  assert.match(bodyText, /2 CV/);
  assert.match(bodyText, /3\/6 nhiệm vụ/);

  // Test editing personal info
  await clickButton('Chỉnh sửa');
  await page.evaluate(() => {
    const input = document.querySelector('input[placeholder="Nhập họ và tên"]');
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(input, 'Khang Cập Nhật');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await clickButton('Lưu thay đổi');
  await page.waitForFunction(() => document.body.innerText.includes('Khang Cập Nhật'));

  // Test password error stays on /profile without logging out
  await page.type('input[placeholder="Nhập mật khẩu hiện tại"]', 'wrong');
  await page.type('input[placeholder="Tối thiểu 6 ký tự"]', 'newpass123');
  await page.type('input[placeholder="Nhập lại mật khẩu mới"]', 'newpass123');
  await clickButton('Đổi mật khẩu');
  await page.waitForFunction(() => document.body.innerText.includes('Mật khẩu hiện tại không chính xác.'));
  assert.equal(new URL(page.url()).pathname, '/profile');

  // Test previewing CV text in dialog
  await clickButton('Xem nội dung');
  await page.waitForSelector('[role="dialog"]');
  assert.match(await page.$eval('[role="dialog"]', (el) => el.innerText), /Spring Boot, PostgreSQL/);
  await page.keyboard.press('Escape');
  await page.waitForSelector('[role="dialog"]', { hidden: true });

  // Test switching default CV
  await clickButton('Đặt mặc định');
  await page.waitForFunction(() => document.querySelector('#cv-library')?.innerText.includes('CV_Fullstack_Node_React_2026.pdf'));

  // Desktop screenshot (light)
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: '.next/profile-desktop-light.png', fullPage: true });

  // Switch to dark mode via ThemePicker and take screenshot
  await page.click('button[aria-label="Chế độ tối"]');
  await page.waitForFunction(() => document.documentElement.classList.contains('dark'));
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await page.screenshot({ path: '.next/profile-desktop-dark.png', fullPage: true });

  // Mobile viewport check
  await page.setViewport({ width: 390, height: 844 });
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: '.next/profile-mobile-dark.png', fullPage: true });

  assert.deepEqual(errors, []);
  console.log('PASS: profile page aligned with system, edits, CV library, dark mode & mobile layouts verified.');
} finally {
  await browser.close();
}
