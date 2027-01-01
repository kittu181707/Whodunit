const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// Render the same board functions as the browser, without fetching a real case.
function board(report, flags = {}, request) {
  const elements = {};
  const document = {
    getElementById(id) {
      return (elements[id] ??= { showModal() {} });
    },
    querySelectorAll() {
      return [];
    },
    addEventListener() {},
  };
  const ctx = vm.createContext({
    document,
    testCase: report,
    flags,
    request,
    clearTimeout,
    fetch: () => new Promise(() => {}),
  });
  vm.runInContext(
    readFileSync(join(__dirname, "../agent/static/board.js"), "utf8"),
    ctx,
  );
  vm.runInContext(
    "if(request) fetch = request; state = {cases: [testCase], ...flags}; render()",
    ctx,
  );
  return elements;
}

function sample() {
  return {
    id: "unit",
    source: "owner",
    started: 0,
    stage: "Complete",
    verdict: "inconclusive",
    cards: [],
    runs: [],
    complaint: "Discount refused",
    baseline: {
      selection: {
        store: "Stationery & more",
        name: "<Ink>",
        coupon: "sea&sand",
      },
      totals: {
        before: "44,00 EUR",
        discount: "-4,00 EUR",
        total: "40,00 EUR",
        receipt: "40,00 EUR",
      },
    },
  };
}

test("case notes escape product and coupon and show the observed totals", () => {
  const page = board(sample());
  assert.equal(page.store.textContent, "Stationery & more");
  for (const text of [
    "&lt;Ink&gt;",
    "sea&amp;sand",
    "44,00 EUR",
    "-4,00 EUR",
    "40,00 EUR",
  ]) {
    assert.ok(page.board.innerHTML.includes(text), text);
  }
  assert.doesNotMatch(page.board.innerHTML, /<Ink>/);
});

test("checkout only has no invented discount and older cases have no invented cart", () => {
  const report = sample();
  report.baseline.selection.coupon = null;
  report.baseline.totals = {
    before: "JPY 12",
    receipt: "JPY 12",
    total: "JPY 12",
  };
  const html = board(report).board.innerHTML;
  assert.match(html, /checkout only/);
  assert.doesNotMatch(html, /Receipt discount/);
  delete report.baseline;
  assert.doesNotMatch(board(report).board.innerHTML, /cart-summary/);
});

test("failed attempt shows observed and control amounts together", () => {
  const report = sample();
  report.runs.push({
    n: 1,
    attempt: 1,
    config: "Latest",
    outcome: "fail",
    step: "Check total",
    steps: [],
    totals: { total: "43,00 EUR" },
  });
  const page = board(report);
  page.board.onclick({
    target: { closest: () => ({ dataset: { run: "1" } }) },
  });
  assert.match(
    page.screen.innerHTML,
    /expected 40,00 EUR · observed 43,00 EUR/,
  );
});

test("completed passing reports show the verifier finding alone", () => {
  const report = sample();
  report.verdict = "could not reproduce";
  report.note = "Misleading model draft";
  report.cards = [{ slug: "one", status: "pending", id: "P1" }];
  const html = board(report).board.innerHTML;
  assert.doesNotMatch(html, /Misleading model draft/);
  assert.match(html, /No finding/);
});

test("a connected shop keeps its own view, fix and wording", () => {
  const shop = {
    ...sample(),
    id: "20270101T000000Z-abcd",
    source: "backup",
    complaint: "Plugins changed",
    workspace: "a1",
    scenario_origin: "https://shop.example/",
    backups: ["1", "2"],
    verified_by: "case",
  };
  const page = board(shop, {
    mine: true,
    store: {
      state: "ready",
      name: "<Shop>",
      origin: "https://shop.example/",
      health: "Checkout failed",
      fix: { case: shop.id, slug: "guest-offers", from: "1.1", to: "1.0" },
    },
  });
  const html = page.board.innerHTML;
  assert.match(html, /Guest Offers<\/b>, back from 1\.1 to 1\.0/);
  assert.match(html, /shop\.example\/wp-admin\/tools\.php\?page=whodunit/);
  assert.doesNotMatch(html, /app\.box\.com|Scenario replay/);
  assert.equal(page.backup.hidden, true);
  assert.equal(page.open.disabled, false);
  assert.doesNotMatch(page.pair.innerHTML, /<Shop>/);
});

