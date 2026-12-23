"use strict";

const RU_MONTHS = [
  "Январь",
  "Февраль",
  "Март",
  "Апрель",
  "Май",
  "Июнь",
  "Июль",
  "Август",
  "Сентябрь",
  "Октябрь",
  "Ноябрь",
  "Декабрь",
];

const CHEVRON_SVG =
  '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="6 3.5 10.5 8 6 12.5"></polyline></svg>';

const CHECK_SVG =
  '<svg viewBox="0 0 16 16" width="13" height="13" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 8.5 6.5 12 13 4.5"></polyline></svg>';

const state = {
  meta: { products: [], marketplaces: [] },
  dashboard: null,
  operationDates: new Set(),
  dateFrom: "",
  dateTo: "",
  activeTab: "sales",
  expandedSales: new Set(),
  hasAutoExpandedInitial: false,
  dp: {
    activeInput: null,
    viewYear: 2026,
    viewMonth: 11,
  },
};

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function formatIntWithSpaces(num) {
  return String(num).replace(/\B(?=(\d{3})+(?!\d))/g, " ");
}

function formatMoneyMinor(minor) {
  const n = Math.trunc(Number(minor) || 0);
  const sign = n < 0 ? "-" : "";
  const abs = Math.abs(n);
  const rubles = Math.trunc(abs / 100);
  const kopeks = abs % 100;
  const rubStr = formatIntWithSpaces(rubles);
  if (kopeks === 0) {
    return `${sign}${rubStr} ₽`;
  }
  return `${sign}${rubStr},${String(kopeks).padStart(2, "0")} ₽`;
}

function formatCompactRubles(minor) {
  const n = Math.trunc(Number(minor) || 0);
  const sign = n < 0 ? "-" : "";
  const abs = Math.abs(n);
  const rubles = Math.trunc(abs / 100);
  const kopeks = abs % 100;
  const rubStr = formatIntWithSpaces(rubles);
  return kopeks === 0 ? `${sign}${rubStr}` : `${sign}${rubStr},${String(kopeks).padStart(2, "0")}`;
}

function formatPercent(value) {
  const num = Number(String(value ?? "0.00"));
  if (!Number.isFinite(num)) {
    return "0.00%";
  }
  return `${num.toFixed(2)}%`;
}

function pluralRu(count, one, few, many) {
  const n = Math.abs(Math.trunc(Number(count) || 0)) % 100;
  const n1 = n % 10;
  if (n > 10 && n < 20) {
    return many;
  }
  if (n1 > 1 && n1 < 5) {
    return few;
  }
  if (n1 === 1) {
    return one;
  }
  return many;
}

function formatDateRu(isoDate) {
  if (!isoDate) {
    return "-";
  }
  const parts = String(isoDate).split("-");
  if (parts.length !== 3) {
    return isoDate;
  }
  return `${parts[2]}.${parts[1]}.${parts[0]}`;
}

function isValidCalendarDate(year, month, day) {
  if (year < 1900 || year > 2100 || month < 1 || month > 12 || day < 1 || day > 31) {
    return false;
  }
  const dt = new Date(Date.UTC(year, month - 1, day));
  return (
    dt.getUTCFullYear() === year &&
    dt.getUTCMonth() === month - 1 &&
    dt.getUTCDate() === day
  );
}

