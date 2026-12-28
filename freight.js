"use strict";
function openFreight(source) {
  if (source === "chat") {
    const last = turns
      .map((t) => t.reply)
      .reverse()
      .find((r) => r.action !== "knowledge");
    view("freight", false);
    freight(last.shipping_inputs);
    return;
  }
  const sheet = source ? data.quotes.find((q) => q.id === Number(source)) : current;
  if (!sheet) throw Error("请先核对报价条件");
  view("freight", false);
  freight({
    sku: sheet.product.sku,
    quantity: sheet.quantity,
    deadline: sheet.deadline ?? "",
    margin_pct: sheet.margin_pct,
    factory: sheet.factory.id,
    offer: "",
    ...sheet.constraints,
    ...sheet.shipping_inputs,
  });
}
function shippingDetails(sheet) {
  const s = sheet.shipping;
  return `<div class="result"><strong>${esc(s.title)}</strong> · 模拟费用<br>采购 ${money(s.goods)}　包装 ${money(s.packing)}　起运 ${money(s.origin)}<br>运费 ${money(s.freight)}　保险 ${money(s.insurance)}　总成本 ${money(s.total)}<br>生产 ${s.factory.days} 天 · ${s.mode === "FOB" ? "买方安排运输" : "预计至港口或机场共 " + s.elapsed + " 天"}<br>1 USD ≈ ${s.fx} ${s.currency} · 折合成本 ${number(s.converted)} ${s.currency}</div>`;
}
function freight(initial = {}) {
  const v = {
    sku: "DEMO-01",
    quantity: 500,
    deadline: 20,
    margin_pct: 25,
    offer: 25,
    lane: "LAX",
    currency: "CNY",
    packing: "0.50",
    origin: "100",
    insurance: "50",
    ...initial,
  };
  if (initial.sku) {
    v.deadline = initial.deadline ?? "";
    v.offer = initial.offer ?? "";
  }
  const lane = data.lanes[v.lane];
  const input = (name, title, val, optional = false, step = "0.01", min = "0") =>
    `<label>${title}<input type="number" name="${name}" value="${esc(val)}" min="${min}" step="${step}" ${optional ? 'placeholder="可留空"' : "required"}></label>`;
  const select = (name, title, entries) =>
    `<label>${title}<select name="${name}">${Object.entries(entries)
      .map(([id, l]) => `<option value="${id}" ${v[name] === id ? "selected" : ""}>${esc(l)}</option>`)
      .join("")}</select></label>`;
  $("page").innerHTML = `<div class="bargain shipping">
 <section class="panel pad"><form id="freightForm" class="stack">
 <div class="row"><h2>${icon("freight")} 运输条件</h2>${badge("演示数据", "amber")}</div>
 <label>商品<select name="sku">${skus(v.sku)}</select></label>
 <div class="pair">${input("quantity", "数量（张）", v.quantity, false, 1, 1)}${input("deadline", "生产上限（天）", v.deadline, true, 1, 1)}</div>
 ${select("factory", "供应商", { "": v.priority === "fastest" ? "优先最快生产" : "按可行方案取最低成本", ...Object.fromEntries(data.suppliers.map((o) => [o.id, o.name + " · " + o.days + " 天"])) })}
 <div class="pair">${select("lane", "目的地", Object.fromEntries(Object.entries(data.lanes).map(([id, o]) => [id, o.label])))}${input("arrival_days", "至港口 / 机场（天）", v.arrival_days, true, 1, 1)}</div>
 <div class="pair">${select("required_mode", "指定方案", { "": "全部比较", INCLUDED: "包含运费", FOB: "FOB 上海", CIF: "CIF 到港", AIR: "空运到机场" })}${input("transit_days", "运输上限（天）", v.transit_days, true, 1, 1)}</div>
 <div class="pair">${input("offer", "客户价（USD/张）", v.offer, true, "0.01", "0.01")}${input("margin_pct", "目标毛利率（%）", v.margin_pct)}</div>
 <div class="pair">${select("currency", "换算币种", { CNY: "CNY 人民币", EUR: "EUR 欧元", GBP: "GBP 英镑" })}${input("fx", "1 USD 兑换", v.fx ?? data.fx[v.currency], false, "0.0001", "0.0001")}</div>
 <details><summary>运价、包装与保险 · 可调整</summary><div class="stack">
 <div class="pair">${input("packing", "包装 USD/张", v.packing)}${input("origin", "起运杂费 USD/单", v.origin)}</div>
 <div class="pair">${input("sea", "海运 USD/张", v.sea ?? lane.sea, false, "0.01", "0.01")}${input("sea_days", "海运天数", v.sea_days ?? lane.sea_days, false, 1, 1)}</div>
 <div class="pair">${input("air", "空运 USD/张", v.air ?? lane.air, false, "0.01", "0.01")}${input("air_days", "空运天数", v.air_days ?? lane.air_days, false, 1, 1)}</div>
 ${input("insurance", "CIF 保险 USD/单", v.insurance, false, "0.01", "0.01")}
 <small>切换目的地会重置运费与运输天数。所有费率仅供演示。</small></div></details>
 <button class="primary" type="submit">测算综合成本</button>
 </form></section>
 <section class="panel pad stack" id="freightResult" aria-live="polite"></section></div>`;
  const form = $("freightForm"),
    host = $("freightResult"),
    fields = form.elements;
  let generation = 0;
  if (v.fixed_qty) fields.quantity.readOnly = true;
  if (v.fixed_days && v.deadline) fields.deadline.readOnly = true;
  form.oninput = (e) => {
    generation++;
    host.textContent = "条件已更改，请重新测算。";
    if (e.target.name === "lane")
      for (const k of ["sea", "sea_days", "air", "air_days"])
        fields[k].value = data.lanes[e.target.value][k];
    if (e.target.name === "currency") fields.fx.value = data.fx[e.target.value];
  };
  form.addEventListener("invalid", () => (form.querySelector("details").open = true), true);
  wire("freightForm", async (args) => {
    if (v.priority) args.priority = v.priority;
    if (v.fixed_qty) args.fixed_qty = true;
    if (v.fixed_days) args.fixed_days = true;
    const id = ++generation;
    host.textContent = "测算中…";
    let res;
    try {
      res = await api("/api/freight", args);
    } catch (e) {
      if (id === generation) host.textContent = e.message;
      return;
    }
    if (id !== generation) return;
    const currency = (x) =>
      Number(x).toLocaleString("zh-CN", { style: "currency", currency: args.currency });
    const preferred = res.rows.find((r) => r.mode === args.required_mode) || res.rows[1];
    const chosen = preferred.reasons.length
      ? res.rows.find((r) => !r.reasons.length) || preferred
      : preferred;
    const line = (name, key) =>
      `<tr><td>${name}</td>${res.rows.map((r) => `<td>${money(r[key])}</td>`).join("")}</tr>`;
    host.innerHTML = `<div class="row wrap"><h2>上海 → ${data.lanes[args.lane].label}</h2>${badge(args.quantity + " 张", "grey")}<small class="push">USD · ${args.offer ? "按客户价评估" : "按目标底价评估"}</small></div>
 <div class="shiphero"><div>${chosen.title} · ${chosen.reasons.length ? "待确认" : "综合成本"}<strong>${money(chosen.total)}</strong><small>${currency(chosen.converted)} · 模拟汇率</small></div><div>毛利润<strong>${money(chosen.profit)}</strong><small>${chosen.margin}% 毛利率</small></div></div>
 ${chosen.reasons.length ? `<div class="hint">${chosen.reasons.join(" · ")}，暂不能保存。</div>` : ""}<div class="scroll"><table class="shiptable"><thead><tr><th>成本明细</th><th>FOB 上海</th><th>CIF 到港</th><th>空运到机场</th></tr></thead><tbody>
 <tr><td>供应商</td>${res.rows.map((r) => `<td>${r.factory.name}</td>`).join("")}</tr>
 ${line("商品采购", "goods")}${line("包装", "packing")}${line("起运杂费", "origin")}${line("国际运费", "freight")}${line("保险", "insurance")}${line("综合成本", "total")}${line("每张成本", "unit_cost")}${line("销售额", "revenue")}${line("毛利润", "profit")}
 <tr><td>毛利率</td>${res.rows.map((r) => `<td>${badge(r.margin + "%", r.meets ? "" : "amber")}</td>`).join("")}</tr>
 ${line("最低单价", "minimum")}
 <tr><td>生产 + 运输</td>${res.rows.map((r) => `<td>${r.factory.days} + ${r.mode === "FOB" ? "买方安排" : r.days + " 天"}</td>`).join("")}</tr>
 <tr><td>折合成本</td>${res.rows.map((r) => `<td>${currency(r.converted)}</td>`).join("")}</tr>
 </tbody></table></div>
 <small>FOB 由买方安排国际运输。CIF 含海运与保险。空运仅至机场，不含保险。报价均以美元结算，时效待确认。</small>
 ${res.rows.map((r) => `<div class="row wrap shipment"><div><b>${r.title}</b><br><small>${r.reasons.join(" · ") || (r.mode === "FOB" ? "仅计生产 " + r.factory.days + " 天" : "预计共 " + r.elapsed + " 天") + " · " + (r.meets ? "达到目标" : "低于目标，建议反报")}</small></div>${r.reasons.length ? badge("待确认", "amber") : `<button type="button" class="push ${r === chosen ? "primary" : ""}" data-ship="${r.mode}">保存报价 · ${money(r.price)} / 张</button>`}</div>`).join("")}
 <small>保存时按客户价和目标底价中的较高者报价。计入模拟成交时使用综合成本。</small>`;
    for (const b of host.querySelectorAll("[data-ship]")) {
      b.onclick = async () => {
        b.disabled = true;
        try {
          const q = await api("/api/freight/quotes", {
            ...args,
            mode: b.dataset.ship,
            expected: res.expected,
          });
          await refresh();
          b.textContent = "已保存";
          if ($("freightResult") === host) snapshot(data.quotes.find((s) => s.id === q.id));
        } catch (e) {
          b.disabled = false;
          notify(e.message);
        }
      };
    }
  });
  form.requestSubmit();
}
