// Run with: node --test tests/js/*.test.mjs
import assert from "node:assert/strict";
import test from "node:test";
import { filterJobs, isNew, matchesTitle } from "../../site/js/filters.js";

const NOW = Date.parse("2026-12-09T12:00:00Z");
const H = 3600 * 1000;
const job = (title, hoursAgo, since = 0) => ({ title, search: title.toLowerCase(), time: NOW - hoursAgo * H, since });

test("every typed word must be in the title, any order", () => {
  assert.ok(matchesTitle(job("Senior Backend Engineer", 1), "engineer backend"));
  assert.ok(!matchesTitle(job("Senior Backend Engineer", 1), "frontend"));
  assert.ok(matchesTitle(job("מפתח/ת Backend", 1), "מפתח"));
});

test("posted filter", () => {
  const jobs = [job("A", 2), job("B", 50), job("C", 24 * 10)];
  assert.deepEqual(filterJobs(jobs, { days: 1 }, NOW).map((j) => j.title), ["A"]);
  assert.deepEqual(filterJobs(jobs, { days: 7 }, NOW).map((j) => j.title), ["A", "B"]);
  assert.equal(filterJobs(jobs, { days: 0 }, NOW).length, 3);
});

test("NEW only for jobs found in the last 24 hours, not the first-run backlog", () => {
  assert.ok(isNew(job("A", 3), NOW));
  assert.ok(!isNew(job("A", 30), NOW));
  assert.ok(!isNew(job("A", 3, 1), NOW));
});