function toIsoDate(year, month, day) {
  return `${String(year).padStart(4, "0")}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

function parseUserDateToIso(raw) {
  const str = String(raw ?? "").trim();
  if (!str) {
    return "";
  }
  const ruMatch = /^(\d{1,2})\.(\d{1,2})\.(\d{4})$/.exec(str);
  if (ruMatch) {
    const day = Number(ruMatch[1]);
    const month = Number(ruMatch[2]);
    const year = Number(ruMatch[3]);
    return isValidCalendarDate(year, month, day) ? toIsoDate(year, month, day) : null;
  }
  const isoMatch = /^(\d{4})-(\d{1,2})-(\d{1,2})$/.exec(str);
  if (isoMatch) {
    const year = Number(isoMatch[1]);
    const month = Number(isoMatch[2]);
    const day = Number(isoMatch[3]);
    return isValidCalendarDate(year, month, day) ? toIsoDate(year, month, day) : null;
  }
  return null;
}

function setDateFieldIso(inputOrId, isoDate) {
  const input = typeof inputOrId === "string" ? document.getElementById(inputOrId) : inputOrId;
  if (!input) {
    return;
  }
  if (!isoDate) {
    input.dataset.isoValue = "";
    input.value = "";
    return;
  }
  input.dataset.isoValue = isoDate;
  input.value = formatDateRu(isoDate);
}

function getDateFieldIso(inputOrId) {
  const input = typeof inputOrId === "string" ? document.getElementById(inputOrId) : inputOrId;
  if (!input) {
    return "";
  }
  const trimmed = input.value.trim();
  if (!trimmed) {
    input.dataset.isoValue = "";
    return "";
  }
  const parsed = parseUserDateToIso(trimmed);
  if (parsed) {
    input.dataset.isoValue = parsed;
    return parsed;
  }
  return null;
}

function marginClass(marginValue, revenueMinor) {
  if (!revenueMinor) {
    return "";
  }
  const m = Number(marginValue);
  if (m >= 20) {
    return "margin-good";
  }
  if (m >= 15) {
    return "margin-warn";
  }
  return "margin-bad";
}

function mpBadgeHtml(code, name) {
  const cls = code === "ozon" ? "mp-ozon" : code === "wb" ? "mp-wb" : "mp-default";
  return `<span class="mp-badge ${cls}">${escapeHtml(name)}</span>`;
}

function translateValidationMessage(msg) {
  if (!msg) {
    return "Проверьте корректность введенных данных.";
  }
  const clean = msg.replace(/^Value error,\s*/i, "");
  if (/greater than 0/i.test(clean)) {
    return "Значение должно быть больше 0.";
  }
  if (/valid date/i.test(clean)) {
    return "Укажите корректную дату в формате дд.мм.гггг.";
  }
  if (/valid integer/i.test(clean)) {
    return "Укажите целое число.";
  }
  return clean;
}

function extractApiError(payload, fallbackMessage) {
  if (!payload) {
    return fallbackMessage;
  }
  if (typeof payload.detail === "string") {
    return payload.detail;
  }
  if (Array.isArray(payload.detail) && payload.detail.length > 0) {
    const first = payload.detail[0];
    if (first && typeof first.msg === "string") {
      return translateValidationMessage(first.msg);
    }
  }
  return fallbackMessage;
}

function showToast(message, isError = false) {
  const region = document.getElementById("toast-region");
  const el = document.createElement("div");
  el.className = isError ? "toast toast-error" : "toast";
  el.textContent = message;
  region.appendChild(el);
  setTimeout(() => {
    el.remove();
  }, 3600);
}

async function apiRequest(url, options = {}) {
  const response = await fetch(url, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let body = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const err = new Error(extractApiError(body, `Ошибка запроса (${response.status})`));
    err.status = response.status;
    err.payload = body;
    throw err;
  }
  return body;
}

/* ---------------- Custom Offline Datepicker ---------------- */

function getReferenceOperationYearMonth() {
  const asOf = state.dashboard?.inventory?.as_of_date;
  if (asOf) {
    const [y, m] = asOf.split("-").map(Number);
    if (y && m) {
      return { year: y, month: m - 1 };
    }
  }
  return { year: 2026, month: 11 };
}

function openDatepicker(input) {
  if (!input) {
    return;
  }
  if (state.dp.activeInput && state.dp.activeInput !== input) {
    state.dp.activeInput.classList.remove("is-open");
  }
  state.dp.activeInput = input;
  input.classList.add("is-open");

  const currentIso = getDateFieldIso(input);
  if (currentIso) {
    const [y, m] = currentIso.split("-").map(Number);
    state.dp.viewYear = y;
    state.dp.viewMonth = m - 1;
  } else {
    const ref = getReferenceOperationYearMonth();
    state.dp.viewYear = ref.year;
    state.dp.viewMonth = ref.month;
  }

  renderDatepickerGrid();
  const popover = document.getElementById("dp-popover");
  popover.hidden = false;
  positionDatepicker(input, popover);
}

function closeDatepicker() {
  const popover = document.getElementById("dp-popover");
  if (popover.hidden) {
    return;
  }
  popover.hidden = true;
  if (state.dp.activeInput) {
    state.dp.activeInput.classList.remove("is-open");
    state.dp.activeInput = null;
  }
}

function positionDatepicker(input, popover) {
  const rect = input.getBoundingClientRect();
  const popWidth = popover.offsetWidth || 284;
  const popHeight = popover.offsetHeight || 310;
  const gap = 6;
  const margin = 12;

  let left = rect.left;
  if (left + popWidth > window.innerWidth - margin) {
    left = Math.max(margin, window.innerWidth - popWidth - margin);
  }
  let top = rect.bottom + gap;
  if (top + popHeight > window.innerHeight - margin && rect.top - popHeight - gap >= margin) {
    top = rect.top - popHeight - gap;
  }

  popover.style.left = `${Math.round(left)}px`;
  popover.style.top = `${Math.round(top)}px`;
}

function renderDatepickerGrid() {
  const { viewYear, viewMonth, activeInput } = state.dp;
  document.getElementById("dp-month-label").textContent = `${RU_MONTHS[viewMonth]} ${viewYear}`;

  const selectedIso = activeInput ? activeInput.dataset.isoValue || "" : "";
  const isFilterInput =
    activeInput && (activeInput.id === "filter-date-from" || activeInput.id === "filter-date-to");
  const rangeStart = isFilterInput ? state.dateFrom : "";
  const rangeEnd = isFilterInput ? state.dateTo : "";

  const now = new Date();
  const todayIso = toIsoDate(now.getFullYear(), now.getMonth() + 1, now.getDate());

  const firstOfMonth = new Date(Date.UTC(viewYear, viewMonth, 1));
  const mondayOffset = (firstOfMonth.getUTCDay() + 6) % 7;
  const gridStart = new Date(Date.UTC(viewYear, viewMonth, 1 - mondayOffset));

  const cells = [];
  for (let i = 0; i < 42; i += 1) {
    const dt = new Date(gridStart.getTime() + i * 86400000);
    const y = dt.getUTCFullYear();
    const m = dt.getUTCMonth() + 1;
    const d = dt.getUTCDate();
    const iso = toIsoDate(y, m, d);
    const dayOfWeek = (dt.getUTCDay() + 6) % 7;

    const classes = ["dp-day"];
    if (dt.getUTCMonth() !== viewMonth) {
      classes.push("is-outside");
    }
    if (dayOfWeek >= 5) {
      classes.push("is-weekend");
    }
    if (iso === todayIso) {
      classes.push("is-today");
    }
    if (state.operationDates.has(iso)) {
      classes.push("has-data");
    }
    if (rangeStart && rangeEnd && iso >= rangeStart && iso <= rangeEnd) {
      classes.push("is-in-range");
    }
    if (iso === selectedIso) {
      classes.push("is-selected");
    }

    cells.push(
      `<button type="button" class="${classes.join(" ")}" data-dp-date="${iso}">${d}</button>`
    );
  }

  document.getElementById("dp-grid").innerHTML = cells.join("");
}

function handleDateSelection(isoDate) {
  const input = state.dp.activeInput;
  if (!input) {
    return;
  }
  setDateFieldIso(input, isoDate);
  closeDatepicker();

  if (input.id === "filter-date-from" || input.id === "filter-date-to") {
    const fromIso = getDateFieldIso("filter-date-from");
    const toIso = getDateFieldIso("filter-date-to");
    if (fromIso !== null && toIso !== null) {
      state.dateFrom = fromIso;
      state.dateTo = toIso;
      if (!fromIso || !toIso || fromIso <= toIso) {
        loadDashboard();
      } else {
        updatePresetButtons();
      }
    }
  }
}

/* ---------------- Dashboard Loading & Rendering ---------------- */

function updatePresetButtons() {
  const btnAll = document.getElementById("preset-all");
  const btnDec = document.getElementById("preset-dec-6-7");
  const isAll = !state.dateFrom && !state.dateTo;
  const isDec = state.dateFrom === "2026-12-06" && state.dateTo === "2026-12-07";
  btnAll.classList.toggle("is-active", isAll);
  btnDec.classList.toggle("is-active", isDec);
}

async function loadMeta() {
  state.meta = await apiRequest("/api/meta");
  populateFormSelects();
}

function populateFormSelects() {
  const productOptions = state.meta.products
    .map((p) => `<option value="${p.id}">${escapeHtml(p.name)}</option>`)
    .join("");
  const mpOptions = state.meta.marketplaces
    .map((m) => `<option value="${m.id}">${escapeHtml(m.name)}</option>`)
    .join("");

  document.getElementById("receipt-product").innerHTML = productOptions;
  document.getElementById("sale-product").innerHTML = productOptions;
  document.getElementById("sale-marketplace").innerHTML = mpOptions;
}

async function loadDashboard() {
  const filterError = document.getElementById("filter-error");
  filterError.hidden = true;
  filterError.textContent = "";

  const params = new URLSearchParams();
  if (state.dateFrom) {
    params.set("date_from", state.dateFrom);
  }
  if (state.dateTo) {
    params.set("date_to", state.dateTo);
  }
  const query = params.toString();
  const url = query ? `/api/dashboard?${query}` : "/api/dashboard";

  try {
    const data = await apiRequest(url);
    state.dashboard = data;

    if (!state.dateFrom && !state.dateTo) {
      const dates = new Set();
      data.sales.forEach((s) => dates.add(s.sale_date));
      data.receipts.forEach((r) => dates.add(r.receipt_date));
      state.operationDates = dates;
    }

    if (!state.hasAutoExpandedInitial && data.sales.length > 0) {
      state.expandedSales.add(data.sales[0].sale_id);
      state.hasAutoExpandedInitial = true;
    }

    renderDashboard(data);
    updatePresetButtons();
  } catch (err) {
    filterError.textContent = err.message;
    filterError.hidden = false;
  }
}

function renderDashboard(data) {
  renderPeriodCaption(data.period);
  renderKpi(data.kpi, data.inventory);
  renderByProductTable(data.by_product, data.kpi);
  renderByMarketplaceTable(data.by_marketplace, data.kpi);
  renderExpensesBars(data.expenses_breakdown, data.kpi.expenses_minor);
  renderProfitBars(data.by_product, data.kpi.profit_minor);
  renderInventory(data.inventory);
  renderSalesTable(data.sales);
  renderReceiptsTable(data.receipts, data.inventory.as_of_date);
  updateSaleStockHint();
}

function renderPeriodCaption(period) {
  const caption = document.getElementById("period-caption");
  if (!period.date_from && !period.date_to) {
    caption.textContent = "Весь период - сводка прибыли, FIFO и товарных остатков";
    return;
  }
  const fromLabel = period.date_from ? formatDateRu(period.date_from) : "начала";
  const toLabel = period.date_to ? formatDateRu(period.date_to) : "конца";
  caption.textContent = `Период: ${fromLabel} - ${toLabel} (FIFO рассчитан по полной хронологии)`;
}

function renderKpi(kpi, inventory) {
  const heroCell = document.querySelector(".kpi-cell-hero");
  heroCell.classList.toggle("is-negative", kpi.profit_minor < 0);

  document.getElementById("kpi-profit").textContent = formatMoneyMinor(kpi.profit_minor);
  const marginPill = document.getElementById("kpi-margin-pill");
  marginPill.textContent = `Маржа ${formatPercent(kpi.margin_pct)}`;
  marginPill.className = `margin-pill ${marginClass(kpi.margin_pct, kpi.revenue_minor)}`;
  document.getElementById("kpi-profit-meta").textContent =
    kpi.sales_count > 0
      ? "Прибыль после FIFO и расходов МП"
      : "Нет продаж за выбранный период";

  document.getElementById("kpi-revenue").textContent = formatMoneyMinor(kpi.revenue_minor);
  document.getElementById("kpi-revenue-meta").textContent =
    `${kpi.sales_count} ${pluralRu(kpi.sales_count, "продажа", "продажи", "продаж")}, ${kpi.qty_sold} шт.`;

  document.getElementById("kpi-fifo").textContent = formatMoneyMinor(kpi.fifo_cost_minor);
  const fifoShare =
    kpi.revenue_minor > 0
      ? `${((kpi.fifo_cost_minor / kpi.revenue_minor) * 100).toFixed(2)}% от выручки`
      : "0.00% от выручки";
  document.getElementById("kpi-fifo-meta").textContent = fifoShare;

  document.getElementById("kpi-expenses").textContent = formatMoneyMinor(kpi.expenses_minor);
  document.getElementById("kpi-expenses-share").textContent =
    `${formatPercent(kpi.expenses_share_pct)} выр.`;
  document.getElementById("kpi-expenses-meta").textContent =
    `Ком. ${formatCompactRubles(kpi.commission_minor)} / Рекл. ${formatCompactRubles(kpi.ads_minor)} / Лог. ${formatCompactRubles(kpi.logistics_minor)} ₽`;

  document.getElementById("kpi-inventory-value").textContent = formatMoneyMinor(
    inventory.total_value_minor
  );
  document.getElementById("kpi-inventory-date").textContent = inventory.as_of_date
    ? `на ${formatDateRu(inventory.as_of_date)}`
    : "нет операций";
  const openBatchesCount = inventory.batches.length;
  const openBatchesLabel =
    openBatchesCount % 10 === 1 && openBatchesCount % 100 !== 11
      ? "открытой партии"
      : "открытых партиях";
  document.getElementById("kpi-inventory-meta").textContent =
    `${inventory.total_qty} шт. в ${openBatchesCount} ${openBatchesLabel}`;
}

function renderSummaryFootRow(kpi) {
  const pCls = kpi.profit_minor >= 0 ? "profit-positive" : "profit-negative";
  const mCls = marginClass(kpi.margin_pct, kpi.revenue_minor);
  return `
    <tr>
      <td>Итого</td>
      <td class="num">${kpi.qty_sold}</td>
      <td class="num">${formatMoneyMinor(kpi.revenue_minor)}</td>
      <td class="num">${formatMoneyMinor(kpi.fifo_cost_minor)}</td>
      <td class="num">${formatMoneyMinor(kpi.expenses_minor)}</td>
      <td class="num ${pCls}">${formatMoneyMinor(kpi.profit_minor)}</td>
      <td class="num"><span class="margin-pill ${mCls}">${formatPercent(kpi.margin_pct)}</span></td>
    </tr>
  `;
}

function renderByProductTable(rows, kpi) {
  const tbody = document.getElementById("tbody-by-product");
  const tfoot = document.getElementById("tfoot-by-product");
  if (!rows.length) {
    tbody.innerHTML =
      '<tr><td colspan="7" class="empty-cell">За выбранный период продаж по товарам нет.</td></tr>';
    tfoot.innerHTML = "";
    return;
  }
  tbody.innerHTML = rows
    .map((row) => {
      const pCls = row.profit_minor >= 0 ? "profit-positive" : "profit-negative";
      const mCls = marginClass(row.margin_pct, row.revenue_minor);
      return `
        <tr>
          <td><strong>${escapeHtml(row.product_name)}</strong></td>
          <td class="num">${row.qty_sold}</td>
          <td class="num">${formatMoneyMinor(row.revenue_minor)}</td>
          <td class="num">${formatMoneyMinor(row.fifo_cost_minor)}</td>
          <td class="num">${formatMoneyMinor(row.expenses_minor)}</td>
          <td class="num ${pCls}">${formatMoneyMinor(row.profit_minor)}</td>
          <td class="num"><span class="margin-pill ${mCls}">${formatPercent(row.margin_pct)}</span></td>
        </tr>
      `;
    })
    .join("");
  tfoot.innerHTML = renderSummaryFootRow(kpi);
}

function renderByMarketplaceTable(rows, kpi) {
  const tbody = document.getElementById("tbody-by-marketplace");
  const tfoot = document.getElementById("tfoot-by-marketplace");
  if (!rows.length) {
    tbody.innerHTML =
      '<tr><td colspan="7" class="empty-cell">За выбранный период продаж по площадкам нет.</td></tr>';
    tfoot.innerHTML = "";
    return;
  }
  tbody.innerHTML = rows
    .map((row) => {
      const pCls = row.profit_minor >= 0 ? "profit-positive" : "profit-negative";
      const mCls = marginClass(row.margin_pct, row.revenue_minor);
      return `
        <tr>
          <td>${mpBadgeHtml(row.marketplace_code, row.marketplace_name)}</td>
          <td class="num">${row.qty_sold}</td>
          <td class="num">${formatMoneyMinor(row.revenue_minor)}</td>
          <td class="num">${formatMoneyMinor(row.fifo_cost_minor)}</td>
          <td class="num">${formatMoneyMinor(row.expenses_minor)}</td>
          <td class="num ${pCls}">${formatMoneyMinor(row.profit_minor)}</td>
          <td class="num"><span class="margin-pill ${mCls}">${formatPercent(row.margin_pct)}</span></td>
        </tr>
      `;
    })
    .join("");
  tfoot.innerHTML = renderSummaryFootRow(kpi);
}

function renderExpensesBars(items, totalExpensesMinor) {
  document.getElementById("expenses-chart-total").textContent = formatMoneyMinor(totalExpensesMinor);
  const container = document.getElementById("expenses-bars");
  if (!items.length || totalExpensesMinor === 0) {
    container.innerHTML = '<div class="empty-cell">Расходы за выбранный период отсутствуют.</div>';
    return;
  }

  const maxAmount = Math.max(...items.map((item) => item.amount_minor), 1);
  const colorMap = {
    commission: "bar-fill-commission",
    ads: "bar-fill-ads",
    logistics: "bar-fill-logistics",
  };
  const dotColor = {
    commission: "var(--bar-commission)",
    ads: "var(--bar-ads)",
    logistics: "var(--bar-logistics)",
  };

  container.innerHTML = items
    .map((item) => {
      const widthPct = Math.max((item.amount_minor / maxAmount) * 100, item.amount_minor > 0 ? 4 : 0);
      const fillClass = colorMap[item.code] || "bar-fill-commission";
      const dot = dotColor[item.code] || "var(--bar-commission)";
      return `
        <div class="bar-row">
          <div class="bar-row-head">
            <span class="bar-name">
              <span class="bar-dot" style="background: ${dot};"></span>
              ${escapeHtml(item.name)}
            </span>
            <span class="bar-values">
              <span class="bar-amount">${formatMoneyMinor(item.amount_minor)}</span>
              <span class="bar-meta">${formatPercent(item.share_of_expenses_pct)} затрат (${formatPercent(item.share_of_revenue_pct)} выр.)</span>
            </span>
          </div>
          <div class="bar-track">
            <div class="bar-fill ${fillClass}" style="width: ${widthPct.toFixed(1)}%;"></div>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderProfitBars(products, totalProfitMinor) {
  const totalEl = document.getElementById("profit-chart-total");
  totalEl.textContent = formatMoneyMinor(totalProfitMinor);
  totalEl.className = `panel-total ${totalProfitMinor >= 0 ? "profit-positive" : "profit-negative"}`;

  const container = document.getElementById("profit-bars");
  if (!products.length) {
    container.innerHTML = '<div class="empty-cell">Нет данных о прибыли за выбранный период.</div>';
    return;
  }

  const maxAbs = Math.max(...products.map((p) => Math.abs(p.profit_minor)), 1);
  container.innerHTML = products
    .map((item) => {
      const isNegative = item.profit_minor < 0;
      const widthPct = Math.max((Math.abs(item.profit_minor) / maxAbs) * 100, item.profit_minor !== 0 ? 4 : 0);
      const fillClass = isNegative ? "bar-fill-loss" : "bar-fill-profit";
      const amountClass = isNegative ? "profit-negative" : "profit-positive";
      return `
        <div class="bar-row">
          <div class="bar-row-head">
            <span class="bar-name">${escapeHtml(item.product_name)} (${item.qty_sold} шт.)</span>
            <span class="bar-values">
              <span class="bar-amount ${amountClass}">${formatMoneyMinor(item.profit_minor)}</span>
              <span class="bar-meta">маржа ${formatPercent(item.margin_pct)}</span>
            </span>
          </div>
          <div class="bar-track">
            <div class="bar-fill ${fillClass}" style="width: ${widthPct.toFixed(1)}%;"></div>
          </div>
        </div>
      `;
    })
    .join("");
}

function renderInventory(inventory) {
  const dateLabel = inventory.as_of_date ? formatDateRu(inventory.as_of_date) : "-";
  document.getElementById("inventory-subtitle").textContent =
    `Незакрытые закупочные партии по состоянию на ${dateLabel}`;

  const pillsContainer = document.getElementById("inventory-summary-pills");
  if (inventory.by_product.length) {
    pillsContainer.innerHTML = inventory.by_product
      .map(
        (p) => `
        <span class="inv-pill">
          <span>${escapeHtml(p.product_name)}:</span>
          <strong>${p.remaining_qty} шт. (${formatMoneyMinor(p.remaining_cost_minor)})</strong>
        </span>
      `
      )
      .join("");
  } else {
    pillsContainer.innerHTML = '<span class="inv-pill">Остатков нет</span>';
  }

  const tbody = document.getElementById("tbody-inventory-batches");
  if (!inventory.batches.length) {
    tbody.innerHTML =
      '<tr><td colspan="7" class="empty-cell">На выбранную дату незакрытых партий в остатках нет.</td></tr>';
  } else {
    tbody.innerHTML = inventory.batches
      .map(
        (b) => `
        <tr>
          <td><strong>${escapeHtml(b.product_name)}</strong></td>
          <td>${formatDateRu(b.receipt_date)}</td>
          <td class="num">${b.initial_qty} шт.</td>
          <td class="num muted-cell">${b.used_qty} шт.</td>
          <td class="num"><strong>${b.remaining_qty} шт.</strong></td>
          <td class="num">${formatMoneyMinor(b.unit_cost_minor)}</td>
          <td class="num"><strong>${formatMoneyMinor(b.remaining_cost_minor)}</strong></td>
        </tr>
      `
      )
      .join("");
  }

  const rec = inventory.reconciliation;
  const badgeClass = rec.is_balanced ? "reconcil-ok" : "reconcil-err";
  const badgeInner = rec.is_balanced ? `${CHECK_SVG} Баланс сходится` : "Расхождение баланса";
  document.getElementById("reconciliation-strip").innerHTML = `
    <div class="reconcil-equation">
      Балансовая сверка на ${dateLabel}:
      Закупки <strong>${formatMoneyMinor(rec.purchased_minor)}</strong> (${rec.purchased_qty} шт.)
      = Списано по FIFO <strong>${formatMoneyMinor(rec.allocated_fifo_minor)}</strong> (${rec.allocated_qty} шт.)
      + Остатки <strong>${formatMoneyMinor(rec.inventory_minor)}</strong> (${rec.inventory_qty} шт.)
    </div>
    <span class="reconcil-badge ${badgeClass}">${badgeInner}</span>
  `;
}

function renderSalesTable(sales) {
  document.getElementById("tab-count-sales").textContent = String(sales.length);
  const tbody = document.getElementById("tbody-sales");

  if (!sales.length) {
    tbody.innerHTML =
      '<tr><td colspan="11" class="empty-cell">За выбранный период продаж нет.</td></tr>';
    updateToggleAllButton(sales);
    return;
  }

  const htmlRows = [];
  for (const s of sales) {
    const isExpanded = state.expandedSales.has(s.sale_id);
    const pCls = s.profit_minor >= 0 ? "profit-positive" : "profit-negative";
    const mCls = marginClass(s.margin_pct, s.revenue_minor);

    htmlRows.push(`
      <tr
        class="sale-row ${isExpanded ? "is-expanded" : ""}"
        data-sale-id="${s.sale_id}"
        tabindex="0"
        role="button"
        aria-expanded="${isExpanded ? "true" : "false"}"
      >
        <td class="col-expand"><span class="expand-chevron" aria-hidden="true">${CHEVRON_SVG}</span></td>
        <td>${formatDateRu(s.sale_date)}</td>
        <td>${mpBadgeHtml(s.marketplace_code, s.marketplace_name)}</td>
        <td><strong>${escapeHtml(s.product_name)}</strong></td>
        <td class="num">${s.qty}</td>
        <td class="num">${formatMoneyMinor(s.unit_price_minor)}</td>
        <td class="num">${formatMoneyMinor(s.revenue_minor)}</td>
        <td class="num">${formatMoneyMinor(s.fifo_cost_minor)}</td>
        <td class="num">${formatMoneyMinor(s.expenses_minor)}</td>
        <td class="num ${pCls}">${formatMoneyMinor(s.profit_minor)}</td>
        <td class="num"><span class="margin-pill ${mCls}">${formatPercent(s.margin_pct)}</span></td>
      </tr>
    `);

    if (isExpanded) {
      const batchesList = s.fifo_batches
        .map(
          (b) => `
          <li>
            <span>Партия от ${formatDateRu(b.receipt_date)}: ${b.qty} шт. x ${formatMoneyMinor(b.unit_cost_minor)}</span>
            <strong>${formatMoneyMinor(b.total_cost_minor)}</strong>
          </li>
        `
        )
        .join("");

      const resNegClass = s.profit_minor < 0 ? "is-negative" : "";
      htmlRows.push(`
        <tr class="sale-detail-row">
          <td colspan="11">
            <div class="fifo-breakdown-box">
              <div class="formula-strip">
                <div class="formula-step">
                  <span class="formula-step-label">Выручка (${s.qty} шт. x ${formatMoneyMinor(s.unit_price_minor)})</span>
                  <span class="formula-step-value">${formatMoneyMinor(s.revenue_minor)}</span>
                </div>
                <span class="formula-op">-</span>
                <div class="formula-step">
                  <span class="formula-step-label">Себестоимость FIFO (${s.fifo_batches.length} ${pluralRu(s.fifo_batches.length, "партия", "партии", "партий")})</span>
                  <span class="formula-step-value">${formatMoneyMinor(s.fifo_cost_minor)}</span>
                </div>
                <span class="formula-op">-</span>
                <div class="formula-step">
                  <span class="formula-step-label">Расходы МП</span>
                  <span class="formula-step-value">${formatMoneyMinor(s.expenses_minor)}</span>
                </div>
                <span class="formula-op">=</span>
                <div class="formula-step formula-step-result ${resNegClass}">
                  <span class="formula-step-label">Чистая прибыль (маржа ${formatPercent(s.margin_pct)})</span>
                  <span class="formula-step-value">${formatMoneyMinor(s.profit_minor)}</span>
                </div>
              </div>

              <div class="breakdown-columns">
                <div class="breakdown-card">
                  <h3 class="breakdown-card-title">Списанные партии по FIFO</h3>
                  <ul class="batch-chip-list">${batchesList}</ul>
                </div>

                <div class="breakdown-card">
                  <h3 class="breakdown-card-title">Детализация расходов площадки</h3>
                  <div class="expense-inline-list">
                    <span class="expense-inline-item">Комиссия: <strong>${formatMoneyMinor(s.commission_minor)}</strong></span>
                    <span class="expense-inline-item">Логистика: <strong>${formatMoneyMinor(s.logistics_minor)}</strong></span>
                    <span class="expense-inline-item">Реклама: <strong>${formatMoneyMinor(s.ads_minor)}</strong></span>
                  </div>
                </div>
              </div>
            </div>
          </td>
        </tr>
      `);
    }
  }

  tbody.innerHTML = htmlRows.join("");
  updateToggleAllButton(sales);
}

function updateToggleAllButton(sales) {
  const btn = document.getElementById("btn-toggle-all-fifo");
  if (!sales.length) {
    btn.disabled = true;
    btn.textContent = "Раскрыть все";
    return;
  }
  btn.disabled = false;
  const allExpanded = sales.every((s) => state.expandedSales.has(s.sale_id));
  btn.textContent = allExpanded ? "Свернуть все" : "Раскрыть все";
}

function renderReceiptsTable(receipts, asOfDate) {
  document.getElementById("tab-count-receipts").textContent = String(receipts.length);
  const note = document.getElementById("receipts-note");
  note.textContent = asOfDate
    ? `Показаны партии поступлений и их списание по состоянию на ${formatDateRu(asOfDate)}.`
    : "Поступления отсутствуют.";

  const tbody = document.getElementById("tbody-receipts");
  if (!receipts.length) {
    tbody.innerHTML = '<tr><td colspan="9" class="empty-cell">Поступлений нет.</td></tr>';
    return;
  }

  tbody.innerHTML = receipts
    .map((r) => {
      let statusCls = "status-open";
      let statusLabel = "В остатке";
      if (r.remaining_qty === 0) {
        statusCls = "status-closed";
        statusLabel = "Списана";
      } else if (r.used_qty > 0) {
        statusCls = "status-partial";
        statusLabel = "Частично списана";
      }

      return `
        <tr>
          <td>${formatDateRu(r.receipt_date)}</td>
          <td><strong>${escapeHtml(r.product_name)}</strong></td>
          <td class="num">${r.qty} шт.</td>
          <td class="num">${formatMoneyMinor(r.unit_cost_minor)}</td>
          <td class="num">${formatMoneyMinor(r.total_cost_minor)}</td>
          <td class="num muted-cell">${r.used_qty} шт.</td>
          <td class="num"><strong>${r.remaining_qty} шт.</strong></td>
          <td class="num"><strong>${formatMoneyMinor(r.remaining_cost_minor)}</strong></td>
          <td><span class="status-badge ${statusCls}">${statusLabel}</span></td>
        </tr>
      `;
    })
    .join("");
}

function switchTab(tabName) {
  state.activeTab = tabName;
  const isSales = tabName === "sales";
  document.getElementById("tab-btn-sales").classList.toggle("is-active", isSales);
  document.getElementById("tab-btn-sales").setAttribute("aria-selected", String(isSales));
  document.getElementById("tab-btn-receipts").classList.toggle("is-active", !isSales);
  document.getElementById("tab-btn-receipts").setAttribute("aria-selected", String(!isSales));
  document.getElementById("tab-sales").hidden = !isSales;
  document.getElementById("tab-receipts").hidden = isSales;
  document.getElementById("sales-tools").hidden = !isSales;
}

function defaultOperationDate() {
  const asOf = state.dashboard?.inventory?.as_of_date;
  if (!asOf) {
    return "2026-12-08";
  }
  const [y, m, d] = asOf.split("-").map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d + 1));
  return dt.toISOString().slice(0, 10);
}

