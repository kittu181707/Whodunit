const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { join } = require("node:path");
const { test } = require("node:test");
const vm = require("node:vm");

// Render the same board functions as the browser, without fetching a real case.
function board(report) {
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
    clearTimeout,
    fetch: () => new Promise(() => {}),
  });
  vm.runInContext(
    readFileSync(join(__dirname, "../static/board.js"), "utf8"),
    ctx,
  );
  vm.runInContext("state = {cases: [testCase]}; render()", ctx);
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
