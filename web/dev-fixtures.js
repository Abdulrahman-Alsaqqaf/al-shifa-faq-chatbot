/* Loaded only by the opt-in /dev/ui route. No synthetic request reaches the API. */
(() => {
  if (location.pathname !== "/dev/ui") return;
  const params = new URLSearchParams(location.search);
  const mode = params.get("data") || "demo";
  const longQuestion = "هل يمكنني حجز موعد لعيادة الأطفال مساء الخميس، ومعرفة الأوراق المطلوبة وطريقة استلام نتائج التحاليل؟ رقم التقرير https://example.com/reports/2026/november/pediatric-followup-reference-123456789";
  const answer = "يمكن حجز الموعد عبر الاستقبال. يرجى إحضار بطاقة الهوية والتقارير السابقة.\nللاستفسار عن الرسوم، تواصل مع المركز على 01-456789.\nالنص المنقول <script>alert(1)</script> يُعرض كنص فقط، وكذلك **هذه العبارة**.";
  const makeLog = (index) => ({
    id: index + 1,
    timestamp: new Date(Date.UTC(2026, 10, 26, 9, 0, index)).toISOString(),
    question: index === 0 ? longQuestion : ["بكم السعر؟", "هل لديكم فرع في عدن؟", "السلام عليكم 👋", "أين يقع المركز؟", "What are your working hours?"][index % 5],
    answer: index === 0 ? answer : "مرحبًا بكم في مركز الشفاء الطبي. للاستفسار يرجى الاتصال بالاستقبال.",
    used_llm: index % 3 !== 1,
    is_fallback: index % 3 === 1,
    matched_faqs: index % 3 === 1 ? [] : [{ id: 3, question: longQuestion, score: 0.837 }],
    input_tokens: index === 0 ? 1284 : 248,
    output_tokens: index === 0 ? 320 : 48,
    total_tokens: index === 0 ? 1604 : 296,
    latency_ms: index === 0 ? 12840.25 : 2087.66,
    top_score: 0.837,
  });
  let logs = Array.from({ length: mode === "empty" || mode === "error" ? 0 : mode === "one" ? 1 : mode === "huge" ? 1000 : mode === "worst" ? 31 : 5 }, (_, i) => makeLog(i)).reverse();
  const stats = () => ({
    total_requests: logs.length,
    llm_calls: logs.filter((log) => log.used_llm).length,
    local_blocks: logs.filter((log) => !log.used_llm).length,
    avg_latency_ms: logs.length ? logs.reduce((total, log) => total + log.latency_ms, 0) / logs.length : 0,
    langfuse_enabled: false,
  });
  window.fetch = async (url, options = {}) => {
    const path = String(url);
    // A preview has no network fallback, even for unexpected paths.
    if (mode === "error") return new Response(JSON.stringify({ detail: "خدمة التجربة غير متاحة مؤقتًا." }), { status: 503 });
    let data;
    if (path === "/api/logs") data = logs;
    else if (path === "/api/stats") data = stats();
    else if (path === "/api/faqs") data = { faqs: [{ id: 1, category: "الحجز والتواصل", question: longQuestion, answer }] };
    else if (path === "/api/benchmark") data = { model: "Preview · بيانات تجريبية", faq_count: 21, summary: { total_queries: 1000, in_scope_count: 700, out_of_scope_count: 300, local_blocks_count: 187, local_blocks_pct: 18.7 }, projections: { projected_1000_input_tokens: 201827, projected_1000_output_tokens: 38821, projected_1000_total_tokens: 240648 } };
    else if (path === "/api/chat") {
      await new Promise((resolve) => setTimeout(resolve, 500));
      const log = { ...makeLog(logs.length), question: JSON.parse(options.body).question, answer: mode === "worst" ? answer : makeLog(logs.length).answer };
      logs.unshift(log);
      data = { log, stats: stats() };
    } else return new Response("{}", { status: 404 });
    return new Response(JSON.stringify(data), { headers: { "Content-Type": "application/json" } });
  };

  document.addEventListener("DOMContentLoaded", () => {
    const toolbar = document.createElement("nav");
    toolbar.setAttribute("aria-label", "بيانات اختبار الواجهة فقط");
    toolbar.style.cssText = "position:fixed;bottom:8px;left:50%;transform:translateX(-50%);z-index:20;display:flex;flex-wrap:wrap;justify-content:center;gap:4px;width:max-content;max-width:calc(100% - 16px);padding:5px;background:#e5e7eb;border:1px solid #9ca3af;border-radius:10px;direction:ltr;font:12px system-ui";
    for (const [value, label] of [["demo", "Demo data"], ["worst", "Worst case"], ["empty", "Empty"], ["one", "One"], ["huge", "1,000 rows"], ["error", "API error"]]) {
      const button = document.createElement("button");
      button.textContent = label;
      button.setAttribute("aria-pressed", String(mode === value));
      button.style.cssText = `padding:6px 10px;white-space:nowrap;border:0;background:${mode === value ? "white" : "transparent"};color:#111827;font:12px system-ui !important`;
      button.onclick = () => { params.set("data", value); location.search = params.toString(); };
      toolbar.appendChild(button);
    }
    document.querySelector(".app-shell").appendChild(toolbar);
    document.body.style.paddingBottom = "150px";
    if (params.get("large") === "1") {
      const largeText = document.createElement("style");
      largeText.textContent = "body,button,input,textarea,select,p,span,td,th,strong,h1,h2,h3,h4{font-size:32px !important}";
      document.head.appendChild(largeText);
    }
    if (mode === "worst" || mode === "huge") {
      const form = document.getElementById("chat-form");
      document.getElementById("chat-input").value = longQuestion;
      form.requestSubmit();
    }
    if (params.get("modal") === "1") {
      const observer = new MutationObserver(() => {
        const button = document.querySelector(".detail-btn");
        if (button) { observer.disconnect(); button.click(); }
      });
      observer.observe(document.getElementById("logs-table-body"), { childList: true });
      const button = document.querySelector(".detail-btn");
      if (button) { observer.disconnect(); button.click(); }
    }
    if (params.get("verify") === "1") {
      const script = document.createElement("script");
      script.src = "/static/dev-smoke.js";
      document.body.appendChild(script);
    }
  });
})();
