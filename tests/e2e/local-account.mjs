import { randomBytes } from 'node:crypto';
import { spawnSync } from 'node:child_process';

export async function createLocalAccount(backendUrl) {
  const url = new URL(process.env.SMILE_E2E_OTP_BACKEND_URL || backendUrl);
  const container = process.env.SMILE_E2E_OTP_CONTAINER || 'smile-qa-otp';
  if (!['127.0.0.1', 'localhost'].includes(url.hostname) || !/^[a-zA-Z0-9][\w.-]*$/.test(container)) {
    throw new Error('Chỉ đọc OTP từ backend kiểm thử local.');
  }
  const account = {
    email: `smile-e2e-${randomBytes(6).toString('hex')}@example.test`,
    password: randomBytes(24).toString('base64url'),
  };
  async function post(path, data, status) {
    const response = await fetch(new URL('/api/auth/' + path, url), {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data), redirect: 'error',
    });
    if (response.status !== status) throw new Error(`${path} HTTP ${response.status}. Kiểm tra backend OTP local trong README.`);
  }
  await post('register-otp', { email: account.email }, 200);
  const logs = spawnSync(process.env.SMILE_E2E_DOCKER || 'docker', ['logs', '--since', '1m', container],
    { encoding: 'utf8', windowsHide: true, timeout: 10000 });
  const marker = '[MAIL][CONSOLE] Registration OTP for ' + account.email + ' is ';
  const otp = (logs.stdout + '\n' + logs.stderr).split(marker)[1]?.match(/^\d{6}\b/)?.[0];
  if (!otp) throw new Error('Không đọc được OTP của tài khoản thử. Kiểm tra container mail console.');
  await post('register', { username: 'Smile E2E Test', ...account, otp }, 201);
  return account;
}
