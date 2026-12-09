// Dates shown on the board, in the reader's own time zone.

const rtf = new Intl.RelativeTimeFormat("en", { numeric: "auto" });
const dayMonth = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const full = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export function ago(time, now = Date.now()) {
  const mins = Math.round((now - time) / 60000);
  if (mins < 60) return rtf.format(-Math.max(mins, 1), "minute");
  const hours = Math.round(mins / 60);
  if (hours < 24) return rtf.format(-hours, "hour");
  const days = Math.round(hours / 24);
  if (days < 14) return rtf.format(-days, "day");
  return dayMonth.format(time);
}

export function postedLabel(job, now = Date.now()) {
  return job.since ? `Seen since ${dayMonth.format(job.time)}` : `Posted ${ago(job.time, now)}`;
}

export function updatedLabel(iso, now = Date.now()) {
  const time = Date.parse(iso.replace(/Z$/, ":00Z"));
  return `Last updated ${ago(time, now)} (${full.format(time)})`;
}
