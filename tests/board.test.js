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
    readFileSync(join(__dirname, "../static/board.js"), "utf8"),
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
  assert.deepEqual(urls, ["/api/backup-and-check", "/api/board"]);
  assert.match(page.board.innerHTML, /On-demand backup and checkout/);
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
  assert.match(html, /Lab-only checkouts/);
});

test("actual model and trial ids are shown in the repair review", () => {
  const c = sample();
  c.model = "OpenRouter / a/real-model";
  c.validated_alternatives = [
    { slug: "<a>", from: "3", to: "2", trials: [5, 6] },
  ];
  const page = board(c);
  assert.match(page.board.innerHTML, /a\/real-model/);
  assert.match(page.board.innerHTML, /&lt;a&gt;/);
  assert.match(page.board.innerHTML, /Passed trials 5, 6/);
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
  const code = readFileSync(join(__dirname, "../static/board.js"), "utf8");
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
  assert.equal(page.previous.hidden, true);
  assert.match(page.board.innerHTML, /No cases yet/);
  assert.doesNotMatch(page.board.innerHTML, /Passed/);
});

test("a report without recordings omits the player and keeps notes collapsible", () => {
  const c = sample();
  c.runs = [{ n: 1, outcome: "unavailable", config: "Latest" }];
  const html = board(c).board.innerHTML;
  assert.doesNotMatch(html, /class="reel"|class="score"/);
  assert.match(html, /No checkout attempted/);
  assert.match(html, /<details class="notes record"><summary>/);
});
test("case video opens on the latest failure and offers the verified clip separately", () => {
  const c = sample();
  c.verdict = "solved";
  c.runs = ["Control", "Latest", "Latest", "Revert P1", "Revert P1"].map(
    (config, i) => ({
      n: i + 1,
      config,
      outcome: config === "Latest" ? "fail" : "pass",
      attempt: 1,
    }),
  );
  const html = board(c).board.innerHTML;
  assert.match(html, /class="sheet finding"/);
  assert.match(html, /class="poster" data-run="2"/);
  assert.match(html, /data-run="4">.*Watch fix in lab/);
  assert.match(html, /aria-label="Next runs"/);
  assert.match(html, /data-clip="3" aria-label="Next clip"/);
  assert.match(html, /3 of 5 runs passed/);
});
