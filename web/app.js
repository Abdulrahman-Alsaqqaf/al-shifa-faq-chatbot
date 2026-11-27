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
    logPage: 0,
    logRevision: 0,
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
  const logSearch = document.getElementById("log-search");
  const logFilter = document.getElementById("log-filter");
  const logRange = document.getElementById("log-range");
  const prevPage = document.getElementById("logs-prev");
  const nextPage = document.getElementById("logs-next");
  const dashboardStatus = document.getElementById("dashboard-status");
  const chatStatus = document.getElementById("chat-status");
  const characterCount = document.getElementById("character-count");
  const PAGE_SIZE = 25;
  let activeDialog = null;
  let previousFocus = null;
  let refreshSequence = 0;

  function openDialog(dialog) {
    previousFocus = document.activeElement;
    activeDialog = dialog;
    dialog.hidden = false;
    document.querySelector(".app-shell").inert = true;
    document.body.classList.add("dialog-open");
    dialog.querySelector("button").focus();
  }

  function closeDialog() {
    if (!activeDialog) return;
    activeDialog.hidden = true;
    activeDialog = null;
    document.querySelector(".app-shell").inert = false;
    document.body.classList.remove("dialog-open");
    if (previousFocus?.isConnected) previousFocus.focus();
  }

  async function requestJson(url, options = {}) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 45000);
    try {
      const response = await fetch(url, { ...options, signal: controller.signal });
      const data = await response.json();
      if (!response.ok) throw new Error(typeof data.detail === "string" ? data.detail : "تعذر تحميل البيانات. حاول مرة أخرى.");
      return data;
    } finally {
      clearTimeout(timer);
    }
  }

  function updateComposer() {
    characterCount.textContent = `${chatInput.value.length.toLocaleString("en-US")} / 2,000`;
  }

  const finiteNumber = (value) => Number.isFinite(Number(value)) ? Number(value) : 0;

  function computeUsdCost(inputTokens, outputTokens) {
    const inCost = (inputTokens / 1_000_000) * state.priceInputPerM;
    const outCost = (outputTokens / 1_000_000) * state.priceOutputPerM;
    return inCost + outCost;
  }

  function formatTime(isoString) {
    if (!isoString) return "—";
    const date = new Date(isoString);
    if (Number.isNaN(date.getTime())) {
      return "—";
    }
    return date.toLocaleTimeString("en-GB", {
      hour: "2-digit",
      minute: "2-digit",
      second: "2-digit",
    });
  }

  function formatNumber(num) {
    return finiteNumber(num).toLocaleString("en-US", { maximumFractionDigits: 2 });
  }

  function createEl(tag, className, textContent) {
    const el = document.createElement(tag);
    if (className) el.className = className;
    if (textContent !== undefined) el.textContent = textContent;
    return el;
  }

  function createTextBlock(className, value) {
    const paragraph = createEl("p", className);
    paragraph.dir = "auto";
    const text = String(value ?? "");
    const ltrTokens = /https?:\/\/[^\s]+|[A-Za-z0-9][A-Za-z0-9._:/?&=#%+@-]*/g;
    let end = 0;
    for (const match of text.matchAll(ltrTokens)) {
      paragraph.appendChild(document.createTextNode(text.slice(end, match.index)));
      const token = createEl("bdi", "", match[0]);
      token.dir = "ltr";
      paragraph.appendChild(token);
      end = match.index + match[0].length;
    }
    paragraph.appendChild(document.createTextNode(text.slice(end)));
    return paragraph;
  }

  function renderBotMarkdown(value) {
    const entities = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
    const escapeHtml = (text) => text.replace(/[&<>"']/g, (char) => entities[char]);
    const escaped = escapeHtml(String(value ?? "").replace(/\r\n?/g, "\n"));
    const decodeHtml = (text) => text.replace(/&(amp|lt|gt|quot|#39);/g,
      (entity) => ({ "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'" })[entity]);

    function webLink(destination, label) {
      const raw = decodeHtml(destination);
      // Accept absolute HTTP(S) only; never let input supply HTML attributes.
      if (!/^https?:\/\//i.test(raw) || /[\u0000-\u0020\u007f]/.test(raw)) return null;
      try {
        const url = new URL(raw);
        if (url.protocol !== "https:" && url.protocol !== "http:") return null;
        return `<a href="${escapeHtml(url.href)}" target="_blank" rel="noopener noreferrer">${label}</a>`;
      } catch {
        return null;
      }
    }

    function inline(text, allowLinks = true) {
      // Consume code and links as whole tokens so later formatting cannot alter them.
      const tokens = /`(?<code>[^`\n]+)`|\[(?<label>[^\]\n]+)\]\((?<destination>(?:[^()\n]|\([^()\n]*\))*)\)|(?<url>https?:\/\/(?:(?!&(?:lt|gt|quot|#39);)[^\s])+)|(?<![\p{L}\p{N}_+])(?<phone>(?:\+\d{1,3}[ -]?)?(?:0\d{1,2}[- ]\d{6,7}|[1-9]\d{8}))(?![\p{L}\p{N}_])|\*\*(?<bold>[^\n]+?)\*\*|\*(?<italic>[^*\n]+)\*/giu;
      let html = "";
      let end = 0;
      for (const match of text.matchAll(tokens)) {
        html += text.slice(end, match.index);
        const { code, label, destination, url, phone, bold, italic } = match.groups;
        if (code !== undefined) {
          html += `<code>${code}</code>`;
        } else if (label !== undefined) {
          html += (allowLinks && webLink(destination, inline(label, false))) || match[0];
        } else if (url !== undefined) {
          let address = url;
          // Sentence punctuation and unmatched closing brackets are not part of a URL.
          while (/[.,!?;:،؛؟]$/.test(address) || [ ["(", ")"], ["[", "]"], ["{", "}"] ].some(
            ([open, close]) => address.endsWith(close) && address.split(close).length > address.split(open).length
          )) address = address.slice(0, -1);
          html += ((allowLinks && webLink(address, address)) || address) + url.slice(address.length);
        } else if (phone !== undefined) {
          html += allowLinks ? `<a href="tel:${phone.replace(/[^\d+]/g, "")}" dir="ltr">${phone}</a>` : phone;
        } else if (bold !== undefined) {
          html += `<strong>${inline(bold, allowLinks)}</strong>`;
        } else {
          html += `<em>${inline(italic, allowLinks)}</em>`;
        }
        end = match.index + match[0].length;
      }
      return html + text.slice(end);
    }

    const blocks = [];
    let paragraph = [];
    let listType = "";
    function closeParagraph() {
      if (paragraph.length) blocks.push(`<p>${inline(paragraph.join("\n")).replace(/\n/g, "<br>")}</p>`);
      paragraph = [];
    }
    function closeList() {
      if (listType) blocks.push(`</${listType}>`);
      listType = "";
    }
    for (const line of escaped.split("\n")) {
      const item = line.match(/^\s*(?:([-*])|\d+\.)\s+(.+)$/);
      if (item) {
        closeParagraph();
        const type = item[1] ? "ul" : "ol";
        if (listType !== type) {
          closeList();
          blocks.push(`<${type}>`);
          listType = type;
        }
        blocks.push(`<li>${inline(item[2])}</li>`);
      } else if (!line.trim()) {
        closeParagraph();
        closeList();
      } else {
        closeList();
        paragraph.push(line);
      }
    }
    closeParagraph();
    closeList();
    return blocks.join("");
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
    text.dir = "auto";
    article.appendChild(createEl("span", "message-author", "أنت"));
    bubble.appendChild(text);
    article.appendChild(bubble);
    chatMessages.appendChild(article);
    chatMessages.scrollTop = chatMessages.scrollHeight;
  }

  function appendErrorMessage(message, question) {
    const article = createEl("article", "message message-bot message-error");
    const bubble = createEl("div", "message-bubble");
    const text = createEl("p", "message-text", message);
    bubble.appendChild(text);
    if (question) {
      const retry = createEl("button", "retry-btn", "إعادة المحاولة");
      retry.type = "button";
      retry.addEventListener("click", () => submitQuestion(question));
      bubble.appendChild(retry);
    }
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
    const text = createEl("div", "message-text bot-markdown");
    text.innerHTML = renderBotMarkdown(log.answer);
    article.appendChild(createEl("span", "message-author", "مساعد المركز"));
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
    langfuseStatusBadge.textContent = `Langfuse: ${lfEnabled ? "مفعل" : "غير مفعل"}`;
    langfuseStatusBadge.className = `badge ${lfEnabled ? "badge-langfuse" : "badge-langfuse-off"}`;
  }

  function openLogModal(log) {
    modalBody.replaceChildren();

    const qSec = createEl("div", "modal-section");
    qSec.append(createEl("h4", "", `السؤال (#${log.id})`), createTextBlock("", log.question));

    const aSec = createEl("div", "modal-section");
    aSec.append(createEl("h4", "", "إجابة المساعد"), createTextBlock("", log.answer));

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
    openDialog(logModal);
  }

  function renderLogsTable(logs) {
    state.logs = Array.isArray(logs) ? logs : [];
    logsTableBody.replaceChildren();
    const query = logSearch.value.trim().toLocaleLowerCase("ar");
    const filtered = state.logs.filter((log) => {
      const text = `${log.id} ${log.question || ""} ${log.answer || ""}`.toLocaleLowerCase("ar");
      const status = logFilter.value;
      return text.includes(query) && (status === "all" ||
        (status === "answered" && !log.is_fallback) ||
        (status === "fallback" && log.is_fallback) ||
        (status === "local" && !log.used_llm));
    });
    state.logPage = Math.min(state.logPage, Math.max(0, Math.ceil(filtered.length / PAGE_SIZE) - 1));
    const start = state.logPage * PAGE_SIZE;
    prevPage.disabled = state.logPage === 0;
    nextPage.disabled = start + PAGE_SIZE >= filtered.length;
    exportLogsBtn.disabled = state.logs.length === 0;
    logRange.textContent = filtered.length
      ? `${formatNumber(start + 1)}–${formatNumber(Math.min(start + PAGE_SIZE, filtered.length))} من ${formatNumber(filtered.length)} طلب`
      : "لا توجد نتائج";

    if (filtered.length === 0) {
      const tr = createEl("tr");
      const td = createEl("td", "empty-cell", state.logs.length ? "لا توجد طلبات تطابق البحث. جرّب كلمة أخرى أو غيّر الحالة." : "لم تُسجّل طلبات بعد. ابدأ بسؤال في المحادثة.");
      td.colSpan = 8;
      tr.appendChild(td);
      logsTableBody.appendChild(tr);
      return;
    }

    filtered.slice(start, start + PAGE_SIZE).forEach((log) => {
      const tr = createEl("tr");

      tr.appendChild(createEl("td", "", String(log.id)));
      tr.appendChild(createEl("td", "", formatTime(log.timestamp)));

      const qTd = createEl("td", "question-cell");
      qTd.appendChild(createEl("span", "question-preview", log.question || "—"));
      qTd.dir = "auto";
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
          log.is_fallback ? "إجابة بديلة" : "تمت الإجابة"
        )
      );
      tr.appendChild(statusTd);

      tr.appendChild(
        createEl("td", "", `${formatNumber(log.input_tokens)} / ${formatNumber(log.output_tokens)}`)
      );
      tr.appendChild(createEl("td", "numeric", finiteNumber(log.latency_ms).toFixed(2)));

      const actionTd = createEl("td");
      const btn = createEl("button", "detail-btn", "عرض التفاصيل");
      btn.type = "button";
      btn.setAttribute("aria-label", `عرض تفاصيل الطلب ${log.id}`);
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
      const report = await requestJson("/api/benchmark");
      renderBenchmarkReport(report);
    } catch (err) {
      document.getElementById("benchmark-status").textContent = "تقرير الاختبار غير متاح حاليًا. سجلات الجلسة تظل متاحة أدناه.";
    }
  }

  async function fetchDashboardData() {
    const sequence = ++refreshSequence;
    const revision = state.logRevision;
    refreshDashboardBtn.disabled = true;
    dashboardStatus.textContent = "جارٍ تحديث السجل…";
    try {
      const [stats, logs] = await Promise.all([
        requestJson("/api/stats"),
        requestJson("/api/logs"),
      ]);
      if (sequence !== refreshSequence) return;
      if (revision !== state.logRevision) {
        dashboardStatus.textContent = "السجل محدّث بعد آخر رسالة.";
        return;
      }
      renderLogsTable(logs);
      renderStats(stats);
      dashboardStatus.textContent = "السجل محدّث · الأحدث أولًا";
    } catch (err) {
      if (sequence === refreshSequence) dashboardStatus.textContent = "تعذر تحديث السجل. البيانات السابقة محفوظة؛ اضغط تحديث للمحاولة مجددًا.";
    } finally {
      if (sequence === refreshSequence) refreshDashboardBtn.disabled = false;
    }
  }

  function setSendingState(sending) {
    state.isSending = sending;
    chatInput.disabled = sending;
    sendBtn.disabled = sending;
    sendBtn.textContent = sending ? "جارٍ الإرسال..." : "إرسال";
    chatStatus.textContent = sending ? "جارٍ البحث عن إجابة من معلومات المركز…" : "";
    chatMessages.setAttribute("aria-busy", String(sending));
    quickChips.forEach((btn) => {
      btn.disabled = sending;
    });
  }

  async function submitQuestion(rawQuestion) {
    const question = rawQuestion.trim();
    if (!question || state.isSending) return;
    if (question.length > 2000) {
      chatStatus.textContent = "يرجى اختصار السؤال إلى 2,000 حرف أو أقل.";
      return;
    }

    appendUserMessage(question);
    chatInput.value = "";
    updateComposer();
    setSendingState(true);

    try {
      const data = await requestJson("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });

      state.logRevision += 1;
      state.logs = [data.log, ...state.logs.filter((log) => log.id !== data.log.id)];
      appendBotMessage(data.log);
      renderLogsTable(state.logs);
      renderStats(data.stats);
    } catch (err) {
      appendErrorMessage(err.name === "AbortError" ? "انتهت مهلة الانتظار. قد يكون الطلب وصل إلى الخادم؛ راجع السجل قبل إعادة المحاولة." : `تعذر إتمام الطلب: ${err.message}`, question);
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
      btn.tabIndex = active ? 0 : -1;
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
    btn.addEventListener("keydown", (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
      event.preventDefault();
      const buttons = [...tabButtons];
      const index = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1 : (buttons.indexOf(btn) + (event.key === "ArrowLeft" ? 1 : -1) + buttons.length) % buttons.length;
      switchTab(buttons[index].dataset.tab);
      buttons[index].focus();
    });
  });

  chatInput.addEventListener("input", updateComposer);
  chatInput.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      chatForm.requestSubmit();
    }
  });
  [logSearch, logFilter].forEach((control) => control.addEventListener("input", () => {
    state.logPage = 0;
    renderLogsTable(state.logs);
  }));
  prevPage.addEventListener("click", () => { state.logPage -= 1; renderLogsTable(state.logs); });
  nextPage.addEventListener("click", () => { state.logPage += 1; renderLogsTable(state.logs); });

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

      const answerEl = createTextBlock("faq-item-answer", item.answer);
      card.append(header, answerEl);
      faqModalList.appendChild(card);
    });
  }

  async function openFaqModal() {
    openDialog(faqModal);
    faqSearchInput.value = "";
    faqSearchInput.focus();
    if (state.faqs.length === 0) {
      try {
        faqModalList.textContent = "جارٍ تحميل الأسئلة الشائعة…";
        const data = await requestJson("/api/faqs");
        state.faqs = data.faqs || [];
      } catch (err) {
        faqModalList.textContent = "تعذر تحميل الأسئلة. أغلق النافذة وافتحها للمحاولة مجددًا.";
        return;
      }
    }
    renderFaqList("");
  }

  openFaqBtn.addEventListener("click", openFaqModal);
  faqModalCloseBtn.addEventListener("click", () => {
    closeDialog();
  });
  faqModal.addEventListener("click", (event) => {
    if (event.target === faqModal) {
      closeDialog();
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
    closeDialog();
  });

  logModal.addEventListener("click", (event) => {
    if (event.target === logModal) {
      closeDialog();
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      closeDialog();
    }
    if (event.key === "Tab" && activeDialog) {
      const controls = [...activeDialog.querySelectorAll('button:not(:disabled), input, select, textarea, [tabindex="0"]')].filter((el) => !el.hidden);
      const first = controls[0], last = controls[controls.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    }
  });

  renderLogsTable([]);
  const initialTab = new URLSearchParams(location.search).get("tab");
  if (initialTab === "dashboard") switchTab("dashboard");
  else fetchDashboardData();
  fetchBenchmarkReport();
})();