function openModal(modalId) {
  closeDatepicker();
  const modal = document.getElementById(modalId);
  if (modalId === "modal-receipt") {
    const dateInput = document.getElementById("receipt-date");
    if (!dateInput.value.trim()) {
      setDateFieldIso(dateInput, defaultOperationDate());
    }
    document.getElementById("receipt-error").hidden = true;
    updateReceiptPreview();
  } else if (modalId === "modal-sale") {
    const dateInput = document.getElementById("sale-date");
    if (!dateInput.value.trim()) {
      setDateFieldIso(dateInput, defaultOperationDate());
    }
    document.getElementById("sale-error").hidden = true;
    updateSaleStockHint();
    updateSalePreview();
  }
  modal.hidden = false;
  const firstSelect = modal.querySelector("select, input[type='number']");
  if (firstSelect) {
    firstSelect.focus();
  }
}

function closeModal(modalId) {
  closeDatepicker();
  document.getElementById(modalId).hidden = true;
}

function parseInputToMinor(value) {
  const normalized = String(value ?? "").trim().replace(",", ".");
  if (!normalized || !/^\d+(\.\d{1,2})?$/.test(normalized)) {
    return null;
  }
  const [rubPart, kopPart = ""] = normalized.split(".");
  return Number(rubPart) * 100 + Number(kopPart.padEnd(2, "0"));
}

