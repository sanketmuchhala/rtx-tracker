(() => {
  "use strict";

  const API_BASE = "https://rtx-5090-founders-edition-tracker-production.up.railway.app";
  const API_ENABLED = true;

  const retailers = [
    {key: "best_buy", id: "bb", name: "Best Buy", sku: "6614151", prices: [1999.99]},
    {key: "nvidia", id: "nv", name: "NVIDIA Marketplace", sku: "NVGFT590", prices: [1999]},
    {key: "newegg", id: "ne", name: "Newegg", sku: "1FT-0004-008V4", prices: [1999, 1999.99], checkSeller: true},
    {key: "walmart", id: "wm", name: "Walmart", sku: "15176552726", prices: [1999, 1999.99], checkSeller: true},
  ];
  const EMPTY_CHECK = Object.fromEntries(retailers.map(({key}) => [key, "unknown"]));
  EMPTY_CHECK.last_checked = null;
  const MAX_AGE_MS = 360_000;

  const FALLBACK_RESTOCKS = [
    {
      event_id: "E12-NV",
      date: "2026-09-04",
      end_date: "2026-09-07",
      weekday: "Friday",
      retailer: "NVIDIA (PAX West 2026, in-person)",
      price_usd: "1999.0",
      availability_duration: "Sep 4-7, codes sold out by Sep 6",
      source_url: "https://www.tomshardware.com/pc-components/gpus/nvidia-sells-rtx-5090-5080-and-5070-at-msrp-at-pax-west",
      confidence: "confirmed",
      event_type: "event_sale",
      notes: "Verified Priority Access IRL at PAX West 2026, Seattle. Purchase codes redeemable on the NVIDIA store; 5090 codes sold out by Sep 6. In-person only.",
    },
    {
      event_id: "E11-NV",
      date: "2026-08-06",
      end_date: "2026-08-09",
      weekday: "Thursday",
      retailer: "NVIDIA (QuakeCon 2026, in-person)",
      price_usd: "1999.0",
      availability_duration: "Aug 6-9, while supplies last",
      source_url: "https://www.pcguide.com/news/nvidia-is-selling-rtx-50-series-gpus-for-msrp-during-quakecon-2026-or-you-could-win-one-for-free/",
      confidence: "confirmed",
      event_type: "event_sale",
      notes: "Verified Priority Access IRL at QuakeCon 2026, Gaylord Texan, Grapevine TX. In-person over-the-counter MSRP sale.",
    },
    {
      event_id: "E09-BB",
      date: "2025-08-29",
      end_date: "",
      weekday: "Friday",
      retailer: "Best Buy",
      price_usd: "1999.99",
      availability_duration: "minutes",
      source_url: "https://www.nowinstock.net/full_historydetails/1694/80141/",
      confidence: "reported",
      event_type: "restock",
      notes: "NowInStock tracker flips only; no independent buyer post found.",
    },
    {
      event_id: "E08-BB",
      date: "2025-08-28",
      end_date: "",
      weekday: "Thursday",
      retailer: "Best Buy",
      price_usd: "1999.99",
      availability_duration: "minutes",
      source_url: "https://www.nowinstock.net/full_historydetails/1694/80141/",
      confidence: "confirmed",
      event_type: "restock",
      notes: "Corroborated by TrackaLacker Instagram the same day: FE in stock at MSRP.",
    },
    {
      event_id: "E07-BB",
      date: "2025-05-29",
      end_date: "",
      weekday: "Thursday",
      retailer: "Best Buy",
      price_usd: "1999.99",
      availability_duration: "minutes (8 flips)",
      source_url: "https://www.nowinstock.net/full_historydetails/1694/80141/",
      confidence: "reported",
      event_type: "restock",
      notes: "NowInStock tracker flips only; no independent buyer post found.",
    },
    {
      event_id: "E06-BB",
      date: "2025-05-09",
      end_date: "",
      weekday: "Friday",
      retailer: "Best Buy",
      price_usd: "1999.99",
      availability_duration: "~60-100 sec",
      source_url: "https://www.facebook.com/groups/pcbuilderandsetups/permalink/1320356013097769/",
      confidence: "confirmed",
      event_type: "restock",
      notes: "Friday drop. NowInStock flips 12:01/12:19 EST; Facebook post, 21 comments, sellouts in ~60-100 sec.",
    },
    {
      event_id: "E05-BB",
      date: "2025-04-17",
      end_date: "",
      weekday: "Thursday",
      retailer: "Best Buy",
      price_usd: "1999.99",
      availability_duration: "minutes (sold out while buyers were in queue)",
      source_url: "https://hardforum.com/threads/h-stock-alerts-tips-tears-2025.2005068/page-213",
      confidence: "confirmed",
      event_type: "restock",
      notes: "Best Buy morning FE drop corroborated by HardForum and Best Buy Q&A; no HotStock alert fired.",
    },
    {
      event_id: "E04-NV",
      date: "2025-02-26",
      end_date: "2025-02-27",
      weekday: "Wednesday",
      retailer: "NVIDIA Marketplace",
      price_usd: "1999.0",
      availability_duration: "invite wave Feb 26-27",
      source_url: "https://www.pcguide.com/news/rtx-5090-and-rtx-5080-available-at-msrp-again-as-nvidia-rolls-out-first-wave-of-priority-access-invites/",
      confidence: "confirmed",
      event_type: "vpa_wave",
      notes: "First VPA invite wave: 18 Reddit users confirmed 'You've Been Selected' emails with a Marketplace order link for 5090 FE $1,999.",
    },
    {
      event_id: "E03-BB",
      date: "2025-02-20",
      end_date: "",
      weekday: "Thursday",
      retailer: "Best Buy",
      price_usd: "1999.99",
      availability_duration: "minutes (3 flips)",
      source_url: "https://www.nowinstock.net/full_historydetails/1694/80141/",
      confidence: "reported",
      event_type: "restock",
      notes: "NowInStock tracker flips only, 11:31-12:04 EST. Same day VPA enrollment opened (separate event).",
    },
    {
      event_id: "E03-NV",
      date: "2025-02-20",
      end_date: "",
      weekday: "Thursday",
      retailer: "NVIDIA Marketplace",
      price_usd: "1999.0",
      availability_duration: "enrollment window",
      source_url: "https://www.techspot.com/news/106847-nvidia-launches-verified-priority-access-scarce-rtx-5090.html",
      confidence: "confirmed",
      event_type: "vpa_enrollment",
      notes: "Verified Priority Access US enrollment opened (invite-only; not a public restock).",
    },
    {
      event_id: "E02-BB",
      date: "2025-02-12",
      end_date: "",
      weekday: "Wednesday",
      retailer: "Best Buy",
      price_usd: "1999.99",
      availability_duration: "minutes (5 flips)",
      source_url: "https://www.nowinstock.net/full_historydetails/1694/80141/",
      confidence: "confirmed",
      event_type: "restock",
      notes: "Buyer corroboration: TrackaLacker Trustpilot reviews and a Best Buy review ('2nd chance since launch').",
    },
    {
      event_id: "E01-NV",
      date: "2025-01-30",
      end_date: "",
      weekday: "Thursday",
      retailer: "NVIDIA Marketplace",
      price_usd: "1999.0",
      availability_duration: "minutes (<1 hour)",
      source_url: "https://www.polygon.com/news/518422/nvidia-rtx-geforce-5080-5090-graphics-cards-sold-out",
      confidence: "confirmed",
      event_type: "launch",
      notes: "Launch day, 6:00 AM PT / 9:00 AM ET. Sold out within minutes.",
    },
    {
      event_id: "E01-BB",
      date: "2025-01-30",
      end_date: "",
      weekday: "Thursday",
      retailer: "Best Buy",
      price_usd: "1999.99",
      availability_duration: "minutes (<1 hour)",
      source_url: "https://www.polygon.com/news/518422/nvidia-rtx-geforce-5080-5090-graphics-cards-sold-out",
      confidence: "confirmed",
      event_type: "launch",
      notes: "Launch day. Sold out within minutes at Best Buy and all major US retailers.",
    },
  ];

  const state = {
    lastCheck: null,
    restocks: FALLBACK_RESTOCKS,
    forecast: [],
    daily: [],
    activeFilter: "all",
    checking: false,
  };

  async function fetchJSON(url, timeoutMs = 8000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    try {
      const resp = await fetch(url, { cache: "no-store", signal: controller.signal });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      return await resp.json();
    } finally {
      clearTimeout(timer);
    }
  }

  async function keepLoadingVisible(element, startedAt) {
    if (!element?.classList.contains("is-loading")) return;
    const remaining = 650 - (performance.now() - startedAt);
    if (remaining > 0) await new Promise((resolve) => setTimeout(resolve, remaining));
  }

  function apiRows(payload) {
    const rows = Array.isArray(payload) ? payload : payload?.rows || payload?.items || [];
    if (!Array.isArray(rows)) return [];
    return rows.map((row) => {
      const obj = {};
      for (const [k, v] of Object.entries(row)) obj[k] = v == null ? "" : String(v);
      return obj;
    });
  }

  function parseCSV(text) {
    const rows = [];
    let row = [];
    let field = "";
    let inQuotes = false;

    for (let i = 0; i < text.length; i++) {
      const ch = text[i];
      const next = text[i + 1];
      if (inQuotes) {
        if (ch === '"' && next === '"') {
          field += '"';
          i++;
        } else if (ch === '"') {
          inQuotes = false;
        } else {
          field += ch;
        }
      } else {
        if (ch === '"') {
          inQuotes = true;
        } else if (ch === ",") {
          row.push(field);
          field = "";
        } else if (ch === "\n") {
          row.push(field.replace(/\r$/, ""));
          if (row.some((c) => c.length > 0)) rows.push(row);
          row = [];
          field = "";
        } else {
          field += ch;
        }
      }
    }
    if (field.length > 0 || row.length > 0) {
      row.push(field.replace(/\r$/, ""));
      if (row.some((c) => c.length > 0)) rows.push(row);
    }
    if (rows.length < 2) return [];
    const headers = rows[0].map((h) => h.trim());
    return rows.slice(1).map((r) => {
      const obj = {};
      headers.forEach((h, idx) => {
        obj[h] = (r[idx] || "").trim();
      });
      return obj;
    });
  }

  function escapeHTML(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function formatUSD(val, fallback) {
    const num = Number(val);
    if (!Number.isFinite(num)) return fallback;
    return num.toLocaleString("en-US", {
      style: "currency",
      currency: "USD",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }

  function formatLongDate(dateStr, endDateStr) {
    const d = new Date(`${dateStr}T12:00:00Z`);
    if (Number.isNaN(d.getTime())) return dateStr;
    const base = d.toLocaleDateString("en-US", {
      month: "long",
      day: "numeric",
      year: "numeric",
      timeZone: "UTC",
    });
    if (!endDateStr) return base;
    const e = new Date(`${endDateStr}T12:00:00Z`);
    if (Number.isNaN(e.getTime())) return `${base} – ${endDateStr}`;
    const endFmt = e.toLocaleDateString("en-US", {
      month: "short",
      day: "numeric",
      year: "numeric",
      timeZone: "UTC",
    });
    return `${base} – ${endFmt}`;
  }

  function formatTimestamp(iso) {
    if (!iso) return { exact: "Unknown", relative: "—" };
    const date = new Date(iso);
    if (Number.isNaN(date.getTime())) return { exact: iso, relative: "—" };

    const exact = date.toLocaleString(undefined, {
      month: "short",
      day: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      timeZoneName: "short",
    });

    const diffMs = Date.now() - date.getTime();
    let relative;
    if (diffMs < 0) relative = "just now";
    else if (diffMs < 60_000) relative = `${Math.max(1, Math.floor(diffMs / 1000))}s ago`;
    else if (diffMs < 3_600_000) relative = `${Math.floor(diffMs / 60_000)}m ago`;
    else if (diffMs < 86_400_000) {
      const h = Math.floor(diffMs / 3_600_000);
      const m = Math.floor((diffMs % 3_600_000) / 60_000);
      relative = `${h}h ${m}m ago`;
    } else {
      relative = `${Math.floor(diffMs / 86_400_000)}d ago`;
    }
    return { exact, relative };
  }

  function showToast(msg) {
    const el = document.getElementById("toast");
    if (!el) return;
    el.textContent = msg;
    el.classList.add("show");
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.remove("show"), 2500);
  }

  function setApiSource(label, viaApi) {
    const el = document.getElementById("api-source");
    if (el) el.textContent = label;
    const statusEl = document.getElementById("monitor-status");
    if (statusEl) {
      statusEl.textContent = viaApi ? "Operational" : "Static Fallback";
      statusEl.className = `component-status ${viaApi ? "status-operational" : "status-muted"}`;
    }
  }

  function applyRetailerStatus(prefix, status, priceVal, fallbackPrice) {
    const statusEl = document.getElementById(`${prefix}-status`);
    const priceEl = document.getElementById(`${prefix}-price`);
    if (priceEl) priceEl.textContent = priceVal == null ? `MSRP ${fallbackPrice}` : formatUSD(priceVal, fallbackPrice);
    if (!statusEl) return;

    if (status === "in_stock") {
      statusEl.textContent = "In Stock";
      statusEl.className = "component-status status-instock";
    } else if (status === "rate_limited") {
      statusEl.textContent = "Rate limited";
      statusEl.className = "component-status status-unknown";
    } else if (status === "blocked") {
      statusEl.textContent = "Blocked";
      statusEl.className = "component-status status-unknown";
    } else if (status === "delisted") {
      statusEl.textContent = "Delisted";
      statusEl.className = "component-status status-delisted";
    } else if (status === "unknown") {
      statusEl.textContent = "Unknown";
      statusEl.className = "component-status status-unknown";
    } else {
      statusEl.textContent = "Sold Out";
      statusEl.className = "component-status status-soldout";
    }
  }

  function renderCheckStatus(data) {
    state.lastCheck = data;
    for (const {key, id, prices} of retailers) {
      const target = prices.map(price => formatUSD(price)).join(" or ");
      applyRetailerStatus(id, data[key], data[`price_${key}_usd`], target);
    }

    const detailList = document.getElementById("retailer-details");
    if (detailList) {
      detailList.innerHTML = retailers.map(({key, id, name}) => {
        const detail = data.details?.[key];
        const observation = detail?.status_label || ({unknown: "No readable retailer answer", blocked: "Retailer refused the automated check", rate_limited: "Checking too often; slowing down", delisted: "Retailer no longer lists this item"}[data[key]] || "Status reported");
        const checked = detail?.checked_at ? formatTimestamp(detail.checked_at).exact : "Check time unavailable";
        const price = data[`price_${key}_usd`] == null ? "Target price shown on product page" : formatUSD(data[`price_${key}_usd`]);
        const links = {best_buy: "https://www.bestbuy.com/product/nvidia-geforce-rtx-5090-founders-edition-32gb-gddr7-pci-express-5-0-graphics-card-dark-gun-metal/6614151", nvidia: "https://marketplace.nvidia.com/en-us/consumer/graphics-cards/geforce-rtx-5090-founders-edition/", newegg: "https://www.newegg.com/nvidia-founder-edition-900-1g144-2530-000-geforce-rtx-5090-32gb-graphics-card-double-fans/p/1FT-0004-008V4", walmart: "https://www.walmart.com/ip/15176552726"};
        return `<article class="retailer-detail-row">
          <div class="retailer-main"><strong>${escapeHTML(name)}</strong><a href="${links[key]}" target="_blank" rel="noopener noreferrer">Open listing ↗</a></div>
          <span class="retailer-badge ${escapeHTML(data[key])}">${escapeHTML(data[key].replace("_", " "))}</span>
          <span class="retailer-price">${escapeHTML(price)}</span>
          <div class="retailer-observation"><span>${escapeHTML(observation)}</span><time>${escapeHTML(checked)}</time></div>
        </article>`;
      }).join("");
      detailList.classList.remove("is-loading", "is-refreshing");
      detailList.setAttribute("aria-busy", "false");
    }
    const ts = formatTimestamp(data.last_checked);
    const checkedEl = document.getElementById("last-checked");
    const relEl = document.getElementById("last-checked-rel");
    if (checkedEl) checkedEl.textContent = ts.exact;
    if (relEl) relEl.textContent = ts.relative;

    const banner = document.getElementById("global-banner");
    const titleEl = document.getElementById("banner-title");
    const subEl = document.getElementById("banner-sub");
    const available = retailers.filter(({key}) => data[key] === "in_stock");
    const anyUnknown = retailers.some(({key}) => ["unknown", "blocked", "rate_limited"].includes(data[key]));

    if (banner) {
      banner.classList.remove("is-loading", "is-checking");
      banner.setAttribute("aria-busy", "false");
      banner.classList.remove("state-instock", "state-soldout", "state-unknown");
      if (available.length) {
        banner.classList.add("state-instock");
        const where = available.map(({key, name, prices}) => {
          const price = data[`price_${key}_usd`];
          return `${name} (${formatUSD(price)}${prices.includes(price) ? "" : ", above MSRP"})`;
        }).join(" & ");
        titleEl.textContent = `In Stock — ${where}`;
        subEl.textContent = "The retailer confirmed its direct offer twice. Prices are before applicable sales tax.";
        document.title = "In Stock — RTX 5090 FE Status";
      } else if (anyUnknown) {
        banner.classList.add("state-unknown");
        titleEl.textContent = "Availability unconfirmed";
        subEl.textContent = "A current retailer offer could not be verified. See the forecast below for estimated watch windows.";
        document.title = "RTX 5090 Founders Edition Status";
      } else {
        banner.classList.add("state-soldout");
        titleEl.textContent = "All Tracked Retailers Sold Out";
        subEl.textContent = "Monitoring new Founders Edition cards at US retail price before applicable sales tax.";
        document.title = "RTX 5090 Founders Edition Status";
      }
    }
  }

  function renderUptimeStrip(containerId, readoutId, summaryId, rows, colKey, retailerLabel) {
    const strip = document.getElementById(containerId);
    const readout = document.getElementById(readoutId);
    const summary = document.getElementById(summaryId);
    if (!strip || !rows.length) return;

    const windowRows = rows.slice(-90);
    const dropDays = windowRows.filter((r) => r[colKey] === "1").length;
    const pct = ((dropDays / windowRows.length) * 100).toFixed(2);
    if (summary) {
      summary.textContent = dropDays === 0
        ? `0 restock days in last ${windowRows.length}d`
        : `${dropDays} restock day${dropDays === 1 ? "" : "s"} (${pct}%) in last ${windowRows.length}d`;
    }

    const frag = document.createDocumentFragment();
    windowRows.forEach((r) => {
      const val = r[colKey];
      const bar = document.createElement("div");
      const cls = val === "1" ? "bar-drop" : val === "0" ? "bar-soldout" : "";
      bar.className = `uptime-bar ${cls}`;
      bar.tabIndex = 0;
      const statusLabel = val === "1" ? "Verified In Stock" : val === "0" ? "Confirmed Sold Out" : "Unobserved";
      bar.setAttribute("aria-label", `${r.date} (${r.weekday}): ${statusLabel}`);
      const show = () => {
        if (!readout) return;
        readout.innerHTML = `<span><strong>${escapeHTML(r.date)}</strong> (${escapeHTML(r.weekday)})</span><span>${escapeHTML(retailerLabel)}: <strong>${statusLabel}</strong></span>`;
      };
      bar.addEventListener("mouseenter", show);
      bar.addEventListener("focus", show);
      bar.addEventListener("click", show);
      frag.appendChild(bar);
    });

    strip.innerHTML = "";
    strip.appendChild(frag);
  }

  function renderDailyStrips(rows) {
    if (!rows.length) return;
    renderUptimeStrip("bb-strip", "bb-readout", "bb-summary", rows, "bestbuy_in_stock", "Best Buy");
    renderUptimeStrip("nv-strip", "nv-readout", "nv-summary", rows, "nvidia_in_stock", "NVIDIA Marketplace");
  }

  function buildFallbackDaily() {
    const weekdayNames = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
    const end = new Date("2026-12-07T12:00:00Z");
    return Array.from({ length: 90 }, (_, idx) => {
      const d = new Date(end.getTime() - (89 - idx) * 86_400_000);
      const iso = d.toISOString().slice(0, 10);
      return {
        date: iso,
        weekday: weekdayNames[d.getUTCDay()],
        // No in-stock days in the last 90d (last online sighting Feb 2, 2026).
        // The old Sep 16, 2026 marker was removed: that Monity claim was
        // downgraded to excluded on Dec 7 validation.
        bestbuy_in_stock: iso === "2026-12-07" ? "0" : "unknown",
        nvidia_in_stock: iso === "2026-12-07" ? "0" : "unknown",
        event_flag: "0",
      };
    });
  }

  function buildFallbackForecast() {
    const weekdayNames = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
    // Forecast-v3 fallback: trailing-90-day window holds zero online
    // events, so every day is the smoothed floor (0.0082), holidays halved.
    const baselineByDay = { 0: 0.0309, 1: 0.0722, 2: 0.0625, 3: 0.1146, 4: 0.1443, 5: 0.1237, 6: 0.0515 }; // v1 online weekday rates
    const holidays = new Set(["2026-12-24", "2026-12-25", "2026-12-31", "2027-01-01"]);
    const todayPT = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit", day: "2-digit",
    }).format(new Date());
    const start = new Date(`${todayPT}T12:00:00Z`);
    return Array.from({ length: 30 }, (_, i) => {
      const d = new Date(start.getTime() + i * 86_400_000);
      const dow = d.getUTCDay();
      const date = d.toISOString().slice(0, 10);
      const v3 = holidays.has(date) ? 0.0041 : 0.0082;
      return {
        date,
        weekday: weekdayNames[dow],
        timesfm_daily_prob: "0.0000",
        v3_daily_prob: v3.toFixed(4),
        baseline_daily_prob: baselineByDay[dow].toFixed(4),
      };
    });
  }

  function renderForecastChart(rows) {
    const barsEl = document.getElementById("forecast-bars");
    const readoutEl = document.getElementById("forecast-readout");
    const startEl = document.getElementById("axis-start");
    const midEl = document.getElementById("axis-mid");
    const endEl = document.getElementById("axis-end");
    if (!barsEl || !rows.length) return;

    const barCount = 96;
    const colors = { rest: [203, 213, 225], mid: [45, 212, 191], peak: [13, 148, 136] };
    const mix = (a, b, t) => `rgb(${a.map((value, i) => Math.round(value + (b[i] - value) * t)).join(",")})`;
    const colorAt = (t) => t < 0.5
      ? mix(colors.rest, colors.mid, t * 2)
      : mix(colors.mid, colors.peak, (t - 0.5) * 2);
    const probOf = (row) => Math.max(0, Number(row.timesfm_daily_prob ?? row.v3_daily_prob ?? row.baseline_daily_prob) || 0);
    const maxP = Math.max(...rows.map(probOf), 0.0001);
    const todayPT = new Intl.DateTimeFormat("en-CA", {
      timeZone: "America/Los_Angeles", year: "numeric", month: "2-digit", day: "2-digit",
    }).format(new Date());
    const upcoming = rows.filter((row) => row.date >= todayPT);
    const peak = upcoming.length ? Math.max(...upcoming.map(probOf)) : 0;
    const best = upcoming.find((row) => probOf(row) === peak && row.weekday === "Thursday")
      || upcoming.find((row) => probOf(row) === peak);
    const bestIndex = best ? rows.indexOf(best) : -1;
    const windowEl = document.querySelector(".forecast-window");
    if (windowEl) windowEl.textContent = best
      ? `TimesFM prediction · ${best.weekday}, ${best.date} · ${(peak * 100).toFixed(2)}% daily estimate`
      : "No upcoming dates in this forecast.";
    if (startEl) startEl.textContent = rows[0].date;
    if (midEl) midEl.textContent = rows[Math.floor(rows.length / 2)].date;
    if (endEl) endEl.textContent = rows[rows.length - 1].date;
    const rangeEl = document.getElementById("forecast-range");
    if (rangeEl) rangeEl.textContent = `${rows[0].date} – ${rows[rows.length - 1].date}`;
    const noteEl = document.querySelector(".forecast-note-inline");
    if (noteEl) {
      const expectedDays = rows.reduce((sum, row) => sum + (Number(row.timesfm_daily_prob) || 0), 0);
      noteEl.textContent = `TimesFM estimate · ${expectedDays.toFixed(2)} expected in-stock days across ${rows.length} days`;
    }

    const values = Array.from({ length: barCount }, (_, i) => {
      const point = (i / (barCount - 1)) * (rows.length - 1);
      const left = Math.floor(point);
      const right = Math.min(rows.length - 1, left + 1);
      const fraction = point - left;
      return probOf(rows[left]) + (probOf(rows[right]) - probOf(rows[left])) * fraction;
    });
    barsEl.innerHTML = values.map((value, i) => {
      const height = 0.12 + (value / maxP) * 0.70;
      const dayIndex = Math.round((i / (barCount - 1)) * (rows.length - 1));
      const predictionMark = dayIndex === bestIndex ? " is-top-prediction" : "";
      return `<span class="forecast-wave-bar${predictionMark}" aria-hidden="true" style="transform:scaleY(${height});background-color:${colorAt(0)}"></span>`;
    }).join("");
    barsEl.classList.remove("is-loading");
    barsEl.setAttribute("aria-busy", "false");
    barsEl.setAttribute("aria-valuemax", String(rows.length - 1));
    barsEl.setAttribute("aria-valuemin", "0");

    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)");
    const bars = [...barsEl.querySelectorAll(".forecast-wave-bar")];
    let activeIndex = Math.max(0, bestIndex);
    let targetX = (activeIndex / Math.max(rows.length - 1, 1)) * (barCount - 1);
    let currentX = targetX;
    let targetStrength = 0;
    let strength = 0;
    let frame = 0;
    let running = false;
    let readoutIndex = -1;

    const updateReadout = (idx) => {
      const row = rows[idx];
      if (!row || !readoutEl) return;
      activeIndex = idx;
      if (idx !== readoutIndex) {
        const timesFM = Number(row.timesfm_daily_prob) || 0;
        const weekday = Number(row.v3_daily_prob ?? row.baseline_daily_prob) || 0;
        const highlighted = idx === bestIndex ? " · Top prediction" : "";
        readoutEl.innerHTML = `<span><strong>${escapeHTML(row.weekday)}, ${escapeHTML(row.date)}</strong>${highlighted}</span><span>TimesFM: <strong>${(timesFM * 100).toFixed(2)}%</strong> · Weekday: <strong>${(weekday * 100).toFixed(2)}%</strong></span>`;
        barsEl.setAttribute("aria-valuenow", String(idx));
        barsEl.setAttribute("aria-valuetext", `${row.weekday}, ${row.date}. TimesFM prediction ${(timesFM * 100).toFixed(2)} percent per day.`);
        readoutIndex = idx;
      }
      kick();
    };

    const paint = () => {
      currentX += (targetX - currentX) * (reduced.matches ? 1 : 0.18);
      strength += (targetStrength - strength) * (reduced.matches ? 1 : 0.12);
      for (let i = 0; i < barCount; i++) {
        const dayPoint = (i / (barCount - 1)) * (rows.length - 1);
        const dayIndex = Math.round(dayPoint);
        const distance = i - currentX;
        const cursorLift = Math.exp(-(distance * distance) / (2 * 3.2 * 3.2)) * strength;
        const selectedLift = dayIndex === activeIndex ? 0.34 : 0;
        const height = 0.12 + (values[i] / maxP) * 0.70;
        const interactiveLift = cursorLift * 0.26;
        bars[i].style.transform = `scaleY(${height + (1 - height) * interactiveLift})`;
        bars[i].style.backgroundColor = colorAt(Math.max(selectedLift, cursorLift));
      }
      const settled = Math.abs(targetX - currentX) < 0.01 && Math.abs(targetStrength - strength) < 0.005;
      if (settled) {
        running = false;
        return;
      }
      frame = requestAnimationFrame(paint);
    };
    const kick = () => {
      if (running) return;
      running = true;
      frame = requestAnimationFrame(paint);
    };
    const dayAtX = (x) => Math.max(0, Math.min(rows.length - 1,
      Math.round((x / Math.max(barCount - 1, 1)) * (rows.length - 1))));
    const moveTo = (idx) => {
      targetX = (idx / Math.max(rows.length - 1, 1)) * (barCount - 1);
      targetStrength = 0;
      updateReadout(idx);
    };
    const onPointerMove = (event) => {
      const rect = barsEl.getBoundingClientRect();
      const x = Math.max(0, Math.min(barCount - 1, ((event.clientX - rect.left) / rect.width) * barCount - 0.5));
      if (targetStrength === 0) currentX = x;
      targetX = x;
      targetStrength = reduced.matches ? 0 : 1;
      updateReadout(dayAtX(x));
    };
    const onPointerLeave = () => {
      targetStrength = 0;
      kick();
    };
    barsEl.addEventListener("pointermove", onPointerMove);
    barsEl.addEventListener("pointerdown", onPointerMove);
    barsEl.addEventListener("pointerleave", onPointerLeave);
    barsEl.addEventListener("pointercancel", onPointerLeave);
    barsEl.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
        event.preventDefault();
        moveTo(Math.max(0, activeIndex - 1));
      } else if (event.key === "ArrowRight" || event.key === "ArrowUp") {
        event.preventDefault();
        moveTo(Math.min(rows.length - 1, activeIndex + 1));
      } else if (event.key === "Home") {
        event.preventDefault();
        moveTo(0);
      } else if (event.key === "End") {
        event.preventDefault();
        moveTo(rows.length - 1);
      }
    });
    updateReadout(Math.max(0, bestIndex));
  }

  function labelForType(type) {
    switch (type) {
      case "restock":
        return "Online restock";
      case "launch":
        return "Launch";
      case "event_sale":
        return "In-person event";
      case "vpa_enrollment":
        return "VPA enrollment";
      case "vpa_wave":
        return "VPA invite wave";
      default:
        return type || "Event";
    }
  }

  function renderRestocks() {
    const container = document.getElementById("incident-list");
    if (!container) return;

    const sorted = [...state.restocks].sort((a, b) => (b.date || "").localeCompare(a.date || ""));
    const filtered = sorted.filter((r) => {
      if (state.activeFilter === "bestbuy") return /best buy/i.test(r.retailer);
      if (state.activeFilter === "nvidia") return /nvidia/i.test(r.retailer);
      if (state.activeFilter === "online") return r.event_type === "restock" || r.event_type === "launch";
      return true;
    });

    if (!filtered.length) {
      container.innerHTML = `<p style="color:var(--text-muted);margin:12px 0;">No events match this filter.</p>`;
      return;
    }

    // Group by date key (just like a status page incident timeline)
    const groups = [];
    const byKey = new Map();
    filtered.forEach((r) => {
      const key = r.end_date ? `${r.date}|${r.end_date}` : r.date;
      if (!byKey.has(key)) {
        const g = { date: r.date, endDate: r.end_date, items: [] };
        byKey.set(key, g);
        groups.push(g);
      }
      byKey.get(key).items.push(r);
    });

    container.innerHTML = groups
      .map((g) => {
        const heading = formatLongDate(g.date, g.endDate);
        const itemsHtml = g.items
          .map((r) => {
            const price = formatUSD(r.price_usd, "$1,999.00");
            const conf = (r.confidence || "reported").toLowerCase();
            const confClass = conf === "confirmed" ? "pill-confirmed" : "pill-reported";
            const metaParts = [
              price,
              r.availability_duration || null,
              r.time_pt ? `${r.time_pt} PT` : null,
            ].filter(Boolean);
            const src = r.source_url
              ? `<a href="${escapeHTML(r.source_url)}" target="_blank" rel="noopener noreferrer">Source ↗</a>`
              : "";
            return `
              <div class="incident-item type-${escapeHTML(r.event_type || "other")}">
                <div class="incident-head">
                  <span class="incident-title">${escapeHTML(r.retailer)} &mdash; ${escapeHTML(labelForType(r.event_type))}</span>
                  <span class="incident-badges">
                    <span class="pill ${confClass}">${escapeHTML(conf)}</span>
                  </span>
                </div>
                <p class="incident-notes">${escapeHTML(r.notes)}</p>
                <div class="incident-meta">
                  <span class="tabular">${escapeHTML(metaParts.join(" · "))}</span>
                  ${src}
                </div>
              </div>
            `;
          })
          .join("");

        return `
          <div class="incident-day">
            <h3 class="incident-date">${escapeHTML(heading)}</h3>
            ${itemsHtml}
          </div>
        `;
      })
      .join("");
  }

  function fresh(timestamp) {
    const age = Date.now() - Date.parse(timestamp);
    return age >= 0 && age < MAX_AGE_MS;
  }

  // Mirrors price_accepted in api/stock.py: Best Buy's API decides stock on its
  // orderable status and reports the real price; the page checks still need MSRP.
  function priceAccepted(key, prices, price) {
    if (key === "best_buy") return typeof price === "number" && price > 0;
    return prices.includes(price);
  }

  function normalizeStatusPayload(raw, live) {
    const timestamp = live ? raw.checked_at : raw.last_checked;
    const result = {...EMPTY_CHECK, last_checked: timestamp || null};
    for (const {key, sku, prices, name, checkSeller} of retailers) {
      const item = raw[key];
      if (!fresh(timestamp)) continue;
      if (["sold_out", "blocked", "rate_limited", "delisted"].includes(item?.status ?? item)) result[key] = item?.status ?? item;
      if (item?.detail || item?.scheduled_check) {
        const observation = item.scheduled_check || {checked_at: timestamp, detail: item.detail, status: item.status};
        result.details ||= {};
        result.details[key] = {checked_at: observation.checked_at || timestamp,
          status_label: observation.detail || observation.status};
      }
      if (live && item?.status === "in_stock" && item.verified === true &&
          item.sku === sku && item.currency === "USD" && priceAccepted(key, prices, item.price_usd) &&
          (!checkSeller || item.seller === name)) {
        result[key] = "in_stock";
        result[`price_${key}_usd`] = item.price_usd;
      }
    }
    return result;
  }

  function expireStatus() {
    const check = state.lastCheck;
    if (check?.last_checked && !fresh(check.last_checked)) {
      renderCheckStatus({...EMPTY_CHECK, last_checked: check.last_checked});
    }
  }

  let expiryTimer;
  async function loadLastCheck(manual = false) {
    if (state.checking) return;
    state.checking = true;
    const startedAt = performance.now();
    const detailList = document.getElementById("retailer-details");
    if (manual && detailList) detailList.classList.add("is-refreshing");
    const banner = document.getElementById("global-banner");
    if (manual && banner) banner.classList.add("is-checking");
    try {
      const sources = [
        ...(API_ENABLED ? [
          [`${API_BASE}/api/check?source=${manual ? "website-manual&force=true" : "website"}`, "Coordinated retailer check via Railway", true],
          [`${API_BASE}/api/status`, "Scheduled snapshot via Railway", false],
        ] : []),
        ["data/last-check.json", "Saved repository snapshot", false],
      ];
      for (const [url, label, live] of sources) {
        try {
          const raw = await fetchJSON(url, live ? 20000 : 8000);
          if (!raw?.best_buy || !raw.nvidia) continue;
          const check = normalizeStatusPayload(raw, live);
          await keepLoadingVisible(detailList, startedAt);
          renderCheckStatus(check);
          clearTimeout(expiryTimer);
          if (fresh(check.last_checked)) {
            expiryTimer = setTimeout(expireStatus, Date.parse(check.last_checked) + MAX_AGE_MS - Date.now());
          }
          setApiSource(label, url.startsWith(API_BASE));
          if (manual) showToast(label);
          return;
        } catch {
          // Try the next source. Snapshots cannot verify a live offer.
        }
      }
      await keepLoadingVisible(detailList, startedAt);
      renderCheckStatus(EMPTY_CHECK);
      setApiSource("Retailer check unavailable", false);
      if (manual) showToast("Could not verify current availability");
    } finally {
      if (detailList) detailList.classList.remove("is-refreshing");
      if (banner) banner.classList.remove("is-checking");
      state.checking = false;
    }
  }

  async function loadDatasets() {
    const startedAt = performance.now();
    const forecastBars = document.getElementById("forecast-bars");
    let gotRestocks = false;
    let gotForecast = false;
    let gotDaily = false;

    if (API_ENABLED) {
      const [restocksRes, forecastRes, dailyRes] = await Promise.allSettled([
        fetchJSON(`${API_BASE}/api/restocks`),
        fetchJSON(`${API_BASE}/api/forecast`),
        fetchJSON(`${API_BASE}/api/daily?limit=677`),
      ]);
      if (restocksRes.status === "fulfilled") {
        const rows = apiRows(restocksRes.value);
        if (rows.length) {
          state.restocks = rows;
          gotRestocks = true;
        }
      }
      if (forecastRes.status === "fulfilled") {
        const rows = apiRows(forecastRes.value);
        if (rows.length) {
          state.forecast = rows;
          await keepLoadingVisible(forecastBars, startedAt);
          renderForecastChart(rows);
          gotForecast = true;
        }
      }
      if (dailyRes.status === "fulfilled") {
        const rows = apiRows(dailyRes.value);
        if (rows.length) {
          state.daily = rows;
          renderDailyStrips(rows);
          gotDaily = true;
        }
      }
    }

    if (!gotRestocks || !gotForecast || !gotDaily) {
      try {
        const [restocksRes, forecastRes, dailyRes] = await Promise.allSettled([
          fetch(`data/rtx-5090-fe-restocks.csv?t=${Date.now()}`, { cache: "no-store" }),
          fetch(`data/timesfm-forecast.csv?t=${Date.now()}`, { cache: "no-store" }),
          fetch(`data/rtx-5090-fe-daily-availability.csv?t=${Date.now()}`, { cache: "no-store" }),
        ]);

        if (!gotRestocks && restocksRes.status === "fulfilled" && restocksRes.value.ok) {
          const parsed = parseCSV(await restocksRes.value.text());
          if (parsed.length) {
            state.restocks = parsed;
            gotRestocks = true;
          }
        }

        if (!gotForecast && forecastRes.status === "fulfilled" && forecastRes.value.ok) {
          const parsed = parseCSV(await forecastRes.value.text());
          if (parsed.length) {
            state.forecast = parsed;
            await keepLoadingVisible(forecastBars, startedAt);
            renderForecastChart(parsed);
            gotForecast = true;
          }
        }

        if (!gotDaily && dailyRes.status === "fulfilled" && dailyRes.value.ok) {
          const parsed = parseCSV(await dailyRes.value.text());
          if (parsed.length) {
            state.daily = parsed;
            renderDailyStrips(parsed);
            gotDaily = true;
          }
        }
      } catch {
        // Keep the animated placeholders until generated fallback data is rendered below.
      }
    }

    renderRestocks();
    if (!gotForecast) {
      await keepLoadingVisible(forecastBars, startedAt);
      renderForecastChart(buildFallbackForecast());
    }
    if (!gotDaily) renderDailyStrips(buildFallbackDaily());
  }

  function wireControls() {
    const checkBtn = document.getElementById("btn-check");
    if (checkBtn) {
      checkBtn.addEventListener("click", async () => {
        checkBtn.disabled = true;
        const orig = checkBtn.textContent;
        checkBtn.textContent = "Checking…";
        checkBtn.classList.add("is-loading");
        checkBtn.setAttribute("aria-busy", "true");
        try {
          await loadLastCheck(true);
        } finally {
          checkBtn.disabled = false;
          checkBtn.textContent = orig;
          checkBtn.classList.remove("is-loading");
          checkBtn.removeAttribute("aria-busy");
        }
      });
    }

    document.querySelectorAll(".filter-tab").forEach((tab) => {
      tab.addEventListener("click", () => {
        state.activeFilter = tab.dataset.filter || "all";
        document.querySelectorAll(".filter-tab").forEach((t) => t.classList.toggle("active", t === tab));
        renderRestocks();
      });
    });
  }

  function initSectionReveals() {
    if (!("IntersectionObserver" in window)
        || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const sections = document.querySelectorAll("main > .section");
    if (!sections.length) return;
    document.documentElement.classList.add("section-reveal-ready");
    const observer = new IntersectionObserver((entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("is-visible");
        observer.unobserve(entry.target);
      });
    }, { threshold: 0.06, rootMargin: "0px 0px -24px 0px" });
    sections.forEach((section) => observer.observe(section));
  }

  document.addEventListener("DOMContentLoaded", () => {
    wireControls();
    renderDailyStrips(buildFallbackDaily());
    renderRestocks();
    initSectionReveals();
    loadLastCheck(false);
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) {
        expireStatus();
        loadLastCheck(false);
      }
    });
    loadDatasets();
    setInterval(() => {
      loadLastCheck(false);
    }, 60_000);
    setInterval(() => {
      if (state.lastCheck?.last_checked) {
        const ts = formatTimestamp(state.lastCheck.last_checked);
        const relEl = document.getElementById("last-checked-rel");
        if (relEl) relEl.textContent = ts.relative;
      }
    }, 15_000);
  });
})();
