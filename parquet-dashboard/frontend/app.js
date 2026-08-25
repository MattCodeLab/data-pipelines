// Reads Parquet files directly in the browser with hyparquet - no backend, no
// database. See vendor/hyparquet (vendored from npm "hyparquet", MIT licensed)
// for the actual parser; this file only wires it up to a small UI.
import {
  asyncBufferFromUrl,
  parquetMetadataAsync,
  parquetReadObjects,
  parquetSchema,
} from "./vendor/hyparquet/index.js";

const FIRST_YEAR = 2000;
const LAST_YEAR = 2026;
const DATA_DIR = "../data";

const yearSelect = document.getElementById("year");
const inspectBtn = document.getElementById("inspect-btn");
const inspectSummary = document.getElementById("inspect-summary");

const columnsPanel = document.getElementById("columns-panel");
const columnsDiv = document.getElementById("columns");
const groupBySelect = document.getElementById("groupby");
const loadBtn = document.getElementById("load-btn");

const resultsPanel = document.getElementById("results-panel");
const loadSummary = document.getElementById("load-summary");
const chartDiv = document.getElementById("chart");
const table = document.getElementById("table");

const networkPanel = document.getElementById("network-panel");
const networkLogBody = document.querySelector("#network-log tbody");

/** @type {{file: object, metadata: object, byteLength: number, year: number} | null} */
let current = null;

// --- year picker -----------------------------------------------------------

for (let y = LAST_YEAR; y >= FIRST_YEAR; y--) {
  const opt = document.createElement("option");
  opt.value = String(y);
  opt.textContent = String(y);
  yearSelect.appendChild(opt);
}

// --- tracked fetch: logs every HTTP request hyparquet makes ----------------

let requestCount = 0;
let purpose = "";
let bytesTransferred = 0;

function resetNetworkLog() {
  requestCount = 0;
  bytesTransferred = 0;
  networkLogBody.innerHTML = "";
}

/** Wraps the real fetch() so we can show exactly what hyparquet requested. */
async function trackedFetch(url, init) {
  const res = await fetch(url, init);
  const method = init?.method ?? "GET";
  const range = init?.headers instanceof Headers
    ? init.headers.get("Range")
    : init?.headers?.Range;
  // A HEAD response carries no body, even though it reports the Content-Length
  // a GET would return - so it transfers 0 bytes of actual file content.
  const bytes = method === "HEAD" ? 0 : Number(res.headers.get("Content-Length") ?? 0);
  bytesTransferred += bytes;
  requestCount += 1;

  const row = document.createElement("tr");
  row.innerHTML = `
    <td>${requestCount}</td>
    <td>${method}</td>
    <td>${range ?? "(whole response)"}</td>
    <td>${res.status}</td>
    <td>${bytes.toLocaleString()} B</td>
    <td>${purpose}</td>
  `;
  networkLogBody.appendChild(row);
  return res;
}

// --- step 1: inspect a single partition's metadata only --------------------

inspectBtn.addEventListener("click", () => inspectYear(Number(yearSelect.value)));

async function inspectYear(year) {
  resetNetworkLog();
  networkPanel.hidden = false;
  columnsPanel.hidden = true;
  resultsPanel.hidden = true;

  const url = `${DATA_DIR}/cars_${year}.parquet`;
  inspectSummary.textContent = `Fetching metadata for ${url} ...`;

  purpose = "discover file size (HEAD)";
  const file = await asyncBufferFromUrl({ url, fetch: trackedFetch });

  purpose = "read footer / metadata";
  const metadata = await parquetMetadataAsync(file);

  current = { file, metadata, byteLength: file.byteLength, year };

  const numRows = Number(metadata.num_rows);
  const schema = parquetSchema(metadata);
  const columnNames = schema.children.map((c) => c.element.name);

  inspectSummary.innerHTML = `
    <strong>cars_${year}.parquet</strong> &mdash;
    ${(file.byteLength / 1024).toFixed(1)} KB total,
    ${numRows.toLocaleString()} rows,
    ${metadata.row_groups.length} row group(s),
    ${columnNames.length} columns.
    Only <strong>${bytesTransferred.toLocaleString()} bytes</strong>
    (${((bytesTransferred / file.byteLength) * 100).toFixed(1)}% of the file)
    were fetched to learn all of this &mdash; the row data itself hasn't been read yet.
  `;

  buildColumnPicker(columnNames);
  columnsPanel.hidden = false;
}

