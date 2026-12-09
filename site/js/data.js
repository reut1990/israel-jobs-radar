// Loads data/jobs.json (written by jobradar/export.py) and turns each row into an object.

export async function loadJobs(url = "data/jobs.json") {
  const res = await fetch(url, { cache: "no-cache" });
  if (!res.ok) throw new Error(`Could not load jobs (HTTP ${res.status})`);
  const data = await res.json();
  const jobs = data.jobs.map((row) => {
    const job = Object.fromEntries(data.fields.map((f, i) => [f, row[i]]));
    job.time = Date.parse(job.date.replace(/Z$/, ":00Z"));
    job.search = job.title.toLowerCase();
    return job;
  });
  return { updated: data.updated, jobs };
}
