'use strict';

// Project a copy at the upload boundary. Scanner anchors and the session archive
// must keep their original identities, including both sides of a mirrored call.
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const { DatabaseSync } = require('node:sqlite');

const fingerprint = (input, read, write) => [input, read, write].join(':');
const day = ms => new Date(ms).toLocaleDateString('sv-SE');

function classify(rows) {
  let firstUser = true;
  const calls = new Map();
  for (const { entrypoint, type, message, timestamp } of rows) {
    if (type === 'user' && firstUser) {
      firstUser = false;
      if (entrypoint === 'sdk-cli' && typeof message?.content === 'string'
        && /IMPORTANT: Generate exactly \d+ commit messages, one per line\. Do not include any other text, explanations, or formatting - just the commit messages\.\s*$/.test(message.content)) {
        return { lazy: true, calls: [] };
      }
    }
    if (type !== 'assistant' || !['opencode', 'sdk-ts'].includes(entrypoint)) continue;
    const u = message?.usage;
    if (!u || !message.id || !/^claude-[\w.-]+$/.test(message.model)) continue;
    calls.set(message.id, {
      key: fingerprint(u.input_tokens, u.cache_read_input_tokens, u.cache_creation_input_tokens),
      model: message.model.replace(/-\d{8}$/, ''), at: Date.parse(timestamp), request: message.id
    });
  }
  return { lazy: false, calls: [...calls.values()] };
}

// Inspect only local metadata. Avoid re-reading large transcripts on every tick;
// neither prompt text nor message bodies enter the cache or the Hub payload.
const cache = new Map();
function metadata(file) {
  const { size, mtimeMs } = fs.statSync(file);
  const stamp = `${size}:${mtimeMs}`;
  if (cache.get(file)?.stamp === stamp) return cache.get(file).value;
  const fd = fs.openSync(file, 'r');
  let value;
  try {
    const tail = Buffer.alloc(Math.min(size, 65536));
    fs.readSync(fd, tail, 0, tail.length, size - tail.length);
    if (/"entrypoint"\s*:\s*"(opencode|sdk-ts|sdk-cli)"/.test(tail.toString())) {
      value = classify(transcriptRows(fd));
    }
  } finally { fs.closeSync(fd); }
  cache.set(file, { stamp, value });
  return value;
}

function* transcriptRows(fd) {
  const buffer = Buffer.alloc(65536);
  let pending = '';
  const decoder = new TextDecoder();
  for (;;) {
    const n = fs.readSync(fd, buffer);
    const lines = (pending + decoder.decode(buffer.subarray(0, n), { stream: n > 0 })).split('\n');
    pending = n ? lines.pop() : '';
    for (const line of lines) {
      if (!line.includes('"entrypoint"')) continue;
      try { yield JSON.parse(line); } catch { /* partially written line */ }
    }
    if (!n) break;
  }
}