test("backup action is unavailable for offline reviews and during a case", async () => {
  for (const flags of [{ readonly: true }, { busy: true }]) {
    const page = board(sample(), flags, () => assert.fail("duplicate backup"));
    assert.equal(page.backup.disabled, true);
    await page.backup.onclick();
  }
});

test("a single button click submits only a fixed action and selects its case", async () => {
  const urls = [];
  const fresh = {
    ...sample(),
    id: "new",
    source: "backup",
    verified_by: "case",
    backups: ["1", "2"],
  };
  const page = board(sample(), {}, async (url, options) => {
    urls.push(url);
    if (options) {
      assert.equal(options.method, "POST");
      assert.equal(options.headers["X-Whodunit"], "board");
      assert.equal(options.body, undefined);
    }
    return {
      ok: true,
      json: async () =>
        options
          ? { id: fresh.id }
          : { cases: [sample(), fresh], busy: false, readonly: false },
    };
  });
  await Promise.all([page.backup.onclick(), page.backup.onclick()]);
  assert.deepEqual(urls, ["/api/backup-and-check", "/api/board?mine=0"]);
  assert.match(page.board.innerHTML, /You asked for a check/);
  assert.match(page.board.innerHTML, /Verified backup/);
  assert.equal(page.backup.disabled, false);
});

test("a rejected backup displays an error without starting an investigation", async () => {
  const report = sample();
  const page = board(report, {}, async (url, options) =>
    options
      ? { ok: false, json: async () => ({ detail: "Already running" }) }
      : {
          ok: true,
          json: async () => ({ cases: [report], busy: false, readonly: false }),
        },
  );
  await page.backup.onclick();
  assert.equal(page["backup-error"].textContent, "Already running");
  assert.equal(page["backup-error"].hidden, false);
  assert.equal(page.backup.disabled, false);
});

test("verified and latest backup links identify their snapshot times", () => {
  const html = board({
    ...sample(),
    source: "backup",
    verified_by: "audit",
    good: "20261228T090100Z-broken",
    current: "20261229T092200Z-current",
    backups: ["555", "777"],
  }).board.innerHTML;
  assert.match(html, /folder\/555[^>]+>Verified backup · 28 Dec/);
  assert.match(html, /folder\/777[^>]+>Latest backup · 29 Dec/);
});

test("actual model and trial ids are shown in the repair review", () => {
  const c = sample();
  c.verdict = "solved";
  c.model = "OpenRouter / a/real-model";
  c.validated_alternatives = [
    { slug: "<a>", from: "3", to: "2", trials: [5, 6] },
  ];
  const page = board(c);
  assert.match(page.board.innerHTML, /a\/real-model/);
  assert.match(page.board.innerHTML, /&lt;a&gt;/);
  assert.match(page.board.innerHTML, /Checkout worked in runs 5 and 6/);
});
test("owner can ask about checkout evidence without making a new request", async () => {
  const c = sample();
  c.runs = [{ n: 1, config: "Latest", outcome: "error" }];
  const page = board(c);
  page.query = { value: "What was tested?" };
  await page.question.onsubmit({ preventDefault() {} });
  assert.match(page.answer.textContent, /Latest · error/);
});

test("verified receipt reports the checked version and preserved database", () => {
  const c = sample();
  c.verdict = "solved";
  c.validated_alternatives = [
    { slug: "coupon-filter", from: "3", to: "2", trials: [5, 6] },
  ];
  c.repair = {
    phase: "verified",
    slug: "coupon-filter",
    to: "2",
    check: "new-check",
    database_unchanged: true,
    folder: "676",
  };
  const page = board(c);
  assert.match(page.board.innerHTML, /Full database matched/);
  assert.match(page.board.innerHTML, /new-check/);
  assert.match(page.board.innerHTML, /folder\/676/);
});

