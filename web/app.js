(() => {
  "use strict";

  const state = {
    logs: [],
    stats: null,
    benchmark: null,
    faqs: [],
    isSending: false,
    priceInputPerM: 0,
    priceOutputPerM: 0,
  };

  const tabButtons = document.querySelectorAll(".nav-tab");
  const tabPanels = document.querySelectorAll(".tab-panel");
  const navRequestCount = document.getElementById("nav-request-count");

  const chatMessages = document.getElementById("chat-messages");
  const chatForm = document.getElementById("chat-form");
  const chatInput = document.getElementById("chat-input");
  const sendBtn = document.getElementById("send-btn");
  const quickChips = document.querySelectorAll(".chip-btn");

  const benchModelBadge = document.getElementById("bench-model-badge");
  const benchTotalQueries = document.getElementById("bench-total-queries");
  const benchSplitMeta = document.getElementById("bench-split-meta");
  const benchLocalBlocks = document.getElementById("bench-local-blocks");
  const benchLocalPct = document.getElementById("bench-local-pct");
  const benchTotalTokens = document.getElementById("bench-total-tokens");
  const benchTokensBreakdown = document.getElementById("bench-tokens-breakdown");
  const benchCost = document.getElementById("bench-cost");
  const benchCostMeta = document.getElementById("bench-cost-meta");

  const refreshDashboardBtn = document.getElementById("refresh-dashboard-btn");
  const exportLogsBtn = document.getElementById("export-logs-btn");
  const langfuseStatusBadge = document.getElementById("langfuse-status-badge");
  const priceInputEl = document.getElementById("price-input-per-m");
  const priceOutputEl = document.getElementById("price-output-per-m");

  const kpiTotalRequests = document.getElementById("kpi-total-requests");
  const kpiLlmCalls = document.getElementById("kpi-llm-calls");
  const kpiLocalBlocks = document.getElementById("kpi-local-blocks");
  const kpiAvgLatency = document.getElementById("kpi-avg-latency");
  const logsTableBody = document.getElementById("logs-table-body");

  const logModal = document.getElementById("log-modal");
  const modalCloseBtn = document.getElementById("modal-close-btn");
  const modalBody = document.getElementById("modal-body");

  const openFaqBtn = document.getElementById("open-faq-btn");
  const faqModal = document.getElementById("faq-modal");
  const faqModalCloseBtn = document.getElementById("faq-modal-close-btn");
  const faqSearchInput = document.getElementById("faq-search-input");
  const faqCountPill = document.getElementById("faq-count-pill");
  const faqModalList = document.getElementById("faq-modal-list");

  function computeUsdCost(inputTokens, outputTokens) {
    const inCost = (inputTokens / 1_000_000) * state.priceInputPerM;
    const outCost = (outputTokens / 1_000_000) * state.priceOutputPerM;
    return inCost + outCost;
  }

  function formatTime(isoString) {
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) {
      return isoString;
    }
    return date.toLocaleTimeString("en-GB", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  function formatNumber(num) {
    return Number(num || 0).toLocaleString("en-US");
  }

  function createEl(tag, className, textContent) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (textContent !== undefined) el.textContent = textContent;
    return el;
  }

  function buildKvItem(label, value) {
    const row = createEl("div", "log-kv");
    const keySpan = createEl("span", "", label);
    const valCode = createEl("code", "", String(value));
    row.append(keySpan, valCode);
    return row;
  }

  function appendUserMessage(question) {
    const article = createEl("article", "message message-user");
    const bubble = createEl("div", "message-bubble");
    const text = createEl("p", "message-text", question);
    bubble.appendChild(text);
    article.appendChild(bubble);
    chatMessages.appendChild(article);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function appendErrorMessage(message) {
    const article = createEl("article", "message message-bot message-error");
    const bubble = createEl("div", "message-bubble");
    const text = createEl("p", "message-text", message);
    bubble.appendChild(text);
    article.appendChild(bubble);
    chatMessages.appendChild(article);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function renderLogPanelContent(panel, log) {
    panel.replaceChildren();
    const grid = createEl("div", "log-kv-grid");
    const estCost = computeUsdCost(log.input_tokens, log.output_tokens);

    grid.append(
      buildKvItem("used_llm", log.used_llm ? "نعم (true)" : "لا (false)"),
      buildKvItem("is_fallback", log.is_fallback ? "نعم (true)" : "لا (false)"),
      buildKvItem("top_score", Number(log.top_score).toFixed(4)),
      buildKvItem("input_tokens", formatNumber(log.input_tokens)),
      buildKvItem("output_tokens", formatNumber(log.output_tokens)),
      buildKvItem("total_tokens", formatNumber(log.total_tokens)),
      buildKvItem("latency_ms", `${Number(log.latency_ms).toFixed(2)} ms`),
      buildKvItem("estimated_cost", `$${estCost.toFixed(6)}`)
    );
    panel.appendChild(grid);

    const matchesBox = createEl("div", "log-matches");
    const matchesTitle = createEl(
      "div",
      "log-matches-title",
      "التطابقات المسترجعة (Matched FAQs):"
    );
    matchesBox.appendChild(matchesTitle);

    if (Array.isArray(log.matched_faqs) && log.matched_faqs.length > 0) {
      const list = createEl("ul");
      log.matched_faqs.forEach((m) => {
        const li = createEl(
          "li",
          "",
          `[#${m.id}] ${m.question} (score: ${Number(m.score).toFixed(4)})`
        );
        list.appendChild(li);
      });
      matchesBox.appendChild(list);
    } else {
      const noneText = createEl("div", "", "لا يوجد تطابق فوق عتبة الاسترجاع المحلي.");
      matchesBox.appendChild(noneText);
    }

    panel.appendChild(matchesBox);
  }

  function appendBotMessage(log) {
    const article = createEl("article", "message message-bot");
    const bubble = createEl("div", "message-bubble");
    const text = createEl("p", "message-text", log.answer);
    bubble.appendChild(text);
    article.appendChild(bubble);
    chatMessages.appendChild(article);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function renderStats(stats) {
    if (!stats) return;
    state.stats = stats;

    navRequestCount.textContent = formatNumber(stats.total_requests);
    kpiTotalRequests.textContent = formatNumber(stats.total_requests);
    kpiLlmCalls.textContent = formatNumber(stats.llm_calls);
    kpiLocalBlocks.textContent = formatNumber(stats.local_blocks);
    kpiAvgLatency.textContent = `${Number(stats.avg_latency_ms).toFixed(2)} ms`;

    const lfEnabled = Boolean(stats.langfuse_enabled);
    langfuseStatusBadge.textContent = `Langfuse Observability: ${lfEnabled ? "مفعل" : "غير مفعل"}`;
    langfuseStatusBadge.className = `badge ${lfEnabled ? "badge-langfuse" : "badge-langfuse-off"}`;
  }

  function openLogModal(log) {
    modalBody.replaceChildren();

    const qSec = createEl("div", "modal-section");
    qSec.append(createEl("h4", "", `السؤال (#${log.id})`), createEl("p", "", log.question));

    const aSec = createEl("div", "modal-section");
    aSec.append(createEl("h4", "", "إجابة المساعد"), createEl("p", "", log.answer));

    const mSec = createEl("div", "modal-section");
    mSec.appendChild(createEl("h4", "", "ملخص القياسات"));
    const tempPanel = createEl("div");
    renderLogPanelContent(tempPanel, log);
    mSec.appendChild(tempPanel);

    const jSec = createEl("div", "modal-section");
    jSec.appendChild(createEl("h4", "", "البيانات الخام (JSON)"));
    const pre = createEl("pre", "modal-json", JSON.stringify(log, null, 2));
    jSec.appendChild(pre);

    modalBody.append(qSec, aSec, mSec, jSec);
    logModal.hidden = false;
  }

  function renderLogsTable(logs) {
    state.logs = logs;
    logsTableBody.replaceChildren();

    if (!logs || logs.length === 0) {
      const tr = createEl("tr");
      const td = createEl("td", "empty-cell", "لا توجد طلبات مسجلة في هذه الجلسة بعد.");
      td.colSpan = 8;
      tr.appendChild(td);
      logsTableBody.appendChild(tr);
      return;
    }

    logs.forEach((log) => {
      const tr = createEl("tr");

      tr.appendChild(createEl("td", "", String(log.id)));
      tr.appendChild(createEl("td", "", formatTime(log.timestamp)));

      const qTd = createEl("td", "question-cell", log.question);
      qTd.title = log.question;
      tr.appendChild(qTd);

      const routeTd = createEl("td");
      routeTd.appendChild(
        createEl(
          "span",
          `badge ${log.used_llm ? "badge-llm" : "badge-info"}`,
          log.used_llm ? "Gemini" : "رفض محلي"
        )
      );
      tr.appendChild(routeTd);

      const statusTd = createEl("td");
      statusTd.appendChild(
        createEl(
          "span",
          `badge ${log.is_fallback ? "badge-warn" : "badge-success"}`,
          log.is_fallback ? "Fallback" : "ناجح"
        )
      );
      tr.appendChild(statusTd);

      tr.appendChild(
        createEl("td", "", `${formatNumber(log.input_tokens)} / ${formatNumber(log.output_tokens)}`)
      );
      tr.appendChild(createEl("td", "", Number(log.latency_ms).toFixed(2)));

      const actionTd = createEl("td");
      const btn = createEl("button", "detail-btn", "عرض التفاصيل");
      btn.type = "button";
      btn.addEventListener("click", () => openLogModal(log));
      actionTd.appendChild(btn);
      tr.appendChild(actionTd);

      logsTableBody.appendChild(tr);
    });
  }

  function renderBenchmarkCost() {
    if (!state.benchmark || !state.benchmark.projections) return;
    const p = state.benchmark.projections;
    const inTokens = p.projected_1000_input_tokens || 0;
    const outTokens = p.projected_1000_output_tokens || 0;
    const cost = computeUsdCost(inTokens, outTokens);
    const isFree = state.priceInputPerM === 0 && state.priceOutputPerM === 0;

    benchCost.textContent = isFree ? "$0.00" : `$${cost.toFixed(4)}`;
    benchCostMeta.textContent = isFree
      ? "الخطة المجانية ($0.00)"
      : `محاكاة مدفوعة (${formatNumber(inTokens)} / ${formatNumber(outTokens)})`;
  }

  function renderBenchmarkReport(report) {
    if (!report || !report.summary || !report.projections) return;
    state.benchmark = report;

    const s = report.summary;
    const p = report.projections;

    benchModelBadge.textContent = `${report.model || "gemini-3.5-flash-lite"} | ${report.faq_count || 21} FAQ`;
    benchTotalQueries.textContent = formatNumber(s.total_queries);
    benchSplitMeta.textContent = `${formatNumber(s.in_scope_count)} داخل FAQ | ${formatNumber(s.out_of_scope_count)} خارج FAQ`;
    benchLocalBlocks.textContent = formatNumber(s.local_blocks_count);
    benchLocalPct.textContent = `${s.local_blocks_pct}% بدون استدعاء API`;
    benchTotalTokens.textContent = formatNumber(p.projected_1000_total_tokens);
    benchTokensBreakdown.textContent = `إدخال: ${formatNumber(p.projected_1000_input_tokens)} | إخراج: ${formatNumber(p.projected_1000_output_tokens)}`;

    renderBenchmarkCost();
  }

  async function fetchBenchmarkReport() {
    try {
      const res = await fetch("/api/benchmark");
      if (!res.ok) return;
      const report = await res.json();
      renderBenchmarkReport(report);
    } catch (err) {
      console.error("Failed to fetch benchmark report:", err);
    }
  }

  async function fetchDashboardData() {
    try {
      const [statsRes, logsRes] = await Promise.all([
        fetch("/api/stats"),
        fetch("/api/logs"),
      ]);
      if (!statsRes.ok || !logsRes.ok) {
        return;
      }
      const [stats, logs] = await Promise.all([statsRes.json(), logsRes.json()]);
      renderLogsTable(logs);
      renderStats(stats);
    } catch (err) {
      console.error("Failed to refresh dashboard data:", err);
    }
  }

  function setSendingState(sending) {
    state.isSending = sending;
    chatInput.disabled = sending;
    sendBtn.disabled = sending;
    sendBtn.textContent = sending ? "جارٍ الإرسال..." : "إرسال";
    quickChips.forEach((btn) => {
      btn.disabled = sending;
    });
  }

  async function submitQuestion(rawQuestion) {
    const question = rawQuestion.trim();
    if (!question || state.isSending) return;

    appendUserMessage(question);
    chatInput.value = "";
    setSendingState(true);

    try {
      const res = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });

      const data = await res.json();
      if (!res.ok) {
        const detail = data && data.detail ? data.detail : "حدث خطأ غير متوقع.";
        appendErrorMessage(`تعذر إتمام الطلب: ${detail}`);
        return;
      }

      state.logs = [data.log, ...state.logs];
      appendBotMessage(data.log);
      renderLogsTable(state.logs);
      renderStats(data.stats);
    } catch (err) {
      appendErrorMessage(`تعذر الاتصال بالخادم: ${err.message}`);
    } finally {
      setSendingState(false);
      chatInput.focus();
    }
  }

  function switchTab(targetTab) {
    tabButtons.forEach((btn) => {
      const active = btn.dataset.tab === targetTab;
      btn.classList.toggle("is-active", active);
      btn.setAttribute("aria-selected", String(active));
    });

    tabPanels.forEach((panel) => {
      const active = panel.id === `panel-${targetTab}`;
      panel.classList.toggle("is-active", active);
      panel.hidden = !active;
    });

    if (targetTab === "dashboard") {
      fetchDashboardData();
    }
  }

  tabButtons.forEach((btn) => {
    btn.addEventListener("click", () => switchTab(btn.dataset.tab));
  });

  chatForm.addEventListener("submit", (event) => {
    event.preventDefault();
    submitQuestion(chatInput.value);
  });

  quickChips.forEach((btn) => {
    btn.addEventListener("click", () => {
      submitQuestion(btn.dataset.question || "");
    });
  });

  refreshDashboardBtn.addEventListener("click", fetchDashboardData);

  function exportLogsAsJson() {
    const payload = JSON.stringify(state.logs, null, 2);
    const blob = new Blob([payload], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "shifa_logs.json";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
  }

  exportLogsBtn.addEventListener("click", exportLogsAsJson);

  function renderFaqList(filterText = "") {
    const query = filterText.trim().toLowerCase();
    const filtered = state.faqs.filter((item) => {
      if (!query) return true;
      return (
        item.category.toLowerCase().includes(query) ||
        item.question.toLowerCase().includes(query) ||
        item.answer.toLowerCase().includes(query)
      );
    });

    faqCountPill.textContent = `${filtered.length} سؤال`;
    faqModalList.replaceChildren();

    if (filtered.length === 0) {
      faqModalList.appendChild(
        createEl("p", "empty-cell", "لا توجد نتائج مطابقة للبحث في قاعدة المعرفة.")
      );
      return;
    }

    filtered.forEach((item) => {
      const card = createEl("article", "faq-item");
      const header = createEl("div", "faq-item-header");
      const questionEl = createEl("h4", "faq-item-question", `#${item.id} — ${item.question}`);
      const catBadge = createEl("span", "badge badge-info", item.category);
      header.append(questionEl, catBadge);

      const answerEl = createEl("p", "faq-item-answer", item.answer);
      card.append(header, answerEl);
      faqModalList.appendChild(card);
    });
  }

  async function openFaqModal() {
    faqModal.hidden = false;
    faqSearchInput.value = "";
    if (state.faqs.length === 0) {
      try {
        const res = await fetch("/api/faqs");
        if (res.ok) {
          const data = await res.json();
          state.faqs = data.faqs || [];
        }
      } catch (err) {
        console.error("Failed to fetch FAQs:", err);
      }
    }
    renderFaqList("");
    faqSearchInput.focus();
  }

  openFaqBtn.addEventListener("click", openFaqModal);
  faqModalCloseBtn.addEventListener("click", () => {
    faqModal.hidden = true;
  });
  faqModal.addEventListener("click", (event) => {
    if (event.target === faqModal) {
      faqModal.hidden = true;
    }
  });
  faqSearchInput.addEventListener("input", () => {
    renderFaqList(faqSearchInput.value);
  });

  function handlePricingChange() {
    state.priceInputPerM = Math.max(0, Number(priceInputEl.value) || 0);
    state.priceOutputPerM = Math.max(0, Number(priceOutputEl.value) || 0);
    renderStats(state.stats);
    renderBenchmarkCost();
  }

  priceInputEl.addEventListener("input", handlePricingChange);
  priceOutputEl.addEventListener("input", handlePricingChange);

  modalCloseBtn.addEventListener("click", () => {
    logModal.hidden = true;
  });

  logModal.addEventListener("click", (event) => {
    if (event.target === logModal) {
      logModal.hidden = true;
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      if (!logModal.hidden) logModal.hidden = true;
      if (!faqModal.hidden) faqModal.hidden = true;
    }
  });

  fetchBenchmarkReport();
  fetchDashboardData();
})();