function buildColumnPicker(columnNames) {
  columnsDiv.innerHTML = "";
  groupBySelect.innerHTML = "";

  const defaultChecked = new Set(["maker", "fuel_type"]);
  for (const name of columnNames) {
    const id = `col-${name}`;
    const wrap = document.createElement("label");
    wrap.className = "checkbox";
    wrap.innerHTML = `<input type="checkbox" id="${id}" value="${name}" ${
      defaultChecked.has(name) ? "checked" : ""
    }> ${name}`;
    columnsDiv.appendChild(wrap);

    const opt = document.createElement("option");
    opt.value = name;
    opt.textContent = name;
    groupBySelect.appendChild(opt);
  }
  groupBySelect.value = "maker";
}

// --- step 2: load only the checked columns ----------------------------------

loadBtn.addEventListener("click", loadSelectedColumns);

async function loadSelectedColumns() {
  if (!current) return;
  resetNetworkLog();

  const checked = [...columnsDiv.querySelectorAll("input[type=checkbox]:checked")].map(
    (el) => el.value,
  );
  if (checked.length === 0) {
    loadSummary.textContent = "Pick at least one column first.";
    return;
  }

  const groupByCol = groupBySelect.value;
  const columns = checked.includes(groupByCol) ? checked : [...checked, groupByCol];

  // current.file already routes every slice() through trackedFetch, since it
  // was created with asyncBufferFromUrl({ url, fetch: trackedFetch }) above.
  purpose = `read column data (${columns.join(", ")})`;
  const rows = await parquetReadObjects({
    file: current.file,
    metadata: current.metadata,
    columns,
  });

  const pct = ((bytesTransferred / current.byteLength) * 100).toFixed(1);
  loadSummary.innerHTML = `
    Loaded <strong>${rows.length.toLocaleString()} rows</strong> x
    ${columns.length} column(s) from <strong>cars_${current.year}.parquet</strong>.
    Bytes fetched for this step: <strong>${bytesTransferred.toLocaleString()} B</strong>
    out of ${current.byteLength.toLocaleString()} B total file size (${pct}%).
  `;

  renderChart(rows, groupByCol);
  renderTable(rows, checked);

  resultsPanel.hidden = false;
  networkPanel.hidden = false;
}

// --- rendering ---------------------------------------------------------------

function renderChart(rows, groupByCol) {
  const counts = new Map();
  for (const row of rows) {
    const key = row[groupByCol] ?? "(null)";
    counts.set(key, (counts.get(key) ?? 0) + 1);
  }
  const entries = [...counts.entries()].sort((a, b) => b[1] - a[1]);
  const max = entries.length ? entries[0][1] : 1;

  chartDiv.innerHTML = "";
  for (const [key, count] of entries) {
    const bar = document.createElement("div");
    bar.className = "bar-row";
    bar.innerHTML = `
      <span class="bar-label">${key}</span>
      <span class="bar-track"><span class="bar-fill" style="width:${(count / max) * 100}%"></span></span>
      <span class="bar-count">${count}</span>
    `;
    chartDiv.appendChild(bar);
  }
}

function renderTable(rows, columns) {
  const thead = `<thead><tr>${columns.map((c) => `<th>${c}</th>`).join("")}</tr></thead>`;
  const body = rows
    .slice(0, 15)
    .map((row) => `<tr>${columns.map((c) => `<td>${formatCell(row[c])}</td>`).join("")}</tr>`)
    .join("");
  table.innerHTML = `${thead}<tbody>${body}</tbody>`;
}

function formatCell(value) {
  if (value instanceof Date) return value.toISOString().slice(0, 10);
  return String(value);
}

// kick things off with the most recent year already inspected
inspectYear(LAST_YEAR);
