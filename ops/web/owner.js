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
  if (data.desktop && !desktopStarted) {
    desktopStarted = true;
    el("workspace").hidden = el("delivery").hidden = false;
    el("manual").hidden = true;
    el("review").parentElement.hidden = true;
    refreshOwner();
  }
  el("org").textContent = data.org + " · whodunit-store";
  el("step").textContent = data.step || "";
  record = data.record;
  el("confirm").checked = false;
  el("record").hidden = !record;
  if (record) {
    el("case").value = record.case;
    el("slug").value = record.slug;
    el("phase").textContent = record.phase;
    el("phase").classList.toggle(
      "warning",
      !["verified", "restored checkout passed"].includes(record.phase),
    );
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
          record.phase === "manual intervention" &&
            "Verification stopped. Keep maintenance mode on and review the journal.",
        ]
          .filter(Boolean)
          .join(" · ");
    if (record.preserved_orders != null && record.database_unchanged)
      el("health").textContent +=
        " · " + record.preserved_orders + " matching orders";
    if (pending && record.orders != null)
      el("health").textContent +=
        " · " + record.orders + " orders in current snapshot";
  }
  buttons();
  if (busy) setTimeout(read, 1500);
  else if (desktopStarted && record) refreshOwner();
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

let desktopStarted = false,
  enabled = false,
  timer,
  lastFeed;
async function desktopAction(choice) {
  const r = await fetch("/desktop/" + choice, {
    method: "POST",
    headers: { "X-Whodunit": "owner" },
  });
  if (!r.ok) {
    el("recent").textContent = (await r.json()).detail;
    return;
  }
  if (choice === "quit") {
    clearTimeout(timer);
    el("delivery").textContent =
      "Owner app closed. Desktop monitoring stopped.";
    el("workspace").hidden = el("review").parentElement.hidden = true;
    return;
  }
  await refreshOwner();
}
el("refresh").onclick = () => desktopAction("refresh");
el("quit").onclick = () => desktopAction("quit");
el("preference").onclick = () => desktopAction(enabled ? "disable" : "enable");
function openItem(item) {
  if (busy) return;
  el("case").value = item.case;
  el("slug").value = item.slug;
  el("review").parentElement.hidden = false;
  el("record").hidden = true;
  el("review").textContent = item.phase
    ? "Repair journal"
    : "Review proposed repair";
  el("review").scrollIntoView({ block: "center" });
  send(item.phase ? "status" : "prepare");
}
async function refreshOwner() {
  clearTimeout(timer);
  try {
    const r = await fetch("/desktop");
    if (!r.ok) throw Error();
    const data = await r.json();
    enabled = data.enabled;
    el("preference").textContent = enabled ? "Disable" : "Enable";
    el("recent").textContent = data.jobs
      .slice(0, 2)
      .map((j) => j.slug + " · " + j.status + " · " + j.step)
      .join(" | ");
    el("outbox").textContent =
      data.notifications
        .map((n) => n.stamp + " UTC · " + n.kind + " · " + n.status)
        .join("\n") || "No desktop deliveries yet.";
    el("summary").textContent =
      data.error ||
      (data.feed
        ? data.feed.state + " · Private demo store"
        : "Reading the private agent…");
    el("summary").classList.toggle(
      "warning",
      !!data.error || data.feed?.state !== "Checkout passed",
    );
    const list = [...(data.feed?.cases || [])];
    for (const job of data.jobs) {
      if (job.status === "complete") continue;
      const proposal = list.find((item) => item.case === job.id);
      if (proposal) proposal.phase = "Read journal";
      else list.push({ case: job.id, slug: job.slug, phase: "Read journal" });
    }
    if ((data.feed || list.length) && lastFeed !== JSON.stringify(list)) {
      lastFeed = JSON.stringify(list);
      el("proposals").replaceChildren();
      if (!list.some((item) => !item.phase || item.phase === "pending")) {
        const note = document.createElement("p");
        note.textContent = list.length
          ? "No new eligible repair. Previous decisions are available below."
          : "No eligible repair to review.";
        el("proposals").append(note);
      }
      for (const item of list) {
        const button = document.createElement("button");
        button.className = "item";
        button.textContent =
          item.slug +
          " " +
          (item.from ? item.from + " → " + item.to : "") +
          " · #" +
          item.case.slice(-4).toUpperCase() +
          " · " +
          (item.phase || "Review proposal");
        button.disabled = busy;
        button.onclick = () => openItem(item);
        el("proposals").append(button);
      }
      const linked = list.find(
        (row) => row.case === caseId && row.slug === slug,
      );
      if (linked && !busy && el("review").parentElement.hidden && linked.phase)
        openItem(linked);
    }
  } catch {
    el("summary").textContent =
      "Owner service unavailable. Reopen the owner app.";
  }
  timer = setTimeout(refreshOwner, 4000);
}
read();
