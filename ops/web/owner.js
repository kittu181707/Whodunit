const el = (id) => document.getElementById(id);
const [caseId, slug] = location.hash.slice(1).split("/");
el("case").value = caseId || "";
el("slug").value = slug || "";
let record,
  busy = false;
function buttons() {
  for (const button of document.querySelectorAll("button"))
    button.disabled = busy;
  el("case").disabled = el("slug").disabled = busy;
  el("approve").disabled = el("recover").disabled =
    busy || !el("confirm").checked;
}
function show(data) {
  busy = data.busy;
  el("org").textContent = data.org + " · whodunit-store";
  el("step").textContent = data.step || "";
  record = data.record;
  el("confirm").checked = false;
  el("record").hidden = !record;
  if (record) {
    el("case").value = record.case;
    el("slug").value = record.slug;
    el("phase").textContent = record.phase;
    el("change").textContent =
      record.slug + " · " + record.from + " → " + record.to;
    el("digest").textContent = record.plan;
    el("proof").textContent = record.trials.length
      ? "Failed twice at " +
        record.failure +
        ". Reversion passed trials " +
        record.trials.join(", ") +
        "."
      : "See the case board for trial evidence.";
    const pending = record.phase === "pending",
      recovery = ["switching", "awaiting check", "recovering"].includes(
        record.phase,
      );
    el("decision").hidden = !(pending || recovery);
    el("approve").hidden = el("reject").hidden = !pending;
    el("recover").hidden = !recovery;
    el("health").textContent = pending
      ? "Expires " + new Date(record.expires * 1000).toLocaleString()
      : [
          record.post_check && "Post-check " + record.post_check,
          record.recovery_check && "Recovery check " + record.recovery_check,
          record.database_unchanged === true && "Database unchanged",
        ]
          .filter(Boolean)
          .join(" · ");
  }
  buttons();
  if (busy) setTimeout(read, 1500);
}
async function read() {
  try {
    const r = await fetch("/state");
    if (!r.ok) throw Error();
    show(await r.json());
  } catch {
    el("step").textContent =
      "Connection lost. Reopen the console and read the journal.";
  }
}
async function send(action) {
  if (busy) return;
  const body = {
    case: el("case").value,
    slug: el("slug").value,
    action,
    plan: record?.plan || "",
    confirmed: action === "reject" || el("confirm").checked,
  };
  if (
    ["reject", "approve", "recover"].includes(action) &&
    !confirm(
      action.toUpperCase() +
        " · " +
        record.slug +
        " · " +
        record.from +
        " → " +
        record.to +
        " · " +
        record.case +
        "?",
    )
  )
    return;
  busy = true;
  buttons();
  try {
    const r = await fetch("/decision", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-Whodunit": "owner" },
      body: JSON.stringify(body),
    });
    if (!r.ok) {
      const d = await r.json();
      throw Error(
        typeof d.detail === "string" ? d.detail : "Check the case and plugin.",
      );
    }
    await read();
  } catch (e) {
    el("step").textContent = e.message;
    busy = false;
    buttons();
  }
}
for (const id of ["prepare", "status", "approve", "reject", "recover"])
  el(id).onclick = () => send(id);
for (const id of ["case", "slug"])
  el(id).oninput = () => {
    el("record").hidden = true;
    record = null;
  };
el("confirm").onchange = buttons;
read();