test("replays cannot operate on a paired store", () => {
  const c = sample();
  c.scenario_origin = "https://shop.example";
  const page = board(c);
  assert.equal(page.backup.disabled, true);
  assert.equal(page.open.disabled, true);
  assert.match(page.board.innerHTML, /No repair access/);
  assert.doesNotMatch(page.board.innerHTML, /owner console/);
});
test("approval only exposed for a migration-free validated change", () => {
  const c = sample();
  c.validated_alternatives = [
    { slug: "any", from: "2", to: "1", trials: [5, 6] },
  ];
  c.verdict = "solved";
  c.cards = [
    {
      id: "P1",
      slug: "any",
      old: "1",
      new: "2",
      status: "guilty",
      migration: false,
    },
  ];
  assert.match(board(c).board.innerHTML, /Review in owner console/);
  assert.doesNotMatch(
    board(c, { readonly: true }).board.innerHTML,
    /Review in owner console/,
  );
  c.cards[0].migration = null;
  assert.doesNotMatch(board(c).board.innerHTML, /Review in owner console/);
});

test("content changes and limited investigations never offer automated maintenance", () => {
  const c = sample();
  c.validated_alternatives = [
    { slug: "bundle", from: "1", to: "1", trials: [5, 6] },
  ];
  c.cards = [
    {
      id: "P1",
      slug: "bundle",
      change: "content",
      old: "1",
      new: "1",
      migration: null,
      status: "guilty",
    },
  ];
  const markup = board(c).board.innerHTML;
  assert.match(markup, /File changes at 1/);
  assert.doesNotMatch(markup, /Review in owner console/);
  c.cards[0].migration = false;
  c.cards[0].new = c.validated_alternatives[0].from = "2";
  for (const key of ["partial_search", "synthetic", "published_reproduction"]) {
    assert.doesNotMatch(
      board({ ...c, [key]: true }).board.innerHTML,
      /Review in owner console/,
    );
  }
});

test("only a displayed notification counts as delivered", () => {
  const notices = [];
  const saved = new Map();
  const label = {};
  const context = vm.createContext({
    Notification: class {
      constructor(title, opts) {
        notices.push(this);
        this.title = title;
        this.tag = opts.tag;
      }
    },
    localStorage: { setItem: (name, value) => saved.set(name, value) },
    $: () => label,
  });
  const code = readFileSync(join(__dirname, "../agent/static/board.js"), "utf8");
  vm.runInContext(
    code.slice(
      code.indexOf("let pendingAlert"),
      code.indexOf("function summary()"),
    ),
    context,
  );
  const notify = () =>
    context.notifyOwner({ alert: "case", state: "Checkout failed" });
  notify();
  notify();
  assert.equal(notices.length, 1);
  assert.equal(notices[0].tag, "case");
  notices[0].onerror();
  assert.equal(saved.has("alert-seen"), false);
  notify();
  assert.match(notices[1].title, /Checkout failed/);
  notices[1].onshow();
  assert.equal(saved.get("alert-seen"), "case");
});

test("legacy free-text drafts are hidden on failed cases", () => {
  const c = sample();
  c.note = "Unverified model draft";
  assert.doesNotMatch(board(c).board.innerHTML, /Unverified model draft/);
  c.note_source = "verifier";
  c.note = "Of 6 lab attempts, 4 passed and 2 failed.";
  assert.match(board(c).board.innerHTML, /4 passed and 2 failed/);
});

