"use strict";
const strategies = { cost: "成本优先", fastest: "交期优先", balanced: "均衡优先" };
const taskFields = {
  quantity: "数量",
  sku: "商品",
  supplier: "指定工厂",
  excluded: "排除工厂",
  unit_cap: "单价上限",
  total_cap: "整单预算",
  mode: "运输",
};
function mountWorkflow(t, loadVersion, execute) {
  const host = $("taskOutput"),
    f = t.flow,
    s = t.sheet,
    hard = t.limits || s?.conditions?.limits || {};
  const current = f.latest === t.id && !f.won,
    options = s?.alternatives || t.alternatives || [];
  const cap = (k, label) => hard[k] && label + (hard[k + "_strict"] ? " < " : " ≤ ") + money(hard[k]);
  const tags = [
    cap("unit_cap", "每张"),
    cap("total_cap", "整单"),
    hard.supplier && "指定 " + hard.supplier,
    hard.exclude && "排除 " + hard.exclude.join("、"),
    hard.common && "同厂",
    hard.max_suppliers && "最多 " + hard.max_suppliers + " 家",
    hard.transport && (hard.transport === "sea" ? "仅海运" : "仅空运"),
  ].filter(Boolean);
  const planned = t.steps.find((x) => x.tool === "plan") || {};
  const prev = f.versions.find((x) => x.id === f.parent);
  const delta = prev?.total && s ? Number(s.total_price) - Number(prev.total) : null;
  let state =
    f.won === t.id
      ? "已成交"
      : f.active === t.id
        ? s.expiry < data.crm.today
          ? "已过期"
          : "当前确认版本"
        : t.confirmed
          ? "已被替代"
          : current
            ? s
              ? "草稿"
              : "待补充"
            : "历史草稿";
  const focus = options.find((x) => x.priority === s?.priority),
    cheap = options.find((x) => x.priority === "cost");
  const why =
    focus && cheap && focus.elapsed < cheap.elapsed
      ? `比成本优先方案多报 ${money(focus.total - cheap.total)}，总周期缩短 ${cheap.elapsed - focus.elapsed} 天。`
      : "";
  const changes =
    prev && s
      ? `<small>数量 ${prev.qty ? number(prev.qty) : "待定"} → ${number(s.quantity)} 张</small>`
      : "";
  host.insertAdjacentHTML(
    "afterbegin",
    `<section class="panel pad stack" id="decisionPanel">
 <div class="row wrap"><h2>${taskId(t.id)} · V${f.version}</h2>${badge(state, current ? "" : "grey")}${delta !== null ? `<small>较 V${f.version - 1}　${delta > 0 ? "+" : ""}${money(delta)}</small>` : ""}<button class="plain accent push" id="versions">版本记录 (${f.versions.length})</button></div>
 ${tags.length ? `<div class="row wrap">${tags.map((v) => badge(v)).join("")}</div>` : ""}
 ${t.change ? `<small>本轮修改　${esc(t.change)}</small>` : ""}${changes}
 ${planned.discarded?.length ? `<div class="hint">模型建议与原文核验不一致，已舍弃 ${esc(planned.discarded.map((k) => taskFields[k]).join("、"))} 建议。请在确认前核对原文。</div>` : ""}
 ${
   options.length
     ? `<div class="decisionCards">${options
         .map(
           (
             o,
           ) => `<div class="option35 ${o === focus ? "selected" : o.reason ? "blocked" : ""}"><div class="row wrap"><strong>${strategies[o.priority] || "方案"}</strong>${o === focus ? badge("已选") : ""}</div>
 <b>${money(o.total)}</b><span>${o.mode && o.mode !== "FOB" ? `${o.mode === "AIR" ? "空运" : "海运"} · 共 ${o.elapsed} 天` : o.days + " 天生产"}</span><small>${esc(o.names.join("、"))} · 最高 ${money(o.unit)} / 张</small>
 ${o.reason ? badge([+o.unit_gap && "单价超 " + money(o.unit_gap), +o.total_gap && "整单超 " + money(o.total_gap)].filter(Boolean).join(" · ") || o.reason, "amber") : ""}
 </div>`,
         )
         .join(
           "",
         )}</div><small>${why} 卡片显示销售总额，均衡方案按综合成本和周期等权比较。策略可能重合。</small>`
     : ""
 }
 ${travelPanel(t)}
 <details><summary>查看条件原文与模型核对结果</summary>
 ${(t.evidence || []).map((e) => `<p>${badge(e.fields.join(" · ") || "待核对", "grey")}　${esc(e.source)}</p>`).join("")}
 <small>${
   planned.verified
     ? "模型与规则一致的字段　" +
       esc(
         Object.entries(planned.verified)
           .map(([k, v]) => taskFields[k] + " · " + v)
           .join("，") || "无",
       )
     : "使用规则核验采购条件"
 }${planned.discarded?.length ? "。已丢弃不一致的建议　" + esc(planned.discarded.map((k) => taskFields[k]).join("、")) : ""}</small></details>
 ${current ? `<form id="deltaForm" class="row wrap"><input id="amendText" aria-label="本轮修改" placeholder="只写变化，如 DEMO-01 改为 800 张" maxlength="400" required><button class="primary">继续议价</button><button type="button" id="simulate">试算条件</button></form>` : ""}
 <div id="flowActions" class="row wrap"></div></section>`,
  );
  const confirmBtn = $("confirmTask");
  wireTravel(t, execute);
  if (confirmBtn && !current) confirmBtn.remove();
  if (current && t.review_required && confirmBtn) {
    confirmBtn.parentElement.parentElement.insertAdjacentHTML(
      "beforebegin",
      `<label class="row"><input type="checkbox" id="reviewLimit">已核对原文、数量、运输和预算限制</label>`,
    );
    confirmBtn.disabled = true;
    $("reviewLimit").onchange = (e) => (confirmBtn.disabled = !e.target.checked);
  }
  if (current) {
    $("deltaForm").onsubmit = (e) => {
      e.preventDefault();
      execute($("amendText").value);
    };
    $("simulate").onclick = () => simulateConditions(t, execute);
  }
  $("versions").onclick = () => {
    modal(
      "版本记录 · " + taskId(f.root),
      `<div class="stack">${[...f.versions]
        .reverse()
        .map(
          (
            v,
          ) => `<div class="taskLine"><div class="row wrap"><strong>V${v.version} · ${taskId(v.id)}</strong>${badge(v.id === f.won ? "已成交" : v.id === f.active ? "当前报价" : v.confirmed ? "已被替代" : v.total ? "草稿" : "待补充", "grey")}<button class="push" data-version="${v.id}">查看</button></div>
 <p>${esc(v.message)}</p><small>${v.created}　${v.qty ? number(v.qty) + " 张 · " + money(v.total) : ""}</small>${current && t.id !== v.id ? `<button class="plain accent" data-restore="${v.id}">恢复为新草稿</button>` : ""}</div>`,
        )
        .join("")}</div>`,
    );
    $("detail")
      .querySelectorAll("[data-restore]")
      .forEach(
        (b) =>
          (b.onclick = () => {
            if (window.confirm("将按该版本的要求重新核价，原记录不会变更。")) {
              $("dialog").close();
              execute("恢复报价", Number(b.dataset.restore));
            }
          }),
      );
    $("detail")
      .querySelectorAll("[data-version]")
      .forEach(
        (b) =>
          (b.onclick = () => {
            $("dialog").close();
            loadVersion(b.dataset.version);
          }),
      );
  };
  const actions = $("flowActions");
  if (f.client)
    actions.innerHTML = btn(
      "客户 · " + esc(clientBy(f.client)?.name || f.client),
      "sales-client",
      f.client,
    );
  if (f.active === t.id && !f.won && !t.risks?.length && s.expiry >= data.crm.today) {
    const link = !f.client;
    actions.insertAdjacentHTML(
      "beforeend",
      `<button id="flowAction" class="push">${link ? "关联客户" : "记录模拟成交"}</button>`,
    );
    $("flowAction").onclick = () => {
      modal(
        (link ? "关联客户" : "记录模拟成交") + " · " + taskId(t.id),
        `<form id="flowForm" class="stack">${link ? `<label>客户<select name="client" required>${clients()}</select></label><small>后续版本沿用该客户。</small>` : `<strong>${esc(clientBy(f.client).name)} · ${money(s.total_price)}</strong><p>${s.lines.length} 款 · ${number(s.quantity)} 张。确认后将计入经营看板，该系列将锁定，不会创建真实订单。</p>`}<div role="alert"></div><button class="primary" type="submit">${link ? "确认关联" : "确认模拟成交"}</button></form>`,
      );
      wire("flowForm", async (payload) => {
        await api("/api/tasks/" + (link ? "link" : "win"), {
          task: t.id,
          client: f.client || Number(payload.client),
        });
        await refresh();
        $("dialog").close();
        await loadVersion(t.id);
        notify(link ? "已关联客户" : "模拟成交已入账");
      });
    };
  }
  if (f.active && f.active !== t.id) {
    actions.insertAdjacentHTML("beforeend", `<button id="goCurrent">打开当前报价</button>`);
    $("goCurrent").onclick = () => loadVersion(f.active);
  }
  if (!current && f.latest !== t.id) {
    actions.insertAdjacentHTML("beforeend", `<button id="goLatest">查看最新版本</button>`);
    $("goLatest").onclick = () => loadVersion(f.latest);
  }
  if (!actions.children.length) actions.remove();
}
function simulateConditions(t, execute) {
  modal(
    "采购试算 · 不修改报价",
    `<form class="stack" id="simForm">
 <small>只填写要变更的条件，留空沿用当前值。试算使用规则，不写入历史。</small>
 <div class="pair"><label>最高单价 USD<input type="number" step=".01" min=".01" name="unit"></label><label>整单预算 USD<input type="number" step=".01" min=".01" name="total"></label></div>
 <div class="pair"><label>毛利率 %<input type="number" min="0" max="99.99" step=".01" name="margin"></label><label>生产上限（天）<input type="number" min="1" name="days"></label></div>
 <label>选择策略<select name="priority">${options(Object.values(strategies), strategies[t.request?.priority] || "成本优先")}</select></label>
 <button class="primary">重新测算</button><div aria-live="polite" id="simResult"></div></form>`,
  );
  const form = $("simForm"),
    out = $("simResult");
  let version = 0;
  form.oninput = () => {
    version++;
    out.replaceChildren();
  };
  form.onsubmit = async (e) => {
    e.preventDefault();
    const token = ++version;
    const v = Object.fromEntries(new FormData(form));
    const message = [
      v.unit && "最高单价 USD " + v.unit,
      v.total && "总预算 USD " + v.total,
      v.margin && "毛利率" + v.margin + "%",
      v.days && "生产" + v.days + "天",
      v.priority,
    ]
      .filter(Boolean)
      .join("，");
    try {
      const r = await api("/api/tasks/simulate", { parent: t.id, message });
      if (!out.isConnected || version !== token) return;
      out.innerHTML = `<div class="stack"><p>${esc(r.message)}</p>${r.alternatives.map((x) => `<div class="row wrap">${strategies[x.priority]} · ${x.mode && x.mode !== "FOB" ? `${x.mode === "AIR" ? "空运" : "海运"} 共 ${x.elapsed} 天` : `生产 ${x.days} 天`} <strong class="push">${money(x.total)}</strong></div>`).join("")}<button id="applySim" type="button">生成新版本</button></div>`;
      $("applySim").onclick = () => {
        $("dialog").close();
        execute(message);
      };
    } catch (err) {
      if (version === token) out.textContent = err.message;
    }
  };
}
function customerBatches(c) {
  const rows = data.crm.batches.filter((x) => x.client === c.id);
  return rows.length
    ? `<h3>采购报价</h3>${rows.map((x) => `<div class="row wrap">${btn(taskId(x.id) + " · V" + x.version, "sales-task", x.id)} ${money(x.total)} <small>至 ${x.expiry}</small>${badge(x.won ? "已成交" : x.expiry < data.crm.today ? "已过期" : "待跟进")}</div>`).join("")}`
    : "";
}
function mountBoard() {
  $("people").insertAdjacentHTML(
    "beforebegin",
    `<div class="pipeline" id="pipeline">${data.crm.stages
      .map((s) => {
        const group = data.crm.clients.filter((c) => c.stage === s);
        return `<button data-stage="${s}"><span>${s}</span><b>${group.length}</b><small>${group.filter(pending).length} 位待跟进</small></button>`;
      })
      .join("")}</div>`,
  );
  const stage = $("stage");
  $("pipeline").onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    stage.value = stage.value === b.dataset.stage ? "" : b.dataset.stage;
    stage.dispatchEvent(new Event("input"));
  };
  stage.addEventListener("input", () =>
    document
      .querySelectorAll("#pipeline button")
      .forEach((b) => b.classList.toggle("selected", stage.value === b.dataset.stage)),
  );
}
