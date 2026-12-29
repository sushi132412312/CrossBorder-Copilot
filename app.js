"use strict";
const $ = (id) => document.getElementById(id);
const esc = (s) =>
  String(s ?? "").replace(
    /[&<>"']/g,
    (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c],
  );
const money = (n) =>
  n == null ? "待核实" : Number(n).toLocaleString("en-US", { style: "currency", currency: "USD" });
const number = (n) => Number(n).toLocaleString("en-US");
const paths = {
  camera: "M3 6h4l2-3h6l2 3h4v14H3z M16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  folder: "M2 6v-2h7l2 3h11v13H2V6zm0 4h20",
  freight:
    "M2 5h12v12H8m-4 0H2V5m12 4h4l4 5v3h-2m-4 0h-2M6 15a2 2 0 1 0 0 4 2 2 0 1 0 0-4M18 15a2 2 0 1 0 0 4 2 2 0 1 0 0-4",
  dashboard: "M3 3h7v8H3zM14 3h7v5h-7zM3 15h7v6H3zM14 12h7v9h-7z",
  negotiation: "M3 7h17l-4-4m5 14H4l4 4",
  users: "M15 21v-2a6 6 0 0 0-12 0v2M9 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8M16 4a4 4 0 0 1 0 7m1 3q5 1 5 7",
  chart: "M3 3v18h18M7 16v-4m5 4V6m5 10V9",
  listing: "M15 5l4 4M4 20l1-5L17 3q4-2 4 3L9 18zM13 21h8",
  chat: "M4 4h16v13H9l-5 4z M8 9h8M8 13h5",
  box: "M3 7l9-5 9 5v10l-9 5-9-5zM3 7l9 5 9-5M12 12v10M8 5l9 5",
  factory: "M3 21V4h4v9l7-5v5l7-5v13z M7 17h1m4 0h1m4 0h1",
  page: "M5 2h9l5 5v15H5zM14 2v6h5M9 12h6M9 16h6",
  book: "M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15",
  plus: "M5 12h14M12 5v14",
  arrow: "M12 20V4m-7 7 7-7 7 7",
  menu: "M3 6h18M3 12h18M3 18h18",
  ai: "M11 3q1 8 9 9-8 1-9 9-1-8-9-9 8-1 9-9zM19 2v6M16 5h6",
  close: "M6 6l12 12M6 18L18 6",
  mail: "M3 5h18v14H3zM3 6l9 7 9-7",
  trace: "M3 12h4l3-8 4 16 3-8h4",
  download: "M4 16v5h16v-5M12 3v12m-5-5 5 5 5-5",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 6v6l4 2",
  save: "M5 3h11l5 5v13H3V3zM7 3v6h9V3M7 21v-8h10v8",
  calc: "M5 2h14v20H5zM8 6h8M8 10h1m3 0h1m3 0h.1M8 14h1m3 0h1m3 0h.1M8 18h1m3 0h1m3 0h.1",
  check: "M4 12l5 5L20 6",
  go: "M4 12h16M14 6l6 6-6 6",
};
const icon = (name) =>
  `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${paths[name]}"/></svg>`;
const menu = {
  overview: ["经营看板", "dashboard", "模拟成交订单 · 美元计价 · 本月截至今天"],
  chat: ["询盘工作台", "chat", "多轮选品、工厂比价与英文报价"],
  tasks: ["采购任务", "trace", "多款比价 · 询盘条件核对 · 确认后生成客户版 PDF"],
  visual: ["图片选品", "camera", "图文联合检索 · 默认图片为模拟纹样 · 可选本机 CLIP 模型"],
  negotiate: ["智能议价", "negotiation", "核对客户还价、毛利底线和备选方案"],
  freight: ["物流测算", "freight", "上海出运 · 模拟费率与汇率 · 税费、目的地操作及末端配送另计"],
  clients: ["客户管理", "users", "关联报价、安排跟进与记录模拟成交"],
  analysis: ["数据助手", "chart", "自然语言查询 · 仅汇总已成交的演示订单"],
  products: ["商品目录", "box", "查看规格、维护演示成本与起订量"],
  listing: ["商品文案", "listing", "根据目录生成英文标题、描述与关键词"],
  vendors: ["供应商比价", "factory", "按采购量和生产期限筛选工厂，所有价格和排期均为模拟数据"],
  quotes: ["报价记录", "page", "保留历史报价快照，可随时下载买家版 PDF"],
  documents: ["文档中心", "folder", "在本机解析演示资料 · 核对后写入本地工作空间"],
  kb: ["知识库", "book", "VERALOOM 演示手册与导入记录 · 供应商信息需另行核实"],
  benchmark: ["评测中心", "chart", "开发集测量与本机任务记录 · 合成数据不能代表真实询盘准确率"],
};
const examples = [
  ["工厂比价", "采购 500 张米色涤纶地毯，160×230 cm，20 天内生产完成，帮我比价。"],
  ["小单询价", "Hi, can you quote 80 beige polyester rugs, 160 × 230 cm?"],
  ["材质对比", "羊毛和涤纶地毯有什么区别？"],
  ["自然语言选品", "We need 150 gray polyester rugs, each 160 cm wide and 230 cm long."],
  ["补充数量", "改为 300 张，按 30% 毛利率报价。"],
  ["含运费报价", "DEMO-01，500 张，20 天内生产，发往洛杉矶，含运费每张 25 美元，目标毛利率 25%，报价。"],
];
let data,
  health,
  thread = null,
  turns = [],
  busy = false,
  page = "chat",
  priceVersion = 0,
  current = null,
  notification;
const btn = (text, action, val = "", cls = "") =>
  `<button type="button" class="${cls}" data-do="${action}" data-val="${esc(val)}">${text}</button>`;
const badge = (s, cls = "") => `<span class="tag ${cls}">${esc(s)}</span>`;
const download = (id) =>
  `<a class="button primary" href="/api/quotes/${id}.pdf" download>${icon("download")} 下载 PDF</a>`;
const qid = (id) => "VL-" + String(id).padStart(5, "0");
const rug = (p) => `<img loading="lazy" alt="${esc(p.sku)}" class="rugThumb" src="/api/photos/${p.sku}">`;
const goods = (p) =>
  `<div class="goods">${rug(p)}<div><h3>${esc(p.label)}</h3><small>${p.sku}　·　${esc(p.dimensions)}</small></div></div>`;
function notify(message) {
  clearTimeout(notification);
  $("toast").hidden = false;
  $("toast").textContent = message;
  notification = setTimeout(() => ($("toast").hidden = true), 3800);
}
function modal(title, html) {
  $("dialogTitle").textContent = title;
  $("detail").innerHTML = html;
  if (!$("dialog").open) $("dialog").showModal();
}
async function api(path, body) {
  const r = await fetch(
    path,
    body
      ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
      : {},
  );
  const json = await r.json();
  if (!r.ok) throw Error(json.error || "请求失败，请检查服务");
  return json;
}
function historyList(max) {
  return data.threads
    .slice(0, max)
    .map((t) =>
      btn(
        icon("chat") + '<span class="ell">' + esc(t.title) + "</span>",
        "thread",
        t.id,
        max ? "" : "full",
      ),
    )
    .join("");
}
function nav() {
  $("nav").innerHTML = Object.entries(menu)
    .map(([k, [title, i]]) =>
      btn(
        icon(i) + title + (k === "quotes" || k === "products" ? `<span>${data[k].length}</span>` : ""),
        "nav",
        k,
        page === k ? "on" : "",
      ),
    )
    .join("");
  $("recent").innerHTML = historyList(6);
}
async function refresh() {
  data = await api("/api/init");
  nav();
}
function view(key, render = true) {
  document.body.classList.remove("menu");
  $("dialog").close();
  page = key;
  nav();
  priceVersion++;
  $("title").textContent = $("crumb").textContent = menu[key][0];
  $("caption").textContent = menu[key][2];
  $("create").innerHTML = icon("plus") + "新建会话";
  if (render)
    ({
      chat: workspace,
      products: catalog,
      vendors: suppliers,
      quotes: archive,
      kb: knowledge,
      documents: documentCenter,
      tasks: () => taskPage(),
      visual: visualPage,
      benchmark: benchmarkPage,
      overview: dashboard,
      negotiate: bargain,
      freight: freight,
      clients: customers,
      analysis: analyst,
      listing: listing,
    })[key]();
  window.scrollTo(0, 0);
}
function compare(offers) {
  return `<div class="scroll compare"><table><thead><tr><th>供应商</th><th>采购单价</th><th class="optional">起订量</th><th>生产</th><th class="wide">总成本</th><th>评估</th></tr></thead><tbody>${offers
    .map((o, i) => {
      const best = i === 0 && o.eligible;
      return `<tr class="${best ? "best" : ""}"><td>${o.name}</td><td>${money(o.cost)}</td><td class="optional">${o.moq} 张</td><td>${o.days} 天</td><td class="wide">${o.eligible ? money(o.total) : "—"}</td><td>${best ? badge("推荐") : o.eligible ? badge("可选", "grey") : badge(o.reasons[0], "amber")}</td></tr>`;
    })
    .join("")}</tbody></table></div>`;
}
function answer(t, i) {
  const r = t.reply,
    p = r.product,
    s = r.state;
  const summary =
    r.offers && (r.sheet || r.status === "unavailable")
      ? `<div class="row wrap" style="margin:12px 0">${badge(p.sku, "grey")}${badge(s.quantity + " 张", "grey")}${s.deadline ? badge("生产 ≤ " + s.deadline + " 天", "grey") : ""}${badge("5 家工厂", "grey")}</div>${compare(r.offers)}`
      : "";
  const flag = r.trace.some((t) => t.model)
    ? "模型辅助"
    : r.trace[0].tool === "requested_tool"
      ? "规则计算"
      : "规则计算";
  return `<article class="turn"><div class="question">${esc(t.message)}</div>
 <div class="row"><div class="avatar">${icon("ai")}</div><h3>Copilot</h3><small>${flag}</small><small class="push">${esc(t.created?.slice(11, 16))}</small></div>
 <div class="response">${esc(r.note)}</div>${summary}
 ${r.sheet ? `<div class="hint" style="margin-top:8px">${r.sheet.factory.name}　·　售价 ${money(r.sheet.unit_price)} / 张　·　总额 ${money(r.sheet.total_price)}</div>` : ""}
 <div class="actions row wrap">
 ${(r.candidates || []).map((c) => btn(c.sku + " · " + c.dimensions, "choose", c.sku)).join("")}
 ${(r.sources || []).map((d, j) => btn(icon("book") + (j ? "相关 " : "来源 ") + esc(d.id) + " " + esc(d.title), "doc", d.id)).join("")}
 ${r.drafts?.supplier ? btn(icon("mail") + "工厂询价", "supplier", i) : ""}
 ${r.drafts?.buyer ? btn(icon("mail") + "买家回复", "buyer", i) : ""}
 ${btn(icon("trace") + "调用记录 · " + r.trace.length, "trace", i, "plain accent")}
 </div></article>`;
}
function workspace() {
  $("page").innerHTML = `<div class="workspace">
 <section class="panel" id="chat"><div class="paneltop row">${icon("ai")}<h2>采购助手</h2><small class="push">${turns.length ? "已记录 " + turns.length + " 轮对话" : "新会话"}</small>${btn(icon("clock") + " 会话记录", "history", "", "plain")}</div>
 <div id="turns" aria-live="polite">${
   turns.length
     ? turns.map(answer).join("")
     : `<div class="empty"><div class="avatar">${icon("ai")}</div><h2>从一封买家询盘开始</h2><p>写下商品规格、数量或生产期限，也可以从下方示例开始。</p>${examples
         .slice(0, 4)
         .map(([label, text], i) => btn(esc(text), "example", i, "full") + "<br><br>")
         .join("")}</div>`
 }</div>
 <form class="composer" id="composer"><div class="chips">${examples.map(([label, _], i) => btn(label, "example", i)).join("")}</div>
 <div class="entry"><textarea id="prompt" placeholder="输入买家询盘，或继续说「改成 300 张，按 30% 毛利率报价」" maxlength="1500" rows="2" required></textarea><button class="primary" id="send" title="发送" aria-label="发送">${icon("arrow")}</button></div>
 </form></section>
 <section class="panel"><div class="paneltop row">${icon("calc")}<h2>报价预览</h2><span class="tag grey push">内部 · USD</span></div><div id="pricing"></div></section></div>`;
  $("composer").onsubmit = (e) => {
    e.preventDefault();
    send($("prompt").value);
  };
  $("prompt").onkeydown = (e) => {
    if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      send($("prompt").value);
    }
  };
  const last = turns
    .map((t) => t.reply)
    .reverse()
    .find((r) => r.action !== "knowledge");
  pricing(last);
  if (turns.length > 1) $("turns").scrollTop = $("turns").scrollHeight;
}
function pricing(r) {
  current = null;
  if (r?.shipping_inputs) {
    $("pricing").innerHTML =
      goods(r.product) +
      '<div class="stack"><p>' +
      esc(r.note) +
      "</p>" +
      btn("查看物流与成本明细", "freight-open", "chat", "primary") +
      "</div>";
    return;
  }
  if (!r?.sheet) {
    $("pricing").innerHTML =
      (r?.product ? goods(r.product) : "") +
      `<div class="empty">${icon("page")}<h2>${r ? "待补充报价条件" : "还没有报价"}</h2><p>${esc(r?.note || "确认商品、数量和工厂后，这里会显示单价、总额和利润。")}</p>${r?.status === "below_moq" ? btn("模拟改为 " + r.product.moq + " 张", "quantity", r.product.moq) : ""}</div>`;
    return;
  }
  const s = r.sheet;
  $("pricing").innerHTML =
    goods(s.product) +
    `<div class="stack"><label>供应商<select id="factory">${r.offers.map((o) => `<option value="${o.id}" ${o.id === s.factory.id ? "selected" : ""} ${!o.eligible ? "disabled" : ""}>${o.name} · ${o.days} 天${!o.eligible ? " · " + o.reasons.join("，") : ""}</option>`).join("")}</select></label></div>
 <div class="pair" style="margin-top:12px"><label>数量（张）<input id="qty" type="number" min="1" max="999999999" value="${s.quantity}"></label><label>目标毛利率（%）<input type="number" min="0" max="99.99" step=".01" id="margin" value="${esc(s.margin_pct)}"></label></div>
 <div id="estimate"></div>
 <div class="row" style="margin-top:12px">${btn(icon("check") + "同步到对话", "sync", "", "full")}${btn(icon("save") + "保存报价", "save", "", "primary full")}</div>
 <div class="hint" style="margin-top:9px">编辑仅影响预览。保存后可下载英文 PDF。</div>
 ${btn(icon("negotiation") + " 评估买家还价", "sales-bid", "", "full accent bid")}
 ${btn(icon("freight") + " 加入运费测算", "freight-open", "", "full accent bid")}`;
  function update() {
    const id = ++priceVersion;
    for (const option of $("factory").options) {
      const o = r.offers.find((f) => f.id === option.value);
      const reasons = [];
      if (Number($("qty").value) < o.moq) reasons.push(o.moq + " 张起订");
      if (s.deadline && o.days > s.deadline) reasons.push("超期");
      option.disabled = Boolean(reasons.length);
      option.textContent = [o.name, o.days + " 天", ...reasons].join(" · ");
    }
    const inputs = {
      sku: s.product.sku,
      quantity: $("qty").value,
      margin_pct: $("margin").value,
      factory: $("factory").value,
      deadline: s.deadline,
    };
    current = null;
    $("estimate").textContent = "正在核算…";
    setTimeout(async () => {
      if (id !== priceVersion) return;
      try {
        const q = await api("/api/preview", inputs);
        if (id !== priceVersion) return;
        q.constraints = s.constraints;
        renderPrice(q);
      } catch (e) {
        if (id === priceVersion)
          $("estimate").innerHTML =
            '<div class="note">' + esc(e.message) + " 请将新数量同步到对话重新比价。</div>";
      }
    }, 170);
  }
  if (s.constraints?.fixed_qty) {
    $("qty").readOnly = true;
    $("qty").title = "客户锁定数量，需在会话中确认允许改量";
  }
  for (const id of ["qty", "margin", "factory"]) $(id).oninput = update;
  renderPrice(s);
}
function renderPrice(s) {
  current = s;
  $("estimate").innerHTML =
    `<div class="totals"><small>订单总额 · USD</small><div class="total">${money(s.total_price)}</div><div class="pair"><div><small>销售单价</small><span class="amount">${money(s.unit_price)}</span></div><div><small>采购总成本</small><span class="amount">${money(s.total_cost)}</span></div></div></div>
 <div class="row profit">预计毛利润<strong>${money(s.gross_profit)}</strong></div>
 <div class="divider"></div><div class="row"><h3>阶梯报价</h3><small class="push">同一工厂 · 不含运税</small></div>
 <div class="scroll"><table class="tiers"><thead><tr><th>数量</th><th class="right">单价</th><th class="right">总额</th></tr></thead><tbody>${s.tiers.map((t) => `<tr class="${t.qty === s.quantity ? "best" : ""}"><td>${number(t.qty)}</td><td class="right">${money(t.unit_price)}</td><td class="right">${money(t.total_price)}</td></tr>`).join("")}</tbody></table></div>`;
}
async function send(text, extra = {}) {
  if (busy || !text.trim()) return;
  if (
    !extra.action &&
    !/查文档|查资料|知识库/.test(text) &&
    (new Set(text.toUpperCase().match(/[A-Z]+-\d+/g)).size > 1 ||
      /最快到港|只考虑|不允许|不得由|只能从|只选|别超|低于\s*(?:usd|\$|\d)|除外|不选|不要(?:选|用|由)?(?:松原|禾川|澜庭|南岸|宜锦)|均衡优先|交期优先|at most \d+ suppliers/i.test(
        text,
      ) ||
      /已核实|批量报价|采购任务|同厂|同一.{0,2}(?:供应商|厂家|工厂)|(?:只|仅|禁止|不得|必须).{0,5}(?:海运|空运)|仅限|指定|排除|必须由|只允许|最高单价|上限|预算|不(?:得|能)?超过|最多|(?:美元|美金)\s*以内|budget|same (?:supplier|factory)|no air|sea only|exclude|maximum|must use|only use/i.test(
        text,
      ))
  ) {
    view("tasks", false);
    taskPage(text);
    notify("已带入采购任务，请核对比价范围并执行");
    return;
  }
  busy = true;
  const prompt = $("prompt");
  prompt.value = text;
  $("send").disabled = true;
  const el = document.createElement("div");
  el.className = "thinking";
  el.textContent = "正在识别需求、核对业务数据…";
  $("turns").append(el);
  $("turns").scrollTop = $("turns").scrollHeight;
  try {
    const r = await api("/api/chat", {
      thread,
      message: text,
      use_model: $("mode").value === "model",
      ...extra,
    });
    thread = r.thread;
    turns = await api("/api/threads/" + thread);
    await refresh();
    view("chat");
  } catch (e) {
    notify(e.message);
  } finally {
    busy = false;
    el.remove();
    if ($("send")) $("send").disabled = false;
  }
}

