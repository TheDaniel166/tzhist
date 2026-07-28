const state = {
  selectedZone: null,
  notesKey: "tzhist-research-notes",
};

async function loadJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    throw new Error(`Request failed: ${url}`);
  }
  return response.json();
}

function metric(label, value) {
  const wrapper = document.createElement("div");
  wrapper.className = "metric";
  wrapper.innerHTML = `<strong>${value}</strong><span class="metric-label">${label}</span>`;
  return wrapper;
}

function renderSummary(summary) {
  const metrics = document.getElementById("metrics");
  metrics.innerHTML = "";
  metrics.append(
    metric("Zones indexed", summary.zone_count),
    metric("Zones with AZN", summary.zones_with_azn),
    metric("USA zones", summary.source_counts.usa),
    metric("Canada zones", summary.source_counts.canada),
  );

  const risk = document.getElementById("risk-regions");
  risk.innerHTML = "";
  const column = document.createElement("div");
  column.className = "risk-columns";

  for (const [key, rows] of Object.entries(summary.risk_regions)) {
    const group = document.createElement("div");
    group.className = "risk-group";
    const title = key === "usa" ? "United States" : "Canada";
    group.innerHTML = `<strong>${title}</strong>`;
    const chips = document.createElement("div");
    chips.className = "chips";
    rows.slice(0, 12).forEach((row) => {
      const chip = document.createElement("span");
      chip.className = "chip";
      chip.textContent = `${row.code} (${row.approx_zones})`;
      chips.appendChild(chip);
    });
    group.appendChild(chips);
    column.appendChild(group);
  }
  risk.appendChild(column);

  const caseStudy = document.getElementById("case-study");
  const cs = summary.case_study;
  caseStudy.innerHTML = `
    <div class="task-list">
      <p><strong>${cs.title}</strong></p>
      <p class="hint">${cs.focus}</p>
      <ul>
        <li><strong>Critical period:</strong> ${cs.critical_period}</li>
        <li><strong>Current finding:</strong> ${cs.finding}</li>
        <li><strong>Birth example:</strong> ${cs.birth_example}</li>
      </ul>
    </div>
    <div class="task-list">
      <p><strong>Member places</strong></p>
      <div class="chips">${cs.members.map((name) => `<span class="chip">${name}</span>`).join("")}</div>
    </div>
    <div class="task-list">
      <p><strong>Evidence targets</strong></p>
      <ul>${cs.evidence_targets.map((item) => `<li>${item}</li>`).join("")}</ul>
    </div>
  `;
}

function renderSources(sources) {
  const container = document.getElementById("source-overview");
  container.innerHTML = "";
  sources.forEach((source) => {
    const card = document.createElement("div");
    card.className = "source-card";
    card.innerHTML = `
      <p><strong>${source.source_file}</strong></p>
      <p class="source-meta">${source.zone_count} zones · ${source.line_count} lines</p>
      <pre>${source.preview}</pre>
    `;
    container.appendChild(card);
  });
}

function renderZoneResults(zones) {
  const container = document.getElementById("zone-results");
  const count = document.getElementById("result-count");
  container.innerHTML = "";
  count.textContent = `${zones.length} matches`;

  const template = document.getElementById("zone-item-template");
  zones.forEach((zone) => {
    const fragment = template.content.cloneNode(true);
    const button = fragment.querySelector(".zone-item");
    button.dataset.zoneName = zone.name;
    button.querySelector(".zone-name").textContent = zone.name;
    button.querySelector(".zone-meta").textContent = `AZN ${zone.azn ?? "n/a"} · ${zone.source_file} · ${zone.interval_count} intervals`;
    if (zone.name === state.selectedZone) {
      button.classList.add("active");
    }
    button.addEventListener("click", () => selectZone(zone.name));
    container.appendChild(fragment);
  });
}

function intervalRows(intervals) {
  return intervals.map((interval) => `
    <tr>
      <td>${interval.seq}</td>
      <td>${interval.stdoff_text}</td>
      <td>${interval.rules}</td>
      <td>${interval.format}</td>
      <td>${interval.until_year ?? "open"}-${String(interval.until_month).padStart(2, "0")}-${String(interval.until_day).padStart(2, "0")}<br>${interval.until_time}</td>
    </tr>
  `).join("");
}

function renderZoneDetail(detail) {
  const container = document.getElementById("zone-detail");
  const badge = document.getElementById("detail-badge");
  badge.textContent = `${detail.source_file} · AZN ${detail.azn ?? "n/a"}`;
  container.className = "detail-block";
  container.innerHTML = `
    <div>
      <h3>${detail.name}</h3>
      <p class="hint">${detail.interval_count} intervals indexed from the preprocessed source file.</p>
    </div>
    <div>
      <h3>Intervals</h3>
      <table class="interval-table">
        <thead>
          <tr>
            <th>Seq</th>
            <th>Std Offset</th>
            <th>Rules</th>
            <th>Format</th>
            <th>Until</th>
          </tr>
        </thead>
        <tbody>${intervalRows(detail.intervals)}</tbody>
      </table>
    </div>
    <div>
      <h3>Source Excerpt</h3>
      <pre>${detail.source_excerpt || "No excerpt available."}</pre>
    </div>
  `;
}

async function refreshZoneResults() {
  const query = document.getElementById("search-input").value.trim();
  const source = document.getElementById("source-filter").value;
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (source) params.set("source", source);
  params.set("limit", "80");
  const zones = await loadJson(`/api/zones?${params.toString()}`);
  renderZoneResults(zones);
  if (!state.selectedZone && zones.length) {
    selectZone(zones[0].name);
  }
}

async function selectZone(zoneName) {
  state.selectedZone = zoneName;
  const detail = await loadJson(`/api/zones/${encodeURIComponent(zoneName)}`);
  renderZoneDetail(detail);
  await refreshZoneResults();
}

function setupNotes() {
  const notes = document.getElementById("notes");
  notes.value = localStorage.getItem(state.notesKey) || "";
  document.getElementById("save-notes").addEventListener("click", () => {
    localStorage.setItem(state.notesKey, notes.value);
  });
}

async function main() {
  setupNotes();
  const bootstrap = await loadJson("/api/bootstrap");
  renderSummary(bootstrap.summary);
  renderSources(bootstrap.sources);
  renderZoneResults(bootstrap.zones);
  if (bootstrap.zones.length) {
    await selectZone(bootstrap.zones[0].name);
  }

  document.getElementById("search-input").addEventListener("input", refreshZoneResults);
  document.getElementById("source-filter").addEventListener("change", refreshZoneResults);
}

main().catch((error) => {
  const detail = document.getElementById("zone-detail");
  detail.textContent = error.message;
});
