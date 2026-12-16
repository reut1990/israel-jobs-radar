// Draws the job cards. All text is set with textContent, never as HTML.

import { isNew } from "./filters.js";
import { postedLabel } from "./format.js";

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

export function jobCard(job, now = Date.now()) {
  const li = el("li", "job");

  const title = el("h2", "", job.title);
  if (isNew(job, now)) title.append(el("span", "tag-new", "NEW"));

  const meta = el("p", "meta");
  meta.append(el("span", "company", job.company), el("span", "city", job.city));

  const about = el("div", "about");
  if (job.summary) about.append(el("p", "summary", job.summary));
  if (job.skills && job.skills.length) {
    const list = el("ul", "skills");
    list.setAttribute("aria-label", "Skills");
    job.skills.forEach((s) => list.append(el("li", "", s)));
    about.append(list);
  }

  const side = el("div", "side");
  const posted = el("span", "posted-at", postedLabel(job, now));
  const apply = el("a", "apply", "Apply");
  apply.href = job.url;
  apply.target = "_blank";             // Apply always opens the job in a new tab
  apply.rel = "noopener noreferrer";
  apply.setAttribute("aria-label", `Apply: ${job.title} at ${job.company} (opens in a new tab)`);
  side.append(posted, apply);

  li.append(title, meta, side);
  if (about.childElementCount) li.append(about);
  return li;
}

export function renderList(listEl, jobs, now = Date.now()) {
  const frag = document.createDocumentFragment();
  jobs.forEach((j) => frag.append(jobCard(j, now)));
  listEl.append(frag);
}

export function renderEmpty(listEl) {
  listEl.replaceChildren(el("li", "empty", "No jobs match. Try fewer words or a longer time range."));
}