function updateReceiptPreview() {
  const qty = Number(document.getElementById("receipt-qty").value) || 0;
  const costMinor = parseInputToMinor(document.getElementById("receipt-cost").value);
  const preview = document.getElementById("receipt-preview");
  if (qty <= 0 || costMinor === null) {
    preview.textContent = "Укажите корректное количество и цену закупки";
    return;
  }
  preview.textContent = `Сумма партии: ${formatMoneyMinor(qty * costMinor)}`;
}

function updateSalePreview() {
  const qty = Number(document.getElementById("sale-qty").value) || 0;
  const priceMinor = parseInputToMinor(document.getElementById("sale-price").value);
  const commMinor = parseInputToMinor(document.getElementById("sale-commission").value || "0");
  const logMinor = parseInputToMinor(document.getElementById("sale-logistics").value || "0");
  const adsMinor = parseInputToMinor(document.getElementById("sale-ads").value || "0");
  const preview = document.getElementById("sale-preview");

  if (
    qty <= 0 ||
    priceMinor === null ||
    commMinor === null ||
    logMinor === null ||
    adsMinor === null
  ) {
    preview.textContent = "Укажите корректные суммы (до 2 знаков после запятой)";
    return;
  }
  const revenueMinor = qty * priceMinor;
  const expensesMinor = commMinor + logMinor + adsMinor;
  preview.textContent = `Выручка: ${formatMoneyMinor(revenueMinor)} | Расходы МП: ${formatMoneyMinor(expensesMinor)}`;
}