test("opening a paired shop after an import keeps the shop controls available", () => {
  const imported = {
    ...sample(),
    id: "newer",
    scenario_origin: "https://another.example",
  };
  const shop = { ...sample(), id: "paired" };
  const page = board(imported, {
    cases: [imported, shop],
    store_url: "https://shop.example",
    readonly: false,
    busy: false,
  });
  assert.equal(page.backup.disabled, false);
  assert.equal(page.open.disabled, false);
  assert.doesNotMatch(page.board.innerHTML, /Isolated catalog replay/);
});

test("recent checkout history counts only distinct paired Latest attempts", () => {
  const c = sample();
  c.runs = [
    { n: 1, attempt: 1, config: "Control", outcome: "pass" },
    { n: 2, attempt: 1, config: "Latest", outcome: "fail" },
    { n: 3, attempt: 2, config: "Latest", outcome: "pass" },
    { n: 4, attempt: 1, config: "Revert P1", outcome: "pass" },
    { n: 5, attempt: 3, config: "Latest", outcome: "error" },
  ];
  const other = { ...c, id: "other", scenario_origin: "https://other.example" };
  const page = board(c, { cases: [other, c], patrol: c });
  const bars = page.bars.innerHTML;
  assert.equal(bars.match(/<button/g).length, 2);
  assert.doesNotMatch(bars, /other|Control|Revert|error/);
  assert.match(bars, /class="fail".*class="pass"/);
  assert.match(page.board.innerHTML, /3 of 5 runs passed/);
});
test("archive filters case-insensitively, escapes complaints and handles empty results", () => {
  const c = sample();
  c.complaint = "<broken>";
  c.cards = [{ slug: "one-two", status: "pending" }];
  const page = board(c);
  page.filter.value = "One Two";
  page.filter.oninput();
  assert.match(page.files.innerHTML, /&lt;broken&gt;/);
  page.filter.value = "missing";
  page.filter.oninput();
  assert.match(page.files.innerHTML, /No matching cases/);
});
test("empty workspace hides history and avoids invented trial counts", () => {
  const page = board(null, { cases: [], health: { state: "No check yet" } });
  assert.equal(page.checks.hidden, true);
  assert.equal(page.latest.hidden, true);
  assert.equal(page.condition.textContent, "Ready for the first check");
  assert.equal(page.verified.textContent, "");
  assert.equal(page.board.innerHTML, "");
});

test("a report without recordings omits the player and opens on its notes", () => {
  const c = sample();
  c.runs = [{ n: 1, outcome: "unavailable", config: "Latest" }];
  const html = board(c).board.innerHTML;
  assert.doesNotMatch(html, /class="reel"|class="score"/);
  assert.match(html, /No checkout attempted/);
  assert.match(
    html,
    /role="tabpanel" id="panel-notes" aria-labelledby="tab-notes">/,
  );
});
test("case video opens on the latest failure and offers the verified clip separately", () => {
  const c = sample();
  c.verdict = "solved";
  c.cards = [{ slug: "any", status: "guilty", id: "P1", old: "1" }];
  c.validated_alternatives = [
    { slug: "any", from: "2", to: "1", trials: [4, 5] },
  ];
  c.runs = ["Control", "Latest", "Latest", "Revert P1", "Revert P1"].map(
    (config, i) => ({
      n: i + 1,
      config,
      outcome: config === "Latest" ? "fail" : "pass",
      reverted: config === "Revert P1" ? ["any"] : [],
      attempt: 1,
    }),
  );
  const html = board(c).board.innerHTML;
  assert.match(html, /class="sheet finding"/);
  const clips = [...html.matchAll(/class="poster" data-run="(\d)"/g)];
  assert.deepEqual(
    clips.map((m) => m[1]),
    ["2", "4"],
  );
  assert.match(html, /class="stamp fail">Broken<.*class="stamp pass">Fixed</s);
  const steps = [...html.matchAll(/<li class="(\w+)"><h3>(.*?)<\/h3>/g)];
  assert.deepEqual(
    steps.map(([, tone, name]) => [tone, name]),
    [
      ["pass", "Before the plugin changes"],
      ["fail", "The shop as it is now"],
      ["pass", "Without Any"],
    ],
  );
  assert.match(html, /3 of 5 runs passed/);
});

