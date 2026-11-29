const list = document.getElementById("list");
const drawer = document.getElementById("drawer");
const sent = new Set();
let state = { variant: "control", preview: false, alerts: [] };

function sevCell(sev) {
  if (state.variant === "ranked") return `<span class="badge b-${sev}">${sev}</span>`;
  return `<span class="sev-plain">${sev}</span>`;
}

function render() {
  document.body.classList.toggle("ranked", state.variant === "ranked");
  document.getElementById("count").textContent = state.alerts.length;
  list.innerHTML = state.alerts.map(a => `
    <li class="row r-${a.sev}" data-id="${a.id}">
      <span>${sevCell(a.sev)}</span>
      <span>${a.title}</span>
      <span class="mono">${a.host}</span>
      <span class="mono">${a.user}</span>
      <span class="mono">${a.mitre}</span>
      <span class="mono">${a.src}</span>
      <span class="mono">${a.mins}m</span>
    </li>`).join("");
  const tag = state.preview ? "preview, no events sent" : "live";
  document.getElementById("exp").textContent = `alert_order = ${state.variant} (${tag})`;
}

function openAlert(a, row) {
  row.classList.add("seen");
  document.getElementById("d-sev").textContent = a.sev;
  document.getElementById("d-title").textContent = a.title;
  document.getElementById("d-meta").innerHTML =
    ["host", "user", "mitre", "src"].map(k => `<dt>${k}</dt><dd>${a[k]}</dd>`).join("") +
    `<dt>age</dt><dd>${a.mins} min</dd>`;
  drawer.hidden = false;
  if (state.preview || sent.has(a.id)) return;
  sent.add(a.id);
  fetch("/api/event", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ alert_id: a.id }),
  });
}

list.addEventListener("click", e => {
  const row = e.target.closest(".row");
  if (!row) return;
  openAlert(state.alerts.find(a => a.id === row.dataset.id), row);
});
document.getElementById("close").onclick = () => { drawer.hidden = true; };
setInterval(() => { document.getElementById("clock").textContent = new Date().toLocaleTimeString(); }, 1000);

const prev = new URLSearchParams(location.search).get("preview");
fetch("/api/alerts" + (prev ? `?preview=${prev}` : ""))
  .then(r => r.json())
  .then(d => { state = d; render(); });
