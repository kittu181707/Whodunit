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
// Recordings open with a few blank seconds while checkout loads.
const film = (c, r) => media(c, r, "checkout.webm") + "#t=3";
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
    ? "Nightly check"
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
const byRank = (c) =>
  [...c.cards].sort(
    (a, b) =>
      (b.status === "guilty") - (a.status === "guilty") ||
      (a.rank || 99) - (b.rank || 99),
  );
function standing(k, c) {
  const closed = Boolean(c.verdict);
  if (k.status === "unproven" || (closed && k.status === "pending"))
    return c.verdict === "explained" ? "Not tested" : "No finding";
  if (k.status === "guilty") return proven(c) ? "Guilty" : "Fix works";
  return (
    {
      pending: "Suspect",
      testing: "Questioning",
      implicated: "Fix works",
      cleared: "Cleared",
    }[k.status] || k.status
  );
}
function change(k) {
  return k.change === "added"
    ? "Added " + esc(k.new)
    : k.change === "content"
      ? "File changes at " + esc(k.new)
      : esc(k.old) + " to " + esc(k.new);
}
// The wall has room for three people. Everyone is in the list below it.
function lineup(c) {
  const order = byRank(c);
  const shown = order.slice(0, 3);
  return `<div class="wall of${shown.length}"><ul class="chart" aria-hidden="true"><li>190</li><li>180</li><li>170</li><li>160</li><li>150</li></ul>
${shown
  .map(
    (k) => `<figure class="person ${esc(k.status)}">
<svg viewBox="0 0 130 128" aria-hidden="true"><use href="/static/portraits.svg#p${c.cards.indexOf(k) % 4}"/></svg>
<figcaption><b>${esc(pretty(k.slug))}</b><span class="stamp ${esc(k.status)}">${esc(standing(k, c))}</span></figcaption></figure>`,
  )
  .join(
    "",
  )}${order.length > shown.length ? `<span class="more">and ${order.length - shown.length} more</span>` : ""}</div>`;
}
function suspect(k, c) {
  const closed = Boolean(c.verdict);
  const reason =
    k.status === "cleared"
      ? closed
        ? "Alibi: undoing it was not needed for the fix."
        : "Alibi: undoing it did not fix checkout."
      : k.motive || "";
  return `<article class="suspect ${esc(k.status)}"><div><h3>${esc(pretty(k.slug))}</h3>
<span class="version">${change(k)}</span></div>
<span class="stamp ${esc(k.status)}">${esc(standing(k, c))}</span>
${k.rank === 1 && !closed ? "<p>Prime suspect</p>" : ""}${reason ? `<p>${esc(reason)}</p>` : ""}${k.prior ? "<p>Named in a past case.</p>" : ""}${k.status === "guilty" && k.migration !== false ? '<p class="fail">' + (k.migration ? "It changed the database" : "It may have changed the database") + ". Make a backup before undoing it.</p>" : ""}</article>`;
}
const tick = icon("m5 12 4 4L19 6");
const arrow = icon("M9 5l7 7-7 7");
const cross = icon("M6 6l12 12M18 6 6 18");
const outcome = (r) =>
  r.outcome === "pass"
    ? "Passed"
    : r.outcome === "fail"
      ? "Failed"
      : r.outcome === "explained"
        ? "Answered"
        : title(r.outcome);
