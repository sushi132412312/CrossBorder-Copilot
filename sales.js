"use strict";
const cash = (cents) => money(cents / 100);
const modelOn = () => $("mode").value === "model";
const clientBy = (id) => data.crm.clients.find((c) => c.id === Number(id));
const owner = (id) => data.crm.links.find((l) => l.quote === Number(id))?.client;
const assigned = (id) => data.quotes.filter((q) => owner(q.id) === id);
const closed = (c) => ["已成交", "已搁置"].includes(c.stage);
const isDue = (c) => !closed(c) && c.due && c.due <= data.crm.today;
const expiring = (c) => {
  if (
    !closed(c) &&
    data.crm.batches.some(
      (b) => b.client === c.id && !b.won && Date.parse(b.expiry) - Date.parse(data.crm.today) <= 172800000,
    )
  )
    return true;
  const q = data.quotes.find((q) => q.id === c.latest_quote);
  return (
    !closed(c) &&
    q &&
    !data.crm.sold.includes(q.id) &&
    Date.parse(q.expiry) - Date.parse(data.crm.today) <= 2 * 86400000
  );
};
const pending = (c) => isDue(c) || expiring(c);
const options = (values, active) =>
  values.map((v) => `<option ${active === v ? "selected" : ""}>${esc(v)}</option>`).join("");
const skus = (selected) =>
  data.products
    .map(
      (p) =>
        `<option value="${p.sku}" ${selected === p.sku ? "selected" : ""}>${p.sku} · ${p.label} · ${p.dimensions}</option>`,
    )
    .join("");
const clients = (selected) =>
  '<option value="">暂不关联客户</option>' +
  data.crm.clients
    .map(
      (c) =>
        `<option value="${c.id}" ${c.id === selected ? "selected" : ""}>${esc(c.name)} · ${c.market} #${c.id}</option>`,
    )
    .join("");
