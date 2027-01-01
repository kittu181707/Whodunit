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
// The archive belongs to this board's operator. A shop owner sees the evidence here.
const shelf = (c, id, label) => (c.workspace ? "" : box(id, label));
const media = (c, r, file) =>
  "/evidence/" + encodeURIComponent(c.id) + "/" + r.n + "/" + file;
const CASE = /^\d{8}T\d{6}Z-[0-9a-f]{4}$/;
const hash =
  typeof location !== "undefined" && location.hash
    ? location.hash.slice(1)
    : "";
const remembered = (key, value) => {
  try {
    if (value === undefined) return localStorage.getItem(key);
    localStorage.setItem(key, value);
  } catch {
    // Private windows may refuse storage. The choice then lasts for this visit.
  }
  return null;
};
// An old operator import has no private view, so it cannot be rechecked here.
const replay = (c) => !!c?.scenario_origin && !c.workspace;
let state = { cases: [] },
  mine = remembered("shop") === "mine",
  selected = CASE.test(hash) ? hash : null,
  current = null,
  rendered = "",
  timer;
const nameOf = (c) =>
  c.source === "nightly"
    ? "Night patrol"
    : c.workspace && c.source === "backup"
      ? c.complaint
      : "Case #" + c.id.slice(-4).toUpperCase();
const words = {
  wp: "WP",
  seo: "SEO",
  faz: "FAZ",
  for: "for",
  and: "and",
  woocommerce: "WooCommerce",
};
const pretty = (slug) =>
  slug
    .split("-")
    .filter(Boolean)
    .map(
      (w, i) =>
        (i && words[w]) ||
        (/^(wp|seo|faz|woocommerce)$/.test(w) ? words[w] : title(w)),
    )
    .join(" ");
const listed = (names) =>
  names.length < 2
    ? names.join("")
    : names.slice(0, -1).join(", ") + " and " + names.at(-1);
// Turn "Revert P2" into the plugin's own name for the owner.
function describe(config, c) {
  const names = (text) =>
    listed(
      (text.match(/P\d+/g) || []).map((id) => {
        const card = c.cards.find((k) => k.id === id);
        return card ? pretty(card.slug) : id;
      }),
    );
  if (config === "Control") return "Before the plugin changes";
  if (config === "Latest") return "The shop as it is now";
  if (/^(Revert|Remove) P/.test(config)) return "Without " + names(config);
  if (config.startsWith("Keep only")) return "Only " + names(config);
  if (/^(Undo|Screen) group/.test(config))
    return "Without group " + config.replace(/^\w+ group /, "");
  return config;
}
const progress = (c) =>
  c.stage.replace(
    /^Testing (.+) · (\d) of (\d)$/,
    (_, config, n, of) =>
      "Trying checkout: " + describe(config, c) + " · " + n + " of " + of,
  );
