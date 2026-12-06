// Fixture-backed browser smoke check for /profile (desktop, mobile, dark mode, and all interactions).
import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import puppeteer from 'puppeteer';

const base = process.argv[2] || 'http://localhost:3219';
const errors = [];
const apiGets = [];
const uploadFixture = '.next/profile-upload-fixture.pdf';
await mkdir('.next', { recursive: true });
await writeFile(uploadFixture, '%PDF-1.7\n%%EOF\n');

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
    createdAt: '2026-11-20T09:00:00',
  },
];
let failResumeLoad = true;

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
    if (request.method() === 'GET') apiGets.push(url.pathname);
    if (url.pathname === '/api/auth/me') return send(userState);
    if (url.pathname === '/api/auth/profile' && request.method() === 'PUT') {
      const payload = JSON.parse(request.postData() || '{}');
      if (payload.username !== undefined) userState.username = payload.username;
      if (payload.phoneNumber !== undefined) userState.phoneNumber = payload.phoneNumber || null;
      if (payload.avatarUrl !== undefined) userState.avatarUrl = payload.avatarUrl || null;
      if (payload.defaultResumeId !== undefined) userState.defaultResumeId = payload.defaultResumeId || null;
      return send(userState);
    }
    if (url.pathname === '/api/auth/avatar' && request.method() === 'POST') {
      userState.avatarUrl = `${base}/logo.png`;
      return send(userState);
    }
    if (url.pathname === '/api/auth/default-resume' && request.method() === 'POST') {
      const resume = { id: 'res-3', fileName: 'profile-upload-fixture.pdf', createdAt: '2026-12-05T09:00:00' };
      resumesState.unshift(resume);
      userState.defaultResumeId = resume.id;
      return send({ success: true, defaultResumeId: resume.id, resume });
    }
    if (url.pathname === '/api/auth/change-password' && request.method() === 'POST') {
      const payload = JSON.parse(request.postData() || '{}');
      if (payload.currentPassword === 'wrong') {
        return send({ message: 'Mật khẩu hiện tại không chính xác.' }, 400);
      }
      return send({ message: 'Đổi mật khẩu thành công.' });
    }
    if (url.pathname === '/api/v1/resumes' && request.method() === 'GET') {
      if (failResumeLoad) {
        failResumeLoad = false;
        return send({ message: 'Không thể tải danh sách CV. Vui lòng thử lại.' }, 503);
      }
      return send(resumesState);
    }
    if (url.pathname === '/api/v1/resumes/res-2/raw') {
      return send({ rawText: 'Fullstack Engineer\nNext.js, TypeScript, Spring Boot, REST APIs.' });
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

  const openSection = async (id) => {
    await page.click(`nav[aria-label="Các mục hồ sơ"] a[href="#${id}"]`);
    await page.waitForSelector(`#${id}`, { visible: true });
  };
  const firstResume = () => page.$eval('#cv-library li', (row) => row.innerText);
  const openResumeMenu = async () => {
    await page.click('#cv-library li button[aria-label^="Thao tác với"]');
    await page.waitForSelector('[role="menu"]', { visible: true });
  };
  const clickMenuItem = async (label) => {
    await page.evaluate((text) => {
      [...document.querySelectorAll('[role="menuitem"]')].find((item) => item.textContent.trim() === text).click();
    }, label);
  };

  await page.setViewport({ width: 1365, height: 1000 });
  await page.emulateMediaFeatures([{ name: 'prefers-reduced-motion', value: 'reduce' }]);
  await page.goto(`${base}/profile`, { waitUntil: 'networkidle0' });
  await page.waitForSelector('#personal-info');
  const accountText = await page.$eval('#personal-info', (el) => el.innerText);
  assert.match(accountText, /Nguyễn Hoàng Khang[\s\S]*khang@smile.test[\s\S]*0901234567/);
  assert.doesNotMatch(accountText, /Vai trò|CV mặc định|Bảo mật tài khoản/);
  assert.equal(await page.$('input[type="password"]'), null);
  assert.equal(await page.$('#cv-library'), null);
  assert.equal(apiGets.some((path) => path.startsWith('/api/v1/')), false);
  await page.screenshot({ path: '.next/profile-desktop-light.png' });

  // Test editing personal info
  await clickButton('Chỉnh sửa');
  await page.waitForSelector('[role="dialog"]', { visible: true });
  await page.evaluate(() => {
    const input = document.querySelector('input[placeholder="Nhập họ và tên"]');
    const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set;
    setter.call(input, 'Khang Cập Nhật');
    input.dispatchEvent(new Event('input', { bubbles: true }));
  });
  await clickButton('Lưu thay đổi');
  await page.waitForSelector('[role="dialog"]', { hidden: true });
  assert.match(await page.$eval('#personal-info', (el) => el.innerText), /Khang Cập Nhật/);
  const avatarInput = await page.$('#personal-info input[type="file"]');
  await avatarInput.uploadFile('public/logo.png');
  await page.waitForSelector('#personal-info img[alt="Ảnh đại diện hiện tại"]', { visible: true });
  await clickButton('Xóa ảnh');
  await page.waitForSelector('#personal-info img', { hidden: true });

  // Test password error stays on /profile without logging out
  await openSection('security');
  await page.type('input[placeholder="Nhập mật khẩu hiện tại"]', 'wrong');
  await page.type('input[placeholder="Tối thiểu 6 ký tự"]', 'newpass123');
  await page.type('input[placeholder="Nhập lại mật khẩu mới"]', 'newpass123');
  await clickButton('Đổi mật khẩu');
  await page.waitForFunction(() => document.body.innerText.includes('Mật khẩu hiện tại không chính xác.'));
  assert.equal(new URL(page.url()).pathname, '/profile');
  await page.click('input[placeholder="Nhập mật khẩu hiện tại"]', { clickCount: 3 });
  await page.type('input[placeholder="Nhập mật khẩu hiện tại"]', 'correct');
  await clickButton('Đổi mật khẩu');
  await page.waitForFunction(() => document.body.innerText.includes('Đã đổi mật khẩu.'));

  // Test section navigation, CV preview and list actions
  await openSection('cv-library');
  await page.waitForSelector('#cv-library [role="alert"]');
  await clickButton('Thử lại');
  await page.waitForSelector('#cv-library li');
  assert.match(await firstResume(), /Nguyen_Hoang_Khang_Backend_CV.pdf[\s\S]*Mặc định/);
  assert.equal(await page.$$eval('#cv-library li', (rows) => rows.length), 2);
  await page.click('#cv-library li button[aria-label^="Xem nội dung"]');
  await page.waitForSelector('[role="dialog"]', { visible: true });
  assert.match(await page.$eval('[role="dialog"]', (el) => el.innerText), /Spring Boot, PostgreSQL/);
  await page.keyboard.press('Escape');
  await page.waitForSelector('[role="dialog"]', { hidden: true });

  await page.click('#cv-library li:nth-child(2) button[aria-label^="Xem nội dung"]');
  await page.waitForFunction(() => document.querySelector('[role="dialog"]')?.innerText.includes('Fullstack Engineer'));
  assert.match(await page.$eval('[role="dialog"]', (el) => el.innerText), /Mở PDF gốc/);
  await page.keyboard.press('Escape');
  await page.waitForSelector('[role="dialog"]', { hidden: true });

  await page.click('#cv-library li:nth-child(2) button[aria-label^="Thao tác với"]');
  await page.waitForSelector('[role="menu"]', { visible: true });
  await clickMenuItem('Đặt làm mặc định');
  await page.waitForFunction(() => /CV_Fullstack_Node_React_2026.pdf[\s\S]*Mặc định/.test(document.querySelector('#cv-library li')?.innerText));

  await openResumeMenu();
  await clickMenuItem('Bỏ mặc định');
  await page.waitForFunction(() => !document.querySelector('#cv-library ul')?.innerText.includes('Mặc định'));

  await openResumeMenu();
  await clickMenuItem('Xóa CV');
  await page.waitForSelector('[role="dialog"]', { visible: true });
  await clickButton('Xóa CV');
  await page.waitForFunction(() => document.querySelector('#cv-library [role="alert"]')?.innerText.includes('không thể xóa'));

  const cvInput = await page.$('#cv-library input[type="file"]');
  await cvInput.uploadFile(uploadFixture);
  await page.waitForFunction(() => /profile-upload-fixture.pdf[\s\S]*Mặc định/.test(document.querySelector('#cv-library li')?.innerText));
  await openResumeMenu();
  await clickMenuItem('Xóa CV');
  await page.waitForSelector('[role="dialog"]', { visible: true });
  await clickButton('Xóa CV');
  await page.waitForFunction(() => !document.querySelector('#cv-library ul')?.innerText.includes('profile-upload-fixture.pdf'));

  await page.goBack();
  await page.waitForSelector('#security', { visible: true });
  await page.goForward();
  await page.waitForSelector('#cv-library', { visible: true });
  await page.reload({ waitUntil: 'networkidle0' });
  await page.waitForSelector('#cv-library li', { visible: true });
  await page.focus('#cv-library li button[aria-label^="Thao tác với"]');
  await page.keyboard.press('Enter');
  await page.waitForSelector('[role="menu"]', { visible: true });
  await page.waitForFunction(() => document.activeElement?.textContent.trim() === 'Đặt làm mặc định');
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.querySelector('#cv-library li')?.innerText.includes('Mặc định'));

  // Switch to dark mode via ThemePicker and take screenshot
  await page.click('button[aria-label="Chế độ tối"]');
  await page.waitForFunction(() => document.documentElement.classList.contains('dark'));
  await page.waitForSelector('[data-sonner-toast]', { hidden: true });
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  await page.screenshot({ path: '.next/profile-desktop-dark.png' });

  // Mobile viewport check
  await page.setViewport({ width: 390, height: 844 });
  await page.evaluate(() => window.scrollTo({ top: 0, behavior: 'instant' }));
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: '.next/profile-mobile-dark.png' });
  await openSection('personal-info');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  await page.screenshot({ path: '.next/profile-mobile-account.png' });
  await page.setViewport({ width: 320, height: 720 });
  for (const id of ['security', 'cv-library', 'personal-info']) {
    await openSection(id);
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  }

  assert.deepEqual(errors, []);
  console.log('PASS: profile page aligned with system, edits, CV library, dark mode & mobile layouts verified.');
} finally {
  await browser.close();
}
