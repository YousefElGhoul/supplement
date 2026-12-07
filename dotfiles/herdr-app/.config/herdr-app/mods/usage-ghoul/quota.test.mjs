import assert from "node:assert/strict";
import { test } from "node:test";
import { duration, quotaGroups, quotaTiming } from "./quota.js";

const HOUR = 3_600_000;
const now = Date.parse("2026-11-24T12:00:00Z");
const window = (extra = {}) => ({
  kind: "session", label: "5h", length: 5 * HOUR, leftPercent: 20, resetAt: now + 3 * HOUR,
  notStarted: false, forecast: null, ...extra,
});
const view = (...providers) => ({ version: 3, generatedAt: now, providers });
const account = (windows, extra = {}) => ({ label: null, staleAt: now + HOUR, windows, ...extra });

test("shows Claude Code and Codex rows from the Worker view, in order", () => {
  const groups = quotaGroups(view(
    { id: "copilot", name: "Copilot", accounts: [account([window()])] },
    { id: "codex", name: "Codex", accounts: [account([window()], { label: "Work" }), account([window({ label: "7d", leftPercent: 0 })], { label: "Account 2" })] },
    { id: "claude", name: "Claude Code", accounts: [account([window(), window({ label: "7d", leftPercent: 120 })])] },
  ));
  assert.deepEqual(groups.map(({ id, label, rows }) => [id, label, rows.map((row) => [row.label, row.left])]), [
    ["claude", "Claude Code", [["5h", 20], ["7d", 100]]],
    ["codex", "Codex", [["Work · 5h", 20], ["Account 2 · 7d", 0]]],
  ]);
  assert.deepEqual(quotaGroups(view()).map((group) => group.rows.length), [0, 0]);
  assert.throws(() => quotaGroups({}));
});

test("pace and reset are hidden for a session that has not started", () => {
  const [claude] = quotaGroups(view({ id: "claude", name: "Claude Code", accounts: [account([window({ notStarted: true })])] }));
  assert.deepEqual(quotaTiming(claude.rows[0], now), { stale: false, resetIn: 3 * HOUR });
});

test("rows go stale at the Worker's staleAt and show only a valid forecast", () => {
  const forecast = { runsOutAt: now + HOUR / 2, validUntil: now + 600_000 };
  const [claude] = quotaGroups(view({ id: "claude", name: "Claude Code", accounts: [account([window({ forecast })])] }));
  const [row] = claude.rows;
  assert.deepEqual(quotaTiming(row, now), { stale: false, resetIn: 3 * HOUR, evenLeft: 60, runsOutIn: HOUR / 2 });
  assert.equal(quotaTiming(row, forecast.validUntil).runsOutIn, null);
  assert.equal(quotaTiming(row, now + HOUR).stale, true);
  assert.equal(quotaTiming(row, now + HOUR).evenLeft, undefined);
  assert.equal(quotaTiming({ ...row, reset: NaN }, now).evenLeft, undefined);
  assert.equal(quotaTiming({ ...row, length: null }, now).evenLeft, undefined);
});

test("durations round up to the minute and show days", () => {
  assert.equal(duration(3.5 * HOUR), "3h 30m");
  assert.equal(duration(HOUR / 2 + 1), "31m");
  assert.equal(duration(26 * HOUR), "1d 2h");
});