function updateSaleStockHint() {
  const hint = document.getElementById("sale-stock-hint");
  if (!hint || !state.dashboard) {
    return;
  }
  const selectedId = Number(document.getElementById("sale-product").value);
  const invItem = state.dashboard.inventory.by_product.find((p) => p.product_id === selectedId);
  const qty = invItem ? invItem.remaining_qty : 0;
  const asOf = state.dashboard.inventory.as_of_date;
  const suffix = asOf ? ` на ${formatDateRu(asOf)}` : "";
  hint.textContent = `(остаток${suffix}: ${qty} шт.)`;
}

function applyFilterFromInputs() {
  const filterError = document.getElementById("filter-error");
  const fromIso = getDateFieldIso("filter-date-from");
  const toIso = getDateFieldIso("filter-date-to");

  if (fromIso === null || toIso === null) {
    filterError.textContent = "Укажите дату в формате дд.мм.гггг (например, 06.12.2026).";
    filterError.hidden = false;
    return;
  }
  if (fromIso) {
    setDateFieldIso("filter-date-from", fromIso);
  }
  if (toIso) {
    setDateFieldIso("filter-date-to", toIso);
  }
  state.dateFrom = fromIso;
  state.dateTo = toIso;
  loadDashboard();
}

async function handleReceiptSubmit(event) {
  event.preventDefault();
  const errorBox = document.getElementById("receipt-error");
  errorBox.hidden = true;

  const receiptDateIso = getDateFieldIso("receipt-date");
  if (!receiptDateIso) {
    errorBox.textContent = "Укажите корректную дату поступления в формате дд.мм.гггг.";
    errorBox.hidden = false;
    return;
  }

  const submitBtn = document.getElementById("btn-submit-receipt");
  submitBtn.disabled = true;

  const payload = {
    receipt_date: receiptDateIso,
    product_id: Number(document.getElementById("receipt-product").value),
    qty: Number(document.getElementById("receipt-qty").value),
    unit_cost: document.getElementById("receipt-cost").value,
  };

  try {
    await apiRequest("/api/receipts", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    closeModal("modal-receipt");
    setDateFieldIso("receipt-date", "");
    await loadDashboard();
    const outOfRange = Boolean(state.dateTo && payload.receipt_date > state.dateTo);
    showToast(
      outOfRange
        ? "Поступление добавлено, но его дата позже выбранного фильтра - нажмите «Весь период»."
        : "Поступление добавлено, показатели и FIFO пересчитаны."
    );
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.hidden = false;
  } finally {
    submitBtn.disabled = false;
  }
}

async function handleSaleSubmit(event) {
  event.preventDefault();
  const errorBox = document.getElementById("sale-error");
  errorBox.hidden = true;

  const saleDateIso = getDateFieldIso("sale-date");
  if (!saleDateIso) {
    errorBox.textContent = "Укажите корректную дату продажи в формате дд.мм.гггг.";
    errorBox.hidden = false;
    return;
  }

  const submitBtn = document.getElementById("btn-submit-sale");
  submitBtn.disabled = true;

  const payload = {
    sale_date: saleDateIso,
    marketplace_id: Number(document.getElementById("sale-marketplace").value),
    product_id: Number(document.getElementById("sale-product").value),
    qty: Number(document.getElementById("sale-qty").value),
    unit_price: document.getElementById("sale-price").value,
    commission: document.getElementById("sale-commission").value || "0",
    logistics: document.getElementById("sale-logistics").value || "0",
    ads: document.getElementById("sale-ads").value || "0",
  };

  try {
    const created = await apiRequest("/api/sales", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    closeModal("modal-sale");
    setDateFieldIso("sale-date", "");
    state.expandedSales.add(created.id);
    await loadDashboard();
    const outOfRange =
      Boolean(state.dateFrom && payload.sale_date < state.dateFrom) ||
      Boolean(state.dateTo && payload.sale_date > state.dateTo);
    showToast(
      outOfRange
        ? "Продажа добавлена, но находится вне активного фильтра - нажмите «Весь период»."
        : "Продажа добавлена, себестоимость FIFO пересчитана."
    );
  } catch (err) {
    errorBox.textContent = err.message;
    errorBox.hidden = false;
  } finally {
    submitBtn.disabled = false;
  }
}

async function handleReset() {
  closeDatepicker();
  const btn = document.getElementById("btn-reset");
  btn.disabled = true;
  try {
    await apiRequest("/api/reset", { method: "POST" });
    state.dateFrom = "";
    state.dateTo = "";
    setDateFieldIso("filter-date-from", "");
    setDateFieldIso("filter-date-to", "");
    state.expandedSales.clear();
    state.hasAutoExpandedInitial = false;
    await loadMeta();
    await loadDashboard();
    showToast("База данных возвращена к эталонным тестовым данным.");
  } catch (err) {
    showToast(err.message, true);
  } finally {
    btn.disabled = false;
  }
}

function bindDatepickerEvents() {
  document.querySelectorAll("[data-datepicker]").forEach((input) => {
    input.addEventListener("click", () => openDatepicker(input));
    input.addEventListener("keydown", (event) => {
      if (event.key === "Enter" && (input.id === "filter-date-from" || input.id === "filter-date-to")) {
        event.preventDefault();
        closeDatepicker();
        applyFilterFromInputs();
      } else if (event.key === "ArrowDown") {
        event.preventDefault();
        openDatepicker(input);
      }
    });
    input.addEventListener("blur", () => {
      const parsed = getDateFieldIso(input);
      if (parsed) {
        setDateFieldIso(input, parsed);
      }
    });
  });

  document.querySelectorAll("[data-datepicker-trigger]").forEach((btn) => {
    btn.addEventListener("click", (event) => {
      event.stopPropagation();
      const target = document.getElementById(btn.dataset.datepickerTrigger);
      if (state.dp.activeInput === target && !document.getElementById("dp-popover").hidden) {
        closeDatepicker();
      } else {
        openDatepicker(target);
      }
    });
  });

  document.getElementById("dp-prev-month").addEventListener("click", () => {
    state.dp.viewMonth -= 1;
    if (state.dp.viewMonth < 0) {
      state.dp.viewMonth = 11;
      state.dp.viewYear -= 1;
    }
    renderDatepickerGrid();
  });

  document.getElementById("dp-next-month").addEventListener("click", () => {
    state.dp.viewMonth += 1;
    if (state.dp.viewMonth > 11) {
      state.dp.viewMonth = 0;
      state.dp.viewYear += 1;
    }
    renderDatepickerGrid();
  });

  document.getElementById("dp-grid").addEventListener("click", (event) => {
    const dayBtn = event.target.closest("button[data-dp-date]");
    if (dayBtn) {
      handleDateSelection(dayBtn.dataset.dpDate);
    }
  });

  document.getElementById("dp-clear").addEventListener("click", () => {
    handleDateSelection("");
  });

  document.getElementById("dp-jump-ops").addEventListener("click", () => {
    const ref = getReferenceOperationYearMonth();
    state.dp.viewYear = ref.year;
    state.dp.viewMonth = ref.month;
    renderDatepickerGrid();
  });

  document.addEventListener("mousedown", (event) => {
    const popover = document.getElementById("dp-popover");
    if (popover.hidden) {
      return;
    }
    const clickedInsidePopover = popover.contains(event.target);
    const clickedActiveWrap =
      state.dp.activeInput && state.dp.activeInput.closest(".date-input-wrap")?.contains(event.target);
    if (!clickedInsidePopover && !clickedActiveWrap) {
      closeDatepicker();
    }
  });

  window.addEventListener("resize", () => {
    const popover = document.getElementById("dp-popover");
    if (!popover.hidden && state.dp.activeInput) {
      positionDatepicker(state.dp.activeInput, popover);
    }
  });

  window.addEventListener(
    "scroll",
    () => {
      const popover = document.getElementById("dp-popover");
      if (!popover.hidden && state.dp.activeInput) {
        positionDatepicker(state.dp.activeInput, popover);
      }
    },
    true
  );
}

function bindEvents() {
  bindDatepickerEvents();

  document.getElementById("btn-apply-filter").addEventListener("click", () => {
    closeDatepicker();
    applyFilterFromInputs();
  });

  document.getElementById("preset-all").addEventListener("click", () => {
    closeDatepicker();
    state.dateFrom = "";
    state.dateTo = "";
    setDateFieldIso("filter-date-from", "");
    setDateFieldIso("filter-date-to", "");
    loadDashboard();
  });

  document.getElementById("preset-dec-6-7").addEventListener("click", () => {
    closeDatepicker();
    state.dateFrom = "2026-12-06";
    state.dateTo = "2026-12-07";
    setDateFieldIso("filter-date-from", "2026-12-06");
    setDateFieldIso("filter-date-to", "2026-12-07");
    loadDashboard();
  });

  document.getElementById("btn-open-receipt").addEventListener("click", () => {
    openModal("modal-receipt");
  });
  document.getElementById("btn-open-sale").addEventListener("click", () => {
    openModal("modal-sale");
  });
  document.getElementById("btn-reset").addEventListener("click", handleReset);

  document.querySelectorAll("[data-close-modal]").forEach((btn) => {
    btn.addEventListener("click", () => closeModal(btn.dataset.closeModal));
  });

  document.querySelectorAll(".modal-backdrop").forEach((backdrop) => {
    backdrop.addEventListener("click", (event) => {
      if (event.target === backdrop) {
        closeModal(backdrop.id);
      }
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") {
      return;
    }
    const popover = document.getElementById("dp-popover");
    if (!popover.hidden) {
      closeDatepicker();
      return;
    }
    closeModal("modal-receipt");
    closeModal("modal-sale");
  });

  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  document.getElementById("btn-toggle-all-fifo").addEventListener("click", () => {
    const sales = state.dashboard?.sales || [];
    if (!sales.length) {
      return;
    }
    const allExpanded = sales.every((s) => state.expandedSales.has(s.sale_id));
    if (allExpanded) {
      state.expandedSales.clear();
    } else {
      sales.forEach((s) => state.expandedSales.add(s.sale_id));
    }
    renderSalesTable(sales);
  });

  const salesTbody = document.getElementById("tbody-sales");
  const toggleSaleRow = (row) => {
    const saleId = Number(row.dataset.saleId);
    if (state.expandedSales.has(saleId)) {
      state.expandedSales.delete(saleId);
    } else {
      state.expandedSales.add(saleId);
    }
    renderSalesTable(state.dashboard.sales);
  };

  salesTbody.addEventListener("click", (event) => {
    const row = event.target.closest("tr.sale-row");
    if (row) {
      toggleSaleRow(row);
    }
  });

  salesTbody.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" && event.key !== " ") {
      return;
    }
    const row = event.target.closest("tr.sale-row");
    if (row) {
      event.preventDefault();
      toggleSaleRow(row);
    }
  });

  document.getElementById("form-receipt").addEventListener("submit", handleReceiptSubmit);
  document.getElementById("form-sale").addEventListener("submit", handleSaleSubmit);

  ["receipt-qty", "receipt-cost"].forEach((id) => {
    document.getElementById(id).addEventListener("input", updateReceiptPreview);
  });
  ["sale-qty", "sale-price", "sale-commission", "sale-logistics", "sale-ads"].forEach((id) => {
    document.getElementById(id).addEventListener("input", updateSalePreview);
  });
  document.getElementById("sale-product").addEventListener("change", updateSaleStockHint);
}

async function init() {
  bindEvents();
  try {
    await loadMeta();
    await loadDashboard();
  } catch (err) {
    showToast(err.message || "Не удалось загрузить данные дашборда.", true);
  }
}

document.addEventListener("DOMContentLoaded", init);
