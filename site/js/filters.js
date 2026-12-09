// The two filters: free-text job title search and "posted within N days".

const DAY = 24 * 60 * 60 * 1000;

/** Every word typed must appear in the title, in any order ("eng backend" finds "Backend Engineer"). */
export function matchesTitle(job, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return words.every((w) => job.search.includes(w));
}

/** days = 0 means any time. "Today" (1) means the last 24 hours. */
export function postedWithin(job, days, now = Date.now()) {
  return !days || now - job.time <= days * DAY;
}

export function filterJobs(jobs, { query = "", days = 0 }, now = Date.now()) {
  return jobs.filter((j) => postedWithin(j, days, now) && matchesTitle(j, query));
}

export function isNew(job, now = Date.now()) {
  return !job.since && now - job.time <= DAY;
}
