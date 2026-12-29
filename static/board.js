const $ = (id) => document.getElementById(id);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const fmt = (t) =>
  new Date(t).toLocaleString("en-GB", {
    day: "2-digit",
    month: "short",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
    timeZone: "Asia/Kolkata",
  }) + " IST";
const title = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const icon = (d) =>
  '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="' + d + '"/></svg>';
const shield = icon("M12 2 4 5v6q0 7 8 11 8-4 8-11V5z M8 12l3 3 5-6");
const play = icon("M7 4l13 8-13 8z");
const box = (id, label) =>
  /^\d+$/.test(id)
    ? '<a target="_blank" rel="noopener noreferrer" href="https://app.box.com/folder/' +
      id +
      '">' +
      esc(label) +
      " ↗</a>"
    : "";
const media = (c, r, file) =>
  "/evidence/" + encodeURIComponent(c.id) + "/" + r.n + "/" + file;
let state = { cases: [] },
  selected = null,
  current = null,
  rendered = "",
  timer;
const nameOf = (c) =>
  c.source === "nightly"
    ? "Night patrol"
    : "Case #" + c.id.slice(-4).toUpperCase();
function portrait(c, i) {
  const status = c.status === "unproven" ? "No finding" : c.status;
  return (
    '<article class="card"><i class="pin"></i><div class="photo"><svg aria-hidden="true"><use href="/static/portraits.svg#p' +
    (i % 4) +
    '"/></svg><small>' +
    esc(c.id) +
    "</small></div>" +
    "<h3>" +
    esc(c.slug.split("-").map(title).join(" ")) +
    '</h3><div class="version">' +
    esc(c.old) +
    "<b>→</b>" +
    esc(c.new) +
    "</div>" +
    '<span class="stamp ' +
    esc(c.status) +
    '">' +
    esc(status) +
    "</span>" +
    (c.migration === false
      ? ""
      : '<p class="fail">' +
        (c.migration ? "Database migrated" : "Migration unknown") +
        " · Review before reverting</p>") +
    (c.prior ? "<p>Named in a past case</p>" : "") +
    "</article>"
  );
}
function row(r) {
  const usable = ["pass", "fail"].includes(r.outcome);
  return (
    '<button class="trial" data-run="' +
    r.n +
    '" ' +
    (usable ? "" : "disabled") +
    '><span class="id">' +
    String(r.n).padStart(2, "0") +
    "</span>" +
    esc(r.config) +
    " · " +
    r.attempt +
    '<small class="' +
    esc(r.outcome) +
    '">' +
    esc(r.outcome) +
    '</small><span class="time">' +
    (r.seconds ? Math.round(r.seconds) + "s" : "") +
    "</span>" +
    icon("M9 5l7 7-7 7") +
    "</button>"
  );
}
function evidence(c) {
  const ready = c.runs.filter(
    (r) => r.outcome === "pass" || r.outcome === "fail",
  );
  const fail = ready.find((r) => r.outcome === "fail" && r.config === "Latest");
  const fix = ready.find(
    (r) => r.outcome === "pass" && r.config.startsWith("Revert"),
  );
  const r =
    fail || ready.findLast((r) => r.config === "Latest") || ready.at(-1);
  return (
    '<aside><div class="reel"><div class="row"><h2>Video evidence</h2><small>' +
    String(ready.length).padStart(2, "0") +
    " clips</small></div>" +
    (r
      ? '<button class="poster" data-run="' +
        r.n +
        '" aria-label="Play checkout recording"><img src="' +
        media(c, r, "checkout.png") +
        '" alt="Checkout capture"><span class="play">' +
        play +
        "</span></button>" +
        '<button data-run="' +
        r.n +
        '" class="watch">' +
        (fail ? "Watch failure" : "Watch checkout") +
        '<span>↗</span></button><span class="meta">' +
        esc(r.config) +
        " · Attempt " +
        r.attempt +
        " · " +
        esc(r.outcome) +
        "</span>" +
        (fix
          ? '<button class="watch" data-run="' +
            fix.n +
            '">Watch fix in lab <span>↗</span></button>'
          : "")
      : '<p class="placeholder">Recordings appear after each checkout.</p>') +
    '</div><div class="trials"><div class="row"><h2>Experiment log</h2><small>' +
    c.runs.length +
    " / 12</small></div>" +
    c.runs.map(row).join("") +
    box(c.box, c.archived ? "View evidence in Box" : "Filing in Box") +
    "</div></aside>"
  );
}
function report(c) {
  const closed = Boolean(c.verdict);
  const heading = closed
    ? {
        solved: "Cause isolated",
        healthy: "Checkout passed",
        "could not reproduce": "Could not reproduce",
        inconclusive: "Inconclusive",
      }[c.verdict] || "Review results"
    : "Investigating…";
  const snapshot = c.backups || [];
  const caption =
    c.source === "nightly"
      ? "Scheduled checkout test"
      : "“" + esc(c.complaint) + "”";
  const intro =
    '<article class="sheet"><div class="casehead"><span class="num">' +
    nameOf(c) +
    '</span><span class="meta">' +
    fmt(c.started) +
    "</span></div>" +
    '<div class="watermark"><img src="/static/seal.svg" alt=""></div><div class="copy"><div class="quote">' +
    caption +
    "</div><h1>" +
    heading +
    "</h1><p>" +
    esc(c.detail || c.stage) +
    "</p></div>" +
    '<div class="footrow"><span class="seal">' +
    shield +
    ' Live store untouched</span><span class="meta">' +
    esc(
      c.stage === "Complete"
        ? c.kind +
            " test · " +
            c.runs.filter((r) => r.outcome === "pass").length +
            " of " +
            c.runs.length +
            " passed"
        : c.stage,
    ) +
    "</span></div></article>";
  const suspects = c.cards.length
    ? '<div class="section"><h2>Suspect lineup</h2><small>' +
      c.cards.length +
      ' plugin updates</small></div><div class="lineup">' +
      c.cards.map(portrait).join("") +
      "</div>"
    : "";
  const notes =
    '<div class="notes"><div class="row"><h2>Case notes</h2><small>' +
    esc(c.model || "Checking…") +
    "</small></div><p>" +
    esc(
      (c.events || []).filter((s) => !s.includes("drafted")).join(" ") ||
        "Scheduled check on the latest store backup.",
    ) +
    "</p>" +
    '<div class="links">' +
    box(snapshot[0], "Control backup") +
    box(snapshot[1], "Latest backup") +
    "</div>" +
    "<details><summary>How the test works</summary><p>Each attempt starts with a fresh lab restore. The browser adds a $12 notebook, applies SAVE10, checks for $10.80 and submits a cash-on-delivery order. Coupon cases also check the receipt for a $1.20 discount.</p><p>If the control passes and the latest checkout fails twice, each update is reversed separately on the latest database. A pair is implicated only when either single reversal restores checkout.</p>" +
    (c.note ? "<p><b>Model draft</b> · " + esc(c.note) + "</p>" : "") +
    "</details></div>";
  return (
    '<div class="grid"><section>' +
    intro +
    suspects +
    notes +
    "</section>" +
    evidence(c) +
    "</div>"
  );
}
function render() {
  const list = [...state.cases, state.patrol].filter(Boolean);
  current = list.find((c) => c.id === selected) || list[0];
  $("open").disabled = state.busy || state.readonly;
  $("open").title = state.readonly
    ? "Read-only evidence copy"
    : state.busy
      ? "A checkout is in progress"
      : "Open a new case";
  const p = state.patrol;
  $("patrol").disabled = !p;
  $("patrol").innerHTML = p
    ? '<i class="dot ' +
      (p.verdict === "healthy" ? "" : "amber") +
      '"></i> Night patrol · ' +
      esc(p.verdict || "running")
    : "No patrol yet";
  const key = JSON.stringify(current);
  if (rendered !== key) {
    rendered = key;
    $("board").innerHTML = current
      ? report(current)
      : '<article class="sheet"><small>No cases yet</small><h1>Check your checkout.</h1><p>Open a new case to replay the latest Box backup in the lab.</p><br></article>';
  }
}
async function refresh() {
  clearTimeout(timer);
  try {
    const response = await fetch("/api/board");
    if (!response.ok) throw Error("Connection failed");
    state = await response.json();
    render();
  } catch {
    $("patrol").textContent = "Reconnecting…";
    if (!current)
      $("board").textContent = "Waiting for a private connection to the agent…";
  }
  if (!document.hidden && (state.busy || !current))
    timer = setTimeout(refresh, state.busy ? 3000 : 30000);
}
function moveTo(id) {
  selected = id;
  render();
  window.scrollTo({ top: 0, behavior: "smooth" });
}
$("patrol").onclick = () => moveTo(state.patrol.id);
$("history").onclick = () => {
  $("files").innerHTML =
    state.cases
      .map(
        (c) =>
          '<button class="file" data-id="' +
          esc(c.id) +
          '"><span><small>' +
          nameOf(c) +
          " · " +
          fmt(c.started) +
          "</small>" +
          esc(c.complaint) +
          "<br>" +
          esc(title(c.verdict || "running")) +
          "</span>→</button>",
      )
      .join("") || "<p>No complaints filed yet.</p>";
  $("drawer").showModal();
};
$("files").onclick = (e) => {
  const b = e.target.closest("[data-id]");
  if (b) {
    $("drawer").close();
    moveTo(b.dataset.id);
  }
};
$("open").onclick = () => {
  $("problem").textContent = "";
  $("new").showModal();
  $("message").focus();
};
document.querySelectorAll("dialog").forEach((d) => {
  d.querySelector(".x").onclick = () => d.close();
  d.onclick = (e) => {
    if (e.target === d && e.clientX < d.getBoundingClientRect().left) d.close();
  };
});
$("player").onclose = () => {
  $("screen").replaceChildren();
};
$("board").onclick = (e) => {
  const b = e.target.closest("[data-run]");
  if (!b) return;
  const r = current.runs.find((x) => x.n === Number(b.dataset.run));
  $("screen").innerHTML =
    "<small>Experiment " +
    String(r.n).padStart(2, "0") +
    " · " +
    esc(r.outcome) +
    "</small><h2>" +
    esc(r.config) +
    " · Attempt " +
    r.attempt +
    "</h2>" +
    '<video autoplay muted controls playsinline poster="' +
    media(current, r, "checkout.png") +
    '" src="' +
    media(current, r, "checkout.webm") +
    '"></video>' +
    "<p>Golden checkpoint v1 restored in " +
    r.restore_s +
    "s · " +
    r.seconds +
    "s total · " +
    esc(r.total || "Total unavailable") +
    "</p>" +
    '<div class="tags">' +
    r.steps.map((s) => '<span class="tag">✓ ' + esc(s) + "</span>").join("") +
    (r.outcome === "fail"
      ? '<span class="tag fail">Failed at ' + esc(r.step) + "</span>"
      : "") +
    "</div>" +
    '<div class="links"><a href="' +
    media(current, r, "checkout.png") +
    '" target="_blank" rel="noopener">Screenshot ↗</a><a download href="' +
    media(current, r, "php.log") +
    '">PHP log ↓</a></div>';
  $("player").showModal();
};
$("complaint").onsubmit = async (e) => {
  e.preventDefault();
  $("submit").disabled = true;
  try {
    const r = await fetch("/api/cases", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Whodunit": "board" },
      body: JSON.stringify({ complaint: $("message").value.trim() }),
    });
    const d = await r.json();
    if (!r.ok)
      throw Error(
        typeof d.detail === "string" ? d.detail : "Please check the complaint.",
      );
    selected = d.id;
    $("new").close();
    $("message").value = "";
    await refresh();
  } catch (error) {
    $("problem").textContent = error.message;
  } finally {
    $("submit").disabled = false;
  }
};
refresh();

document.addEventListener("visibilitychange", () => {
  if (!document.hidden) refresh();
  else clearTimeout(timer);
});
