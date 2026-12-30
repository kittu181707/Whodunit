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
  selected =
    typeof location !== "undefined" &&
    /^#\d{8}T\d{6}Z-[0-9a-f]{4}$/.test(location.hash)
      ? location.hash.slice(1)
      : null,
  current = null,
  rendered = "",
  timer;
const nameOf = (c) =>
  c.source === "nightly"
    ? "Night patrol"
    : "Case #" + c.id.slice(-4).toUpperCase();
function portrait(c, i, closed) {
  const status =
    c.status === "unproven" || (closed && c.status === "pending")
      ? "No finding"
      : c.status === "guilty"
        ? "Lab fix verified"
        : c.status;
  return (
    '<article class="card"><i class="pin"></i><div class="photo"><svg aria-hidden="true"><use href="/static/portraits.svg#p' +
    (i % 4) +
    '"/></svg><small>' +
    esc(c.id) +
    "</small></div>" +
    "<h3>" +
    esc(c.slug.split("-").map(title).join(" ")) +
    '</h3><div class="version">' +
    (c.change === "added" ? "Added · " : esc(c.old) + "<b>→</b>") +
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
    (r) => r.outcome === "pass" && /^(Revert|Remove) /.test(r.config),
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
    " / " +
    (c.budget || 12) +
    "</small></div>" +
    c.runs.map(row).join("") +
    box(c.box, c.archived ? "View evidence in Box" : "Filing in Box") +
    "</div></aside>"
  );
}
function cartSummary(c) {
  if (!c.baseline) return "";
  const { selection, totals } = c.baseline;
  const rows = [
    ["Product", selection.name],
    ["Coupon", selection.coupon || "None applicable · checkout only"],
    [selection.coupon ? "Before coupon" : "Cart total", totals.before],
    ...(selection.coupon ? [["Receipt discount", totals.discount]] : []),
    ["Order total", totals.receipt],
  ];
  return (
    '<dl class="cart-summary">' +
    rows
      .map(
        ([label, value]) =>
          "<div><dt>" + label + "</dt><dd>" + esc(value) + "</dd></div>",
      )
      .join("") +
    "</dl>"
  );
}
function backupTime(name) {
  const stamp = /^(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z/.exec(name);
  if (!stamp) return "";
  const [, y, m, d, hh, mm, ss] = stamp;
  return fmt(y + "-" + m + "-" + d + "T" + hh + ":" + mm + ":" + ss + "Z");
}
function report(c) {
  const closed = Boolean(c.verdict);
  const heading = closed
    ? {
        solved:
          c.interaction_verified === false
            ? "Two lab fixes found"
            : "Cause isolated",
        healthy: "Checkout passed",
        "could not reproduce": "Could not reproduce",
        inconclusive: "Inconclusive",
        unsupported: "Outside scope",
      }[c.verdict] || "Review results"
    : "Investigating…";
  const snapshot = c.backups || [];
  const caption = c.scenario_origin
    ? "Scenario · " + esc(c.scenario_origin) + " · Isolated catalog replay"
    : c.source === "backup"
      ? "On-demand backup and checkout"
      : c.source === "nightly"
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
    ' Lab-only checkouts</span><span class="meta">' +
    esc(
      c.stage === "Complete"
        ? !c.runs.length || c.runs.some((r) => r.outcome === "unavailable")
          ? "No checkout attempted"
          : c.kind +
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
      (c.cards.length === 1 ? " plugin change" : " plugin changes") +
      '</small></div><div class="lineup">' +
      c.cards.map((card, i) => portrait(card, i, closed)).join("") +
      "</div>"
    : "";
  const snapshotLinks = [
    c.direct
      ? ""
      : box(
          snapshot[0],
          c.verified_by
            ? "Verified backup · " + backupTime(c.good)
            : c.baseline
              ? "Earlier plugin versions"
              : "Control backup",
        ),
    box(
      snapshot[1],
      c.current ? "Latest backup · " + backupTime(c.current) : "Latest backup",
    ),
  ].join("");
  const notes =
    '<div class="notes"><div class="row"><h2>Case notes</h2><small>' +
    esc(c.model || "Checking…") +
    "</small></div>" +
    cartSummary(c) +
    "<p>" +
    esc(
      (c.events || []).filter((s) => !s.includes("drafted")).join(" ") ||
        (c.source === "nightly"
          ? "Scheduled check on the latest store backup."
          : "Owner requested a checkout check."),
    ) +
    "</p>" +
    '<div class="links">' +
    snapshotLinks +
    "</div>" +
    "<details><summary>How the test works</summary>" +
    (c.direct
      ? "<p>The browser tests this backup twice without changing its plugins. Both orders must pass with the same cart and receipt totals before this backup can be used as a reference.</p>"
      : c.baseline
        ? "<p>The lab uses the latest database for every attempt. It first undoes all updates, checks out twice and records the amounts. Then it tests the same cart on the latest plugins and compares each total with the control.</p>"
        : "<p>Each attempt runs on an isolated store copy with a fictional guest and cash on delivery.</p>") +
    (c.direct
      ? ""
      : "<p>If the latest checkout fails twice, the lab tests individual reversions while keeping the latest orders.</p>") +
    (c.note_source === "verifier" &&
    c.note &&
    c.verdict !== "could not reproduce"
      ? "<p><b>Trial summary</b> · " + esc(c.note) + "</p>"
      : "") +
    "</details></div>";
  return (
    '<div class="grid"><section>' +
    intro +
    suspects +
    remedies(c) +
    notes +
    "</section>" +
    evidence(c) +
    "</div>"
  );
}
function remedies(c) {
  if (c.scenario_origin)
    return '<div class="notes"><h2>Scenario replay</h2><p>General coupon rules and virtual products on a clean lab database. This result cannot verify the original checkout, site configuration or order preservation. No repair access.</p></div>';
  if (!c.validated_alternatives?.length) return "";
  return (
    '<div class="notes"><h2>Review a lab result</h2>' +
    c.validated_alternatives
      .map(
        (a) =>
          "<p><b>" +
          esc(a.slug) +
          "</b> · " +
          esc(a.from) +
          " → " +
          esc(a.to || "remove in lab") +
          " · Passed trials " +
          esc(a.trials.join(", ")) +
          "</p>" +
          (c.stage === "Complete" &&
          !state.readonly &&
          (!c.repair ||
            ["pending", "switching", "awaiting check", "recovering"].includes(
              c.repair.phase,
            )) &&
          c.interaction_verified !== false &&
          c.cards.some(
            (k) => k.slug === a.slug && k.migration === false && k.old,
          )
            ? '<div class="links"><a target="_blank" rel="noopener noreferrer" href="http://127.0.0.1:8976/#' +
              encodeURIComponent(c.id) +
              "/" +
              encodeURIComponent(a.slug) +
              '">Review in owner console ↗</a></div><p>Requires the owner console running on this computer.</p>'
            : ""),
      )
      .join("") +
    (c.repair
      ? "<p>Operator decision · <b>" +
        esc(c.repair.phase) +
        "</b> · " +
        esc(c.repair.slug) +
        " → " +
        esc(c.repair.to) +
        "</p>" +
        (c.repair.database_unchanged === true
          ? "<p>Full database matched the pre-repair snapshot.</p>"
          : "") +
        (c.repair.recovery_check
          ? "<p>Recovery check · " + esc(c.repair.recovery_check) + "</p>"
          : "") +
        (c.repair.check
          ? "<p>Post-check · " + esc(c.repair.check) + "</p>"
          : "") +
        '<div class="links">' +
        box(c.repair.folder, "Repair evidence") +
        "</div>"
      : "<p>File replacement requires a separate owner decision in the store operator console. Plugin removals require manual review.</p>") +
    "</div>"
  );
}
function answerQuestion(q, c, list) {
  if (!c) return "No case evidence yet. Run a connected checkout check first.";
  if (/history|before|previous|again/i.test(q)) {
    const prior = list.filter(
      (x) =>
        x.id !== c.id &&
        x.verdict === "solved" &&
        x.cards.some(
          (k) =>
            k.status === "guilty" && c.cards.some((v) => v.slug === k.slug),
        ),
    );
    return prior.length
      ? prior.map((x) => fmt(x.started) + " · " + x.detail).join(" ")
      : "No matching solved incident in the loaded case files.";
  }
  if (/change|update|plugin/i.test(q))
    return (
      c.unsupported?.join(", ") ||
      c.cards
        .map((k) => k.slug + " · " + (k.old || "added") + " → " + k.new)
        .join(", ") ||
      "No plugin changes recorded in this case."
    );
  if (/evidence|experiment|test|proof/i.test(q))
    return (
      c.runs.map((r) => r.n + ". " + r.config + " · " + r.outcome).join(" ") ||
      "No experiments recorded."
    );
  if (/fix|repair|restore|undo/i.test(q) && c.repair)
    return (
      c.repair.slug +
      " · " +
      c.repair.phase +
      (c.repair.check ? " · " + c.repair.check : "")
    );
  if (/fix|repair|restore|undo/i.test(q))
    return (
      c.validated_alternatives
        ?.map(
          (a) =>
            a.slug +
            " · " +
            a.from +
            " → " +
            (a.to || "remove in lab") +
            " passed twice. Owner review required.",
        )
        .join(" ") || "No validated repair in this case."
    );
  if (/why|status|happen|fail|health|result|wrong|broke/i.test(q))
    return fmt(c.started) + " · " + (c.detail || c.stage);
  return "Ask what changed, why checkout failed, what was tested, which fix passed or whether it happened before.";
}
$("question").onsubmit = async (e) => {
  e.preventDefault();
  const q = $("query").value.trim(),
    link = q.match(/https?:\/\/\S+/i);
  if (!link && state.conversation && current) {
    const id = current.id;
    $("ask").disabled = true;
    $("answer").textContent = "Reading this case…";
    try {
      const response = await fetch("/api/discussion/" + id, {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-Whodunit": "board" },
        body: JSON.stringify({ text: q }),
      });
      const data = await response.json();
      if (!response.ok)
        throw Error(
          typeof data.detail === "string"
            ? data.detail
            : "Ask a shorter question.",
        );
      showThread(id, data);
      $("answer").textContent =
        "Saved to this case. New case starts a separate investigation.";
      $("query").value = "";
    } catch (error) {
      $("answer").textContent = error.message;
    } finally {
      $("ask").disabled = false;
    }
    return;
  }
  if (!link) {
    $("answer").textContent = answerQuestion(q, current, state.cases);
    return;
  }
  if (current?.scenario_origin) {
    $("answer").textContent = "Return to the paired store to check a URL.";
    return;
  }
  $("ask").disabled = true;
  $("answer").textContent = "Checking access…";
  try {
    const r = await fetch("/api/website", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Whodunit": "board" },
      body: JSON.stringify({ url: link[0] }),
    });
    const d = await r.json();
    if (!r.ok)
      throw Error(typeof d.detail === "string" ? d.detail : "Check the URL.");
    if (d.id) {
      selected = d.id;
      $("answer").textContent =
        "Taking a fresh backup of the connected store. Follow the lab evidence below.";
      await refresh();
    } else
      $("answer").textContent =
        d.host +
        " · HTTP " +
        d.status +
        " · " +
        d.ms +
        " ms · " +
        (d.title || "No title received") +
        ". Public page only. Checkout and plugins were not tested.";
  } catch (error) {
    $("answer").textContent = error.message;
  } finally {
    $("ask").disabled = false;
  }
};
let conversationID = null;
function showThread(id, rows) {
  if (current?.id !== id) return;
  $("thread").innerHTML = rows
    .map(
      (r) =>
        '<div class="ownerq">' +
        esc(r.question) +
        '</div><div class="reply">' +
        esc(r.answer) +
        (r.references || [])
          .map(
            (ref) =>
              '<button data-case="' +
              esc(ref) +
              '">View ' +
              esc(ref.slice(-4)) +
              " ↗</button>",
          )
          .join("") +
        "</div>",
    )
    .join("");
  $("thread").scrollTop = $("thread").scrollHeight;
}
$("thread").onclick = (e) => {
  if (e.target.dataset.case) moveTo(e.target.dataset.case);
};
$("prompts").onclick = (e) => {
  if (e.target.tagName === "BUTTON") {
    $("query").value = e.target.textContent;
    $("question").requestSubmit();
  }
};
$("alerts").onclick = async () => {
  if (!("Notification" in window)) return;
  const enabled =
    typeof localStorage !== "undefined" &&
    localStorage.getItem("alerts") === "on";
  const wanted =
    !enabled && (await Notification.requestPermission()) === "granted";
  localStorage.setItem("alerts", wanted ? "on" : "off");
  render();
  await refresh();
};
let pendingAlert = null;
function notifyOwner(h) {
  if (pendingAlert === h.alert) return;
  pendingAlert = h.alert;
  const failed = () => {
    if (pendingAlert === h.alert) pendingAlert = null;
    $("alerts").textContent = "Browser alerts unavailable";
  };
  try {
    const notice = new Notification("Whodunit · " + h.state, {
      body: "Open the private board to review the latest evidence.",
      tag: h.alert,
    });
    notice.onshow = () => {
      localStorage.setItem("alert-seen", h.alert);
      pendingAlert = null;
    };
    notice.onerror = failed;
    notice.onclick = () => {
      window.focus();
      moveTo(h.alert);
      notice.close();
    };
  } catch {
    failed();
  }
}
function summary() {
  const h = state.health;
  if (!h || current?.scenario_origin) {
    $("health").hidden = true;
    return;
  }
  $("health").hidden = false;
  $("condition").textContent = h.state;
  $("verified").textContent = h.last_pass
    ? fmt(h.last_pass)
    : "No verified backup yet";
  $("health").className = h.alert ? "attention" : "";
  const enabled =
    typeof localStorage !== "undefined" &&
    localStorage.getItem("alerts") === "on";
  $("alerts").hidden = state.readonly || !("Notification" in window);
  $("alerts").textContent = enabled
    ? "Mute browser alerts"
    : "Enable browser alerts";
  if (
    enabled &&
    h.alert &&
    localStorage.getItem("alert-seen") !== h.alert &&
    "Notification" in window &&
    Notification.permission === "granted"
  ) {
    notifyOwner(h);
  }
}
function render() {
  const list = [...state.cases, state.patrol].filter(Boolean);
  // A manual staging replay must not take over the paired shop on the next visit.
  current =
    list.find((c) => c.id === selected) ||
    list.find((c) => !c.scenario_origin) ||
    list[0];
  summary();
  if (state.conversation && current && conversationID !== current.id) {
    const id = current.id;
    conversationID = id;
    $("thread").replaceChildren();
    $("answer").textContent =
      "Questions stay with this case. Use New case for a fresh investigation.";
    fetch("/api/discussion/" + id)
      .then((r) => (r.ok ? r.json() : []))
      .then((rows) => showThread(id, rows))
      .catch(() => {});
  }
  $("store").textContent =
    current?.baseline?.selection.store ||
    current?.scenario_origin ||
    "WooCommerce store";
  $("connected").textContent = state.store_url
    ? "Connected shop · " + state.store_url
    : "No store URL paired. Public checks never open a case.";
  $("backup").disabled =
    state.busy || state.readonly || !!current?.scenario_origin;
  $("backup").title = state.readonly
    ? "Read-only evidence copy"
    : "Save a fresh snapshot in Box and check it in the isolated lab";
  $("backup-label").textContent =
    state.busy && state.cases.some((c) => c.source === "backup" && !c.verdict)
      ? "Checking backup…"
      : "Back up and check now";
  $("open").disabled =
    state.busy || state.readonly || !!current?.scenario_origin;
  if (current?.scenario_origin) {
    $("connected").textContent =
      "Manual scenario · " +
      current.scenario_origin +
      " · Upload a fresh export to recheck. The paired store is separate.";
    $("backup-label").textContent = "Manual scenario";
  }
  $("open").title = state.readonly
    ? "Read-only evidence copy"
    : state.busy
      ? "A checkout is in progress"
      : "Open a new case";
  const p = state.patrol;
  $("patrol").disabled = !p || !!current?.scenario_origin;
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
  if (
    (!document.hidden ||
      (typeof localStorage !== "undefined" &&
        localStorage.getItem("alerts") === "on")) &&
    (state.busy ||
      !current ||
      ($("backup").disabled && !state.readonly && !current?.scenario_origin) ||
      (typeof localStorage !== "undefined" &&
        localStorage.getItem("alerts") === "on"))
  )
    timer = setTimeout(refresh, state.busy ? 3000 : 30000);
}
function moveTo(id) {
  selected = id;
  if (typeof history !== "undefined") history.replaceState(null, "", "#" + id);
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
          (c.scenario_origin ? " · " + esc(c.scenario_origin) : "") +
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
$("backup").onclick = async () => {
  if ($("backup").disabled || state.readonly || state.busy) return;
  $("backup").disabled = $("open").disabled = true;
  $("backup-label").textContent = "Requesting backup…";
  $("backup-error").hidden = true;
  try {
    const response = await fetch("/api/backup-and-check", {
      method: "POST",
      headers: { "X-Whodunit": "board" },
    });
    const data = await response.json();
    if (!response.ok || !data.id)
      throw Error(data.detail || "Could not start the backup.");
    selected = data.id;
  } catch (error) {
    $("backup-error").textContent = error.message;
    $("backup-error").hidden = false;
  }
  await refresh();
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
    esc(
      r.totals?.receipt || r.totals?.total || r.total || "Total unavailable",
    ) +
    "</p>" +
    (current.baseline && r.totals
      ? Object.entries(r.totals)
          .map(([key, value]) =>
            current.baseline.totals[key] !== value
              ? '<p class="fail">' +
                esc(title(key)) +
                " expected " +
                esc(current.baseline.totals[key]) +
                " · observed " +
                esc(value) +
                "</p>"
              : "",
          )
          .join("")
      : "") +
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
  if (
    !document.hidden ||
    (typeof localStorage !== "undefined" &&
      localStorage.getItem("alerts") === "on")
  )
    refresh();
  else clearTimeout(timer);
});
