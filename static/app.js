const FIELDS = [
  "serial_no",
  "date",
  "shift",
  "employee_no",
  "operation_code",
  "machine_no",
  "work_order_no",
  "quantity_produced",
  "time_taken_hours",
];

let currentDocId = null;
let currentRecords = [];

function toast(msg) {
  const el = document.getElementById("toast");
  el.textContent = msg;
  el.classList.add("show");
  setTimeout(() => el.classList.remove("show"), 4000);
}

function showView(name) {
  document.querySelectorAll("[data-view]").forEach((v) => {
    v.classList.toggle("hidden", v.dataset.view !== name);
  });
  document.querySelectorAll("nav button").forEach((b) => {
    b.classList.toggle("active", b.dataset.nav === name);
  });
}

document.querySelectorAll("nav button").forEach((btn) => {
  btn.addEventListener("click", () => {
    const v = btn.dataset.nav;
    showView(v);
    if (v === "history") loadHistory();
    if (v === "dashboard") loadDashboard();
    if (v === "search") runSearch();
  });
});

async function api(path, opts = {}) {
  const r = await fetch(path, {
    headers: { Accept: "application/json", ...(opts.headers || {}) },
    ...opts,
  });
  if (!r.ok) {
    const t = await r.text();
    throw new Error(t || r.statusText);
  }
  if (r.status === 204) return null;
  return r.json();
}

/* Upload */
const dz = document.getElementById("dropzone");
const finput = document.getElementById("file");
const upStatus = document.getElementById("upload-status");
const prev = document.getElementById("preview");

dz.addEventListener("click", () => finput.click());
dz.addEventListener("dragover", (e) => {
  e.preventDefault();
  dz.classList.add("drag");
});
dz.addEventListener("dragleave", () => dz.classList.remove("drag"));
dz.addEventListener("drop", (e) => {
  e.preventDefault();
  dz.classList.remove("drag");
  if (e.dataTransfer.files.length) handleFile(e.dataTransfer.files[0]);
});
finput.addEventListener("change", () => {
  if (finput.files.length) handleFile(finput.files[0]);
});

function handleFile(file) {
  prev.innerHTML = "";
  if (file.type.startsWith("image/")) {
    const img = document.createElement("img");
    img.src = URL.createObjectURL(file);
    prev.appendChild(img);
  } else {
    prev.innerHTML = `<p class="muted">PDF selected: ${file.name}</p>`;
  }
  uploadFile(file);
}

async function uploadFile(file) {
  upStatus.textContent = "Uploading…";
  const fd = new FormData();
  fd.append("file", file);
  try {
    const res = await api("/api/uploads", { method: "POST", body: fd });
    upStatus.textContent = `Queued document #${res.id}. Extracting with Gemini…`;
    pollDocument(res.id);
  } catch (e) {
    upStatus.textContent = "Upload failed: " + e.message;
    toast(e.message);
  }
}

async function pollDocument(id) {
  for (let i = 0; i < 120; i++) {
    await new Promise((r) => setTimeout(r, 2000));
    try {
      const doc = await api(`/api/documents/${id}`);
      if (doc.status === "ready") {
        upStatus.textContent = `Ready — ${doc.records.length} row(s) extracted.`;
        toast("Extraction complete");
        openDocument(id);
        showView("review");
        return;
      }
      if (doc.status === "failed") {
        upStatus.textContent = "Failed: " + (doc.error_message || "unknown");
        toast("Extraction failed");
        return;
      }
      upStatus.textContent = `Status: ${doc.status}…`;
    } catch (e) {
      upStatus.textContent = e.message;
      return;
    }
  }
  upStatus.textContent = "Timed out waiting for extraction.";
}

