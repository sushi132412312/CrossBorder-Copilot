"use strict";

function travelPanel(t) {
  const s = t.sheet,
    rows = s?.frontier || [],
    risks = t.risks || [];
  const tips = s?.suggestions || t.suggestions || [];
  const alert = risks.length
    ? `<div class="danger36" role="alert"><strong>需重新核价 · 已暂停成交</strong><p>${risks.map(esc).join("，")}</p>原报价保留，核对后请生成新版本。</div>`
    : "";
  const suggestions = tips.length
    ? `<div class="stack"><strong>可选数量 · 须先征得客户同意</strong>${tips.map((x) => `<div class="row wrap">${number(x.quantity)} 张 · ${money(x.unit)} / 张 · 总计 ${money(x.total)} ${t.id === t.flow.latest && !t.flow.won ? `<button class="push" data-qty36="${x.quantity}">按此数量重新测算</button>` : ""}</div>`).join("")}</div>`
    : "";
  if (!s?.routes || !rows.length || !s.shipping || s.shipping.mode === "FOB") return alert + suggestions;
  const price = rows.map((r) => Number(r.cost)),
    days = rows.map((r) => r.elapsed);
  const max = Math.max(...price),
    min = Math.min(...price);
  const first = Math.min(...days),
    last = Math.max(...days);
  const xy = rows.map((r, i) => [
    80 + (460 * (r.elapsed - first)) / (last - first || 1),
    118 - (93 * (price[i] - min)) / (max - min || 1),
  ]);
  const chart =
    rows.length > 1
      ? `<svg class="tradeChart" viewBox="0 0 600 160" role="img" aria-label="按总周期对比综合成本">
 ${[0, 0.5, 1].map((r) => `<path d="M75 ${25 + r * 93}H560" stroke="#d6e4de" stroke-dasharray="4 4"/><text x="68" y="${29 + r * 93}" text-anchor="end">${money(max - r * (max - min)).split(".")[0]}</text>`).join("")}
 <polyline fill="none" stroke="#469d88" stroke-width="2" points="${xy.map((v) => v.join(",")).join(" ")}"/>
 ${xy.map(([x, y], i) => `<circle cx="${x}" cy="${y}" r="6" fill="${rows[i].mode === "AIR" ? "#bd6b22" : "#007365"}" stroke="white" stroke-width="2"><title>${days[i]} 天 · ${money(price[i])}</title></circle>`).join("")}
 <text x="80" y="145" text-anchor="middle">${first} 天</text><text x="540" y="145" text-anchor="middle">${last} 天</text></svg>`
      : "";
  return (
    alert +
    suggestions +
    `<div class="travel36 stack">
 <div class="row wrap"><strong>综合成本与总周期</strong><span class="push">${badge("海运")} ${badge("空运", "amber")}</span></div>${chart}
 <div class="row wrap">${rows.map((r, i) => `<button data-route="${i}">${r.mode === "AIR" ? "空运" : "海运"} ${r.elapsed} 天</button>`).join("")}</div>
 <div id="routeInfo" aria-live="polite"></div>
 ${s.routes
   .filter((r) => !r.feasible)
   .map((r) => `<small>${r.mode === "AIR" ? "空运" : "海运"}未采用 · ${esc(r.reason)}</small>`)
   .join("")}
 <small>周期为生产加运输，到港口或机场为止，不含清关和末端配送。点击各方案查看明细。</small></div>`
  );
}

function wireTravel(t, execute) {
  const panel = $("decisionPanel");
  panel.querySelectorAll("[data-qty36]").forEach(
    (b) =>
      (b.onclick = () => {
        if (confirm("确认已获客户同意，改为 " + b.dataset.qty36 + " 张并生成新版本？"))
          execute("数量改为" + b.dataset.qty36 + "张");
      }),
  );
  const buttons = [...panel.querySelectorAll("[data-route]")];
  buttons.forEach(
    (b, i) =>
      (b.onclick = () => {
        const r = t.sheet.frontier[i];
        buttons.forEach((el) => el.classList.toggle("active36", el === b));
        $("routeInfo").textContent =
          r.names.join("、") +
          " · 生产 " +
          r.days +
          " 天 + 运输 " +
          (r.elapsed - r.days) +
          " 天 · 成本 " +
          money(r.cost) +
          " · 报价 " +
          money(r.total);
      }),
  );
  if (buttons.length) {
    const index = t.sheet.frontier.findIndex(
      (r) => r.mode === t.sheet.shipping.mode && Number(r.cost) === Number(t.sheet.total_cost),
    );
    buttons[Math.max(0, index)].click();
  }
}

const prefApi = (client, params = {}) => api("/api/preferences", { client, ...params });
async function managePreferences(client, after) {
  const { profile: p, revision } = await prefApi(client);
  const opts = (dict, picked) =>
    '<option value="">未设置</option>' +
    Object.entries(dict)
      .map(([k, v]) => `<option value="${esc(k)}" ${k === picked ? "selected" : ""}>${esc(v)}</option>`)
      .join("");
  modal(
    clientBy(client).name + " · 采购偏好",
    `<form id="prefForm" class="stack">
 <small>保存在本机，仅在主动选择后填入采购草稿。新要求优先，未明确的条件请向客户确认。</small>
 <label>常购商品<select name="sku">${opts(Object.fromEntries(data.products.map((x) => [x.sku, x.sku + " · " + x.label + " · " + x.dimensions])), p.sku)}</select></label>
 <div class="pair"><label>常购数量<input type="number" min="1" max="999999999" name="quantity" value="${esc(p.quantity)}"></label><label>常用单价上限 USD<input name="cap" type="number" min=".01" step=".01" value="${esc(p.cap)}"></label></div>
 <div class="pair"><label>目的地<select name="lane">${opts(Object.fromEntries(Object.entries(data.lanes).map(([k, v]) => [k, v.label])), p.lane)}</select></label><label>运输限制<select name="mode">${opts({ sea: "仅海运", air: "仅空运" }, p.mode)}</select></label></div>
 <label class="row"><input type="checkbox" name="verified" ${p.verified ? "checked" : ""}>仅使用已核实报价</label>
 <div role="alert"></div><div class="row wrap"><button type="submit" class="primary">保存偏好</button><button type="button" id="clearPrefs">清除偏好</button>${Object.keys(p).length ? '<button type="button" class="push" id="prefStart">预览采购草稿</button>' : ""}</div></form>`,
  );
  const done = async () => {
    await refresh();
    if (after) after();
    else await clientCard(client);
  };
  wire("prefForm", async (v) => {
    await prefApi(client, { ...v, verified: !!v.verified, action: "save", revision });
    await done();
  });
  if ($("prefStart"))
    $("prefStart").onclick = () => {
      view("tasks", false);
      taskPage("");
      preferencePicker($("requestText"), client);
    };
  $("clearPrefs").onclick = async () => {
    if (confirm("清除这位客户的采购偏好？已经保存的报价不受影响。"))
      try {
        await prefApi(client, { action: "delete", revision });
        await done();
      } catch (e) {
        notify(e.message);
      }
  };
}

function preferencePicker(msg, selected = null) {
  modal(
    "带入客户偏好",
    `<div class="stack"><select id="prefCustomer" aria-label="选择客户">${clients(selected)}</select><div class="stack" id="prefPreview"></div></div>`,
  );
  const field = $("prefCustomer"),
    out = $("prefPreview");
  field.onchange = async () => {
    const id = Number(field.value);
    out.replaceChildren();
    if (!id) return;
    const before = msg.value;
    try {
      const r = await prefApi(id, { message: before });
      if (Number(field.value) !== id || !out.isConnected) return;
      out.innerHTML = `<small>仅勾选本次需要的条件，带入草稿后请复核。此操作不会关联客户或执行采购。</small>
    ${r.clauses.map((c, i) => `<label class="row"><input type="checkbox" value="${i}" checked>${esc(c)}</label>`).join("")}
    ${r.skipped.length ? `<small>沿用当前需求，跳过 ${esc(r.skipped.join("、"))}</small>` : ""}
    <div class="row wrap">${r.clauses.length ? '<button class="primary" id="prefApply">确认带入草稿</button>' : ""}<button id="prefEdit">管理偏好</button></div>`;
      $("prefEdit").onclick = () =>
        managePreferences(id, () => preferencePicker(msg, id)).catch((e) => notify(e.message));
      if ($("prefApply"))
        $("prefApply").onclick = () => {
          const clauses = [...out.querySelectorAll("input:checked")].map((x) => r.clauses[Number(x.value)]);
          if (before !== msg.value || !clauses.length) {
            notify("请选择本次使用的偏好，或重新预览");
            return;
          }
          const sku = clauses.find((v) => v === r.profile.sku);
          const updated = [sku, before, ...clauses.filter((c) => c !== sku)].filter(Boolean).join("，");
          if (updated.length > 1500) {
            notify("合并后超过 1500 字，请精简需求");
            return;
          }
          msg.value = updated;
          msg.dispatchEvent(new Event("input"));
          $("dialog").close();
          msg.focus();
        };
    } catch (e) {
      out.textContent = e.message;
    }
  };
  if (selected) field.onchange();
}
function visualScores(report) {
  return `<h3>图像检索 · 30 款 × 4 种变化</h3><div class="scroll"><table><thead><tr><th>方法</th><th>样本</th><th>Top 1</th><th>Top 5</th><th>MRR@5</th><th>平均耗时</th></tr></thead><tbody>
 ${report.vision
   .filter((x) => x.label === "全部" || x.label === "白边")
   .map(
     (x) =>
       `<tr><td>${{ clip: "CLIP", opencv: "OpenCV", hybrid: report.clip ? "混合检索" : "边框预处理 + OpenCV" }[x.method]}</td><td>${x.label}</td><td>${x.first} / ${x.count}</td><td>${x.found} / ${x.count}</td><td>${x.mrr}</td><td>${x.ms} ms</td></tr>`,
   )
   .join(
     "",
   )}</tbody></table></div><small>合成目录的变体找回测试。未进入前五的样本倒数排名记为零。时延受模型缓存和硬件影响。</small>`;
}