function catalog() {
  $("page").innerHTML =
    `<div class="toolbar row"><input id="filter" aria-label="查询商品" placeholder="搜索 SKU、颜色、材质或尺寸"><select id="mat" aria-label="材质"><option value="">全部材质</option><option>羊毛</option><option>涤纶</option><option>棉</option></select><small id="count"></small></div><div class="list" id="products"></div>`;
  const filter = () => {
    let q = $("filter").value.toLowerCase().trim().replace(/\s/g, "").replace("x", "×");
    const rows = data.products.filter(
      (p) =>
        (p.sku + p.color + p.material + p.label + p.dimensions)
          .toLowerCase()
          .replace(/\s/g, "")
          .includes(q) && p.label.includes($("mat").value),
    );
    $("count").textContent = rows.length + " 款";
    $("products").innerHTML =
      rows
        .map(
          (p) =>
            `<div class="panel"><div class="productArt">${rug(p)}</div><div class="row wrap"><h3>${p.label}</h3><small class="push">${p.sku}</small></div><div class="hint">${p.dimensions} · ${p.moq} 张起订<br>基准成本　${money(p.unit_cost)}</div><div class="row">${btn("编辑", "edit", p.sku)}${btn("选品询价", "pick", p.sku, "primary")}</div></div>`,
        )
        .join("") || "没有匹配的商品";
  };
  $("filter").oninput = $("mat").onchange = filter;
  filter();
}
function suppliers() {
  $("page").innerHTML = `<div class="panel pad stack"><h2>设置采购条件</h2>
 <div class="row wrap"><label>商品<select id="vp">${data.products.map((p) => `<option value="${p.sku}">${p.sku} · ${p.label} · ${p.dimensions}</option>`).join("")}</select></label>
 <label>数量（张）<input id="vn" type="number" min="1" value="500"></label>
 <label>最长生产天数<input id="vd" type="number" min="1" value="20" placeholder="不限"></label></div>
 <div class="row wrap">${btn("新建比价会话 " + icon("go"), "compare", "", "primary")}${btn("查看 PDF 报价比价", "nav", "documents")}</div></div>
 <div class="panel" style="margin-top:18px"><div class="paneltop row"><h2>合作工厂</h2>${badge("5 家 · 模拟")}</div>
 <div class="scroll"><table><thead><tr><th>工厂</th><th>生产时间</th><th>最低数量</th><th>基准价系数</th><th>500 张起折扣</th><th>1,000 张起折扣</th></tr></thead><tbody>
 ${data.suppliers.map((o) => `<tr><td>${o.id}　${o.name}</td><td>${o.days} 天</td><td>${o.min ? o.min + " 张" : "沿用商品"}</td><td>× ${o.factor}</td><td>${Number((o.discounts[1] * 100).toFixed(2))}%</td><td>${Number((o.discounts[2] * 100).toFixed(2))}%</td></tr>`).join("")}</tbody></table></div>
 <p class="pad hint">实际起订量取商品和工厂门槛中较高的一项。生产天数不包含国际物流，阶梯折扣按单档计算。</p></div>`;
}
function archive() {
  $("page").innerHTML = `<div class="panel scroll">${
    data.quotes.length
      ? `<table><thead><tr><th>报价单号</th><th>日期</th><th>商品</th><th>数量</th><th>总额</th><th>有效期至</th><th>操作</th></tr></thead><tbody>
 ${data.quotes.map((s) => `<tr><td>${qid(s.id)}</td><td>${s.created}</td><td>${s.product.sku}</td><td>${s.quantity}</td><td>${money(s.total_price)}</td><td>${s.expiry}</td><td>${btn("详情", "snapshot", s.id, "plain")}　${download(s.id)}</td></tr>`).join("")}</tbody></table>`
      : '<div class="empty"><h2>还没有已保存的报价</h2><p>在工作台确认价格后，点击「保存报价」。</p></div>'
  }</div>`;
  $("page").insertAdjacentHTML("afterbegin", '<div id="batchArchive"></div>');
  taskArchive($("batchArchive"));
}
function knowledge() {
  $("page").innerHTML =
    `<form class="toolbar row" id="kbform"><input id="term" aria-label="知识库搜索" placeholder="例如：羊毛和涤纶有什么区别？">${badge(health.search === "MiniLM" ? "MiniLM · 向量检索" : "关键词检索")}<button class="primary">检索</button>${btn("全部", "nav", "kb")}</form><div id="docs" class="stack"></div>`;
  const display = (docs) => {
    $("docs").innerHTML =
      docs
        .map(
          (d) =>
            `<section class="panel pad doc"><small>${esc(d.source)}</small><h2>${esc(d.title)}</h2><p>${esc(d.text)}</p></section>`,
        )
        .join("") || '<div class="empty">没有找到依据，请换一个问题或联系供应商。</div>';
  };
  display(data.docs);
  $("kbform").onsubmit = async (e) => {
    e.preventDefault();
    const q = $("term").value.trim();
    display(q ? await api("/api/search", { query: q }) : data.docs);
  };
}
function snapshot(s) {
  modal(
    "报价单 " + qid(s.id),
    `${goods(s.product)}<div class="stack"><p>${s.created}　至　${s.expiry}　·　USD</p>
 <div class="message">数量　${s.quantity} 张　 ×　${money(s.unit_price)}\n报价总额　${money(s.total_price)}\n内部毛利　${money(s.gross_profit)}\n供应商　${s.factory.name}</div>
 ${s.shipping ? shippingDetails(s) : ""}
 <small>买家版 PDF 仅含商品、金额、有效期和报价条件。</small>${download(s.id)}
 <div class="row">${quoteLink(s.id)}${s.shipping ? "" : btn("继续议价", "sales-bid", s.id, "full")}</div>
 ${btn(s.shipping ? "重新测算物流" : "加入运费测算", "freight-open", s.id, "full")}</div>`,
  );
}
async function act(action, val, b) {
  if (busy) {
    notify("请等待当前询盘处理完成");
    return;
  }
  if (action === "nav") view(val);
  if (action === "freight-open") return openFreight(val);
  if (action.startsWith("sales-")) return salesAction(action.slice(6), val, b);
  if (action === "history")
    modal("会话记录", '<div class="stack">' + (historyList() || "暂无会话") + "</div>");
  if (action === "thread") {
    turns = await api("/api/threads/" + val);
    thread = val;
    view("chat");
  }
  if (action === "example") {
    if ([0, 1, 3, 5].includes(Number(val))) {
      thread = null;
      turns = [];
      view("chat");
    }
    await send(examples[Number(val)][1]);
  }
  if (action === "choose") await send("选择 " + val);
  if (action === "quantity") await send("改为 " + val + " 张");
  if (action === "compare") {
    const sku = $("vp").value,
      n = $("vn").value,
      d = $("vd").value;
    if (!/^[1-9]\d{0,8}$/.test(n) || (d && !/^[1-9]\d{0,8}$/.test(d))) throw Error("请填写有效的正整数。");
    thread = null;
    turns = [];
    view("chat");
    await send(`${sku}，采购 ${n} 张，${d ? d + " 天内完成生产，" : ""}帮我比价`, {
      action: "compare_suppliers",
    });
  }
  if (action === "pick") {
    thread = null;
    turns = [];
    view("chat");
    await send("查询商品 " + val, { action: "search_products" });
  }
  if (action === "trace") {
    const trace = turns[val].reply.trace;
    modal(
      "工具调用记录",
      '<div class="stack">' +
        trace
          .map(
            (t) =>
              `<div class="message"><div class="row wrap"><b>${esc(t.tool)}</b>${t.failed ? badge("失败", "amber") : ""}<small class="push">${t.ms} ms</small></div>${t.model ? esc(t.model) + " · " + (t.tokens ?? "—") + " tokens<br>" : ""}${t.result ? esc(JSON.stringify(t.result, null, 2)) : ""}</div>`,
          )
          .join("") +
        "</div>",
    );
  }
  if (["supplier", "buyer"].includes(action)) {
    modal(
      action === "buyer" ? "买家回复草稿" : "工厂询价草稿",
      `<div class="stack"><div class="message" id="copytext">${esc(turns[val].reply.drafts[action])}</div><small>对应此轮会话，未经审核请勿发送。</small>${btn("复制英文", "copy", "", "primary")}</div>`,
    );
  }
  if (action === "copy") {
    try {
      await navigator.clipboard.writeText($("copytext").textContent);
      b.textContent = "已复制";
    } catch {
      window.getSelection().selectAllChildren($("copytext"));
      b.textContent = "按 Ctrl+C 复制";
    }
  }
  if (action === "doc") {
    const doc = data.docs.find((d) => d.id === val);
    modal(
      doc.title,
      "<small>" + esc(doc.source) + '</small><div class="message">' + esc(doc.text) + "</div>",
    );
  }
  if (action === "snapshot") snapshot(data.quotes.find((s) => s.id === Number(val)));
  if (action === "sync") {
    const qty = $("qty").value,
      pct = $("margin").value;
    if (!$("qty").validity.valid || !qty || !$("margin").validity.valid || !pct)
      throw Error("请检查数量和毛利率。");
    const factory = current?.factory.id;
    await send(
      `调整为 ${qty} 张，目标毛利率 ${pct}%，${factory ? "选择工厂 " + factory + "，" : ""}重新报价。`,
      { action: "quote", quantity: qty, margin_pct: pct, factory },
    );
  }
  if (action === "save") {
    const s = current;
    if (!s) throw Error("请等待预览完成或重新核对报价条件。");
    b.disabled = true;
    try {
      const res = await api("/api/quotes", {
        sku: s.product.sku,
        factory: s.factory.id,
        quantity: s.quantity,
        margin_pct: s.margin_pct,
        deadline: s.deadline,
        expected_price: s.unit_price,
        expected_cost: s.total_cost,
        ...s.constraints,
      });
      await refresh();
      snapshot(data.quotes.find((q) => q.id === res.id));
    } finally {
      b.disabled = false;
    }
  }
  if (action === "edit") {
    const p = data.products.find((p) => p.sku === val);
    modal(
      "编辑演示商品",
      goods(p) +
        `<form class="stack" id="productform"><label>基准成本（USD / 张），留空表示未知<input id="cost" value="${esc(p.unit_cost)}" type="number" step=".01" min=".01" max="999999"></label><label>最小起订量<input id="minimum" type="number" value="${p.moq}" min="1" required></label><small>仅影响之后的报价，已有记录将保留原值。</small><button class="primary">保存修改</button></form>`,
    );
    $("productform").onsubmit = async (e) => {
      e.preventDefault();
      try {
        await api("/api/product", { sku: val, unit_cost: $("cost").value, moq: $("minimum").value });
        await refresh();
        view("products");
        notify("已更新本地目录");
      } catch (err) {
        alert(err.message);
      }
    };
  }
}
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-do]");
  if (!b) return;
  act(b.dataset.do, b.dataset.val, b).catch((err) => notify(err.message));
});
$("menu").innerHTML = icon("menu");
$("menu").onclick = () => document.body.classList.add("menu");
$("scrim").onclick = () => document.body.classList.remove("menu");
$("close").innerHTML = icon("close");
$("close").onclick = () => $("dialog").close();
$("allThreads").onclick = () => act("history");
$("create").onclick = () => {
  if (!busy) {
    thread = null;
    turns = [];
    view("chat");
    $("prompt").focus();
  }
};
$("mode").onchange = () =>
  notify(
    $("mode").value === "offline"
      ? "已切换到规则模式"
      : health.local
        ? "使用本机 Qwen 处理下一条消息"
        : "询盘、还价留言、分析问题和文案要求可能发送给外部模型，请仅用演示数据",
  );
async function init() {
  health = await api("/health");
  if (health.model) $("mode").add(new Option(health.local ? "Qwen 2.5 · 本地" : "外部模型", "model"));
  if (health.local) $("mode").value = "model";
  await refresh();
  if (!data.threads.length) {
    const r = await api("/api/chat", {
      message: examples[0][1],
      action: "compare_suppliers",
      use_model: false,
    });
    thread = r.thread;
    await refresh();
  } else thread = data.threads[0].id;
  turns = await api("/api/threads/" + thread);
  view("overview");
}
init().catch((e) => {
  $("page").textContent = "无法加载工作台，请重新启动本地服务。" + e.message;
});