function evidence(summary, env = process.env) {
  const root = path.join(env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude'), 'projects');
  const lazy = new Set(), calls = new Map(), links = [];
  if (!fs.existsSync(root)) return { lazy, links };
  for (const dir of fs.readdirSync(root, { withFileTypes: true })) {
    if (!dir.isDirectory()) continue;
    const folder = path.join(root, dir.name);
    for (const file of fs.readdirSync(folder, { withFileTypes: true })) {
      if (!file.isFile() || !file.name.endsWith('.jsonl')) continue;
      const id = path.basename(file.name, '.jsonl');
      let data;
      try { data = metadata(path.join(folder, file.name)); }
      catch (error) {
        if (['ENOENT', 'EACCES'].includes(error.code)) continue;
        throw error;
      }
      if (data?.lazy) lazy.add(id);
      for (const call of data?.calls || []) {
        if (!calls.has(call.key)) calls.set(call.key, []);
        calls.get(call.key).push({ ...call, native: id });
      }
    }
  }
  const database = path.join(env.XDG_DATA_HOME || path.join(os.homedir(), '.local/share'), 'opencode/opencode.db');
  if (!calls.size || !fs.existsSync(database)) return { lazy, links };
  const db = new DatabaseSync(database, { readOnly: true });
  try {
    if (!db.prepare("SELECT 1 FROM sqlite_master WHERE type='table' AND name='session_message'").get()) return { lazy, links };
    const query = db.prepare(`SELECT json_extract(data,'$.model.id') alias,
      json_extract(data,'$.tokens') tokens, json_extract(data,'$.time.created') start,
      json_extract(data,'$.time.completed') end FROM session_message
      WHERE session_id=? AND type='assistant' AND json_extract(data,'$.model.providerID')='claude-agent'`);
    for (const session of Object.values(summary.allTime?.sessions || {})) {
      if (session.client !== 'opencode' || !session.providers?.claude_agent) continue;
      const groups = new Map();
      for (const row of query.all(session.sessionId)) {
        const t = JSON.parse(row.tokens);
        if (!t?.cache || !row.end) continue;
        const matches = calls.get(fingerprint(t.input, t.cache.read, t.cache.write))
          ?.filter(c => c.at >= row.start - 2000 && c.at <= row.end + 2000);
        if (matches?.length !== 1) continue;
        const { native, model, request } = matches[0];
        if (row.alias === model || !/^[a-z0-9-]+$/.test(row.alias) || !model.startsWith(`claude-${row.alias}-`)) continue;
        const key = JSON.stringify([row.alias, native, model]);
        if (!groups.has(key)) groups.set(key, { id: session.sessionId, native, model, alias: row.alias,
          tokens: 0, count: 0, duration: 0, reasoning: 0, requests: new Set(), days: new Map() });
        const group = groups.get(key);
        if (group.requests.has(request)) continue;
        group.requests.add(request);
        const outputTokens = t.output + (t.reasoning || 0);
        const totalTokens = t.input + outputTokens + t.cache.read + t.cache.write;
        const date = day(row.start);
        if (!group.days.has(date)) group.days.set(date, { count: 0, duration: 0, reasoning: 0,
          totalTokens: 0, outputTokens: 0, cacheReadTokens: 0, cacheWriteTokens: 0 });
        const slice = group.days.get(date);
        slice.count++;
        slice.duration += row.end - row.start;
        slice.reasoning += t.reasoning || 0;
        slice.totalTokens += totalTokens;
        slice.outputTokens += outputTokens;
        slice.cacheReadTokens += t.cache.read;
        slice.cacheWriteTokens += t.cache.write;
        group.tokens += totalTokens;
        group.count++;
        group.duration += row.end - row.start;
        group.reasoning += t.reasoning || 0;
      }
      for (const group of groups.values()) {
        // Never drop a partial or ambiguous match, even in a mixed-model chat.
        if (group.tokens > 0 && group.tokens === session.models[group.alias]) links.push(group);
      }
    }
  } finally { db.close(); }
  // A single transcript cannot back two OpenCode sessions (e.g. a fork).
  const ids = new Set(), ambiguous = new Set();
  for (const { native } of links) {
    if (ids.has(native)) ambiguous.add(native);
    ids.add(native);
  }
  return { lazy, links: links.filter(link => !ambiguous.has(link.native)) };
}

const metrics = [
  ['totalTokens', 'clients', 'models', 'tokens'],
  ['costUsd', 'clientCosts', 'modelCosts', 'cost'],
  ['cacheReadTokens', 'clientCacheReads', 'modelCacheReads', 'cacheReadTokens'],
  ['cacheWriteTokens', 'clientCacheWrites', 'modelCacheWrites', 'cacheWriteTokens'],
  ['outputTokens', 'clientOutputs', 'modelOutputs', 'outputTokens']
];
function add(map, key, n) {
  if (!n) return;
  const next = (map[key] || 0) + n;
  if (next > 1e-9) map[key] = next;
  else delete map[key];
}
function moveClient(p, s, to) {
  for (const [field, clients] of metrics) {
    add(p[clients] ??= {}, s.client, -s[field]);
    add(p[clients], to, s[field]);
  }
  for (const [field, clients] of [['models', 'clientModels'], ['modelCosts', 'clientModelCosts']]) {
    for (const [model, n] of Object.entries(s[field] || {})) {
      const map = p[clients] ??= {};
      add(map[s.client] ??= {}, model, -n);
      add(map[to] ??= {}, model, n);
    }
  }
}

function reconcile(p, link) {
  const { id, native, alias, model, tokens, count, duration, reasoning } = link;
  const s = p.sessions[`opencode:${id}`], mirror = p.sessions[`claude:${native}`];
  if (s?.models?.[alias] !== tokens || !s.providers?.claude_agent || s.modelTokenComponents?.[alias]?.totalTokens !== tokens) return;
  if (mirror && (mirror.models?.[model] !== mirror.totalTokens || mirror.messageCount < count)) return;
  const part = { ...s.modelTokenComponents[alias], costUsd: s.modelCosts?.[alias] || 0 };
  for (const [field, clients, models] of metrics) {
    const n = part[field] || 0;
    add(p[models] ??= {}, alias, -n);
    if (!mirror) add(p[models], model, n);
    else {
      add(p, field, -n);
      add(p[clients] ??= {}, 'opencode', -n);
      add(s, field, (mirror[field] || 0) - n);
    }
  }
  for (const [field, map, n] of [['models', 'clientModels', tokens], ['modelCosts', 'clientModelCosts', part.costUsd]]) {
    add(s[field] ??= {}, alias, -n);
    add(s[field], model, mirror ? (mirror[field]?.[model] || 0) : n);
    const byClient = (p[map] ??= {}).opencode ??= {};
    add(byClient, alias, -n);
    if (!mirror) add(byClient, model, n);
  }
  const components = s.modelTokenComponents;
  const source = mirror?.modelTokenComponents?.[model] || components[alias];
  for (const [field, n] of Object.entries(source)) add(components[model] ??= {}, field, n);
  delete components[alias];
  if (s.latestModel === alias) s.latestModel = model;
  if (mirror) {
    moveClient(p, mirror, 'opencode');
    delete p.sessions[`claude:${native}`];
    add(s.providers, 'claude_agent', mirror.totalTokens - tokens);
    add(s, 'messageCount', mirror.messageCount - count);
    add(s, 'inputTokens', (mirror.inputTokens || 0) - (part.inputTokens || 0));
    add(s, 'reasoningTokens', (mirror.reasoningTokens || 0) - (reasoning || 0));
    add(s, 'timedOutputTokens', (mirror.timedOutputTokens || 0) - (part.outputTokens || 0));
    add(s, 'timedDurationMs', (mirror.timedDurationMs || 0) - (duration || 0));
  }
  const timing = p.modelThroughput;
  if (timing?.[alias]) {
    for (const [key, n] of Object.entries({ timedTokens: tokens, timedOutputTokens: part.outputTokens, timedDurationMs: duration })) {
      const delta = Math.min(n || 0, timing[alias][key] || 0);
      timing[alias][key] -= delta;
      if (mirror) p[key] = Math.max(0, p[key] - delta);
      else add(timing[model] ??= {}, key, delta);
    }
    if (!p.models[alias]) delete timing[alias];
  }
  return { part, mirror };
}

function forWindow(link, key) {
  if (!key || link.days.size === 1) return link;
  const scoped = { ...link, tokens: 0, count: 0, reasoning: 0, duration: 0 };
  for (const [date, slice] of link.days) {
    if (!date.startsWith(key)) continue;
    scoped.tokens += slice.totalTokens;
    scoped.count += slice.count;
    scoped.reasoning += slice.reasoning;
    scoped.duration += slice.duration;
  }
  return scoped;
}

function project(summary, links, lazy) {
  const result = structuredClone(summary);
  if (result.trackedClients?.includes('claude') && !result.trackedClients.includes('lazycommit')) result.trackedClients.push('lazycommit');
  for (const period of ['today', 'month', 'allTime']) {
    const p = result[period];
    if (!p?.sessions) continue;
    for (const link of links) {
      const change = reconcile(p, forWindow(link, result.periodWindows?.[period]?.key));
      if (!change || p !== result.allTime || !result.history) continue;
      if (link.days.size === 1) {
        adjustHistory(result.history, link.days.keys().next().value, { ...link, ...change });
      } else if (change.mirror?.totalTokens === link.tokens && !change.part.costUsd) {
        // OpenCode dates requests at creation. Split the duplicate by that clock,
        // not by transcript completion (a turn can run past midnight).
        for (const [date, slice] of link.days) {
          adjustHistory(result.history, date, { ...link, count: slice.count, part: slice,
            mirror: { ...slice, messageCount: slice.count } });
        }
      }
    }
    for (const id of lazy) {
      const s = p.sessions[`claude:${id}`];
      if (!s) continue;
      moveClient(p, s, 'lazycommit');
      if (p === result.allTime && s.startedAt && day(s.startedAt) === day(s.lastUsedAt)) {
        adjustHistory(result.history, day(s.lastUsedAt), { lazy: s });
      }
      delete p.sessions[`claude:${id}`];
      p.sessions[`lazycommit:${id}`] = { ...s, client: 'lazycommit', title: 'Generate commit message' };
    }
  }
  return result;
}

function adjustHistory(history, date, { lazy, alias, model, part, mirror, count }) {
  const daily = history?.daily?.find(d => d.date === date);
  if (!daily || (part && !(daily.perModel?.[alias]?.tokens >= part.totalTokens))) return;
  const moved = lazy || mirror;
  if (moved && !(daily.perClient?.claude?.tokens >= moved.totalTokens)) return;
  const monthly = history.monthly?.find(m => m.month === date.slice(0, 7));
  for (const row of [daily, monthly, history.dailyTotals?.find(d => d.date === date)]) {
    if (!row) continue;
    for (const [field, , , key] of metrics) {
      if (row !== daily && !['tokens', 'cost'].includes(key)) continue;
      const n = part?.[field] || 0;
      if (mirror) add(row, key, -n);
      if (row.perModel && part) {
        add(row.perModel[alias] ??= {}, key, -n);
        if (!mirror) add(row.perModel[model] ??= {}, key, n);
      }
      if (row.perClient && moved) {
        add(row.perClient.claude ??= {}, key, -moved[field]);
        add(row.perClient[lazy ? 'lazycommit' : 'opencode'] ??= {}, key, (moved[field] || 0) - n);
      }
    }
    if (part && row.perModel && !row.perModel[alias]?.tokens) delete row.perModel[alias];
    if (row.perClient && moved) {
      add(row.perClient.claude, 'messages', -moved.messageCount);
      add(row.perClient[lazy ? 'lazycommit' : 'opencode'], 'messages', moved.messageCount - (count || 0));
    }
  }
  if (mirror && history.summary) {
    add(daily, 'messages', -count);
    add(history.summary, 'messages', -count);
    add(history.summary, 'totalTokens', -part.totalTokens);
    add(history.summary, 'totalCost', -part.costUsd);
    if (history.dailyTotals?.length) history.summary.peakDayTokens = Math.max(...history.dailyTotals.map(d => d.tokens));
  }
}

function attribute(summary) {
  if (!summary.allTime?.sessions || summary.limitsOnly) return summary;
  try {
    const { links, lazy } = evidence(summary);
    return project(summary, links, lazy);
  } catch (error) {
    console.warn('[attribution] Using original reading:', error.code || error.name);
    return summary;
  }
}
module.exports = { attribute, classify, evidence, project };