function lineup(statuses, extra = {}) {
  return {
    ...sample(),
    verdict: "solved",
    cards: statuses.map((status, i) => ({
      id: "P" + (i + 1),
      slug: ["guest-offers", "seo-notes", "<img>"][i],
      old: "1",
      new: "2",
      migration: false,
      motive: "Its changed code touches <coupon> rules.",
      rank: statuses.length - i,
      status,
    })),
    ...extra,
  };
}
test("the culprit is named only when the experiments prove it", () => {
  const heading = (c) =>
    /<div class="quote">.*?<h2>(.*?)<\/h2>/s.exec(board(c).board.innerHTML)[1];
  assert.equal(heading(lineup(["guilty", "cleared"])), "Guest Offers did it");
  assert.equal(
    heading(lineup(["guilty", "guilty"], { interaction_verified: true })),
    "Guest Offers and SEO Notes did it together",
  );
  for (const doubt of [
    { partial_search: true },
    { interaction_verified: false },
  ]) {
    const html = board(lineup(["guilty", "unproven"], doubt)).board.innerHTML;
    assert.doesNotMatch(html, /did it|>Guilty</);
    assert.match(html, /Fix works/);
  }
});
test("suspect cards show rank, motive and alibi and escape plugin text", () => {
  const html = board(lineup(["guilty", "cleared", "cleared"])).board.innerHTML;
  assert.match(html, /touches &lt;coupon&gt; rules/);
  assert.match(html, /Alibi: undoing it was not needed/);
  assert.doesNotMatch(html, /<img>|prime suspect/);
  const live = board(
    lineup(["pending", "testing"], {
      verdict: null,
      stage: "Testing Revert P2 · 1 of 2",
    }),
  ).board.innerHTML;
  assert.match(live, /Trying checkout: Without SEO Notes · 1 of 2/);
  assert.match(live, /Questioning/);
  assert.ok(live.indexOf("SEO Notes</h3>") < live.indexOf("Guest Offers</h3>"));
  assert.match(live, /prime suspect/);
});
test("answers from store data never blame a plugin", () => {
  const cards = lineup(["unproven"]).cards;
  const told = board({
    ...sample(),
    verdict: "explained",
    detail: "Coupon OLD20 expired.",
    cards,
    runs: [{ n: 1, config: "Control", outcome: "explained", attempt: 1 }],
  }).board.innerHTML;
  assert.match(told, /The answer is in the store data/);
  assert.match(told, /Not tested/);
  assert.doesNotMatch(told, /class="score"|class="reel"|Guilty/);
});
test("failure and fix play side by side", () => {
  const c = lineup(["guilty"], {
    validated_alternatives: [
      { slug: "guest-offers", from: "2", to: "1", trials: [3, 4] },
    ],
    runs: ["Latest", "Latest", "Revert P1", "Revert P1"].map((config, i) => ({
      n: i + 1,
      config,
      reverted: i >= 2 ? ["guest-offers"] : [],
      outcome: i >= 2 ? "pass" : "fail",
      attempt: (i % 2) + 1,
      steps: [],
    })),
  });
  const page = board(c);
  assert.match(page.board.innerHTML, /data-compare="1,3"/);
  page.board.onclick({
    target: {
      closest: (s) =>
        s === "[data-compare]" ? { dataset: { compare: "1,3" } } : null,
    },
  });
  assert.equal(page.screen.innerHTML.match(/<video/g).length, 2);
  assert.match(page.screen.innerHTML, /Without Guest Offers/);
  for (const change of [
    { verdict: "inconclusive" },
    { validated_alternatives: [] },
    { validated_alternatives: [{ slug: "guest-offers", trials: [3, 3] }] },
    { runs: c.runs.slice(0, 3) },
    { runs: c.runs.map((r) => (r.n === 4 ? { ...r, outcome: "fail" } : r)) },
    {
      runs: c.runs.map((r) => (r.n === 4 ? { ...r, reverted: ["other"] } : r)),
    },
  ]) {
    const html = board({ ...c, ...change }).board.innerHTML;
    assert.doesNotMatch(html, />Fixed<|data-compare=/);
  }
});

