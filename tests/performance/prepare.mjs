import { createHash, randomBytes, randomUUID } from 'node:crypto';
import { readFileSync, writeFileSync } from 'node:fs';
import { setTimeout as delay } from 'node:timers/promises';

const [mode, countArg, collectionPath, fixtureFile, interviewFile] = process.argv.slice(2);
const users = Number(countArg);
const base = 'http://127.0.0.1:18081';
if (!['drafts', 'interviews', 'smoke'].includes(mode) || !Number.isInteger(users) || users < 1 || users > 200) {
  throw new Error('Usage: node prepare.mjs drafts|interviews|smoke users collection profile.csv [interview.csv]');
}

const variables = new Map(JSON.parse(readFileSync(collectionPath, 'utf8')).variable.map(({key, value}) => [key, value]));
const cv = variables.get('sample_cv_text');
const jd = variables.get('sample_jd_text');
if (!cv?.trim() || !jd?.trim()) throw new Error('Missing TC04/TC07 CV or JD');
const hashes = [cv, jd].map(text => createHash('sha256').update(text).digest('hex'));

async function api(path, status, {token, json, form, timeout = 90_000} = {}) {
  const response = await fetch(base + path, {
    method: status === 202 || json || form ? 'POST' : 'GET',
    headers: { ...(token && {Authorization: 'Bearer ' + token}), ...(json && {'Content-Type': 'application/json'}) },
    body: json ? JSON.stringify(json) : form,
    signal: AbortSignal.timeout(timeout),
  });
  const data = await response.json();
  if (response.status !== status) {
    throw new Error(`${path} returned HTTP ${response.status}: ${JSON.stringify(data).slice(0, 800)}`);
  }
  return data;
}

async function draft(index) {
  const account = {username: 'Smile Performance', email: `smile-perf-${randomUUID()}@example.com`,
    password: randomBytes(24).toString('base64url')};
  const {token} = await api('/api/auth/register', 201, {json: account});
  if (!token) throw new Error('Registration response missing test bearer token');
  const form = new FormData();
  form.append('roleTitle', 'Backend Developer');
  form.append('cvText', cv);
  form.append('jdText', jd);
  const {profileId} = await api('/api/v1/application-profiles/drafts', 200, {token, form});
  if (!profileId) throw new Error('Draft response missing profileId');
  return [token, profileId];
}

async function interview([token, profileId], analysisVersion) {
  if (!analysisVersion) {
    const analysis = await api(`/api/v1/application-profiles/${profileId}/analysis`, 200, {token, json: {}});
    analysisVersion = analysis.analysis_version;
  }
  if (!analysisVersion) throw new Error('Analysis response missing its version');
  const activated = await api(`/api/v1/application-profiles/${profileId}/activate`, 200, {
    token, json: {title: 'Backend Developer', company: 'Smile Performance', analysisVersion},
  });
  const sessionId = activated.attempts?.find(attempt => attempt.status === 'Not started')?.id;
  if (!sessionId) throw new Error('Activated profile does not contain a fresh interview');
  const path = `/api/v2/sessions/${sessionId}/interview`;
  const started = await api(path + '/start', 200, {token, json: {
    interaction_mode: 'TEXT', session_purpose: 'ASSESSMENT', focused_question_mode: 'CODING',
    focus_skill_ids: ['sql'], max_questions: 3, duration_seconds: 600,
  }});
  const ready = await api(path + '/conversation', 200, {token, json: {
    request_id: randomUUID(), message_id: started.conversation?.message?.message_id,
    expected_state_version: started.state_version, action: 'SKIP_INTRODUCTION', introduction: '',
  }});
  if (ready.conversation?.phase !== 'INTERVIEW' || ready.awaiting_question !== true
      || !Number.isInteger(ready.state_version)) throw new Error('Session is not awaiting its first question');
  return [token, sessionId, ready.state_version];
}

async function runPreparation(total, concurrency, operation) {
  const result = new Array(total);
  let next = 0;
  let complete = 0;
  let failure;
  await Promise.all(Array.from({length: Math.min(total, concurrency)}, async () => {
    while (!failure && next < total) {
      const index = next++;
      try {
        result[index] = await operation(index);
        if (++complete % 20 === 0 || complete === total) console.log(`${mode} ${complete}/${total}`);
      } catch (error) {
        failure ??= error;
      }
    }
  }));
  if (failure) throw failure;
  return result;
}

function writeCsv(path, header, rows) {
  writeFileSync(path, header + '\n' + rows.map(row => row.join(',')).join('\n') + '\n');
}

if (mode === 'drafts' || mode === 'smoke') {
  const rows = await runPreparation(users, 8, draft);
  writeCsv(fixtureFile, 'token,profile_id', rows);
  console.log(JSON.stringify({users, cvSha256: hashes[0], jdSha256: hashes[1]}));
  if (mode === 'smoke') {
    const [[token, profileId]] = rows;
    const endpoint = `/api/v1/application-profiles/${profileId}/analysis`;
    const queued = await api(endpoint + '?forceRefresh=true', 202, {token});
    for (let i = 0; i < 120; i++) {
      const job = await api(`${endpoint}/${queued.job_id}`, 200, {token});
      if (job.status === 'FAILED') throw new Error(JSON.stringify(job));
      if (job.status === 'SUCCEEDED') {
        const sql = job.result?.skills?.find(skill => skill.jd_skill_id === 'sql');
        console.log(JSON.stringify({matching: job.result?.report?.matching_score,
          degraded: job.result?.report?.degraded, sql, keys: Object.keys(job.result ?? {})}));
        const row = await interview(rows[0], job.result?.analysis_version);
        writeCsv(interviewFile, 'token,session_id,state_version', [row]);
        break;
      }
      if (i === 119) throw new Error('Smoke analysis did not finish');
      await delay(2000);
    }
  }
} else {
  const rows = readFileSync(fixtureFile, 'utf8').trimEnd().split(/\r?\n/).slice(1).map(line => line.split(','));
  if (rows.length !== users) throw new Error(`Expected ${users} profile fixtures, found ${rows.length}`);
  const sessions = await runPreparation(users, 6, index => interview(rows[index]));
  writeCsv(interviewFile, 'token,session_id,state_version', sessions);
}
