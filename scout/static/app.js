"use strict";
// Only tagged template literals and the fixed icon paths below can introduce markup.
const $ = (selector) => document.querySelector(selector);
const escapeText = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (ch) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch],
  );
class Markup {
  constructor(value) {
    this.value = value;
  }
}
function encode(value) {
  if (value instanceof Markup) return value.value;
  if (Array.isArray(value)) return value.map(encode).join("");
  return escapeText(value);
}
function html(strings, ...values) {
  return new Markup(strings.reduce((out, text, i) => out + text + encode(values[i]), ""));
}
const icons = {
  grid: "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
  clock: "M4 6a10 10 0 1 1-1 10M3 3v5h5 M12 7v5l3 2",
  book: "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
  plus: "M5 12h14 M12 5v14",
  close: "M6 6l12 12M6 18 18 6",
  download: "M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5",
  down: "m6 9 6 6 6-6",
  arrow: "M4 12h16m-6-6 6 6-6 6",
  right: "m9 6 6 6-6 6",
  panel: "M4 3h16q2 0 2 2v14q0 2-2 2H4q-2 0-2-2V5q0-2 2-2 M9 3v18",
  sample: "M9 3h6m-5 0v6l-6 10q-1 2 1.5 2h13q2.5 0 1.5-2L14 9V3 M8 14h8",
  cube: "m12 2 9 5v10l-9 5-9-5V7zM3 7l9 5 9-5M12 22V12m-4-7 9 5",
  document: "M14 2H5v20h14V7z M14 2v6h5M8 12h8M8 16h6",
  pin: "M20 10c0 6-8 12-8 12S4 16 4 10a8 8 0 1 1 16 0M15 10a3 3 0 1 1-6 0 3 3 0 1 1 6 0",
  calendar: "M4 5h16q1 0 1 2v13H3V7q0-2 1-2 M7 3v4m10-4v4M3 10h18",
  time: "M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 7v5l3 2",
  job: "M4 7h16q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V9q0-2 2-2M8 7V5q0-2 2-2h4q2 0 2 2v2 M2 12q10 4 20 0M12 13v3",
  org: "M4 21V3h11v18m0-12h5v12M2 21h20M8 7h3M8 11h3M8 15h3",
  cash: "M2 5h20v14H2zM15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0M5 12h.2m13.6 0h.2",
  pulse: "M2 12h5l3-9 4 18 3-9h5",
  chart: "M4 5h13M4 10h16M4 15h10M4 20h7",
  spark: "m10 4 2.2 6.8L19 13l-6.8 2.2L10 22l-2.2-6.8L1 13l6.8-2.2z M19 2v6m-3-3h6",
  link: "M14 4h6v6m0-6L10 14M10 5H4v15h15v-6",
  info: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0 M12 11v5M12 7v.3",
  check: "m5 12 4 4L20 5",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0M15 15l6 6",
  shield: "m12 2 9 4v6q-1 6-9 10-8-4-9-10V6z M8 12l3 3 5-6",
  list: "M9 5h12M9 12h12M9 19h12M3 5h1M3 12h1M3 19h1",
  layers: "m12 2 10 5-10 5L2 7zM2 12l10 5 10-5M2 17l10 5 10-5",
};
function icon(name, size = 18) {
  return html`<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none"
    aria-hidden="true" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"
    stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
}

const state = { history: [], page: "report", tab: "overview", filter: "all", live: false, busy: false };
const statuses = {
  brief_ready: "Complete",
  partial_brief: "Partial brief",
  clarification_required: "Needs details",
  review_required: "Review plan",
  cancelled: "Cancelled",
  no_results: "No matching postings",
  needs_input: "More detail needed",
  verification_failed: "Evidence check failed",
  source_failed: "Search unavailable",
  running: "Interrupted",
};
const date = (value) =>
  value
    ? new Date(value).toLocaleDateString("en-US", {
        month: "short",
        day: "numeric",
        year: "numeric",
        timeZone: "UTC",
      })
    : "Date unknown";
const money = (amount, currency, compact = false) =>
  amount == null
    ? "Unavailable"
    : new Intl.NumberFormat("en-US", {
        style: "currency",
        currency,
        maximumFractionDigits: compact ? 1 : 2,
        minimumFractionDigits: 0,
        notation: compact ? "compact" : "standard",
      }).format(amount);
const status = (key) => statuses[key] ?? "Run stopped";
const action = (name, label, glyph, cls = "") => html`<button type="button" class="${cls}"
    data-action="${name}">${glyph ? icon(glyph) : ""}${label}</button>`;
const eyebrow = (value) => html`<div class="eyebrow">${value}</div>`;

function runLink(item, compact) {
  const active = item.thread_id === state.run.thread_id && state.page === "report";
  return html`<button class="run-link ${active ? "selected" : ""}" data-run="${item.thread_id}">
    ${icon(item.thread_id === "example" ? "sample" : "document", 17)}
    <span><strong>${item.role || "Role pending"}</strong><small>${item.location || "Location pending"}</small></span>
    ${
      compact
        ? ""
        : html`<span class="type">${item.country ? "Adzuna" : "Demo"}</span>
    <span>${date(item.updated)}</span><span class="chip">${status(item.status)}</span>${icon("right")}`
    }
  </button>`;
}
function sidebar() {
  const sample = { role: "Data Analyst", location: "Austin, Texas", thread_id: "example" };
  const nav = [
    ["report", "grid", "Market brief"],
    ["history", "clock", "Run history"],
    ["method", "book", "Methodology"],
  ];
  return html`<div id="shade" data-action="menu"></div><aside id="nav">
    <div class="brand" aria-label="Talent Market Scout"><img alt="" src="/static/compass.svg" width="35" height="35">Talent Scout</div>
    ${action("new", "New brief", "plus", "primary new")}
    <nav aria-label="Workspace">${nav.map(
      ([id, glyph, name]) => html`<button data-action="${id}"
      aria-current="${state.page === id ? "page" : "false"}">${icon(glyph, 19)}${name}</button>`,
    )}</nav>
    <div class="recents">${eyebrow("Recent runs")}
      ${state.history.slice(0, 4).map((item) => runLink(item, true))}
      ${runLink(sample, true)}
    </div>
    <div class="sidebar-end">
      <div class="contours"></div>
      <button data-action="settings">${icon("cube", 21)}
        <span><strong>Local workspace</strong><small><i></i>${state.live ? "Live search ready" : "Demo available"}</small></span>${icon("right", 15)}
      </button>
    </div>
  </aside>`;
}
function exportControl() {
  return html`<div class="exports">
    <button class="primary" data-action="export" aria-expanded="false" aria-controls="formats">
      ${icon("download", 17)}<span>Export<span class="wide"> brief</span></span>${icon("down", 15)}
    </button>
    <div id="formats" hidden>${[
      ["md", "Markdown"],
      ["json", "JSON"],
    ].map(
      ([fmt, title]) => html`
      <a href="/api/runs/${state.run.thread_id}/brief.${fmt}" download="brief.${fmt}">${icon("document")} ${title} <small>.${fmt}</small></a>`,
    )}
    </div>
  </div>`;
}
function header() {
  const isReport = state.page === "report";
  const ready = isReport && state.run.brief;
  const title = isReport
    ? ready
      ? "Market brief"
      : "Hiring request"
    : state.page === "history"
      ? "Run history"
      : "Methodology";
  const demo = isReport && !state.run.country;
  return html`<header><button class="square" data-action="menu" aria-label="Toggle navigation"
    aria-controls="nav">${icon("panel", 19)}</button><span class="crumb">Workspace ${icon("right", 14)}</span>
    <strong>${title}</strong><div class="spacer"></div>
    ${ready ? html`<button class="mobile-new square" data-action="new" aria-label="New brief">${icon("plus")}</button>` : ""}
    ${
      isReport
        ? html`<button class="badge ${demo ? "" : "online"}" data-action="settings">
      ${icon(demo ? "sample" : "pulse", 15)}${demo ? "Demo data" : "Live data"}</button>`
        : ""
    }
    ${ready ? exportControl() : action("new", "New brief", "plus", "primary")}</header>`;
}
function hero(b) {
  const days = [...new Set(b.run_notes.searches.map((s) => s.days))].sort((a, b) => a - b);
  return html`<section class="hero"><div class="hero-inner">
    <h1>${b.role}</h1><div class="meta">
      <span>${icon("pin", 16)}${b.location}</span><span>${icon("calendar", 16)}${date(b.as_of)}</span>
      <span>${icon("time", 16)}${days.join(" / ")}-day search</span>
    </div></div></section>`;
}
function stat(label, value, note, glyph, color, click) {
  return html`<button class="card stat ${color}" data-action="${click}">
    <span class="stat-title"><span class="symbol">${icon(glyph, 18)}</span>${label}</span>
    <strong>${value}</strong><span class="stat-note">${note}</span></button>`;
}
function stats(b, c) {
  const outlook = b.hiring_outlook,
    pay = c.pay;
  return html`<div class="stats">
    ${stat(
      "Job postings",
      b.sources.length,
      c.dated ? c.recent_ids.length + " in the last 7 days" : "Posting dates unavailable",
      "job",
      "iris",
      "all-postings",
    )}
    ${stat("Employers", c.employers || "Unknown", outlook.eligible_ids.length ? outlook.active_employers + " active in 7 days" : "Activity unavailable", "org", "teal", "employers")}
    ${stat(
      "Median salary",
      money(pay.median, pay.currency),
      pay.median == null
        ? "No comparable salaries"
        : "Annual · " + pay.currency + " · " + pay.comparable_ids.length + " ads",
      "cash",
      "blue",
      "salaries",
    )}
    ${stat("Hiring outlook", outlook.label, html`<span class="conf">${outlook.confidence} confidence ${icon("info", 14)}</span>`, "pulse", "amber", "outlook")}
  </div>`;
}
function skills(b, c) {
  const reviewed = b.run_notes.skill_rows_reviewed;
  return html`<section class="card chart skills">
    <div class="heading"><h2>Top skills</h2>${action("all-postings", html`Evidence ${icon("arrow", 15)}`, null, "text-btn")}</div>
    <p>Share of ${reviewed} postings reviewed for skills</p>
    <div class="bars">${
      c.skills.length
        ? c.skills.map((row, i) => {
            const share = Math.round((100 * row.count) / reviewed);
            return html`<button class="bar" data-filter="skill-${i}" title="Inspect supporting postings">
        <span>${row.name}</span><progress max="${reviewed}" value="${row.count}"></progress>
        <strong>${share}%</strong><small>${row.count} ${row.count === 1 ? "ad" : "ads"}</small></button>`;
          })
        : html`<p>No verified skills available. See run notes for coverage.</p>`
    }</div>
    </section>`;
}
function salary(b, c) {
  const pay = c.pay,
    amounts = b.sources.map((s) => s.annual_midpoint).filter((x) => x != null);
  const fmt = (n) => money(n, pay.currency, true);
  const low = Math.min(...amounts),
    high = Math.max(...amounts);
  const position = (x) => (high === low ? 150 : 10 + (280 * (x - low)) / (high - low));
  const from = position(pay.p25),
    to = position(pay.p75),
    center = position(pay.median);
  return html`<section class="card chart salary">
    <div class="heading"><h2>Salary range</h2><span class="chip">${pay.currency} / year</span></div>
    <p>${amounts.length} comparable salaries from ${b.sources.length} postings</p>
    ${
      amounts.length
        ? html`<div class="range">
      <div class="quartiles">${[
        ["25th", pay.p25],
        ["Median", pay.median],
        ["75th", pay.p75],
      ].map(([name, v]) => html`<div><small>${name}</small><strong>${fmt(v)}</strong></div>`)}</div>
      <svg viewBox="0 0 300 24" aria-hidden="true">
        <path d="M10 12H290" fill="none" stroke="#e6eaf2" stroke-width="6" stroke-linecap="round"/>
        <line x1="${from}" x2="${to}" y1="12" y2="12" stroke="#5b54e7" stroke-width="8" stroke-linecap="round"/>
        <circle cx="${center}" cy="12" r="6" fill="#fff" stroke="#5349ca" stroke-width="3.5"/>
      </svg>
      <div class="ends"><span>${fmt(low)}</span><span>${fmt(high)}</span></div>
    </div>`
        : html`<p class="unavailable">A salary comparison needs ads with a verifiable currency and pay period.</p>`
    }
    <button data-action="salaries" class="salary-foot">${icon("cash", 17)}
      ${pay.disclosure_pct}% of ads disclosed pay ${icon("right", 15)}</button>
    </section>`;
}

function overview(b, c) {
  const rec = b.recommendations,
    o = b.hiring_outlook;
  return html`${stats(b, c)}
    <div class="charts">${skills(b, c)}${salary(b, c)}</div>
    <section class="card prose summary"><h2>${icon("spark", 21)}Market summary</h2>
      <p>${b.summary}</p><p><strong>${o.label}.</strong> ${o.reason}</p>
      <h3>Hiring recommendations</h3>
      <ul><li>Advertise the role as <strong>${rec.job_title}</strong>.</li>
      <li>${rec.salary_guidance}</li>
      <li>${
        rec.top_skills.length
          ? "Lead with " + rec.top_skills.join(", ") + " where they match the role."
          : "Confirm essential skills with the hiring manager."
      }</li></ul></section>
    <section class="card findings"><h2>Findings and confidence</h2>
      ${b.insights.map(
        (f, i) => html`<button data-filter="fact-${i}">
        <span>${f.finding}</span><span>${f.support} / ${f.denominator || "—"}</span>
        <span class="chip">${f.confidence}</span>${icon("right", 15)}</button>`,
      )}
    </section>`;
}
function filters(b, c) {
  return [
    ["all", "All postings", b.sources.map((s) => s.source_id)],
    ["pay", "Comparable salaries", c.pay.comparable_ids],
    ["named", "Named employers", c.named_ids],
    ["active", "Active employers", b.hiring_outlook.active_ids],
    ...c.skills.map((s, i) => ["skill-" + i, s.name, s.posting_ids]),
    ...b.insights.map((f, i) => ["fact-" + i, f.metric_id, f.posting_ids]),
  ];
}
function evidence(b, c) {
  const options = filters(b, c);
  const ids = new Set(options.find((o) => o[0] === state.filter)[2]);
  const rows = b.sources.filter((s) => ids.has(s.source_id));
  const idx = state.filter.startsWith("fact-") ? Number(state.filter.slice(5)) : null;
  return html`<section class="card evidence"><div class="heading"><h2>Source postings · ${rows.length}</h2>
    <select aria-label="Filter evidence" id="filter">${options.map(
      ([id, label]) => html`<option value="${id}"
      ${id === state.filter ? "selected" : ""}>${label}</option>`,
    )}</select></div>
    ${idx !== null ? html`<p>${b.insights[idx].finding} · ${b.insights[idx].confidence} confidence</p>` : ""}
    <p>${b.mode === "offline_fixture" ? "Synthetic examples for review. " : ""}Open a row to see the supporting details.</p>
    ${
      rows.length
        ? rows.map(
            (s) => html`<details>
      <summary><span><strong>${s.title || b.role}</strong><small>${s.employer || "Employer unavailable"}</small></span>
        <span>${date(s.posted_at)}</span><span>${
          s.annual_midpoint
            ? money(s.annual_midpoint, c.pay.currency)
            : s.pay_disclosed
              ? "Not comparable"
              : "No pay listed"
        }</span>${icon("down", 16)}</summary>
      <div class="detail"><div>Posting ID <code>${s.source_id}</code></div>
      <div>Pay · ${s.pay_quote || (s.pay_exclusion || "Verified annual midpoint").replaceAll("_", " ")}</div>
      <div>Top skill mentions · ${
        (c.quotes[s.source_id] || []).join(", ") ||
        (s.skills_reviewed ? "No matching excerpts" : "Review unavailable")
      }</div>
      ${
        s.url && /^https?:\/\//i.test(s.url)
          ? html`<a href="${s.url}" rel="noopener noreferrer" target="_blank">
          Open posting ${icon("link", 14)}</a>`
          : ""
      }</div>
    </details>`,
          )
        : html`<p>No postings support this selection.</p>`
    }</section>`;
}
function notes(b) {
  const n = b.run_notes;
  return html`<section class="card prose"><h2>Run notes</h2>
    <h3>Hiring request</h3><p>${n.requested}</p>
    ${
      n.questions.length
        ? n.questions.map((q) => html`<p>${q.question} <strong>${q.answer || "No reply"}</strong></p>`)
        : html`<p>The request needed no clarification.</p>`
    }
    <h3>Search plan</h3><p>${{ automatic: "Automatic approval", edit: "Edited and approved", approve: "Approved" }[n.review]}
        · Target of ${n.target} unique ads</p>
    <ol>${n.searches.map(
      (s) => html`<li>${s.title} in ${s.location}, ${s.days} days · ${s.added} new postings
      ${s.failed ? " · Source error" : ""}</li>`,
    )}</ol>
    <h3>Coverage</h3><p>${n.postings_analysed} ads analysed · ${n.skill_rows_reviewed} reviewed for skills</p>
    <p>${
      {
        template: "Synthetic example with a fixed summary.",
        fallback: "Verified fallback summary.",
        gemini: "Gemini chose the highlights from verified findings.",
      }[n.summary_source]
    }</p>
    ${n.warnings.length ? html`<h3>Warnings</h3><ul>${n.warnings.map((w) => html`<li>${w}</li>`)}</ul>` : ""}
    ${n.partial ? action("review-again", "Review a new search", "clock", "secondary") : ""}
    <h3>Assumptions</h3><ul>${n.assumptions.map((x) => html`<li>${x}</li>`)}</ul>
    <p>${b.hiring_outlook.reason}</p></section>`;
}
function dashboard(run) {
  const b = run.brief,
    c = run.charts;
  const tabs = [
    ["overview", "Overview"],
    ["evidence", "Evidence"],
    ["notes", "Run notes"],
  ];
  return html`${hero(b)}
    <div class="tabs">${tabs.map(
      ([tab, label]) => html`<button data-tab="${tab}" aria-pressed="${tab === state.tab}">
      ${label}${tab === "evidence" ? html`<small>${b.sources.length}</small>` : ""}</button>`,
    )}</div>
    <div class="panels">
      ${
        b.run_notes.partial
          ? html`<button class="notice" data-tab="notes">${icon("info")}
        Partial brief · Review coverage and warnings in run notes ${icon("arrow")}</button>`
          : ""
      }
      ${{ overview, evidence, notes }[state.tab](b, c)}
      <footer>${
        b.mode === "offline_fixture"
          ? "Synthetic sample · For demonstration only"
          : html`<a href="https://www.adzuna.co.uk/" target="_blank" rel="noopener noreferrer">The Adzuna API</a>`
      } ${action("method", "How we calculate these figures", null, "text-btn")}</footer>
    </div>`;
}

function requestForm() {
  return html`<div class="dialog-title"><h2 id="dialog-title">New market brief</h2>
    ${action("close", html`<span class="sr">Close</span>`, "close", "square")}</div>
    <form id="start">
      <label>Data source<select name="mode" id="mode">
        <option value="">Demo · Synthetic postings</option>
        <option value="live">Live · Adzuna and Gemini</option>
      </select></label>
      <div id="live-options" hidden><label>Country<select name="country">
        <option value="in">India</option><option value="us">United States</option>
        <option value="gb">United Kingdom</option></select></label>
        <div class="fields">
          <label>Seniority<select name="seniority">
            <option value="">Any level</option><option>Junior</option><option>Senior</option>
            <option>Lead</option><option>Principal</option>
          </select></label>
          <label>Work mode<select name="work_mode">
            <option value="">Any mode</option><option>Remote</option>
            <option>Hybrid</option><option>On-site</option>
          </select></label>
        </div>
        <label>Compare pay in<select name="currency">
          <option value="">Local currency</option><option>GBP</option><option>INR</option><option>USD</option>
        </select></label>
        <p class="hint">${
          state.live
            ? "Seniority and work mode must appear in the job title. Pay stays in its original currency. Live searches use provider quota."
            : "Live search needs server credentials. Configure GEMINI_API_KEY, ADZUNA_APP_ID and ADZUNA_APP_KEY in your local .env, then reopen this workspace."
        }</p>
      </div>
      <label>Hiring request<input name="request" maxlength="320" placeholder="Role, city or region" required autofocus></label>
      <div id="examples"><p class="hint">The demo covers two roles in Austin, Texas. Try an example or enter a request to clarify.</p>
        <div class="choices"><button type="button" data-fill="Data Analyst, Austin, Texas">Data Analyst, Austin</button>
          <button type="button" data-fill="Data Engineer, Austin, Texas">Data Engineer, Austin</button>
          <button type="button" data-fill="Engineer, Texas">Engineer, Texas</button></div></div>
      <label class="check"><input name="review" type="checkbox" checked>Review search plan before fetching</label>
      <div class="form-error" role="alert"></div>
      <button class="primary" type="submit">Continue ${icon("arrow")}</button></form>`;
}
function decision(t) {
  const clarify = t.status === "clarification_required",
    plan = t.status === "review_required";
  const first = t.plan?.queries[0];
  return html`<section class="card decision prose">${eyebrow(t.country ? "Live search · " + t.country.toUpperCase() : "Demo · Synthetic postings")}
    <h1>${clarify ? "Clarify your request" : plan ? "Review search plan" : status(t.status)}</h1>
    <p class="request">${t.raw_request}</p>
    ${
      clarify
        ? html`<form id="answers">
      <p>Round ${t.answers.length + 1} of 2 · Your place is saved.</p>
      ${t.questions.map(
        (q) => html`<label>${q.prompt}
        <input name="${q.field}" required maxlength="200" placeholder="${q.field === "role" ? "Data Engineer" : "Austin, Texas"}"></label>`,
      )}
      <div class="form-error" role="alert"></div>
      <button type="submit" class="primary">Continue ${icon("arrow")}</button></form>`
        : plan
          ? html`<form id="plan">
        <h3>${t.request.role} · ${t.request.location}</h3>
        ${t.request.currency ? html`<p>Compare ${t.request.currency} only, without currency conversion.</p>` : ""}
        <p>No searches yet. You can edit the plan before approval.</p>
        <div class="fields"><label>Target postings<input type="number" required min="1" name="target" value="${t.plan.target}"></label>
          <label>Lookback in days<input type="number" required min="1" max="60" name="days" value="${first.days}"></label></div>
        <div id="queries">${queries(t, first.days)}</div>
        <p class="hint">The target controls when to stop. We keep every eligible posting on the last page.
          ${t.country ? "Approval can use provider quota." : "This sample has up to ten listings."}</p>
        <div class="form-error" role="alert"></div>
        <div class="buttons">${action("cancel", "Cancel search", null, "secondary")}
          <button class="primary" type="submit">Approve and run ${icon("arrow")}</button></div>
      </form>`
          : html`${t.notes.map((note) => html`<p>${note}</p>`)}
        ${!t.country && t.status === "no_results" ? html`<p>The demo covers Data Analyst and Data Engineer in Austin, Texas. Choose live data for another market.</p>` : ""}
        <p>${t.search_count} searches · ${t.unique_records} unique postings</p>
        ${["source_failed", "no_results"].includes(t.status)
          ? action("review-again", "Review a new search", "clock", "primary")
          : action("new", "Start another brief", "plus", "primary")}`
    }
      ${t.interrupt_id ? action("history", "Pause and leave", null, "text-btn leave") : ""}
    </section>`;
}
function queries(t, days) {
  const fixed = days !== t.plan.queries[0].days;
  const names = new Set();
  const list = t.plan.queries.filter((q) => {
    if (fixed && names.has(q.title)) return false;
    names.add(q.title);
    return true;
  });
  return list.map(
    (q, i) => html`<div><span>${i === 0 ? "First search" : "If needed"}</span>
      ${q.title} · ${q.location} · ${fixed ? days : q.days} days</div>`,
  );
}
function otherPage() {
  if (state.page === "history")
    return html`<div class="page">
    <h1>Run history</h1><p>Reopen a report or continue from a saved decision in this browser.</p>
    <div class="card history">${
      state.history.length
        ? state.history.map((item) => runLink(item, false))
        : html`<div class="empty">${icon("clock", 32)}<h2>No saved runs yet</h2>
        <p>Create a brief to start your history.</p>${action("new", "New brief", "plus", "primary")}</div>`
    }</div></div>`;
  return html`<div class="page"><h1>Methodology</h1>
    <p>How Talent Market Scout turns job postings into a brief.</p>
    <section class="card prose"><h2>What the numbers mean</h2>
      <h3>Sample and recency</h3><p>We count unique postings in the retrieved sample. Up to three approved queries can contribute.
      Recent activity uses the seven days ending at retrieval. Only valid dates qualify.</p>
      <h3>Salary range</h3><p>We compare annual amounts in one currency and use the midpoint of each closed range.
      Predictions and unclear units are excluded. The highlighted middle half spans the 25th and 75th percentiles.
      A recommended band needs at least five comparable salaries.</p>
      <h3>Top skills</h3><p>Each verified skill counts once per ad. Percentages use the postings reviewed for skills.
      An excerpt may omit relevant skills. A mention does not establish a requirement.</p>
      <h3>Hiring outlook</h3><p>We count employers with recent ads. Fewer than 5 means Favourable, 5–14 means Competitive,
      and 15 or more means Hard to fill. This proxy measures competing demand. It cannot predict time to hire.</p>
      <p>At least 30 ads covering 80% of the sample need a date and employer. Otherwise, Competitive is a low-confidence planning assumption.</p>
      <h3>Confidence</h3><p>Low means fewer than 10 supporting ads, Medium means 10–29 and High means 30 or more.
      Partial retrieval or less than half the sample usable for a measure lowers its rating one level.</p></section></div>`;
}

function render() {
  const page =
    state.page === "report" ? (state.run.brief ? dashboard(state.run) : decision(state.run)) : otherPage();
  $("#app").innerHTML = html`${sidebar()}<div class="workspace">${header()}
    <main id="content" tabindex="-1">${page}</main></div>`.value;
  document.body.classList.remove("drawer");
  $("#toast").hidden = true;
  document.title =
    (state.page === "report"
      ? state.run.brief?.role || "Hiring request"
      : state.page === "history"
        ? "Run history"
        : "Methodology") + " · Talent Market Scout";
}
function dialog(markup) {
  $("#dialog").innerHTML = markup.value;
  $("#dialog").showModal();
}
function info(title, content) {
  dialog(html`<div class="dialog-title"><h2 id="dialog-title">${title}</h2>
    ${action("close", html`<span class="sr">Close</span>`, "close", "square")}</div>
    <div class="prose">${content}</div>`);
}
function errorMessage(error) {
  const message = error.message || "Try reopening this workspace.";
  const inline = $("#dialog[open] .form-error") || $("#content .form-error");
  if (inline) inline.textContent = message;
  else {
    $("#toast").hidden = false;
    $("#toast").textContent = message;
  }
}
async function api(path, body) {
  const response = await fetch(
    "/api/" + path,
    body
      ? {
          method: "POST",
          headers: { "Content-Type": "application/json", "X-Scout": "1" },
          body: JSON.stringify(body),
        }
      : {},
  );
  if (!response.ok) {
    const problem = await response.json().catch(() => ({}));
    throw new Error(problem.detail || "Cannot load this run. Check your local server.");
  }
  return response.json();
}
async function waitFor(label, task) {
  if (state.busy) return;
  state.busy = true;
  $("#app").inert = true;
  $("#pending").hidden = false;
  $("#pending").textContent = label;
  const form = $("#dialog[open] form");
  if (form) {
    form.inert = true;
    form.querySelector(".primary").textContent = label;
  }
  try {
    await task();
  } catch (e) {
    errorMessage(e);
  } finally {
    state.busy = false;
    $("#app").inert = false;
    $("#pending").hidden = true;
    if (form) {
      form.inert = false;
      form.querySelector(".primary").textContent = "Continue";
    }
  }
}
function showRun(t) {
  state.run = t;
  state.history = t.history ?? state.history;
  state.page = "report";
  state.tab = "overview";
  state.filter = "all";
  remember();
  $("#dialog").close();
  render();
  window.scrollTo(0, 0);
}
function remember() {
  // No listing, input, answer or credential is retained in browser storage.
  sessionStorage.setItem("last-run", state.run.thread_id);
}
async function openRun(id) {
  if (id === "example") return showRun(state.sample);
  await waitFor("Opening saved run…", async () => showRun(await api("runs/" + id)));
}
function resume(reply) {
  return waitFor(
    reply.action === "cancel"
      ? "Cancelling search…"
      : state.run.status === "review_required" || state.run.country
        ? "Running workflow…"
        : "Checking scope…",
    async () =>
      showRun(
        await api("runs/" + state.run.thread_id + "/resume", {
          interrupt_id: state.run.interrupt_id,
          reply,
        }),
      ),
  );
}
function tab(name, filter = "all") {
  const old = $(".tabs").getBoundingClientRect().top;
  state.tab = name;
  state.filter = filter;
  render();
  if (old < 0) $(".tabs").scrollIntoView();
  $('[data-tab="' + name + '"]').focus({ preventScroll: true });
}
function closeExport() {
  if (!$("#formats")) return;
  $("#formats").hidden = true;
  $('[data-action="export"]').setAttribute("aria-expanded", "false");
}
document.addEventListener("click", async (event) => {
  if (state.busy) return;
  const node = event.target.closest("button,[data-action],a");
  if (!node?.matches('[data-action="export"]')) closeExport();
  if (!node) return;
  const d = node.dataset;
  if (d.tab) return tab(d.tab);
  if (d.filter) return tab("evidence", d.filter);
  if (d.run) return openRun(d.run);
  if (d.fill) {
    $("#start [name=request]").value = d.fill;
    $("#start [name=request]").focus();
    return;
  }
  switch (d.action) {
    case "menu":
      document.body.classList.toggle(matchMedia("(max-width: 900px)").matches ? "drawer" : "collapsed");
      break;
    case "report":
    case "history":
    case "method":
      state.page = d.action;
      render();
      window.scrollTo(0, 0);
      break;
    case "review-again": {
      const t = state.run;
      dialog(requestForm());
      $("#mode").value = t.country ? "live" : "";
      $("#mode").dispatchEvent(new Event("change", { bubbles: true }));
      if (t.country) {
        $("#start [name=country]").value = t.country;
        for (const name of ["seniority", "work_mode", "currency"])
          $("#start").elements.namedItem(name).value = t.request[name] || "";
      }
      $("#start [name=request]").value = t.request.role + ", " + t.request.location;
      $("#start [name=review]").checked = true;
      $("#start [name=review]").disabled = true;
      $("#dialog-title").textContent = "Review a new search";
      break;
    }
    case "new":
      document.body.classList.remove("drawer");
      dialog(requestForm());
      break;
    case "close":
      $("#dialog").close();
      break;
    case "cancel":
      await resume({ action: "cancel" });
      break;
    case "export":
      $("#formats").hidden = !$("#formats").hidden;
      node.setAttribute("aria-expanded", String(!$("#formats").hidden));
      break;
    case "all-postings":
      tab("evidence");
      break;
    case "employers":
      tab("evidence", "named");
      break;
    case "salaries":
      tab("evidence", "pay");
      break;
    case "outlook": {
      const o = state.run.brief.hiring_outlook;
      info(
        "Hiring outlook",
        html`<h3>${o.label} · ${o.confidence} confidence</h3>
        <p>${o.reason}</p><p>${o.eligible_ids.length ? o.active_employers + " employers posted in the last seven days." : "Activity unavailable."}
        Employer activity is a proxy for competition. Candidate availability is unknown.</p>
        ${action("active", "View supporting ads", "arrow", "text-btn")}`,
      );
      break;
    }
    case "active":
      $("#dialog").close();
      tab("evidence", "active");
      break;
    case "settings":
      document.body.classList.remove("drawer");
      info(
        "Local workspace",
        html`<p>Demo data uses synthetic listings from Austin, Texas.
        Live runs retrieve Adzuna postings and send job excerpts to Gemini for skill extraction.</p>
        <h3>${state.live ? "Live settings detected" : "Demo available"}</h3>
        <p>${
          state.live
            ? "Choose Live in a new brief to use the configured providers."
            : "To enable live search, set GEMINI_API_KEY, ADZUNA_APP_ID and ADZUNA_APP_KEY in your local .env file. Reload this page after saving."
        }</p>
        <p>Keep your local checkpoint database and live exports private. This browser uses a local cookie to reopen saved runs.</p>`,
      );
      break;
  }
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    closeExport();
    document.body.classList.remove("drawer");
  }
});
document.addEventListener("change", (e) => {
  if (e.target.id === "filter") {
    state.filter = e.target.value;
    render();
    $("#filter").focus({ preventScroll: true });
  }
  if (e.target.id === "mode") {
    const live = Boolean(e.target.value);
    $("#live-options").hidden = !live;
    $("#examples").hidden = live;
    $("#start .primary").disabled = live && !state.live;
    $("#start [name=request]").placeholder = live ? "Data Analyst, Bangalore" : "Role, city or region";
  }
});
document.addEventListener("input", (e) => {
  if (e.target.name === "days" && e.target.validity.valid)
    $("#queries").innerHTML = encode(queries(state.run, Number(e.target.value)));
});
document.addEventListener("submit", async (e) => {
  e.preventDefault();
  const f = e.target,
    values = Object.fromEntries(new FormData(f));
  const error = f.querySelector(".form-error");
  error.textContent = "";
  const optional = ["mode", "seniority", "work_mode", "currency"];
  if (Object.entries(values).some(([k, v]) => !optional.includes(k) && !v.trim())) {
    error.textContent = "Enter a value for each required field.";
    return;
  }
  if (f.id === "start") {
    const payload = {
      request: values.request,
      review: f.elements.review.checked,
      country: values.mode ? values.country : null,
      seniority: (values.mode && values.seniority) || null,
      work_mode: (values.mode && values.work_mode) || null,
      currency: (values.mode && values.currency) || null,
    };
    return waitFor(payload.review ? "Preparing plan…" : "Running workflow…", async () =>
      showRun(await api("runs", payload)),
    );
  }
  if (f.id === "answers") return resume(values);
  if (f.id === "plan") {
    const changes = {};
    if (+values.target !== state.run.plan.target) changes.target = +values.target;
    if (+values.days !== state.run.plan.queries[0].days) changes.days = +values.days;
    return resume({ action: Object.keys(changes).length ? "edit" : "approve", ...changes });
  }
});
async function init() {
  const w = await api("workspace");
  state.live = w.live;
  state.history = w.history;
  state.sample = w.sample;
  const id = sessionStorage.getItem("last-run");
  state.run = state.sample;
  render();
  if (w.history.some((item) => item.thread_id === id)) await openRun(id);
}
init().catch(errorMessage);