test("the verdict is explained in plain words without hiding the exact finding", () => {
  const solved = board(
    lineup(["guilty", "cleared"], { detail: "Exact <verifier> wording." }),
  ).board.innerHTML;
  assert.match(
    solved,
    /stopped working after Guest Offers went from 1 to 2\. Undoing that change/,
  );
  assert.match(solved, /Exact &lt;verifier&gt; wording/);
  // A pair is only described as one once the interaction was verified.
  const pair = lineup(["guilty", "guilty"], { interaction_verified: true });
  assert.match(board(pair).board.innerHTML, /Undoing either one made it work/);
  pair.interaction_verified = undefined;
  assert.doesNotMatch(board(pair).board.innerHTML, /Undoing either one/);
  // One passing run is not enough to say that checkout works.
  const once = sample();
  once.verdict = "healthy";
  once.detail = "Only one run finished.";
  once.runs = [{ n: 1, config: "Latest", outcome: "pass", attempt: 1 }];
  const html = board(once).board.innerHTML;
  assert.doesNotMatch(html, /Both orders went through/);
  assert.match(html, /<p>Only one run finished/);
});
test("home shows one status, the latest case and nothing else", () => {
  const page = board(lineup(["guilty"]), {
    health: {
      state: "Checkout failed",
      alert: "unit",
      last_pass: "2026-12-30T20:45:00Z",
    },
  });
  assert.equal(page.front.hidden, false);
  assert.equal(page.board.hidden, true);
  assert.equal(page.condition.textContent, "Checkout is broken");
  assert.equal(page.verified.textContent, "last passed 31 Dec, 02:15 am");
  assert.equal(page["latest-label"].textContent, "Guest Offers did it");
  assert.equal(page.complaint.hidden, false);
  page.filter.value = "";
  page.filter.oninput();
  assert.match(page.files.innerHTML, /<b>Guest Offers did it<\/b>/);
  const busy = board(
    { ...sample(), verdict: null, stage: "Creating a store backup in Box" },
    { busy: true },
  );
  assert.equal(busy.complaint.hidden, true);
  assert.equal(busy.follow.hidden, false);
  const fresh = board(null, {
    cases: [],
    mine: true,
    store: { state: "waiting" },
  });
  assert.equal(fresh.condition.textContent, "Waiting for your shop");
  assert.equal(fresh.follow.textContent, "Open store setup");
  // Another shop's private check occupies the lab but is never shown.
  const other = board(sample(), { busy: true });
  assert.equal(other.follow.hidden, true);
  assert.match(other.fresh.textContent, /busy with another shop/);
});
test("a case opens one panel at a time", () => {
  const c = lineup(["guilty", "cleared"]);
  c.runs = [{ n: 1, attempt: 1, config: "Latest", outcome: "pass" }];
  const html = board(c).board.innerHTML;
  const panels = html.match(/role="tabpanel"[^>]*>/g);
  assert.equal(panels.length, html.match(/role="tab"/g).length);
  assert.equal(panels.filter((p) => !p.includes(" hidden")).length, 1);
  assert.match(html, /id="tab-watch"[^>]+aria-selected="true"/);
});
test("notes show dates instead of internal copy names", () => {
  const c = sample();
  c.events = [
    "Selected 20261231T204505Z-current because it passed checkout twice in check 20261231T204502Z-dcf0.",
  ];
  const html = board(c).board.innerHTML;
  assert.match(html, /Selected the copy from 01 Jan 2027, 02:15 am IST/);
  assert.doesNotMatch(html, /T204505Z|dcf0/);
});