const engine = (r) => badge(r.engine + (r.tokens ? " · " + r.tokens + " tokens" : ""), "grey");
function quoteLink(id) {
  const key = owner(id);
  return key
    ? btn("客户 · " + esc(clientBy(key).name), "sales-client", key, "full")
    : btn("关联客户", "sales-link", id, "full");
}
function wire(id, handle) {
  const form = $(id);
  form.onsubmit = async (e) => {
    e.preventDefault();
    const button = form.querySelector("button[type=submit]");
    const label = button.innerHTML;
    button.disabled = true;
    button.textContent = "处理中…";
    try {
      await handle(Object.fromEntries(new FormData(form)));
    } catch (err) {
      if ($("dialog").open) {
        const error = form.querySelector("[role=alert]");
        if (error) error.textContent = err.message;
        else alert(err.message);
      } else notify(err.message);
    } finally {
      button.disabled = false;
      button.innerHTML = label;
    }
  };
}
function metrics(t) {
  return (
    '<div class="metrics">' +
    [
      ["销售额", cash(t.revenue), "chart"],
      ["毛利润", cash(t.gross), "calc"],
      ["综合毛利率", (t.margin ?? "—") + "%", "trace"],
      ["成交订单", number(t.orders), "box"],
    ]
      .map(
        ([k, v, i]) =>
          `<div class="panel kpi"><div class="row">${icon(i)}${k}</div><strong>${v}</strong></div>`,
      )
      .join("") +
    "</div>"
  );
}
function trendChart(rows) {
  if (!rows.length) return '<div class="empty">此期间没有成交记录</div>';
  const max = Math.max(...rows.map((r) => r.revenue), 1);
  const scale = 10 ** Math.floor(Math.log10(max));
  const peak = (Math.ceil((max / scale) * 2) * scale) / 2;
  const x = (i) => (rows.length === 1 ? 345 : 64 + (i * 580) / (rows.length - 1));
  const y = (v) => 215 - (v / peak) * 188;
  const points = (k) => rows.map((r, i) => x(i) + "," + y(r[k])).join(" ");
  const labels = Array.from({ length: 5 }, (_, i) => {
    const amt = (peak * i) / 4;
    return `<line x1="63" y1="${y(amt)}" x2="646" y2="${y(amt)}" stroke="#e5edeb" stroke-dasharray="4 4"/><text x="53" y="${y(amt) + 4}" text-anchor="end">${new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(amt / 100)}</text>`;
  }).join("");
  return `<div class="chart"><svg viewBox="0 0 670 255" aria-label="各月销售额和毛利，单位美元" role="img">
 <defs><linearGradient id="sea" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#15a18e" stop-opacity=".19"/><stop offset="1" stop-color="#15a18e" stop-opacity="0"/></linearGradient></defs>
 ${labels}<polygon points="${x(0)},215 ${points("revenue")} ${x(rows.length - 1)},215" fill="url(#sea)"/>
 ${["revenue", "gross"].map((k, j) => `<polyline fill="none" stroke="${j ? "#d69740" : "#008677"}" stroke-width="3" stroke-linejoin="round" points="${points(k)}"/>`).join("")}
 ${rows
   .map(
     (r, i) => `<g><text x="${x(i)}" y="240" text-anchor="middle">${r.label.slice(5)}月</text>
 <circle cx="${x(i)}" cy="${y(r.revenue)}" r="4" stroke="#008677" stroke-width="2" fill="white"/>
 <circle cx="${x(i)}" cy="${y(r.gross)}" r="3" fill="#d69740"/>
 <rect x="${x(i) - 23}" y="6" width="46" height="216" fill="transparent"><title>${r.label} · 销售额 ${cash(r.revenue)} · 毛利 ${cash(r.gross)}</title></rect></g>`,
   )
   .join("")}</svg></div>`;
}
const askSamples = [
  "近3个月哪个国家销售额最高？",
  "哪些商品销售额高但毛利率低？",
  "哪些客户值得优先跟进复购？",
  "近12个月销售趋势",
];
const chips = () =>
  '<div class="row wrap prompts">' + askSamples.map((q, i) => btn(q, "sales-ask", i)).join("") + "</div>";
const periodSelect = () =>
  '<select id="months" name="months" aria-label="分析周期">' +
  [12, 6, 3, 1]
    .map((n) => `<option value="${n}">${n === 1 ? "本月" : "近 " + n + " 个月"}</option>`)
    .join("") +
  "</select>";
function dashboard() {
  $("page").innerHTML =
    `<div class="row wrap controls"><div class="hint" id="dates">正在核对成交记录…</div><div class="push">${periodSelect()}</div></div><div id="dash" class="stack"></div>`;
  async function load() {
    const host = $("dash"),
      months = $("months").value;
    const r = await api("/api/analytics", { months });
    if ($("dash") !== host || $("months").value !== months) return;
    $("dates").textContent = r.start + " — " + r.end + "　·　" + r.summary.buyers + " 位成交客户";
    const queue = data.crm.clients
      .filter(pending)
      .sort((a, b) => (a.due || "9999").localeCompare(b.due || "9999"));
    const markets = r.markets.slice(0, 6);
    host.innerHTML =
      metrics(r.summary) +
      `<div class="dashgrid">
  <section class="panel pad"><div class="row wrap"><h2>销售与毛利趋势</h2><small class="push"><i class="key"></i>销售额　<i class="key gold"></i>毛利润</small></div>${trendChart(r.trend)}</section>
  <section class="panel pad"><div class="row"><h2>销售额领先市场</h2>${btn("完整排行 " + icon("go"), "sales-markets", months, "plain accent push")}</div>
  ${markets.map((m, i) => `<div class="market"><small>${i + 1}</small><span>${m.label}</span><div class="meter"><div style="width:${(100 * m.revenue) / markets[0].revenue}%"></div></div><b>${cash(m.revenue)}</b></div>`).join("")}</section>
  </div><div class="dashgrid lower"><section class="panel pad"><div class="row"><h2>待跟进客户</h2>${badge(queue.length + " 位", "amber")}${btn("查看全部 " + icon("go"), "sales-due", "", "plain accent push")}</div>
  ${
    queue
      .slice(0, 4)
      .map(
        (c) =>
          `<div class="row task"><b class="ell">${esc(c.name)}</b><small>${c.market}</small><span class="push">${badge(expiring(c) ? "核对报价有效期" : c.due === data.crm.today ? "今天到期" : "已逾期", "amber")}</span>${btn("跟进", "sales-client", c.id, "plain accent")}</div>`,
      )
      .join("") || '<p class="hint">目前没有到期的跟进任务。</p>'
  }</section>
  <section class="panel pad quick"><h2>${icon("ai")} 数据助手</h2><p>从模拟订单中查找销售和客户机会</p>${chips()}</section></div>`;
  }
  $("months").onchange = () => load().catch((e) => notify(e.message));
  load().catch((e) => notify(e.message));
}
function analyst(question = "", months = "12") {
  const label = typeof question === "string" ? question : "";
  $("page").innerHTML =
    `<section class="panel pad stack"><form class="row wrap" id="askForm"><input id="question" name="question" placeholder="按市场、商品或客户查询成交数据…" maxlength="400" value="${esc(label)}">${periodSelect()}<select id="market" name="market" aria-label="市场"><option value="">全部市场</option>${options(data.crm.markets)}</select><button type="submit" class="primary">查询分析</button></form>${chips()}<small>问题中的市场和月份优先。只统计已记录的模拟成交，支持近 1、3、6、12 个月。</small></section><section id="report" class="panel pad"></section>`;
  $("months").value = months;
  let revision = 0;
  $("askForm").oninput = () => {
    revision++;
    $("report").textContent = "查询条件已更改，请重新查询。";
  };
  wire("askForm", async (args) => {
    const version = ++revision;
    const host = $("report");
    host.textContent = "正在查询…";
    let r;
    try {
      r = await api("/api/analytics", { ...args, use_model: modelOn() });
    } catch (e) {
      if (version === revision) host.textContent = e.message;
      return;
    }
    if ($("report") !== host || revision !== version) return;
    $("months").value = String(r.months);
    $("market").value = r.market;
    const buyer = ["repeat", "customers"].includes(r.plan);
    const top = r.rows[0];
    const metric =
      top &&
      {
        gross: "毛利润 " + cash(top.gross),
        revenue: "销售额 " + cash(top.revenue),
        margin: "毛利率 " + top.margin + "%",
        orders: "订单数 " + top.orders,
        qty: "销量 " + number(top.qty) + " 张",
      }[r.sort_key];
    const intro = !top
      ? "未找到符合条件的成交记录。"
      : r.plan === "repeat_rate"
        ? `复购率 ${top.repeat_rate}% · 区间内 ${top.buyers} 位成交客户中有 ${top.repeaters} 位至少成交两次。`
        : r.plan === "summary"
          ? `销售额合计 ${cash(top.revenue)}，销量 ${number(top.qty)} 张，毛利润 ${cash(top.gross)}，综合毛利率 ${top.margin}%，客单价 ${cash(top.average_order)}。`
          : r.plan === "trend"
            ? `区间销售额 ${cash(r.summary.revenue)}，综合毛利率 ${r.summary.margin}%。`
            : r.plan === "repeat"
              ? `优先关注 ${top.label}，区间内采购 ${top.orders} 次，距最近一单 ${top.days} 天。`
              : r.plan === "low_margin"
                ? `在毛利率低于 25% 的商品中，${top.label} 销售额最高，为 ${cash(top.revenue)}。`
                : `${top.label} 排在首位，${metric || "销售额 " + cash(top.revenue)}。`;
    host.innerHTML = `<div class="row wrap"><h2>${r.title}</h2>${engine(r)}<small class="push">${r.start} — ${r.end}　${r.market || "全部市场"}</small></div><p class="result">${esc(intro)}</p>
  ${r.plan === "trend" ? trendChart(r.rows) : ""}
  <div class="scroll"><table><thead><tr><th>项目</th><th>订单</th><th>销量（张）</th><th>销售额</th><th>毛利润</th><th>毛利率</th>${buyer ? "<th>距上次成交</th><th>RFM</th>" : ""}</tr></thead><tbody>
  ${r.rows.map((v) => `<tr><td>${buyer ? btn(esc(v.label), "sales-client", v.id, "plain accent") : esc(v.label)}</td><td>${v.orders}</td><td>${number(v.qty)}</td><td>${cash(v.revenue)}</td><td>${cash(v.gross)}</td><td>${v.margin}%</td>${buyer ? `<td>${v.days} 天</td><td>${v.rfm}/15</td>` : ""}</tr>`).join("")}</tbody></table></div>${buyer ? '<p class="hint">RFM 根据近期购买、区间购买次数和金额各评 1–5 分，相加用于排序。复购列表只选至少成交两次的客户，分数不代表成交概率。</p>' : ""}`;
  });
  $("askForm").requestSubmit();
}
function customers(onlyDue = false) {
  $("page").innerHTML =
    `<div class="row wrap toolbar"><input id="query" placeholder="搜索公司、市场或编号"><select aria-label="客户阶段" id="stage"><option value="">全部阶段</option>${options(data.crm.stages)}</select><label class="row"><input type="checkbox" id="onlyDue" ${onlyDue ? "checked" : ""}>仅待跟进</label>${btn("+ 新增客户", "sales-edit", "", "primary")}</div><div class="panel scroll" id="people"></div>`;
  function filter() {
    const query = $("query").value.trim().toLowerCase();
    const rows = data.crm.clients.filter(
      (c) =>
        (c.name + c.market + "#" + c.id).toLowerCase().includes(query) &&
        (!$("stage").value || c.stage === $("stage").value) &&
        (!$("onlyDue").checked || pending(c)),
    );
    $("people").innerHTML =
      `<table><thead><tr><th>客户 · ${rows.length} 位</th><th>市场</th><th>当前阶段</th><th>累计成交</th><th>下次跟进</th><th>最近报价</th><th></th></tr></thead><tbody>${rows.map((c) => `<tr><td>${btn(esc(c.name), "sales-client", c.id, "plain accent")} <small>#${c.id}</small></td><td>${c.market}</td><td>${badge(c.stage, c.stage === "已搁置" ? "grey" : "")}</td><td>${cash(c.revenue)}</td><td>${isDue(c) ? badge(c.due, "amber") : c.due || "—"}</td><td>${c.latest_quote ? btn(qid(c.latest_quote), "snapshot", c.latest_quote, "plain") : "—"} ${expiring(c) ? badge("临期或过期", "amber") : ""}</td><td>${btn("跟进", "sales-client", c.id)}</td></tr>`).join("")}</tbody></table>`;
  }
  mountBoard();
  for (const id of ["query", "stage", "onlyDue"]) $(id).oninput = filter;
  filter();
}
async function clientCard(id) {
  const c = clientBy(id),
    r = await api("/api/customer", { id });
  const qs = assigned(c.id);
  modal(
    c.name,
    `<div class="stack">
 <div class="row wrap">${badge(c.market)} ${badge(c.stage, "grey")}<small>下次跟进　${c.due || "待安排"}</small>${btn("编辑 / 写跟进", "sales-edit", c.id, "primary push")}</div>
 <button id="managePreference" data-do="sales-pref" data-val="${c.id}">管理采购偏好</button>
 ${customerBatches(c)}
 <div class="row"><h3>单品报价</h3>${btn("新建议价", "sales-start", c.id, "plain accent push")}</div>
 ${qs.map((q) => `<div class="row wrap">${btn(qid(q.id), "snapshot", q.id)} ${money(q.total_price)} <small>至 ${q.expiry}</small><span class="push">${data.crm.sold.includes(q.id) ? badge("已记录") : q.expiry < data.crm.today ? badge("已过期", "grey") : btn("记录模拟成交", "sales-win", q.id)}</span></div>`).join("") || "<small>还没有报价。在报价记录中打开详情可关联客户。</small>"}
 <details><summary>成交记录 · ${r.orders.length} 笔 · ${cash(c.revenue)}</summary>${r.orders.map((o) => `<p class="hint">${o.day}　${o.sku}　${o.qty} 张　${cash(o.revenue)}</p>`).join("")}</details>
 <div class="row"><h3>英文跟进草稿</h3>${btn("复制英文", "copy", "", "push")}</div><div class="message" id="copytext">${esc(r.draft)}</div>
 <h3>跟进时间线</h3>${r.events.map((a) => `<div><small>${a.created}</small><p>${esc(a.entry)}</p></div>`).join("") || "<small>暂无人工跟进</small>"}
 </div>`,
  );
}
function editClient(id) {
  const c = clientBy(id) || {};
  modal(
    id ? "编辑客户与跟进" : "新增客户",
    `<form class="stack" id="customerForm"><label>客户名称<input name="name" required maxlength="70" value="${esc(c.name)}"></label><div class="pair"><label>市场<select name="market">${options(data.crm.markets, c.market)}</select></label><label>阶段<select name="stage">${options(data.crm.stages, c.stage)}</select></label></div><label>下次跟进<input type="date" name="due" value="${esc(c.due)}"></label><label>新增跟进记录<textarea name="note" rows="3" maxlength="800"></textarea></label><small>阶段仅用于管理进度。只有在报价上确认模拟成交才会记入销售额。</small><div role="alert"></div><button class="primary" type="submit">保存客户</button></form>`,
  );
  wire("customerForm", async (payload) => {
    const r = await api("/api/customers", { id, ...payload });
    await refresh();
    view("clients");
    await clientCard(r.id);
  });
}

function bargain(sheet = null, customer = null) {
  const sku = sheet?.product.sku || "DEMO-01",
    qty = sheet?.quantity || 500;
  const d = sheet ? sheet.deadline : 20;
  const margin = sheet?.margin_pct || 25;
  const example = sheet ? "" : "Your price is too high. Can you offer $22 per piece for 500 units?";
  $("page").innerHTML =
    `<div class="bargain"><section class="panel pad"><form id="bidForm" class="stack"><h2>采购条件</h2>
 <label>商品<select name="sku">${skus(sku)}</select></label><div class="pair"><label>采购量（张）<input required name="quantity" type="number" min="1" value="${qty}"></label><label>生产上限（天）<input name="deadline" type="number" min="1" value="${d ?? ""}" placeholder="不限"></label></div>
 <div class="pair"><label>客户单价（USD）<input name="offer" type="number" min=".01" step=".01" value="${sheet ? "" : 22}" placeholder="可从留言识别"></label><label>最低毛利率（%）<input name="margin_pct" type="number" required min="0" max="99.99" step=".01" value="${esc(margin)}"></label></div>
 <label>客户留言（可选）<textarea name="message" rows="3" placeholder="例如 Can you offer $22 per piece?">${example}</textarea></label>
 <small>留言和表单同时提供单价时须一致。仅支持美元，不含运税。</small>
 <label>供应商<select name="supplier"><option value="">按成本自动比价</option>${data.suppliers.map((o) => `<option value="${o.id}" ${o.id === sheet?.factory.id ? "selected" : ""}>${o.name} · ${o.days} 天</option>`).join("")}</select></label>
 <div class="row wrap locks"><label><input type="checkbox" name="fixed_qty" ${sheet?.constraints?.fixed_qty ? "checked" : ""}>数量固定</label><label><input type="checkbox" name="fixed_days" ${sheet?.constraints?.fixed_days ? "checked" : ""}>不能延期</label></div>
 <label>关联至客户<select name="client">${clients(customer)}</select></label>
 <button class="primary" type="submit">${icon("ai")} 分析还价</button>
 </form></section><section class="panel pad" id="strategy"><div class="empty">输入客户还价，查看毛利与还价策略。</div></section></div>`;
  const form = $("bidForm"),
    host = $("strategy");
  let revision = 0;
  let usingExample = !!example;
  function lockFields() {
    form.elements.quantity.readOnly = form.elements.fixed_qty.checked;
    form.elements.deadline.readOnly = form.elements.fixed_days.checked && !!form.elements.deadline.value;
  }
  lockFields();
  form.oninput = (e) => {
    if (e.target.type === "checkbox") lockFields();
    if (usingExample && ["offer", "quantity", "sku"].includes(e.target.name)) {
      form.elements.message.value = "";
      usingExample = false;
    }
    if (e.target.name === "message") usingExample = false;
    revision++;
    host.innerHTML = '<div class="empty">条件已更改，请重新分析。</div>';
  };
  wire("bidForm", async (payload) => {
    const n = ++revision;
    host.textContent = "正在核对工厂门槛和利润…";
    let r;
    try {
      r = await api("/api/negotiate", { ...payload, use_model: modelOn() });
    } catch (e) {
      host.textContent = e.message;
      return;
    }
    if (n !== revision) return;
    const titles = { base: "保持原条件", extend: "放宽生产期限", volume: "增加采购量" };
    const base = r.rows.find((o) => o.kind === "base");
    host.innerHTML = `<div class="row wrap"><h2>议价策略</h2>${engine(r)}</div>
  <div class="result">${base ? `按客户单价 ${money(base.offer)}，原条件下毛利率为 <b>${base.margin}%</b>，${base.meets ? "达到目标。" : "低于目标。建议至少报 " + money(base.minimum) + " / 张。"}` : "当前条件无可用工厂，请先和客户确认新的采购条件。"}</div>
  <div class="stack">${r.rows
    .map(
      (
        o,
      ) => `<section class="proposal ${o.kind === r.choice ? "fav" : ""}"><div class="row wrap"><h3>${titles[o.kind]}</h3>${badge(o.meets ? "可接受还价" : "建议反报", o.meets ? "" : "amber")}${o.kind === r.choice ? badge("优先方案") : ""}<strong class="push">${money(o.price)} / 张</strong></div>
  <div class="hint">${o.factory.name}　·　${o.qty} 张　·　生产 ${o.factory.days} 天　·　成本 ${money(o.factory.cost)} / 张</div>
  <div class="row wrap"><small>按客户价毛利率 ${o.margin}%</small><small>按建议价毛利 ${money(o.gross)}</small></div>
  <div class="row"><button class="plain accent" data-draft="${o.kind}">英文回复草稿</button><button class="push" data-save="${o.kind}">另存为报价</button></div></section>`,
    )
    .join("")}</div>
  <small>仅保存报价，不承诺交期。变更数量或生产时间前需买家确认。</small>`;
    for (const b of host.querySelectorAll("button")) {
      const o = r.rows.find((v) => v.kind === (b.dataset.save || b.dataset.draft));
      b.onclick = async () => {
        if (b.dataset.draft) {
          modal(
            "英文议价草稿",
            `<div class="stack"><div class="message" id="copytext">${esc(o.draft)}</div>${btn("复制英文", "copy")}</div>`,
          );
          return;
        }
        b.disabled = true;
        try {
          const saved = await api("/api/offer", {
            ...payload,
            kind: o.kind,
            factory: o.factory.id,
            expected_price: o.price,
            expected_qty: o.qty,
            expected_gross: o.gross,
          });
          await refresh();
          snapshot(data.quotes.find((q) => q.id === saved.id));
          b.textContent = "已保存";
        } catch (e) {
          b.disabled = false;
          notify(e.message);
        }
      };
    }
  });
  if (!sheet) form.requestSubmit();
}
function listing(id) {
  $("page").innerHTML =
    `<div class="bargain"><section class="panel pad"><form id="writing" class="stack"><h2>商品资料</h2><label>选择 SKU<select name="sku">${skus(id)}</select></label>
 <label>用途<select name="platform"><option value="B2B">B2B 批发</option><option value="Retail">零售展示</option></select></label>
 <label>希望突出什么？<textarea name="brief" placeholder="例如：优先突出颜色" rows="3"></textarea></label><button type="submit" class="primary">生成英文文案</button><small>模型可选择标题侧重点，文案只引用目录字段，不添加未经验证的产品性能。</small></form></section><section class="panel pad" id="writingResult"></section></div>`;
  const host = $("writingResult");
  let revision = 0;
  $("writing").oninput = () => {
    revision++;
    host.textContent = "资料已变更，请重新生成。";
  };
  wire("writing", async (payload) => {
    const n = ++revision;
    host.textContent = "生成中…";
    const r = await api("/api/listing", { ...payload, use_model: modelOn() });
    if (revision !== n) return;
    host.innerHTML = `<div class="row wrap"><h2>英文商品详情</h2>${engine(r)}</div>${goods(data.products.find((p) => p.sku === payload.sku))}
  <div class="stack"><div class="message" id="copytext">${esc(r.title)}\n\n${esc(r.description)}\n\n${esc(r.keywords.join(", "))}</div>${btn("复制英文", "copy")}</div>`;
  });
  $("writing").requestSubmit();
}
async function salesAction(action, val) {
  if (action === "pref") return managePreferences(Number(val));
  if (action === "task") {
    view("tasks", false);
    taskPage(undefined, "all", Number(val));
    return;
  }
  if (action === "ask" || action === "markets") {
    view("analysis", false);
    analyst(
      action === "ask" ? askSamples[Number(val)] : "市场销售额排行",
      action === "markets" ? val : "12",
    );
  }
  if (action === "client") await clientCard(val);
  if (action === "due") {
    view("clients");
    customers(true);
  }
  if (action === "edit") editClient(val);
  if (action === "start" || action === "bid") {
    const s = action === "bid" ? (val ? data.quotes.find((q) => q.id === Number(val)) : current) : null;
    if (action === "bid" && !s) throw Error("请先核对报价条件");
    const c = action === "start" ? Number(val) : owner(val);
    view("negotiate", false);
    bargain(s, c);
  }
  if (action === "link") {
    modal(
      "关联客户 · " + qid(val),
      `<form class="stack" id="assign"><label>客户<select required name="id">${clients()}</select></label><small>每张报价只能归属一位客户，请确认后保存。</small><div role="alert"></div><button class="primary" type="submit">确认关联</button></form>`,
    );
    wire("assign", async (input) => {
      await api("/api/link", { id: input.id, quote: val });
      await refresh();
      await clientCard(input.id);
    });
  }
  if (action === "win") {
    const id = owner(val);
    modal(
      "确认记录模拟成交",
      `<form class="stack" id="win"><p>将 ${esc(clientBy(id).name)} 的 ${qid(val)} 计入本地模拟经营数据。这不会创建真实订单或触发付款。</p><div role="alert"></div><button class="primary" type="submit">确认计入看板</button></form>`,
    );
    wire("win", async () => {
      await api("/api/win", { id, quote: val });
      await refresh();
      view("overview");
      notify("已记录模拟成交");
    });
  }
}
