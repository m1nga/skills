// Evaluate this expression in an already loaded Net.Coffee tool page.
(() => {
  const tool = location.pathname.split("/").filter(Boolean)[0] || "home";
  const supported = ["home", "claude", "gpt", "link", "dns", "webrtc", "cloudflare", "ping", "status", "whois"];
  if (location.origin !== "https://ip.net.coffee" || !supported.includes(tool)) {
    return { state: "unsupported_page", supported_tools: supported };
  }
  const one = (selector, root = document) => root.querySelector(selector);
  const all = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const words = node => (node?.innerText || "").replace(/\s+/g, " ").trim();

  // Only include rendered values from the tool-specific selectors below.
  function sanitize(value) {
    return value
      .replace(/\b[^\s@]+@[^\s@]+\b/g, "[email]")
      .replace(/(?:[\w-]+\.)+local\b/gi, "[mDNS]")
      .replace(/(?:\d{1,3}\.){3}[\d*xX]{1,3}\b/g, "[address]")
      .replace(/[0-9a-f:]*:[0-9a-f:]+/gi, token =>
        token.includes("::") || token.split(":").length >= 4 ? "[address]" : token)
      .slice(0, 240);
  }
  function value(node) {
    if (!node) return { state: "missing" };
    const raw = words(node);
    if (one(".loading-bar, .spinner, .pending-text", node) || /^(?:正在|等待|加载中|检测中|测试中|Fetching|Loading)/i.test(raw)) {
      return { state: "pending" };
    }
    if (!raw || /^[\s—–-]+$/.test(raw)) return { state: "no_result" };
    return { state: "reported", value: sanitize(raw) };
  }
  function group(rootSelector, rowSelector, mapRow) {
    const root = one(rootSelector);
    if (!root) return { state: "missing", rows: [] };
    const items = all(rowSelector, root).map(mapRow).filter(Boolean);
    if (items.length) return { state: "rows_present", rows: items };
    return { state: one(".loading-bar, .spinner, .pending-text", root) ? "pending" : "no_rows", rows: [] };
  }
  function labels(root, allowed, labelSelector = ".risk-label", valueSelector = ".risk-value", rowSelector = ".risk-row") {
    return group(root, rowSelector, row => {
      const label = words(one(labelSelector, row));
      if (!allowed.test(label)) return null;
      return { label, result: value(one(valueSelector, row)) };
    });
  }
  const seen = new Map();
  function egress(node) {
    const raw = words(node);
    // A masked, partial or ambiguous address cannot establish equality.
    const token = raw.match(/^[\da-f:.]+$/i)?.[0];
    if (!token) return { state: "address_unavailable" };
    let key;
    try {
      if (token.includes(":")) key = new URL("https://[" + token + "]/").hostname;
      else if (/^(?:\d{1,3}\.){3}\d{1,3}$/.test(token)) key = new URL("https://" + token + "/").hostname;
    } catch { return { state: "address_unavailable" }; }
    if (!key) return { state: "address_unavailable" };
    if (!seen.has(key)) seen.set(key, "egress-" + (seen.size + 1));
    return { state: "observed", group: seen.get(key), family: token.includes(":") ? 6 : 4 };
  }
  function route(selector) {
    const element = one(selector);
    return element ? egress(one(".ip-mask-target", element) || element) : { state: "missing" };
  }
  function webTimings(root) {
    return group(root, ".ping-item", row => ({
      service: words(one(".ping-name", row)), result: value(one(".ping-ms", row))
    }));
  }
  const data = {};
  if (tool === "claude" || tool === "gpt") {
    const isClaude = tool === "claude";
    data.egress = {
      domestic_observer: route("#ipAddrCN"), international_observer: route("#ipAddr"),
      service_labelled_observer: route(isClaude ? "#ipAddrClaude" : "#ipAddrChatGPT")
    };
    data.site_score = value(one("#gaugeScore"));
    data.site_rating = value(one("#gaugeText"));
    data.site_region_label = value(one(isClaude ? "#claudeRegionSupport" : "#chatgptRegionSupport"));
    data.network = labels("#propsContent", /^(?:地区|城市|IP 属性|ASN|运营商)$/);
    data.reputation = labels("#securityContent", /^(?:Tor|VPN|代理 \(Proxy\)|机器人 \(Crawler\)|滥用记录)$/);
    data.endpoint_checks = labels(isClaude ? "#claudeAvailContent" : "#chatgptAvailContent", /^(?:claude\.ai|anthropic\.com|chatgpt\.com|api\.openai\.com|Claude服务状态|(?:ChatGPT|OpenAI)服务状态)$/i);
    data.site_dns_observation = labels("#dnsLeakContent", /^(?:状态|服务商)$/);
    data.site_udp_observation = labels("#udpLeakContent", /^(?:状态|归属地)$/);
  } else if (tool === "home") {
    data.primary_egress = route("#ipValue");
    data.secondary_egress = route("#ipValue2");
    data.routes = group("#tableBody", "tr", row => ({
      site: words(one(".site-name", row)), egress: egress(one(".ip-cell", row)),
      source_error: value(one(".error-text", row))
    }));
    data.timing = webTimings("#pingGrid");
  } else if (tool === "link") {
    data.timing = webTimings("#linkRoot");
  } else if (tool === "dns" || tool === "webrtc") {
    const dns = tool === "dns";
    data.site_verdict = value(one("#verdictArea .verdict"));
    data.rows = group(dns ? "#dnsBody" : "#resultBody", "tr", row => {
      const cells = all("td", row);
      if (cells.length !== 5) return null;
      return dns
        ? { region: value(cells[2]), resolver_provider: value(cells[3]), site_label: value(cells[4]) }
        : { candidate_type: value(cells[2]), region: value(cells[3]), site_label: value(cells[4]) };
    });
    data.running = Boolean(one("#statusBar .spinner"));
  } else if (tool === "cloudflare") {
    for (const [key, id] of Object.entries({
      edge_code: "coloBig", warp: "warpBig", protocol: "protoSub",
      site_risk: "riskPill", download_mbps: "spDown", upload_mbps: "spUp", edge_rtt_ms: "spRtt",
      non_interactive_state: "tsNiState", managed_state: "tsMgState", assessment_state: "rcState"
    })) data[key] = value(one("#" + id));
    data.connection = labels("#connContent", /^(?:访问协议|TLS 版本|HTTP\/3（QUIC）|WARP|IP 版本|TLS 1.3|加密 SNI（ECH）|数据中心|节点代码)$/);
    data.edge_comparison = group("#compareBody", "tr", row => {
      const cells = all("td", row);
      return cells.length === 5 ? { site: value(cells[0]), tier: value(cells[1]), edge: value(cells[2]), latency: value(cells[3]), protocol: value(cells[4]) } : null;
    });
  } else if (tool === "ping") {
    data.provider_timings = group("#resultsBody", "tr", row => {
      const cells = all("td", row);
      return cells.length === 4 ? { node: value(cells[0]), minimum: value(cells[1]), mean: value(cells[2]), maximum: value(cells[3]) } : null;
    });
    data.cache_note = value(one("#ping-cache-note"));
  } else if (tool === "status") {
    data.site_time = value(one("#fetch-time"));
    data.services = group("#services-root", ".svc-card", row => ({
      service: words(one(".svc-name", row)), site_status: value(one(".svc-status", row))
    }));
  } else if (tool === "whois") {
    data.registration = labels("#wResult", /^(?:注册商|注册时间|到期时间|最近更新|国家\/地区|DNSSEC|域名状态|注册局|网络名称|来源)$/, ".k", ".v", ".w-row");
    data.site_error = value(one("#wResult .w-error"));
  }
  return { tool, read_at_utc: new Date().toISOString(), source: "Net.Coffee rendered page", data };
})()
