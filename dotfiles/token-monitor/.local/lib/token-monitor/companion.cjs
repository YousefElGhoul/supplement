'use strict';

const fs = require('node:fs');
const path = require('node:path');
const { execFile } = require('node:child_process');
const { promisify } = require('node:util');

function createCompanion({ config, refresh, fetch = globalThis.fetch }) {
  let origin, token;
  try {
    origin = fs.readFileSync(path.join(config, 'companion-url'), 'utf8').trim().replace(/\/$/, '');
    token = fs.readFileSync(path.join(config, 'companion-agent-token'), 'utf8').trim();
  } catch (error) {
    if (error.code !== 'ENOENT') console.warn('[companion] Could not read configuration');
    return;
  }
  if (!/^https:\/\/[a-z0-9.-]+(?::\d+)?$/i.test(origin) || !/^[!-~]+$/.test(token)) {
    console.warn('[companion] Invalid HTTPS origin or agent token');
    return;
  }

  const request = async (route, method, payload) => {
    const response = await fetch(`${origin}${route}`, {
      method, redirect: 'error', signal: AbortSignal.timeout(12_000),
      headers: { authorization: `Bearer ${token}`, 'content-type': 'application/json' },
      body: payload ? JSON.stringify(payload) : undefined
    });
    if (response.status === 409 && route === '/api/agent/refresh') return;
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  };

  let fingerprint, published, waking, checking, completed, wokeAt = 0, retryAt = 0;
  function wake() {
    if (waking) return waking;
    waking = (async () => {
      do {
        const current = fingerprint;
        await request('/api/observations', 'POST');
        published = current;
        wokeAt = Date.now();
      } while (published !== fingerprint);
    })().finally(() => { waking = null; });
    return waking;
  }

  async function check() {
    if (checking || retryAt > Date.now()) return;
    checking = true;
    let stage = 'poll';
    try {
      const job = await request('/api/agent/refresh', 'GET');
      if (job.status !== 'pending' || job.expiresAt <= Date.now()) return;
      if (completed?.id !== job.id) {
        let ok = false;
        try {
          await refresh();
          if (waking || wokeAt < job.requestedAt) await wake();
          ok = true;
        } catch {
          console.warn('[companion] Remote refresh or snapshot update failed');
        }
        completed = { id: job.id, ok };
      }
      stage = 'acknowledgment';
      await request('/api/agent/refresh', 'POST', completed);
    } catch (error) {
      retryAt = Date.now() + 120_000;
      console.warn(`[companion] Remote refresh ${stage} failed: ${error.message}`);
    } finally {
      checking = false;
    }
  }

  return {
    uploaded(record) {
      const rows = record?.limits?.providers;
      if (!rows?.length) return;
      const next = JSON.stringify(rows.map(row => JSON.stringify([
        row.provider, row.accountKey, row.updatedAt, row.status, row.stale === true,
        row.resetCredits?.availableCount, row.resetCredits?.nextExpiresAt
      ])).sort());
      if (next === fingerprint) return;
      fingerprint = next;
      wake().catch(error => console.warn(`[companion] Notification wake-up failed: ${error.message}`));
    },
    start() {
      const timer = setInterval(check, 30_000);
      timer.unref();
      return () => clearInterval(timer);
    },
    check
  };
}

function fromEnvironment() {
  const home = process.env.HOME;
  return createCompanion({
    config: path.join(process.env.XDG_CONFIG_HOME || path.join(home, '.config'), 'token-monitor'),
    refresh: () => promisify(execFile)(path.join(home, '.local/bin/token-monitor-refresh'),
      ['--limits-only'], { timeout: 65_000 })
  });
}

module.exports = { createCompanion, fromEnvironment };