// Name a culprit only when the experiments excluded everything else.
const proven = (c) => !c.partial_search && c.interaction_verified !== false;
function suspect(k, c, i) {
  const closed = Boolean(c.verdict);
  const status =
    k.status === "unproven" || (closed && k.status === "pending")
      ? c.verdict === "explained"
        ? "Not tested"
        : "No finding"
      : k.status === "guilty"
        ? proven(c)
          ? "Guilty"
          : "Fix works"
        : {
            pending: "Suspect",
            testing: "Questioning",
            implicated: "Fix works",
            cleared: "Cleared",
          }[k.status] || k.status;
  const reason =
    k.status === "cleared"
      ? closed
        ? "Alibi: undoing it was not needed for the fix."
        : "Alibi: undoing it did not fix checkout."
      : k.motive || "";
  const version =
    k.change === "added"
      ? "Added " + esc(k.new)
      : k.change === "content"
        ? "File changes at " + esc(k.new)
        : esc(k.old) + "<b>→</b>" + esc(k.new);
  return `<article class="suspect ${esc(k.status)}">
<i class="pin"></i><div class="photo"><svg aria-hidden="true"><use href="/static/portraits.svg#p${i % 4}"/></svg><small>${esc(k.id)}</small>${k.rank === 1 && !closed ? '<em class="prime">Prime suspect</em>' : ""}</div>
<h3>${esc(pretty(k.slug))}</h3><div class="version">${version}</div>
<span class="stamp ${esc(k.status)}">${esc(status)}</span>
${reason ? `<p class="motive">${esc(reason)}</p>` : ""}
${k.prior ? '<p class="motive">Named in a past case.</p>' : ""}
${k.status === "guilty" && k.migration !== false ? '<p class="fail">' + (k.migration ? "It changed the database" : "Database changes unknown") + ". Review before undoing it.</p>" : ""}</article>`;
}
const tick = icon("m5 12 4 4L19 6");
const arrow = icon("M9 5l7 7-7 7");
function score(runs) {
  if (
    !runs.some((r) => ["pass", "fail", "error", "running"].includes(r.outcome))
  )
    return "";
  const total = runs.length;
  const count = runs.filter((r) => r.outcome === "pass").length;
  const segments = runs
    .map(
      (r, i) =>
        `<circle class="${esc(r.outcome)}" cx="50" cy="50" r="43" pathLength="100" stroke-dasharray="${100 / total - (total === 1 ? 0 : 1.6)} 100" stroke-dashoffset="${(-100 * i) / total - 0.8}"/>`,
    )
    .join("");
  return `<div class="score" aria-label="${count} of ${total} runs passed"><svg aria-hidden="true" viewBox="0 0 100 100">${segments}</svg><b>${count}/${total}</b><span>Passed</span></div>`;
}
function row(r, c) {
  const usable = ["pass", "fail"].includes(r.outcome);
  return `<button class="trial" data-run="${r.n}" ${usable ? "" : "disabled"}>
<span class="id">${String(r.n).padStart(2, "0")}</span>
<span class="config" title="${esc(r.config)}">${esc(describe(r.config, c))} <small>Attempt ${esc(r.attempt)}</small></span>
<span class="stamp ${esc(r.outcome)}">${r.outcome === "pass" ? tick + "Passed" : r.outcome === "fail" ? "Failed" : r.outcome === "explained" ? "Answered" : esc(title(r.outcome))}</span>
<span class="time">${r.seconds ? Math.round(r.seconds) + "s" : "—"}</span>${arrow}</button>`;
}
const symbols = {
  cart: "M2 3h3l3 13h11l3-10H6m4 14a1 1 0 1 1-2 0 1 1 0 1 1 2 0m10 0a1 1 0 1 1-2 0 1 1 0 1 1 2 0",
  log: "M10 6h11M10 12h11M10 18h11M2 6l2 2 3-4m-5 8 2 2 3-4m-5 8 2 2 3-4",
  video: "M3 6h12v12H3zM15 10l6-4v12l-6-4",
  notes: "M5 3h10l4 4v14H5zM14 3v5h5m-10 4h6m-6 4h4",
};
const badge = (key) =>
  `<span class="symbol ${key}">${icon(symbols[key])}</span>`;
const pageSize = 4;
// Follow the newest run while a case is open.
const latestPage = (c) =>
  c.verdict ? 0 : Math.max(0, Math.ceil(c.runs.length / pageSize) - 1);
