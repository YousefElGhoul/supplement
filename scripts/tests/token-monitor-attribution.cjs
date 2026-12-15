'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { DatabaseSync } = require('node:sqlite');
const { project, classify, evidence } = require('../../dotfiles/token-monitor/.local/lib/token-monitor/attribution.cjs');

const date = '2026-12-07';
const row = (client, sessionId, model, totalTokens) => ({
  client, sessionId, models: { [model]: totalTokens }, modelCosts: {}, costUsd: 0, totalTokens,
  providers: client === 'opencode' ? { claude_agent: totalTokens } : {},
  startedAt: date + 'T10:00:00Z', lastUsedAt: date + 'T10:01:00Z',
  modelTokenComponents: { [model]: { totalTokens, inputTokens: totalTokens } }, messageCount: 1
});
const model = 'claude-opus-5-5';
const link = { id: 'o', native: 'c', alias: 'opus', model, tokens: 100, count: 1, days: new Map([[date, {}]]) };
function fixture() {
  return { trackedClients: ['claude', 'opencode'], allTime: {
    sessions: { 'opencode:o': row('opencode', 'o', 'opus', 100), 'claude:c': row('claude', 'c', model, 120) },
    clients: { opencode: 100, claude: 120 }, models: { opus: 100, [model]: 120 },
    clientModels: { opencode: { opus: 100 }, claude: { [model]: 120 } }, totalTokens: 220
  } };
}
test('a mirror counts once under OpenCode, including native-only usage', () => {
  const input = fixture();
  const result = project(input, [link], new Set()).allTime;
  assert.equal(result.totalTokens, 120);
  assert.equal(result.clients.opencode, 120);
  assert.equal(result.models[model], 120);
  assert.equal(result.sessions['opencode:o'].totalTokens, 120);
  assert.equal(Object.keys(result.sessions).length, 1);
  assert.equal(input.allTime.totalTokens, 220);
});
test('model evidence alone never subtracts a missing mirror', () => {
  const result = project(fixture(), [{ ...link, native: 'absent' }], new Set()).allTime;
  assert.equal(result.models[model], 220);
  assert.equal(result.totalTokens, 220);
  assert.equal(result.clientModels.opencode[model], 100);
});
test('local evidence requires a unique, complete Claude Agent match in the request window', t => {
  const home = fs.mkdtempSync(path.join(os.tmpdir(), 'tm-evidence-'));
  t.after(() => fs.rmSync(home, { recursive: true, force: true }));
  const env = { CLAUDE_CONFIG_DIR: home, XDG_DATA_HOME: home };
  const dir = path.join(home, 'projects', 'test');
  fs.mkdirSync(dir, { recursive: true });
  fs.mkdirSync(path.join(home, 'opencode'));
  const db = new DatabaseSync(path.join(home, 'opencode/opencode.db'));
  const start = Date.parse(`${date}T12:00:00Z`);
  db.exec('CREATE TABLE session_message(session_id TEXT, type TEXT, data TEXT)');
  db.prepare('INSERT INTO session_message VALUES(?,?,?)').run('o', 'assistant', JSON.stringify({
    model: { id: 'opus', providerID: 'claude-agent' }, time: { created: start, completed: start + 3000 },
    tokens: { input: 5, output: 15, cache: { read: 72, write: 8 } }
  }));
  db.close();
  const transcript = ms => JSON.stringify({ entrypoint: 'sdk-ts', type: 'assistant', timestamp: new Date(ms),
    message: { id: 'request', model: 'claude-opus-6-1', usage: {
      input_tokens: 5, cache_read_input_tokens: 72, cache_creation_input_tokens: 8
    } } });
  fs.writeFileSync(path.join(dir, 'c.jsonl'), transcript(start));
  fs.writeFileSync(path.join(dir, 'older.jsonl'), transcript(start - 60000));
  const input = fixture();
  assert.deepEqual(evidence(input, env).links.map(l => [l.native, l.model]), [['c', 'claude-opus-6-1']]);
  input.allTime.sessions['opencode:o'].models.opus++;
  assert.equal(evidence(input, env).links.length, 0);
  fs.writeFileSync(path.join(dir, 'fork.jsonl'), transcript(start));
  assert.equal(evidence(fixture(), env).links.length, 0);
});

test('a midnight split uses each day’s duplicate count, including the Today view', () => {
  const input = fixture();
  const second = '2026-12-08';
  const native = input.allTime.sessions['claude:c'];
  native.totalTokens = native.models[model] = native.modelTokenComponents[model].totalTokens = 100;
  native.messageCount = 2;
  input.today = { ...input.allTime, totalTokens: 120, sessions: {
    'opencode:o': row('opencode', 'o', 'opus', 60), 'claude:c': row('claude', 'c', model, 60)
  } };
  input.periodWindows = { today: { key: second } };
  const days = new Map([[date, { totalTokens: 40, count: 1 }], [second, { totalTokens: 60, count: 1 }]]);
  input.history = { daily: [...days].map(([date, { totalTokens: tokens }]) => ({
    date, tokens: 2 * tokens, perModel: { opus: { tokens }, [model]: { tokens } },
    perClient: { opencode: { tokens }, claude: { tokens } }
  })), summary: { totalTokens: 200 } };
  const result = project(input, [{ ...link, count: 2, days }], new Set());
  assert.equal(result.today.totalTokens, 60);
  assert.deepEqual(result.history.daily.map(d => d.tokens), [40, 60]);
  assert.equal(result.history.summary.totalTokens, 100);
});
test('LazyCommit requires both SDK entrypoint and a commit-generation request, independent of model', () => {
  const request = { type: 'user', entrypoint: 'sdk-cli', message: {
    content: 'IMPORTANT: Generate exactly 3 commit messages, one per line. Do not include any other text, explanations, or formatting - just the commit messages.'
  } };
  assert.equal(classify([request]).lazy, true);
  assert.equal(classify([{ ...request, entrypoint: 'cli' }]).lazy, false);
  assert.equal(classify([{ ...request, message: { content: 'other' } }]).lazy, false);
  const result = project(fixture(), [], new Set(['c'])).allTime;
  assert.equal(result.clients.lazycommit, 120);
  assert.equal(result.sessions['lazycommit:c'].title, 'Generate commit message');
  assert.equal(result.models[model], 120);
});
