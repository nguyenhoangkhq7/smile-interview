import { readFileSync, writeFileSync } from 'node:fs';

const [destination, ...files] = process.argv.slice(2);
if (files.length < 1) throw new Error('Usage: node summarize.mjs summary.json result.jtl [result.jtl ...]');

function cells(line) {
  return Array.from(line.matchAll(/(?:^|,)("(?:[^"]|"")*"|[^,]*)/g), match =>
    match[1].startsWith('"') ? match[1].slice(1, -1).replaceAll('""', '"') : match[1]);
}

function summarize(filename) {
  const [header, ...lines] = readFileSync(filename, 'utf8').trim().split(/\r?\n/);
  const keys = cells(header);
  const rows = lines.map(line => Object.fromEntries(cells(line).map((value, index) => [keys[index], value])));
  if (!rows.length || rows.some(row => !row.timeStamp || !row.elapsed)) throw new Error('Empty or invalid JTL: ' + filename);

  const elapsed = rows.map(row => Number(row.elapsed)).sort((a, b) => a - b);
  const successes = rows.filter(row => row.success === 'true').length;
  const errors = {};
  const events = [];
  for (const row of rows) {
    if (row.success !== 'true') {
      const error = row.responseCode + ' ' + row.responseMessage;
      errors[error] = (errors[error] ?? 0) + 1;
    }
    const start = Number(row.timeStamp);
    events.push([start, 1], [start + Number(row.elapsed), -1]);
  }
  events.sort(([aTime, aDelta], [bTime, bDelta]) => aTime - bTime || aDelta - bDelta);
  let active = 0;
  let peak = 0;
  for (const [, change] of events) peak = Math.max(peak, active += change);
  const started = Math.min(...rows.map(row => Number(row.timeStamp)));
  const ended = events.at(-1)[0];
  const durationSeconds = (ended - started) / 1000;
  const distinctUsers = new Set(rows.map(row => row.threadName)).size;
  // Match the interpolated percentile used by JMeter's HTML dashboard.
  const latency = (percentile) => {
    const position = percentile * (elapsed.length + 1);
    if (position <= 1) return elapsed[0];
    if (position >= elapsed.length) return elapsed.at(-1);
    const index = Math.floor(position);
    return elapsed[index - 1] + (position - index) * (elapsed[index] - elapsed[index - 1]);
  };

  return {
    scenario: rows[0].label, samples: rows.length, distinctUsers,
    peakJMeterGroupThreads: Math.max(...rows.map(row => Number(row.grpThreads))),
    peakOverlappingSamples: peak,
    startSpreadMs: Math.max(...rows.map(row => Number(row.timeStamp))) - started,
    startedUtc: new Date(started).toISOString(), endedUtc: new Date(ended).toISOString(),
    successes, failures: rows.length - successes, failurePercent: 100 * (rows.length - successes) / rows.length,
    errors, durationSeconds, samplesPerSecond: rows.length / durationSeconds,
    successfulSamplesPerSecond: successes / durationSeconds,
    minMs: elapsed[0], averageMs: elapsed.reduce((total, value) => total + value, 0) / elapsed.length,
    p50Ms: latency(0.50), p95Ms: latency(0.95), p99Ms: latency(0.99), maxMs: elapsed.at(-1),
  };
}

const result = files.map(summarize);
writeFileSync(destination, JSON.stringify(result, null, 2) + '\n');
console.log(JSON.stringify(result, null, 2));
