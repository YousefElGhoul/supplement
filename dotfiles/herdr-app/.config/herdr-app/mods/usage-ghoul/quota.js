// Renders the companion Worker's Quota view. The Worker applies every quota
// rule; this file only compares the view's timestamps with the current time.
const MINUTE = 60_000;
const PROVIDERS = ["claude", "codex"];

export function quotaGroups(view) {
  if (!Array.isArray(view?.providers)) throw new Error("Invalid Quota view");
  return PROVIDERS.map((id) => {
    const provider = view.providers.find((item) => item?.id === id);
    const rows = (provider?.accounts ?? []).flatMap((account) => (account.windows ?? []).map((window) => ({
      label: `${account.label ? `${account.label} · ` : ""}${window.label}`,
      left: Math.max(0, Math.min(100, window.leftPercent)),
      reset: window.resetAt ?? NaN,
      length: window.length,
      notStarted: window.notStarted === true,
      staleAt: account.staleAt,
      forecast: window.forecast,
    })));
    return { id, label: provider?.name ?? id, rows };
  });
}

export function quotaTiming(row, now) {
  const resetIn = row.reset - now;
  const stale = !(now < row.staleAt);
  if (stale || row.notStarted || !(resetIn > 0 && resetIn <= row.length)) return { stale, resetIn };
  const evenLeft = 100 * resetIn / row.length;
  const runsOutIn = row.forecast && now < row.forecast.validUntil && row.forecast.runsOutAt > now
    ? row.forecast.runsOutAt - now : null;
  return { stale, resetIn, evenLeft, runsOutIn };
}

export function duration(ms) {
  const minutes = Math.max(1, Math.ceil(ms / MINUTE));
  const days = Math.floor(minutes / 1440);
  const hours = Math.floor(minutes / 60) % 24;
  const rest = minutes % 60;
  if (days) return `${days}d${hours ? ` ${hours}h` : ""}`;
  if (hours) return `${hours}h${rest ? ` ${rest}m` : ""}`;
  return `${rest}m`;
}