const watchable = (r) => ["pass", "fail"].includes(r.outcome);
function clipOf(c, n) {
  const ready = c.runs.filter(watchable);
  return (
    ready.find((r) => r.n === n) ||
    ready.find((r) => r.outcome === "fail" && r.config === "Latest") ||
    ready.findLast((r) => r.config === "Latest") ||
    ready.at(-1)
  );
}
// Runs of one setup belong together. The order of the setups is the argument.
function proof(c, n) {
  const groups = [];
  for (const r of c.runs) {
    const last = groups.at(-1);
    if (last?.[0].config === r.config) last.push(r);
    else groups.push([r]);
  }
  if (!groups.length || (c.verdict && !c.runs.some(watchable))) return "";
  const active = clipOf(c, n)?.n;
  const passed = c.runs.filter((r) => r.outcome === "pass").length;
  const result = (runs) => {
    const kinds = new Set(runs.map((r) => r.outcome));
    if (kinds.has("running")) return ["running", "Testing now"];
    if (kinds.size > 1) return ["mixed", "Results disagreed"];
    if (kinds.has("pass")) return ["pass", "Checkout worked"];
    if (kinds.has("fail")) return ["fail", "Stopped at “" + runs[0].step + "”"];
    return ["mixed", "No checkout attempted"];
  };
  return `<section class="proof"><div class="row"><h2>How we know</h2><small>${c.runs.some(watchable) ? `${passed} of ${c.runs.length} runs passed` : "No checkout attempted"}</small></div>
<ol class="chain${groups.length === 4 ? " four" : ""}">${groups
    .map((runs) => {
      const [tone, text] = result(runs);
      return `<li class="${tone}"><h3>${esc(describe(runs[0].config, c))}</h3><p>${tone === "pass" ? tick : tone === "fail" ? cross : ""}${esc(text)}</p>
<div class="runs">${runs
        .map(
          (r) =>
            `<button class="run ${esc(r.outcome)}" data-clip="${r.n}" ${watchable(r) ? "" : "disabled"} ${r.n === active ? 'aria-current="true"' : ""} aria-label="Show run ${r.n}, ${esc(outcome(r))}"><i class="marker">${r.n}</i>${esc(outcome(r))}<small>${r.seconds ? Math.round(r.seconds) + "s" : ""}</small></button>`,
        )
        .join("")}</div></li>`;
    })
    .join("")}</ol></section>`;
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
function evidence(c, clip, playing = false) {
  const ready = c.runs.filter(watchable);
  if (!ready.length) return "";
  const r = clipOf(c, clip);
  const fail = ready.find((x) => x.outcome === "fail" && x.config === "Latest");
  const fix = comparison(c)?.[1];
  const i = ready.indexOf(r);
  const next = ready[(i + 1) % ready.length],
    prev = ready.at(i - 1);
  const controls =
    ready.length > 1
      ? `<div class="paging">
<button data-clip="${prev.n}" aria-label="Previous clip">${arrow}</button>
<small>${i + 1} of ${ready.length}</small>
<button data-clip="${next.n}" aria-label="Next clip">${arrow}</button></div>`
      : "";
  const image = media(c, r, "checkout.png");
  return `<section class="reel"><div class="row"><h2>Recording</h2>${controls}</div>
${
  playing
    ? `<video class="poster" autoplay muted controls playsinline poster="${image}" src="${film(c, r)}"></video>`
    : `<button class="poster" data-play="${r.n}" aria-label="Play run ${r.n}"><img src="${image}" alt="The checkout page at the end of run ${r.n}"><span class="play">${play}</span></button>`
}
<div class="row clip-info" aria-live="polite"><span><i class="marker">${r.n}</i>${esc(describe(r.config, c))}</span>
<span class="stamp ${r.outcome}">${esc(outcome(r))}</span><button class="quiet" data-run="${r.n}">Details</button></div>
${fail && fix ? `<div class="compare"><button data-play="${fail.n}">Watch failure</button><button data-play="${fix.n}">Watch fix in lab</button><button data-compare="${fail.n},${fix.n}">Side by side</button></div>` : ""}</section>`;
}
function cartRows(c) {
  const { selection, totals } = c.baseline;
  return [
    ["Product", selection.name],
    ["Coupon", selection.coupon || "None applicable · checkout only"],
    [selection.coupon ? "Before coupon" : "Cart total", totals.before],
    ...(selection.coupon ? [["Discount", totals.discount]] : []),
    ["Order total", totals.receipt],
  ]
    .map(
      ([label, value]) =>
        "<div><dt>" + label + "</dt><dd>" + esc(value) + "</dd></div>",
    )
    .join("");
}
const cartSummary = (c) =>
  c.baseline
    ? `<section class="cart"><h2>Test purchase</h2><dl class="cart-summary">${cartRows(c)}</dl></section>`
    : "";
const receipt = (c) =>
  `<div class="desk"><div class="slip"><strong>${esc(c.baseline.selection.store || "Your shop")}</strong><span>Test purchase in the lab</span><dl class="cart-summary">${cartRows(c)}</dl><em>${tick}Order received</em></div></div>`;
// Four plain steps for someone watching a case they just opened.
function phases(c) {
  const at = /^(Writing|Filing)/.test(c.stage)
    ? 3
    : c.runs.some((r) => !["Control", "Latest"].includes(r.config)) ||
        c.stage === "Ranking the suspects"
      ? 2
      : c.runs.length
        ? 1
        : 0;
  return `<div class="desk"><ol class="steps">${[
    ["Copy the shop", "A fresh copy goes into the sealed lab."],
    ["Try to buy", "A real browser goes through checkout."],
    ["Question the suspects", "Plugin changes are undone one at a time."],
    ["Write the verdict", "Videos and results are filed."],
  ]
    .map(
      ([name, text], n) =>
        `<li class="${n < at ? "done" : n === at ? "now" : ""}"><b>${name}</b><span>${text}</span></li>`,
    )
    .join("")}</ol></div>`;
}
function backupTime(name) {
  const stamp = /^(\d{4})(\d\d)(\d\d)T(\d\d)(\d\d)(\d\d)Z/.exec(name);
  if (!stamp) return "";
  const [, y, m, d, hh, mm, ss] = stamp;
  return fmt(y + "-" + m + "-" + d + "T" + hh + ":" + mm + ":" + ss + "Z");
}
// The finding in everyday words. The verifier's exact wording stays in the notes.
function plain(c) {
  const guilty = c.cards.filter((k) => k.status === "guilty");
  if (c.verdict === "solved" && guilty.length === 1 && proven(c)) {
    const [k] = guilty;
    const name = pretty(k.slug);
    const what =
      k.change === "added"
        ? name + " was added"
        : k.change === "content"
          ? "files in " + name + " changed"
          : name + " went from " + k.old + " to " + k.new;
    return (
      "Checkout stopped working after " +
      what +
      ". Undoing that change made it work again, twice."
    );
  }
  if (c.verdict === "solved" && guilty.length === 2 && c.interaction_verified)
    return "Checkout breaks when both changes are in place. Undoing either one made it work again, twice.";
  const latest = c.runs.filter((r) => r.config === "Latest");
  if (
    ["healthy", "could not reproduce"].includes(c.verdict) &&
    c.baseline &&
    latest.length === 2 &&
    latest.every((r) => r.outcome === "pass")
  ) {
    const { selection, totals } = c.baseline;
    return (
      "Whodunit bought “" +
      selection.name +
      "” twice" +
      (selection.coupon ? " with a coupon" : "") +
      ". Both orders went through at " +
      totals.receipt +
      "."
    );
  }
  return c.detail || progress(c);
}
// One line that says what happened, used wherever a case is listed.
function headline(c) {
  const culprits = c.cards
    .filter((k) => k.status === "guilty")
    .map((k) => pretty(k.slug));
  return c.verdict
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
        healthy: "Checkout works",
        "could not reproduce": "No problem found",
        explained: "The answer is in the store data",
        inconclusive: "No clear culprit",
        unsupported: "Outside what Whodunit tests",
      }[c.verdict] || "Review results"
    : c.stage === "Ranking the suspects"
      ? "Ranking the suspects…"
      : "Investigating…";
}
function report(c, clip) {
  const closed = Boolean(c.verdict);
  const caption =
    c.scenario_origin && !c.workspace
      ? "Scenario · " + esc(c.scenario_origin) + " · Isolated catalog replay"
      : c.workspace && c.source === "backup"
        ? esc(c.complaint)
        : c.source === "backup"
          ? "You asked for a check"
          : c.source === "nightly"
            ? "Nightly check"
            : "“" + esc(c.complaint) + "”";
  const tone =
    c.verdict === "healthy" || c.verdict === "could not reproduce"
      ? "success"
      : ["solved", "explained"].includes(c.verdict)
        ? "finding"
        : !closed
          ? "running"
          : "review";
  const suspects = c.cards.length > 0;
  const ready = c.runs.some(watchable);
  const scene = suspects
    ? lineup(c)
    : !closed
      ? phases(c)
      : c.baseline && tone === "success"
        ? receipt(c)
        : "";
  const pair = comparison(c);
  const fix = c.workspace && state.store?.fix?.case === c.id;
  const time = !closed
    ? "Up to " + (c.budget || 12) + " checkouts"
    : c.stage !== "Complete"
      ? c.stage
      : !ready
        ? "No checkout attempted"
        : c.elapsed_s
          ? (c.verdict === "solved" ? "Solved in " : "Took ") +
            Math.round(c.elapsed_s) +
            "s"
          : c.stage;
  const intro = `<article class="sheet ${tone}${scene ? "" : " plain"}"><div class="verdict">
<div class="quote">${caption}<time>${fmt(c.started)}</time></div><h2>${esc(headline(c))}</h2><p>${esc(plain(c))}</p>
<div class="next">${fix ? `<a class="dark" target="_blank" rel="noopener noreferrer" href="${esc(shopAdmin())}">Review the fix in WordPress</a>` : ""}${pair ? `<button class="${fix ? "" : "dark"}" data-compare="${pair[0].n},${pair[1].n}">${play}Watch it break and work</button>` : ready && closed ? `<button class="dark" data-play="${clipOf(c).n}">${play}Watch the recording</button>` : ""}<button id="ask-case">Ask about this case</button></div>
<div class="facts"><span>${shield}Lab-only checkouts</span><span>${esc(time)}</span></div></div>${scene}</article>`;
  const list = suspects
    ? `<section class="lineup"><div class="row"><h2>Suspects</h2><small>${c.cards.length} ${c.cards.length === 1 ? "plugin change" : "plugin changes"}</small></div>${byRank(
        c,
      )
        .map((k) => suspect(k, c))
        .join("")}</section>`
    : "";
  const cart = suspects || tone !== "success" ? cartSummary(c) : "";
  const fixes = remedies(c);
  const reel = evidence(c, clip);
  const stack = (...parts) => {
    const html = parts.join("");
    return html && `<div class="stack">${html}</div>`;
  };
  // A long list of suspects needs more on the other side to stay level.
  const crowd = c.cards.length > 2;
  const aside = suspects && crowd && !fixes;
  const columns = suspects
    ? crowd
      ? [stack(reel, cart), stack(list, fixes || caseNotes(c, true))]
      : [reel, stack(list, cart, fixes)]
    : [reel, stack(cart, fixes)];
  const pairs = columns.filter(Boolean);
  // With nothing else beside the recording, the notes take that place.
  const beside = aside || (pairs.length === 1 && !!reel);
  if (beside && !aside) pairs.push(caseNotes(c, true));
  return `<div class="grid">${intro}${proof(c, clip)}${pairs.length ? `<div class="pairs${pairs.length === 1 ? " one" : ""}">${pairs.join("")}</div>` : ""}${beside ? "" : caseNotes(c, closed && !reel)}</div>`;
}
function caseNotes(c, open = false) {
  const snapshot = c.backups || [];
  const links = [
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
    shelf(c, c.box, c.archived ? "View evidence in Box" : "Filing in Box"),
  ].join("");
  // Internal copy names mean nothing to an owner. Show when the copy was made.
  const events = (c.events || [])
    .filter((s) => !s.includes("drafted"))
    .map((s) =>
      s
        .replace(/ in check \d{8}T\d{6}Z-\w+/, "")
        .replace(
          /\d{8}T\d{6}Z-[\w.]+/g,
          (name) => "the copy from " + backupTime(name),
        ),
    );
  return (
    `<details class="notes record"${open ? " open" : ""}><summary><span>` +
    "Case notes<small>" +
    esc(c.model || "Checking…") +
    "</small></span>" +
    arrow +
    "</summary>" +
    (c.verdict && c.detail ? "<p>" + esc(c.detail) + "</p>" : "") +
    (events.length
      ? "<ul>" + events.map((s) => "<li>" + esc(s) + "</li>").join("") + "</ul>"
      : "<p>" +
        (c.source === "nightly"
          ? "Scheduled check on the latest store backup."
          : "Owner requested a checkout check.") +
        "</p>") +
    (c.note_source === "verifier" &&
    c.note &&
    c.verdict !== "could not reproduce"
      ? "<p>" + esc(c.note) + "</p>"
      : "") +
    (links ? '<div class="links">' + links + "</div>" : "") +
    "<h3>How the test works</h3>" +
    (c.direct
      ? "<p>The browser tests this backup twice without changing its plugins. Both orders must pass with the same cart and receipt totals before this backup can be used as a reference.</p>"
      : c.baseline
        ? "<p>Every attempt uses the latest data. The lab first undoes all updates and checks out twice, then tries the same cart on the latest plugins and compares each total.</p>"
        : "<p>Each attempt runs on an isolated store copy with a fictional guest and cash on delivery.</p>") +
    (c.direct
      ? ""
      : "<p>If the latest checkout fails twice, the lab undoes changes one at a time and keeps the latest orders.</p>") +
    "</details>"
  );
}
function remedies(c) {
  if (c.workspace) return shopNote(c);
  if (c.scenario_origin)
    return '<section class="notes"><h2>Scenario replay</h2><p>General coupon rules and virtual products on a clean lab database. This result cannot verify the original checkout, site configuration or order preservation. No repair access.</p></section>';
  if (c.verdict !== "solved" || !c.validated_alternatives?.length) return "";
  return (
    '<section class="notes repair"><h2>The fix that worked in the lab</h2>' +
    c.validated_alternatives
      .map(
        (a) =>
          "<p><b>" +
          esc(pretty(a.slug)) +
          "</b>, " +
          (a.to
            ? a.to === a.from
              ? "earlier files of " + esc(a.to)
              : "back from " + esc(a.from) + " to " + esc(a.to)
            : "removed") +
          ". Checkout worked in runs " +
          esc(a.trials.join(" and ")) +
          ".</p>" +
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
    "</section>"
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
    : $("store").textContent;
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
        `<button data-id="${esc(c.id)}" title="${esc(c.complaint)}" class="${c.id === selected ? "active" : ""}"><span class="dot ${esc(c.verdict || "running")}"></span><span>${esc(headline(c))}<small>${esc(
          replay(c)
            ? "Scenario"
            : fmt(c.started)
                .replace(/ \d{4}, /, ", ")
                .replace(" IST", ""),
        )}</small></span></button>`,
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
  $("health").hidden = !!selected;
  $("condition").textContent =
    {
      "Checkout passed": "Checkout works",
      "Checkout failed": "Checkout is broken",
      "Needs review": "Needs your attention",
      "Check overdue": "Check is overdue",
      "Checking checkout": "Checking now",
    }[h.state] || h.state;
  $("verified").innerHTML = h.last_pass
    ? fmt(h.last_pass)
        .split(", ")
        .map((part) => "<span>" + esc(part) + "</span>")
        .join(" ")
    : "Not yet";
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
    state.cases.find((c) => !replay(c) && c.baseline)?.baseline.selection
      .store ||
    "WooCommerce store";
  pairing();
  $("backup").hidden = !!state.mine;
  $("backup").disabled = state.busy || state.readonly || replay(current);
  $("backup").title = state.readonly
    ? "Read-only evidence copy"
    : "Save a fresh snapshot in Box and check it in the isolated lab";
  $("backup-label").textContent =
    state.busy && state.cases.some((c) => c.source === "backup" && !c.verdict)
      ? "Checking…"
      : "Check now";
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
    ? "Nightly check: " + (p.verdict || "running")
    : "No nightly check yet";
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
          `<button class="file" data-id="${esc(c.id)}"><span class="dot ${esc(c.verdict || "running")}"></span><span><b>${esc(headline(c))}</b><small>${esc(nameOf(c))}, ${fmt(c.started)}${replay(c) ? ", " + esc(c.scenario_origin) : ""}</small>${c.source === "owner" ? `<q>${esc(c.complaint)}</q>` : ""}</span></button>`,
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
const shopAdmin = () =>
  (state.store?.origin || "") + "wp-admin/tools.php?page=whodunit";
function shopNote(c) {
  const fix = state.store?.fix;
  return (
    '<section class="notes repair"><h2>' +
    (fix?.case === c.id
      ? "The fix that worked in the lab"
      : "What was tested") +
    "</h2>" +
    (fix?.case === c.id
      ? "<p><b>" +
        esc(pretty(fix.slug)) +
        "</b>, back from " +
        esc(fix.from) +
        " to " +
        esc(fix.to) +
        "." +
        '</p><p>Put the earlier version back from your own WordPress. Whodunit then checks the shop again.</p><p><a target="_blank" rel="noopener noreferrer" href="' +
        esc(shopAdmin()) +
        '">Review the fix in WordPress ↗</a></p>'
      : "") +
    "<p>Your plugins and theme, with your public products and general discounts. Orders, customers, plugin settings, payment providers and other WordPress versions are not part of this test.</p></section>"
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
  $("invite").hidden = !!store;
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
  $("backup-label").textContent = "Starting…";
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
<video autoplay muted controls playsinline poster="${media(current, r, "checkout.png")}" src="${film(current, r)}"></video></figure>`;
  };
  $("screen").innerHTML =
    `<small>Same cart, same data</small><h2>Broken and fixed, side by side</h2><div class="sidebyside">${clip(failed, "Failed", "fail")}${clip(fixed, "Passed", "pass")}</div>`;
  $("player").showModal();
}
// Swap the recording in place and mark its run, without redrawing the case.
function show(control, n) {
  const direction = control.getAttribute("aria-label");
  const playing = control.dataset.play !== undefined;
  const board = $("board");
  for (const run of board.querySelectorAll(".run"))
    if (Number(run.dataset.clip) === n)
      run.setAttribute("aria-current", "true");
    else run.removeAttribute("aria-current");
  board.querySelector(".reel").outerHTML = evidence(current, n, playing);
  const reel = board.querySelector(".reel");
  if (control.matches(".paging button"))
    reel
      .querySelector('[aria-label="' + direction + '"]')
      .focus({ preventScroll: true });
  const { top, bottom } = reel.getBoundingClientRect();
  if (top < 0 || bottom > window.innerHeight)
    reel.scrollIntoView({ block: "center", behavior: "smooth" });
}
$("board").onclick = (e) => {
  if (e.target.closest("#ask-case")?.id === "ask-case")
    return $("assistant").click();
  const control = e.target.closest("[data-clip],[data-play]");
  const clip = control?.dataset.play ?? control?.dataset.clip;
  if (clip !== undefined) return show(control, Number(clip));
  const pair = e.target.closest("[data-compare]")?.dataset.compare;
  if (pair) return compare(...pair.split(",").map(Number));
  const b = e.target.closest("[data-run]");
  if (!b) return;
  const r = current.runs.find((x) => x.n === Number(b.dataset.run));
  $("screen").innerHTML =
    "<small>Run " +
    r.n +
    ", attempt " +
    r.attempt +
    "</small><h2>" +
    esc(describe(r.config, current)) +
    " " +
    (r.outcome === "pass" ? "passed" : "failed") +
    "</h2>" +
    '<video autoplay muted controls playsinline poster="' +
    media(current, r, "checkout.png") +
    '" src="' +
    film(current, r) +
    '"></video>' +
    "<p>Started from a clean copy in " +
    r.restore_s +
    "s and took " +
    Math.round(r.seconds) +
    "s in total." +
    (r.totals?.receipt ? " Order total " + esc(r.totals.receipt) + "." : "") +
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