/* History */
async function loadHistory() {
  const tb = document.querySelector("#history-table tbody");
  tb.innerHTML = "<tr><td colspan='6'>Loading…</td></tr>";
  try {
    const rows = await api("/api/documents");
    tb.innerHTML = "";
    rows.forEach((d) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${d.id}</td>
        <td>${escapeHtml(d.original_filename)}</td>
        <td><span class="status-pill status-${d.status}">${d.status}</span></td>
        <td>${d.record_count}</td>
        <td>${d.needs_review_count}</td>
        <td><button class="btn btn-secondary" data-open="${d.id}">Open</button></td>
      `;
      tb.appendChild(tr);
    });
    tb.querySelectorAll("[data-open]").forEach((b) => {
      b.addEventListener("click", () => openDocument(Number(b.dataset.open)));
    });
    if (!rows.length) tb.innerHTML = "<tr><td colspan='6'>No uploads yet.</td></tr>";
  } catch (e) {
    tb.innerHTML = `<tr><td colspan='6'>${escapeHtml(e.message)}</td></tr>`;
  }
}

function escapeHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

/* Review */
async function openDocument(id) {
  currentDocId = id;
  showView("review");
  const title = document.getElementById("review-title");
  const wrap = document.getElementById("review-table-wrap");
  title.textContent = "Loading…";
  wrap.innerHTML = "";
  try {
    const doc = await api(`/api/documents/${id}`);
    title.textContent = `${doc.original_filename} (#${doc.id}) — ${doc.status}`;
    currentRecords = doc.records;
    renderReviewTable(doc);
    const link = document.getElementById("open-file");
    link.href = `/api/documents/${id}/file`;
    link.classList.remove("hidden");
  } catch (e) {
    title.textContent = e.message;
  }
}

function fieldClass(rec, field) {
  const low = rec.low_confidence_fields || [];
  const errs = (rec.validation || []).filter((x) => x.severity === "error" && x.field === field);
  const warns = (rec.validation || []).filter((x) => x.field === field);
  if (errs.length) return "cell err";
  if (warns.length || low.includes(field)) return "cell warn";
  return "cell";
}

function renderReviewTable(doc) {
  const wrap = document.getElementById("review-table-wrap");
  if (doc.status !== "ready") {
    wrap.innerHTML = `<p>${escapeHtml(doc.error_message || "Document not ready yet.")}</p>`;
    return;
  }
  let html = "<table><thead><tr>";
  FIELDS.forEach((f) => {
    html += `<th>${f.replace(/_/g, " ")} <span class="badge badge-low" title="Low model confidence">conf</span></th>`;
  });
  html += "<th>Validation</th></tr></thead><tbody>";
  doc.records.forEach((rec) => {
    html += "<tr>";
    FIELDS.forEach((f) => {
      const val = rec.data[f] ?? "";
      const conf = rec.confidence[f] != null ? Number(rec.confidence[f]).toFixed(2) : "—";
      const cls = fieldClass(rec, f);
      html += `<td><input class="${cls}" data-id="${rec.id}" data-field="${f}" value="${escapeHtml(String(val))}"/>
        <span class="badge badge-low">${conf}</span></td>`;
    });
    const errs = (rec.validation || []).filter((v) => v.severity === "error");
    const warns = (rec.validation || []).filter((v) => v.severity === "warning");
    let cell = "";
    if (errs.length) cell += "<ul class='errors'>" + errs.map((e) => `<li>${escapeHtml(e.message)}</li>`).join("") + "</ul>";
    if (warns.length) cell += "<ul class='warnings'>" + warns.map((e) => `<li>${escapeHtml(e.message)}</li>`).join("") + "</ul>";
    if (rec.extraction_notes) cell += `<p class="muted" style="font-size:0.75rem">${escapeHtml(rec.extraction_notes)}</p>`;
    html += `<td>${cell || "—"}</td></tr>`;
  });
  html += "</tbody></table>";
  wrap.innerHTML = html;
}

document.getElementById("save-review").addEventListener("click", async () => {
  if (!currentDocId) return toast("Open a document first");
  const inputs = document.querySelectorAll("#review-table-wrap input.cell");
  const byId = {};
  inputs.forEach((inp) => {
    const id = Number(inp.dataset.id);
    const field = inp.dataset.field;
    let v = inp.value;
    if (field === "quantity_produced" || field === "serial_no" || field === "time_taken_hours") {
      const t = String(v).trim();
      if (t === "") v = null;
      else {
        const n = Number(t);
        v = Number.isFinite(n) ? n : null;
      }
    }
    if (!byId[id]) byId[id] = { id, data: {} };
    byId[id].data[field] = v;
  });
  const payload = { records: Object.values(byId) };
  try {
    await api(`/api/documents/${currentDocId}/review`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    toast("Saved");
    openDocument(currentDocId);
  } catch (e) {
    toast(e.message);
  }
});

/* Dashboard */
async function loadDashboard() {
  const el = document.getElementById("dashboard-content");
  el.textContent = "Loading…";
  try {
    const d = await api("/api/dashboard");
    el.innerHTML = `
      <div class="grid-stats">
        <div class="stat"><strong>${d.total_uploads}</strong><span>Total uploads</span></div>
        <div class="stat"><strong>${d.ready_documents}</strong><span>Ready docs</span></div>
        <div class="stat"><strong>${d.failed_documents}</strong><span>Failed docs</span></div>
        <div class="stat"><strong>${d.total_records}</strong><span>Records</span></div>
        <div class="stat"><strong>${d.records_with_validation_failures}</strong><span>Rows w/ validation flags</span></div>
        <div class="stat"><strong>${d.records_needing_review}</strong><span>Rows needing review</span></div>
        <div class="stat"><strong>${d.total_quantity_produced}</strong><span>Total qty (parsed)</span></div>
        <div class="stat"><strong>${d.total_hours}</strong><span>Total hours</span></div>
      </div>
      <div style="margin-top:1rem;display:grid;grid-template-columns:1fr 1fr;gap:1rem" class="dash-grid">
        <div class="panel"><h2>Shift — record counts</h2><pre style="margin:0;font-size:0.8rem;color:var(--muted)">${JSON.stringify(d.shift_summary, null, 2)}</pre></div>
        <div class="panel"><h2>Shift — quantity</h2><pre style="margin:0;font-size:0.8rem;color:var(--muted)">${JSON.stringify(d.quantity_by_shift, null, 2)}</pre></div>
      </div>
      <div class="panel" style="margin-top:1rem"><h2>Top machines (by row count)</h2><pre style="margin:0;font-size:0.8rem;color:var(--muted)">${JSON.stringify(d.top_machines, null, 2)}</pre></div>
    `;
  } catch (e) {
    el.textContent = e.message;
  }
}

/* Search */
document.getElementById("search-btn").addEventListener("click", runSearch);

async function runSearch() {
  const q = document.getElementById("sq").value.trim();
  const m = document.getElementById("sm").value.trim();
  const e = document.getElementById("se").value.trim();
  const w = document.getElementById("sw").value.trim();
  const params = new URLSearchParams();
  if (q) params.set("q", q);
  if (m) params.set("machine_no", m);
  if (e) params.set("employee_no", e);
  if (w) params.set("work_order_no", w);
  const tb = document.querySelector("#search-table tbody");
  tb.innerHTML = "<tr><td colspan='3'>Loading…</td></tr>";
  try {
    const rows = await api("/api/records/search?" + params.toString());
    tb.innerHTML = "";
    rows.forEach((r) => {
      const tr = document.createElement("tr");
      tr.innerHTML = `
        <td>${r.document_id}</td>
        <td><button class="btn btn-secondary" data-open="${r.document_id}">Open doc</button></td>
        <td><pre style="margin:0;font-size:0.75rem">${escapeHtml(JSON.stringify(r.data, null, 2))}</pre></td>
      `;
      tb.appendChild(tr);
    });
    tb.querySelectorAll("[data-open]").forEach((b) => {
      b.addEventListener("click", () => openDocument(Number(b.dataset.open)));
    });
    if (!rows.length) tb.innerHTML = "<tr><td colspan='3'>No results.</td></tr>";
  } catch (e) {
    tb.innerHTML = `<tr><td colspan='3'>${escapeHtml(e.message)}</td></tr>`;
  }
}

showView("upload");
