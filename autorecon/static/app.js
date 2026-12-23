const $ = (selector) => document.querySelector(selector);

const STEP_NAMES = {
  subdomains: "Subdomains", live: "Live hosts", takeover: "Takeover", ports: "Open ports",
  technologies: "Technologies", wayback: "Archived URLs", screenshots: "Screenshots",
};
const STEP_NOTES = { waiting: "", running: "Working on it", done: "Done", skipped: "Skipped" };
const MARKS = { waiting: "·", running: "", done: "✓", skipped: "–", stopped: "!" };
const STATES = { waiting: "Starting", running: "Running", done: "Finished", stopped: "Stopped early" };

let timer;

/** Build an element. Text always goes in as text, never as HTML: it comes from scanned sites. */
function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(path, options) {
  const response = await fetch(path, options);
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || "The dashboard returned an error.");
  return body;
}

const when = (seconds) => seconds
  ? new Date(seconds * 1000).toLocaleString("en-GB", { dateStyle: "medium", timeStyle: "short" }) : "";
const selected = () => decodeURIComponent(location.hash.slice(1));

function renderSteps(scan) {
  $("#steps").replaceChildren(...scan.steps.map(({ name, state, note }) => {
    const shown = state === "running" && scan.state !== "running" ? "stopped" : state;
    return el("li", { className: shown },
      el("span", { className: "mark", ariaHidden: "true" }, MARKS[shown]),
      el("span", {}, STEP_NAMES[name]),
      el("span", { className: "note" },
        note || (shown === "stopped" ? "Did not finish" : STEP_NOTES[shown])));
  }));
}

function chips(items, fallback) {
  if (!items.length) return el("span", { className: "none" }, fallback);
  return el("ul", { className: "chips" }, ...items.map((text) => el("li", {}, text)));
}

function renderResults(scan) {
  const { results } = scan;
  const state = Object.fromEntries(scan.steps.map((step) => [step.name, step.state]));
  const finished = (step) => state[step] === "done";
  $("#results").hidden = !results || !["done", "skipped"].includes(state.live);
  if ($("#results").hidden) return;

  const portCount = results.live.reduce((sum, host) => sum + host.ports.length, 0);
  const numbers = [
    ["Subdomains", results.subdomains.length],
    [finished("live") ? "Live hosts" : "Unverified hosts", results.live.length],
    ["Open ports", finished("ports") ? portCount : "–"],
    ["Archived URLs", finished("wayback") ? results.archived_urls : "–"],
  ];
  $("#numbers").replaceChildren(...numbers.map(([label, value]) =>
    el("div", {}, el("dt", {}, label), el("dd", {}, value.toLocaleString("en")))));

  $("#takeovers").hidden = !results.takeovers.length;
  $("#takeovers ul").replaceChildren(...results.takeovers.map((line) => el("li", {}, line)));

  $("#hosts-title").textContent = finished("live") ? "Live hosts" : "Hosts (not verified as live)";
  $("#hosts").hidden = !results.live.length;
  $("#hosts tbody").replaceChildren(...results.live.map(({ host, ports, technologies }) =>
    el("tr", {},
      el("td", {}, host),
      el("td", {}, chips(ports.map((p) => `${p.port} ${p.service}`.trim()),
        finished("ports") ? "No open ports found" : "Ports not scanned")),
      el("td", {}, chips(technologies,
        finished("technologies") ? "Nothing detected" : "Technologies not scanned")))));

  const live = new Set(results.live.map(({ host }) => host));
  const others = results.subdomains.filter((host) => !live.has(host));
  $("#others").hidden = !others.length;
  $("#others summary").textContent = `${others.length} that did not answer`;
  $("#others ul").replaceChildren(...others.map((host) => el("li", {}, host)));

  $("#screenshots").hidden = !results.screenshots;
  $("#screenshots").href = `/files/${encodeURIComponent(scan.domain)}/screenshots/report.html`;
}

async function refresh() {
  clearTimeout(timer);
  let scans;
  try {
    scans = await api("/api/scans");
  } catch {
    $("#error").textContent = "Cannot reach the dashboard. Is it still running?";
    timer = setTimeout(refresh, 5000);
    return;
  }
  const domain = selected() || scans[0]?.domain;
  $("nav").hidden = !scans.length;
  $("#empty").hidden = scans.length > 0 || Boolean(domain);
  $("#scans").replaceChildren(...scans.map((scan) => {
    const link = el("a", { href: `#${scan.domain}` }, el("strong", {}, scan.domain),
      el("span", {}, scan.state === "done" ? when(scan.started) : STATES[scan.state]));
    if (scan.domain === domain) link.setAttribute("aria-current", "page");
    return el("li", {}, link);
  }));

  $("#scan").hidden = !domain;
  if (domain) {
    try {
      const scan = await api(`/api/scans/${encodeURIComponent(domain)}`);
      $("#scan-title").textContent = scan.domain;
      $("#scan-state").textContent = [STATES[scan.state], when(scan.started)].filter(Boolean).join(", ");
      renderSteps(scan);
      renderResults(scan);
    } catch {
      $("#scan").hidden = true;
    }
  }
  if (scans.some((scan) => scan.state === "running" || scan.state === "waiting")) {
    timer = setTimeout(refresh, 2000);
  }
}

$("#start").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = $("#start button");
  $("#error").textContent = "";
  button.disabled = true;
  try {
    const { domain } = await api("/api/scans", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ domain: $("#domain").value, authorised: $("#authorised").checked }),
    });
    $("#start").reset();
    location.hash = domain;
    await refresh();
  } catch (error) {
    $("#error").textContent = error.message;
    $("#domain").focus();
  } finally {
    button.disabled = false;
  }
});

addEventListener("hashchange", refresh);
refresh();
