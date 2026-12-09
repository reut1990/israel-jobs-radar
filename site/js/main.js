// Wires the page: load jobs, read filters (kept in the URL so a search can be shared),
// show the matching jobs newest first, 30 at a time.

import { loadJobs } from "./data.js";
import { filterJobs } from "./filters.js";
import { updatedLabel } from "./format.js";
import { renderEmpty, renderList } from "./render.js";

const PAGE = 30;
const $ = (id) => document.getElementById(id);
const nf = new Intl.NumberFormat("en");

const state = { jobs: [], matches: [], shown: 0 };

function readFilters() {
  const days = Number(document.querySelector('input[name="days"]:checked').value);
  return { query: $("q").value.trim(), days };
}

function syncUrl({ query, days }) {
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (days !== 7) params.set("days", String(days));
  const qs = params.toString();
  history.replaceState(null, "", qs ? `?${qs}` : location.pathname);
}

function restoreFilters() {
  const params = new URLSearchParams(location.search);
  $("q").value = params.get("q") || "";
  const days = params.get("days");
  const radio = document.querySelector(`input[name="days"][value="${CSS.escape(days || "7")}"]`);
  if (radio) radio.checked = true;
}

function showMore() {
  const next = state.matches.slice(state.shown, state.shown + PAGE);
  renderList($("jobs"), next);
  state.shown += next.length;
  $("more").hidden = state.shown >= state.matches.length;
}

function update() {
  const filters = readFilters();
  syncUrl(filters);
  state.matches = filterJobs(state.jobs, filters);
  state.shown = 0;
  const n = state.matches.length;
  $("count").textContent = `${nf.format(n)} ${n === 1 ? "job" : "jobs"}`;
  $("jobs").replaceChildren();
  if (n === 0) {
    renderEmpty($("jobs"));
    $("more").hidden = true;
  } else {
    showMore();
  }
}

async function start() {
  restoreFilters();
  try {
    const { updated, jobs } = await loadJobs();
    state.jobs = jobs;
    $("updated").textContent = updatedLabel(updated);
  } catch (err) {
    $("updated").textContent = "Jobs could not be loaded. Please try again in a few minutes.";
    console.error(err);
    return;
  }
  let timer;
  $("q").addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(update, 120); });
  $("days").addEventListener("change", update);
  $("more").addEventListener("click", showMore);
  update();
}

start();