function log(c, page = latestPage(c)) {
  const first = page * pageSize;
  const last = Math.min(first + pageSize, c.runs.length);
  const link = shelf(
    c,
    c.box,
    c.archived ? "View evidence in Box" : "Filing in Box",
  );
  const pager =
    c.runs.length > pageSize
      ? `<div class="paging"><button data-page="${page - 1}" aria-label="Previous runs" ${!page ? "disabled" : ""}>${arrow}</button><small>${first + 1}–${last} of ${c.runs.length}</small><button data-page="${page + 1}" aria-label="Next runs" ${last >= c.runs.length ? "disabled" : ""}>${arrow}</button></div>`
      : "";
  return `<section class="trials"><div class="row"><h2>${badge("log")}Experiment log</h2><small>${c.runs.length} / ${c.budget || 12} runs</small></div>
<div class="trial labels"><span>#</span><span>Configuration</span><span>Result</span><span class="time">Time</span></div>
${
  c.runs
    .slice(first, last)
    .map((r) => row(r, c))
    .join("") || '<p class="placeholder">No experiments recorded.</p>'
}
${link || pager ? `<div class="logfoot">${link}${pager}</div>` : ""}</section>`;
}
function comparison(c) {
  if (c.verdict !== "solved") return null;
  const failures = c.runs.filter((r) => r.config === "Latest");
  if (
    failures.length !== 2 ||
    failures.some((r) => r.outcome !== "fail" || r.step !== failures[0].step)
  )
    return null;
  for (const remedy of c.validated_alternatives || []) {
    const card = c.cards.find(
      (k) => k.slug === remedy.slug && k.status === "guilty",
    );
    if (
      !card ||
      remedy.trials?.length !== 2 ||
      new Set(remedy.trials).size !== 2
    )
      continue;
    const label = (card.old == null ? "Remove " : "Revert ") + card.id;
    const pair = c.runs.filter((r) => r.config === label);
    if (
      pair.length === 2 &&
      pair.every(
        (r) =>
          remedy.trials.includes(r.n) &&
          r.outcome === "pass" &&
          r.reverted?.length === 1 &&
          r.reverted[0] === card.slug,
      )
    ) {
      return [failures[0], pair[0]];
    }
  }
  return null;
}
function evidence(c, clip) {
  const ready = c.runs.filter((r) => ["pass", "fail"].includes(r.outcome));
  if (!ready.length) return "";
  const fail = ready.find((r) => r.outcome === "fail" && r.config === "Latest");
  const fix = comparison(c)?.[1];
  const r =
    ready.find((r) => r.n === clip) ||
    fail ||
    ready.findLast((r) => r.config === "Latest") ||
    ready.at(-1);
  const i = ready.indexOf(r);
  const next = ready[(i + 1) % ready.length],
    prev = ready.at(i - 1);
  const controls =
    ready.length > 1
      ? `<div class="paging">
<button data-clip="${prev.n}" aria-label="Previous clip">${arrow}</button>
<small>${i + 1} / ${ready.length}</small>
<button data-clip="${next.n}" aria-label="Next clip">${arrow}</button></div>`
      : "";
  return `<section class="reel">
<div class="row"><h2>${badge("video")}Video evidence</h2>${controls}</div>
<button class="poster" data-run="${r.n}" aria-label="Play checkout recording"><img src="${media(c, r, "checkout.png")}" alt="Checkout capture"><span class="play">${play}</span></button>
<div class="row clip-info" aria-live="polite"><button class="watch" data-run="${r.n}">${esc(describe(r.config, c))} · Attempt ${esc(r.attempt)}</button>
<span class="stamp ${r.outcome}">${r.outcome === "pass" ? tick + "Passed" : "Failed"}</span></div>
${fail && fix ? `<div class="compare"><button data-run="${fail.n}">${play} Watch failure</button><button data-run="${fix.n}">${play} Watch fix in lab</button><button data-compare="${fail.n},${fix.n}">Side by side</button></div>` : ""}
</section>`;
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
    `<section class="cart"><h2>${badge("cart")}Test cart</h2><dl class="cart-summary">` +
    rows
      .map(
        ([label, value]) =>
          "<div><dt>" + label + "</dt><dd>" + esc(value) + "</dd></div>",
      )
      .join("") +
    "</dl></section>"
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
  const culprits = c.cards
    .filter((k) => k.status === "guilty")
    .map((k) => pretty(k.slug));
  const heading = closed
    ? {
        solved: c.partial_search
          ? "Found a fix that works"
          : c.interaction_verified === false
            ? "Found two fixes that work"
            : culprits.length > 1
              ? listed(culprits) + " did it together"
              : culprits.length
                ? culprits[0] + " did it"
                : "Cause isolated",
        healthy: "Checkout passed",
        "could not reproduce": "Could not reproduce",
        explained: "What the store data shows",
        inconclusive: "Inconclusive",
        unsupported: "Outside scope",
      }[c.verdict] || "Review results"
    : c.stage === "Ranking the suspects"
      ? "Ranking the suspects…"
      : "Investigating…";
  const snapshot = c.backups || [];
  const caption = c.workspace
    ? c.source === "backup"
      ? esc(c.complaint)
      : "“" + esc(c.complaint) + "”"
    : c.scenario_origin
      ? "Scenario · " + esc(c.scenario_origin) + " · Isolated catalog replay"
      : c.source === "backup"
        ? "On-demand backup and checkout"
        : c.source === "nightly"
          ? "Scheduled checkout test"
          : "“" + esc(c.complaint) + "”";
  const overview = !selected;
  const noTest =
    !c.runs.length ||
    c.runs.every((r) => ["unavailable", "explained"].includes(r.outcome));
  const tone =
    c.verdict === "healthy"
      ? "success"
      : ["solved", "explained"].includes(c.verdict)
        ? "finding"
        : !closed
          ? "running"
          : "review";
  const intro = `<article class="sheet ${tone}">
    <div class="copy"><div><div class="quote">${caption}</div><h2>${heading}</h2>
    <p>${esc(c.detail || progress(c))}</p></div>${score(c.runs)}</div>
    <div class="footrow"><span>${shield}Lab-only checkouts</span><span>${esc(c.stage === "Complete" ? (noTest ? "No checkout attempted" : c.elapsed_s ? (c.verdict === "solved" ? "Solved in " : "Took ") + Math.round(c.elapsed_s) + "s" : c.stage) : closed ? c.stage : c.runs.length ? "Up to " + (c.budget || 12) + " checkouts" : "Preparing the lab")}</span></div></article>`;
  const order = [...c.cards].sort((a, b) => (a.rank || 99) - (b.rank || 99));
  const suspects = c.cards.length
    ? `<section class="lineup"><div class="row"><h2>Suspect lineup</h2><small>${c.cards.length} ${c.cards.length === 1 ? "plugin change" : "plugin changes"}</small></div>
<div class="wall ${c.cards.length === 1 ? "solo" : ""}">${order.map((k) => suspect(k, c, c.cards.indexOf(k))).join("")}</div></section>`
    : "";
  const snapshotLinks = [
    c.direct
      ? ""
      : shelf(
          c,
          snapshot[0],
          c.verified_by
            ? "Verified backup · " + backupTime(c.good)
            : c.baseline
              ? "Earlier plugin versions"
              : "Control backup",
        ),
    shelf(
      c,
      snapshot[1],
      c.current ? "Latest backup · " + backupTime(c.current) : "Latest backup",
    ),
  ].join("");
  const notes =
    `<details class="notes record"><summary>${badge("notes")}Case notes<small>` +
    esc(c.model || "Checking…") +
    "</small>" +
    arrow +
    "</summary>" +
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
    "</details></details>";
  const review = remedies(c);
  return `<div class="casehead"><div><h2>${overview ? (replay(c) ? "Scenario replay" : "Latest case") : "Case details"}</h2>
<span class="num">#${esc(c.id.slice(-4).toUpperCase())}</span><span class="meta">${fmt(c.started)}</span></div>
<button id="ask-case">${icon("M10 4q1 8 9 9-8 1-9 9-1-8-9-9 8-1 9-9ZM19 2v6m-3-3h6")}Ask Whodunit</button></div>
<div class="grid">${intro}${cartSummary(c)}${suspects}${log(c)}${evidence(c)}${review}${notes}</div>`;
}
function remedies(c) {
  if (c.workspace) return shopNote(c);
  if (c.scenario_origin)
    return '<div class="notes"><h2>Scenario replay</h2><p>General coupon rules and virtual products on a clean lab database. This result cannot verify the original checkout, site configuration or order preservation. No repair access.</p></div>';
  if (c.verdict !== "solved" || !c.validated_alternatives?.length) return "";
  return (
    '<div class="notes repair"><h2>The fix that worked in the lab</h2>' +
    c.validated_alternatives
      .map(
        (a) =>
          "<p><b>" +
          esc(pretty(a.slug)) +
          "</b> · " +
          esc(a.from) +
          " → " +
          esc(a.to || "removed in the lab") +
          " · Passed trials " +
          esc(a.trials.join(", ")) +
          "</p>" +
          (c.stage === "Complete" &&
          !state.readonly &&
          !c.synthetic &&
          !c.published_reproduction &&
          (!c.repair ||
            ["pending", "switching", "awaiting check", "recovering"].includes(
              c.repair.phase,
            )) &&
          c.interaction_verified !== false &&
          !c.partial_search &&
          c.cards.length === 1 &&
          a.from !== a.to &&
          c.cards.some(
            (k) => k.slug === a.slug && k.migration === false && k.old,
          )
            ? '<div class="links"><a target="_blank" rel="noopener noreferrer" href="http://127.0.0.1:8976/#' +
              encodeURIComponent(c.id) +
              "/" +
              encodeURIComponent(a.slug) +
              '">Review in owner console ↗</a></div><p>Double-click Whodunit Owner on your demo computer first. Review the exact proposal before approving.</p>'
            : ""),
      )
      .join("") +
    (c.repair
      ? `<div class="decision"><span class="stamp ${c.repair.phase === "verified" ? "pass" : ""}">Repair · ${esc(c.repair.phase)}</span>${box(c.repair.folder, "Repair evidence")}</div>
      <details><summary>Operator decision</summary><p>${esc(c.repair.slug)} → ${esc(c.repair.to)}</p>` +
        (c.repair.database_unchanged === true
          ? "<p>Full database matched the pre-repair snapshot.</p>"
          : "") +
        (c.repair.database_unchanged === true &&
        Number.isInteger(c.repair.preserved_orders)
          ? "<p>" + c.repair.preserved_orders + " orders matched.</p>"
          : "") +
        (c.repair.recovery_check
          ? "<p>Recovery check · " + esc(c.repair.recovery_check) + "</p>"
          : "") +
        (c.repair.check
          ? "<p>Post-check · " + esc(c.repair.check) + "</p>"
          : "") +
        "</details>"
      : "<p>Nothing has changed on your live store. Only the owner can approve a repair.</p>") +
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
    $("answer").textContent = "Switch to the demo shop to check a URL.";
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
      $("tools").close();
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
  if (e.target.dataset.case) {
    $("tools").close();
    moveTo(e.target.dataset.case);
  }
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
// Only observed checkouts on the paired store's latest plugins belong in this strip.
function recentRuns(list) {
  const unique = new Map(list.filter((c) => !replay(c)).map((c) => [c.id, c]));
  return [...unique.values()]
    .sort((a, b) => b.id.localeCompare(a.id))
    .flatMap((c) =>
      c.runs
        .filter(
          (r) => r.config === "Latest" && ["pass", "fail"].includes(r.outcome),
        )
        .reverse()
        .map((r) => ({ c, r })),
    )
    .slice(0, 30)
    .reverse()
    .map(({ c, r }) => {
      const label =
        fmt(c.started) +
        " · " +
        nameOf(c) +
        " · Latest " +
        r.attempt +
        " · " +
        r.outcome;
      return `<button data-id="${esc(c.id)}" class="${r.outcome}" title="${esc(label)}" aria-label="${esc(label)}"></button>`;
    })
    .join("");
}
function navigation(list) {
  $("count").textContent = state.cases.length;
  $("page-title").textContent = selected
    ? replay(current)
      ? "Scenario replay"
      : nameOf(current)
    : "Overview";
  $("home").className = selected ? "" : "active";
  $("patrol").className =
    selected && state.patrol?.id === selected ? "active" : "";
  $("history").className =
    selected && state.patrol?.id !== selected ? "active" : "";
  $("avatar").textContent = $("store")
    .textContent.split(/\s+/)
    .slice(0, 2)
    .map((t) => t[0])
    .join("")
    .toUpperCase();
  $("context").textContent = current
    ? nameOf(current) +
      " · " +
      (replay(current) ? current.scenario_origin : $("store").textContent)
    : "Check a public page";
  $("previous").hidden = !state.cases.length;
  const recent = state.cases
    .slice(0, 5)
    .map(
      (c) =>
        `<button data-id="${esc(c.id)}" title="${esc(c.complaint)}"><span class="dot ${esc(c.verdict || "")}"></span><span>${esc(nameOf(c))}</span><small>${replay(c) ? "Scenario" : c.source === "backup" ? (c.workspace ? "Auto" : "Backup") : c.source === "nightly" ? "Auto" : "Manual"}</small></button>`,
    )
    .join("");
  if ($("recent").innerHTML !== recent) $("recent").innerHTML = recent;
  const bars = recentRuns(list);
  $("checks").hidden = !bars;
  if ($("bars").innerHTML !== bars) $("bars").innerHTML = bars;
}
function summary() {
  const h = state.health;
  $("bell").hidden = !h || replay(current);
  if (!h || replay(current)) {
    $("health").hidden = true;
    return;
  }
  $("health").hidden = false;
  $("condition").textContent = h.state;
  $("verified").innerHTML = h.last_pass
    ? fmt(h.last_pass)
        .split(", ")
        .map((part) => "<span>" + esc(part) + "</span>")
        .join(" ")
    : "No verified backup yet";
  $("health").className = h.alert
    ? "attention"
    : h.state === "Checkout passed"
      ? "healthy"
      : "";
  $("notice").textContent =
    h.state +
    (h.time ? " · " + fmt(h.time) : "") +
    ". Browser alerts work while this dashboard is open.";
  $("bell").className = h.alert ? "attention" : "";
  const enabled =
    typeof localStorage !== "undefined" &&
    localStorage.getItem("alerts") === "on";
  $("alerts").hidden =
    state.readonly ||
    typeof window === "undefined" ||
    !("Notification" in window);
  $("alerts").textContent = enabled
    ? "Mute browser alerts"
    : "Enable browser alerts";
  if (!$("alerts").hidden && Notification.permission === "denied") {
    $("notice").textContent +=
      " Notifications are blocked in this browser’s site settings.";
    $("alerts").hidden = true;
  }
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
  const list = [...state.cases, state.patrol]
    .filter(Boolean)
    .sort((a, b) => b.id.localeCompare(a.id));
  // A manual staging replay must not take over the paired shop on the next visit.
  current =
    list.find((c) => c.id === selected) ||
    list.find((c) => !replay(c)) ||
    list[0];
  if (current?.id !== selected) selected = null;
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
    (state.mine && state.store?.name) ||
    current?.baseline?.selection.store ||
    current?.scenario_origin ||
    "WooCommerce store";
  pairing();
  $("backup").hidden = !!state.mine;
  $("backup").disabled = state.busy || state.readonly || replay(current);
  $("backup").title = state.readonly
    ? "Read-only evidence copy"
    : "Save a fresh snapshot in Box and check it in the isolated lab";
  $("backup-label").textContent =
    state.busy && state.cases.some((c) => c.source === "backup" && !c.verdict)
      ? "Checking backup…"
      : "Back up and check now";
  $("open").disabled =
    state.busy ||
    state.readonly ||
    replay(current) ||
    (!!state.mine && !state.cases.length);
  $("fresh").textContent = state.mine
    ? "Whodunit uses the newest copy of your shop, sent " +
      (state.store?.copied ? fmt(state.store.copied) : "earlier") +
      ". To include today’s changes, start from Tools → Whodunit in WordPress."
    : "Whodunit takes a fresh backup and rebuilds the shop in a private lab.";
  $("open").title = state.readonly
    ? "Read-only evidence copy"
    : state.busy
      ? "A checkout is in progress"
      : "Open a new case";
  const p = state.patrol;
  $("patrol").hidden = !!state.mine;
  $("patrol").disabled = !p || replay(current);
  $("patrol").title = p
    ? "Night patrol · " + (p.verdict || "running")
    : "No patrol yet";
  $("limit").textContent = state.attempt_budget || 12;
  navigation(list);
  const key = JSON.stringify([
    current,
    selected,
    state.readonly,
    state.mine && !current && state.store,
  ]);
  if (rendered !== key) {
    rendered = key;
    $("board").innerHTML = current
      ? report(current)
      : state.mine
        ? '<article class="sheet empty"><h2>' +
          esc(shopState(state.store).title) +
          "</h2><p>" +
          esc(shopState(state.store).text) +
          "</p></article>"
        : '<article class="sheet empty"><h2>No cases yet</h2><p>Open a new case to test the connected checkout in the lab.</p></article>';
  }
}
async function refresh() {
  clearTimeout(timer);
  try {
    const requested = selected;
    const shop = mine;
    const extra =
      CASE.test(requested) &&
      requested !== state.patrol?.id &&
      !state.cases.slice(0, 50).some((c) => c.id === requested);
    const response = await fetch(
      "/api/board?mine=" +
        (mine ? 1 : 0) +
        (extra ? "&include=" + encodeURIComponent(requested) : ""),
    );
    if (!response.ok) throw Error("Connection failed");
    const next = await response.json();
    if (requested !== selected || shop !== mine) return refresh();
    state = next;
    mine = !!state.mine;
    if ($("backup-error").textContent === "Connection lost. Reconnecting…")
      $("backup-error").hidden = true;
    render();
  } catch {
    $("backup-error").hidden = false;
    $("backup-error").textContent = "Connection lost. Reconnecting…";
    if (!current)
      $("board").textContent = "Waiting for a private connection to the agent…";
    timer = setTimeout(refresh, 10000);
    return;
  }
  if (
    (!document.hidden ||
      (typeof localStorage !== "undefined" &&
        localStorage.getItem("alerts") === "on")) &&
    (state.busy ||
      (!current && !state.mine) ||
      moving.includes(state.store?.state) ||
      ($("backup").disabled && !state.readonly && !replay(current)) ||
      (typeof localStorage !== "undefined" &&
        localStorage.getItem("alerts") === "on"))
  )
    timer = setTimeout(
      refresh,
      state.busy ? 3000 : moving.includes(state.store?.state) ? 8000 : 30000,
    );
}
function moveTo(id) {
  selected = id;
  if (typeof history !== "undefined")
    history.replaceState(null, "", id ? "#" + id : "/");
  if (id && id !== state.patrol?.id && !state.cases.some((c) => c.id === id))
    refresh();
  else render();
  window.scrollTo({ top: 0, behavior: "smooth" });
}
$("patrol").onclick = () => moveTo(state.patrol.id);
function filterCases() {
  const term = $("filter").value.trim().toLowerCase();
  const normalized = (text) => text.toLowerCase().replaceAll("-", " ");
  $("files").innerHTML =
    state.cases
      .filter((c) =>
        normalized(
          [
            c.id,
            nameOf(c),
            c.complaint,
            c.source,
            c.scenario_origin,
            c.verdict,
            ...c.cards.map((v) => v.slug),
          ].join(" "),
        ).includes(normalized(term)),
      )
      .map(
        (c) =>
          '<button class="file" data-id="' +
          esc(c.id) +
          '"><span><small>' +
          esc(nameOf(c)) +
          (c.source === "nightly"
            ? " #" + esc(c.id.slice(-4).toUpperCase())
            : "") +
          (replay(c) ? " · " + esc(c.scenario_origin) : "") +
          " · " +
          fmt(c.started) +
          "</small>" +
          esc(c.complaint) +
          '</span><span class="stamp ' +
          esc(c.verdict) +
          '">' +
          esc(title(c.verdict || "running")) +
          "</span></button>",
      )
      .join("") ||
    (term ? "<p>No matching cases.</p>" : "<p>No cases yet.</p>");
}
$("filter").oninput = filterCases;
$("history").onclick = $("search").onclick = () => {
  $("filter").value = "";
  filterCases();
  $("drawer").showModal();
  $("filter").focus();
};
$("files").onclick = (e) => {
  const b = e.target.closest("[data-id]");
  if (b) {
    $("drawer").close();
    moveTo(b.dataset.id);
  }
};
$("home").onclick = () => moveTo(null);
$("recent").onclick = $("bars").onclick = (e) => {
  const b = e.target.closest("[data-id]");
  if (b) moveTo(b.dataset.id);
};
$("assistant").onclick = () => {
  $("tools").showModal();
  $("query").focus();
};
$("settings").onclick = () => $("connection").showModal();
// States that change without a click in this window.
const moving = ["waiting", "queued", "checking"];
function shopState(store) {
  const step = {
    waiting: [
      "Waiting for your shop",
      "Install the plugin and authorize it in WordPress. This page follows along.",
    ],
    queued: [
      "Your copy arrived",
      "Waiting for the lab. One shop is tested at a time.",
    ],
    checking: [
      "Testing checkout",
      "A browser is buying something on the private copy of your shop.",
    ],
    problem: ["Nothing was tested", store?.problem],
    ready: [store?.health || "Connected", store?.case?.detail],
  }[store?.state || "waiting"];
  return { title: step[0], text: step[1] || "" };
}
function shopNote(c) {
  const fix = state.store?.fix;
  const admin =
    (state.store?.origin || "") + "wp-admin/tools.php?page=whodunit";
  return (
    '<div class="notes repair"><h2>' +
    (fix?.case === c.id
      ? "The fix that worked in the lab"
      : "What was tested") +
    "</h2>" +
    (fix?.case === c.id
      ? "<p><b>" +
        esc(pretty(fix.slug)) +
        "</b> · " +
        esc(fix.from) +
        " → " +
        esc(fix.to) +
        '</p><p>Put the earlier version back from your own WordPress. Whodunit then checks the shop again.</p><p><a target="_blank" rel="noopener noreferrer" href="' +
        esc(admin) +
        '">Review the fix in WordPress ↗</a></p>'
      : "") +
    "<p>Your plugins and theme, with your public products and general discounts. Orders, customers, plugin settings, payment providers and other WordPress versions are not part of this test.</p></div>"
  );
}
let paired = "";
function pairing() {
  const store = state.store;
  $("shops").hidden = !store;
  for (const b of $("shops").children || [])
    b.className = !!b.dataset.mine === !!state.mine ? "active" : "";
  $("settings-label").textContent = store
    ? "Store connection"
    : "Connect my store";
  const { title: heading, text } = shopState(store);
  $("connected").textContent = store
    ? (store.name ? store.name + " · " : "") + heading + ". " + text
    : "Whodunit tests your real plugins and theme on a private copy, then watches every plugin update.";
  const key = JSON.stringify([store?.state, store?.origin, state.connect]);
  if (key === paired) return;
  paired = key;
  const steps = (at) =>
    '<ol class="steps">' +
    [
      [
        "Download the plugin",
        '<a class="dark" href="/wordpress/whodunit.zip">Download whodunit.zip</a> It is already paired with this browser, so do not share it.',
      ],
      [
        "Install it in WordPress",
        "Plugins → Add New → Upload Plugin, then Activate.",
      ],
      [
        "Authorize",
        "Open Tools → Whodunit. Read what is sent, then choose Authorize.",
      ],
      [
        "First verified copy",
        "Whodunit buys something twice on the copy. Both orders must pass.",
      ],
    ]
      .map(
        ([name, body], n) =>
          `<li class="${n < at ? "done" : n === at ? "now" : ""}"><b>${name}</b><span>${body}</span></li>`,
      )
      .join("") +
    "</ol>";
  $("pair").innerHTML = !store
    ? state.connect
      ? '<button class="dark" id="connect">Connect my WooCommerce store</button><p>Needs WooCommerce on a single site with a standard theme. Use a staging site if you have one.</p>'
      : "<p>This board is not accepting other shops.</p>"
    : (store.origin
        ? store.state === "ready"
          ? '<p><a target="_blank" rel="noopener noreferrer" href="' +
            esc(store.origin) +
            'wp-admin/tools.php?page=whodunit">Open Whodunit in your WordPress ↗</a></p>'
          : steps(3)
        : steps(0)) +
      '<button id="disconnect">' +
      (store.origin ? "Disconnect and delete every copy" : "Cancel") +
      "</button>";
}
async function post(path, body) {
  const r = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Whodunit": "board" },
    body: JSON.stringify(body || {}),
  });
  const d = await r.json();
  if (!r.ok)
    throw Error(typeof d.detail === "string" ? d.detail : "Try again.");
  return d;
}
function view(next) {
  mine = next;
  remembered("shop", next ? "mine" : "demo");
  moveTo(null);
  return refresh();
}
$("shops").onclick = (e) => {
  if (e.target.dataset.mine !== undefined) view(!!e.target.dataset.mine);
};
$("pair").onclick = async (e) => {
  const button = e.target.closest("button");
  if (!button) return;
  const leaving = button.id === "disconnect";
  if (leaving && state.store?.origin && button.dataset.sure !== "yes") {
    button.dataset.sure = "yes";
    button.textContent = "Delete every copy and case? Press again to confirm";
    return;
  }
  button.disabled = true;
  $("pair-error").hidden = true;
  try {
    await post(leaving ? "/api/store/disconnect" : "/api/store");
    paired = "";
    await view(!leaving);
  } catch (error) {
    $("pair-error").hidden = false;
    $("pair-error").textContent = error.message;
    button.disabled = false;
  }
};
// WordPress opens this board with the shop's own link. Drop it from the address bar at once.
async function arrive() {
  const link = /^connect=(wd_[0-9a-f]{12}_[\w-]{43})(?:&case=([\w-]+))?$/.exec(
    hash,
  );
  if (!link) return;
  history.replaceState(null, "", "/");
  try {
    await post("/api/store/open", { token: link[1] });
    mine = true;
    remembered("shop", "mine");
    selected = CASE.test(link[2] || "") ? link[2] : null;
  } catch (error) {
    $("backup-error").hidden = false;
    $("backup-error").textContent = error.message;
  }
}
$("bell").onclick = () => $("notifications").showModal();
function menu(open) {
  $("sidebar").classList.toggle("visible", open);
  $("menu").setAttribute("aria-expanded", String(open));
  $("overlay").hidden = !open;
  if (open) $("home").focus();
}
if (typeof window !== "undefined") {
  // The same link can arrive in a tab where the board is already open.
  window.addEventListener("hashchange", () => {
    if (location.hash.startsWith("#connect=")) location.reload();
  });
  window
    .matchMedia("(max-width: 1000px)")
    .addEventListener("change", () => menu(false));
}
$("menu").onclick = () => menu($("overlay").hidden);
$("overlay").onclick = () => menu(false);
$("sidebar").onclick = (e) => {
  if (e.target.closest("button")) menu(false);
};
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("overlay").hidden) {
    menu(false);
    $("menu").focus();
  }
  if (
    (e.ctrlKey || e.metaKey) &&
    e.key.toLowerCase() === "k" &&
    !document.querySelector("dialog[open]")
  ) {
    e.preventDefault();
    menu(false);
    $("search").click();
  }
});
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
$("examples").onclick = (e) => {
  if (e.target.tagName !== "BUTTON") return;
  $("message").value = e.target.textContent;
  $("message").focus();
};
$("open").onclick = () => {
  $("problem").textContent = "";
  $("new").showModal();
  $("message").focus();
};
document.querySelectorAll("dialog").forEach((d) => {
  d.querySelector(".x").onclick = () => d.close();
  d.onclick = (e) => {
    const r = d.getBoundingClientRect();
    if (
      e.target === d &&
      (e.clientX < r.left ||
        e.clientX > r.right ||
        e.clientY < r.top ||
        e.clientY > r.bottom)
    )
      d.close();
  };
});
$("player").onclose = () => {
  $("screen").replaceChildren();
};
function compare(failed, fixed) {
  const verified = comparison(current);
  if (!verified || verified[0].n !== failed || verified[1].n !== fixed) return;
  const clip = (n, label, tone) => {
    const r = current.runs.find((x) => x.n === n);
    return `<figure><figcaption><span class="stamp ${tone}">${label}</span> ${esc(describe(r.config, current))}</figcaption>
<video autoplay muted controls playsinline poster="${media(current, r, "checkout.png")}" src="${media(current, r, "checkout.webm")}"></video></figure>`;
  };
  $("screen").innerHTML =
    `<small>Same cart, same data</small><h2>Broken and fixed, side by side</h2><div class="sidebyside">${clip(failed, "Failed", "fail")}${clip(fixed, "Passed", "pass")}</div>`;
  $("player").showModal();
}
$("board").onclick = (e) => {
  if (e.target.closest("#ask-case")?.id === "ask-case")
    return $("assistant").click();
  const control = e.target.closest("[data-page],[data-clip]");
  if (control?.dataset.page !== undefined) {
    const page = Number(control.dataset.page);
    const direction = control.getAttribute("aria-label");
    control.closest(".trials").outerHTML = log(current, page);
    const next = $("board").querySelector(
      '.trials [aria-label="' + direction + '"]',
    );
    (next.disabled
      ? $("board").querySelector(".trials button[data-page]:enabled")
      : next
    ).focus({ preventScroll: true });
    return;
  }
  if (control?.dataset.clip !== undefined) {
    const direction = control.getAttribute("aria-label");
    control.closest(".reel").outerHTML = evidence(
      current,
      Number(control.dataset.clip),
    );
    $("board")
      .querySelector('.reel [aria-label="' + direction + '"]')
      .focus({ preventScroll: true });
    return;
  }
  const pair = e.target.closest("[data-compare]")?.dataset.compare;
  if (pair) return compare(...pair.split(",").map(Number));
  const b = e.target.closest("[data-run]");
  if (!b) return;
  const r = current.runs.find((x) => x.n === Number(b.dataset.run));
  $("screen").innerHTML =
    "<small>Experiment " +
    String(r.n).padStart(2, "0") +
    " · " +
    esc(r.outcome) +
    "</small><h2>" +
    esc(describe(r.config, current)) +
    " · Attempt " +
    r.attempt +
    "</h2>" +
    '<video autoplay muted controls playsinline poster="' +
    media(current, r, "checkout.png") +
    '" src="' +
    media(current, r, "checkout.webm") +
    '"></video>' +
    "<p>Clean copy restored in " +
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
    const r = await fetch("/api/cases?mine=" + (state.mine ? 1 : 0), {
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
if (hash.startsWith("connect=")) arrive().finally(refresh);
else refresh();

document.addEventListener("visibilitychange", () => {
  if (
    !document.hidden ||
    (typeof localStorage !== "undefined" &&
      localStorage.getItem("alerts") === "on")
  )
    refresh();
  else clearTimeout(timer);
});
