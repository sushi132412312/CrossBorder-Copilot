"use strict";
const taskSamples = [
  ["最快到港", "DEMO-01 500 张，20 天内生产，毛利率 25%，发往洛杉矶，含运费，最快到港，总预算 USD 19000。"],
  ["预算内最快", "DEMO-01 500 张，20 天内生产，毛利率 25%，最高单价 USD 24，生产最快。"],
  [
    "多款合并报价",
    "DEMO-01 500 张，DEMO-02 300 张，20 天内生产，目标毛利率 25%，CIF Los Angeles，按最低成本报价。",
  ],
  ["按时到港", "DEMO-01 500 张，发往洛杉矶，含运费，22 天内到港，毛利率 25%。"],
  ["已核实报价", "DEMO-01 500 张，20 天内生产，毛利率 25%，仅用已核实的 PDF 报价。"],
  ["预算冲突", "DEMO-01 500 张，20 天内生产，CIF Los Angeles，最低毛利率 25%，最高单价 USD 25。"],
  ["同厂采购", "DEMO-01 500 张，DEMO-02 150 张，20 天内生产，两款必须同一家工厂生产，按最低成本报价。"],
];
const taskId = (id) => "VT-" + String(id).padStart(5, "0");
const batchDownload = (id) =>
  `<a class="button primary" href="/api/tasks/${id}.pdf" download>${icon("download")} 客户版 PDF</a>`;
const taskLabel = (t) => (t.confirmed ? "已确认" : t.status === "ready" ? "待确认" : "待补充");
const taskTag = (t) => badge(taskLabel(t), t.confirmed ? "" : t.status === "ready" ? "amber" : "grey");

function taskPage(message = taskSamples[0][1], source = "all", openId = null) {
  $("page").innerHTML = `<div class="taskGrid">
 <div class="stack taskLeft">
 <section class="panel pad stack">
 <div class="row wrap"><h2>采购需求</h2><span id="versionLabel"></span><button class="plain accent push" id="freshTask">＋ 新建独立任务</button></div>
 <div class="row wrap">${taskSamples.map(([label], i) => `<button data-sample="${i}">${label}</button>`).join("")}</div>
 <textarea id="requestText" aria-label="采购需求" rows="3" maxlength="1500">${esc(message)}</textarea>
 <div class="row wrap"><small>最多 8 款 · 默认毛利率 25% · 未限定运输方式时同时测算海运与空运</small><button id="usePrefs" class="plain accent push">带入客户偏好</button></div>
 <div class="row wrap"><select id="taskSource" aria-label="比价范围"><option value="all">演示工厂 + 已核实报价</option><option value="verified">仅已核实报价</option><option value="catalog">仅演示工厂</option></select>${btn("审核报价", "nav", "documents", "plain accent")}<button id="runTask" class="primary push">${icon("ai")} 执行采购任务</button></div>
 </section><div id="taskOutput"></div>
 </div>
 <div class="panel taskSteps"><div class="paneltop row"><h2>执行记录</h2><span id="runStatus" class="push"></span></div><div id="taskSteps" class="pad" aria-live="polite"></div></div>
 <section class="panel taskHistory"><div class="paneltop row"><h2>历史任务</h2><small>点击查看当时的执行记录</small></div><div id="historyTasks" class="scroll"></div></section>
 </div>`;
  const run = $("runTask"),
    msg = $("requestText"),
    choice = $("taskSource"),
    history = $("historyTasks");
  choice.value = source;
  $("usePrefs").onclick = () => preferencePicker(msg);
  let parent = null;
  function setParent(t) {
    parent = t?.flow?.latest === t?.id && t && !t.flow.won ? t.id : null;
    $("versionLabel").textContent = parent ? "编辑后保存为 V" + (t.flow.version + 1) : "独立需求";
    $("runTask").textContent = parent ? "保存新版本并测算" : "执行采购任务";
  }
  $("freshTask").onclick = () => {
    taskPage("");
    $("requestText").focus();
  };
  const reset = () => {
    $("taskOutput").innerHTML = "";
    $("taskSteps").innerHTML =
      '<div class="hint">执行后在这里查看每次工具调用、耗时、重试和备选方案。</div>';
    $("runStatus").innerHTML = badge("等待执行", "grey");
  };
  reset();
  msg.oninput = choice.onchange = reset;
  const sampleButtons = [...document.querySelectorAll("[data-sample]")];
  sampleButtons.forEach(
    (b) =>
      (b.onclick = () => {
        msg.value = taskSamples[b.dataset.sample][1];
        choice.value = b.dataset.sample === "4" ? "verified" : "all";
        setParent(null);
        reset();
      }),
  );
  const reload = () => taskArchive(history, true);
  reload();
  let serial = 0;
  const lock = (flag) => {
    for (const el of [run, msg, choice, $("usePrefs"), ...sampleButtons]) el.disabled = flag;
    history.inert = flag;
  };
  const display = (t) => {
    if (!run.isConnected) return;
    msg.value = t.message;
    choice.value = t.source;
    setParent(t);
    traceTask(t.steps, t);
    $("taskOutput").innerHTML = t.sheet
      ? taskSheet(t)
      : `<div class="panel pad stack"><h2>还需要确认</h2><div>${esc(t.question)}</div><div><button id="fixTask">补充采购条件</button></div></div>`;
    if ($("fixTask")) $("fixTask").onclick = () => msg.focus();
    mountWorkflow(t, loadVersion, (change, restore = null) => {
      const acknowledge = /取消|删除|解除/.test(change);
      if (acknowledge && !window.confirm("确认本轮移除指定的预算限制并重新测算？")) return;
      execute({ parent: t.id, amend: !restore, message: change, restore, acknowledge });
    });
    const confirm = $("confirmTask");
    if (confirm)
      confirm.onclick = async () => {
        confirm.disabled = true;
        try {
          const updated = await api("/api/tasks/confirm", {
            id: t.id,
            reviewed: $("reviewLimit")?.checked === true,
          });
          await refresh();
          if (run.isConnected && confirm.isConnected) {
            display(updated);
            reload();
          }
        } catch (err) {
          notify(err.message);
          confirm.disabled = false;
        }
      };
  };
  history.onclick = (e) => loadVersion(e.target.closest("[data-task]")?.dataset.task);
  async function loadVersion(id) {
    if (!id) return;
    const now = ++serial;
    try {
      const t = await api("/api/tasks/" + id);
      if (now === serial && run.isConnected) {
        display(t);
        window.scrollTo(0, 0);
      }
    } catch (err) {
      notify(err.message);
    }
  }
  if (openId) loadVersion(openId);
  run.onclick = () => execute({ parent });
  async function execute(extra) {
    ++serial;
    if (!extra.amend) reset();
    const previous = $("taskOutput");
    previous.inert = true;
    lock(true);
    try {
      const res = await fetch("/api/tasks", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          message: msg.value,
          source: choice.value,
          use_model: $("mode").value === "model",
          ...extra,
        }),
      });
      if (!res.ok) throw Error((await res.json()).error);
      const reader = res.body.pipeThrough(new TextDecoderStream()).getReader(),
        steps = [];
      let buffer = "",
        result;
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += value;
        const lines = buffer.split("\n");
        buffer = lines.pop();
        for (const line of lines) {
          const event = JSON.parse(line);
          if (event.error) throw Error(event.error);
          if (event.result) {
            result = event.result;
            continue;
          }
          steps[event.index] = event;
          if (run.isConnected) traceTask(steps);
        }
      }
      if (!result) throw Error("连接中断，请检查历史任务。");
      display(result);
      reload();
    } catch (err) {
      notify(err.message);
      if (run.isConnected && !extra.amend) reset();
    } finally {
      previous.inert = false;
      lock(false);
    }
  }
}

async function taskArchive(el, history = false) {
  try {
    const rows = (await api("/api/tasks")).filter((t) => history || t.confirmed);
    if (!el.isConnected) return;
    if (!rows.length) {
      el.innerHTML = history ? '<div class="pad hint">还没有任务。试试上方的多款合并报价。</div>' : "";
      return;
    }
    const table = `<table><thead><tr><th>任务编号</th><th>采购需求</th><th>时间</th><th>金额</th><th>状态</th></tr></thead><tbody>${rows.map((t) => `<tr><td>${history ? `<button class="plain accent" data-task="${t.id}">${taskId(t.id)}</button>` : taskId(t.id)}</td><td class="taskSummary">${esc(t.message)}</td><td>${esc(t.created)}</td><td>${t.total ? money(t.total) : "—"}</td><td>${history ? taskTag(t) : batchDownload(t.id)}</td></tr>`).join("")}</tbody></table>`;
    el.innerHTML = history
      ? table
      : `<section class="panel"><div class="paneltop"><h2>采购任务报价</h2></div><div class="scroll">${table}</div></section><h2 class="pad">单品报价</h2>`;
  } catch (err) {
    notify(err.message);
  }
}
function traceTask(steps, t) {
  $("runStatus").innerHTML = t ? taskTag(t) : badge("执行中");
  const plan = steps.find((s) => s.plan)?.plan;
  const total = t ? steps.length : plan ? Math.max(plan.length + 2, steps.length) : 0;
  const completed = steps.filter((s) => s.state !== "running").length;
  $("taskSteps").innerHTML =
    (total ? `<progress aria-label="任务进度" value="${completed}" max="${total}"></progress>` : "") +
    steps
      .map(
        (s) =>
          `<div class="stepRow ${s.state}"><span>${s.state === "blocked" ? "!" : s.state === "running" ? "…" : icon("check")}</span><div><strong>${esc(s.title)}</strong>${s.detail ? `<div class="hint">${esc(s.detail)}</div>` : ""}${s.tool === "plan" ? `<small>${s.model_choice ? "模型建议 · " + strategies[s.model_choice] : s.fallback ? "模型失败，规则接管" : "规则规划"}${s.retries ? " · 重试 1 次" : ""}</small>` : ""}</div><small>${s.ms != null ? s.ms + " ms" : "…"}</small></div>`,
      )
      .join("") +
    (t
      ? `<div class="row wrap taskTime">${badge(t.steps.length + " 步", "grey")}<small>${t.ms} ms　·　${t.tokens} Tokens</small></div>`
      : "");
  if (t)
    $("taskSteps").insertAdjacentHTML(
      "beforeend",
      `<details class="trace35"><summary>调用详情 · ${steps.filter((s) => s.retries).length} 步重试</summary>${steps.map((s) => `<p><b>${esc(s.tool)}</b>　${s.ms} ms · ${s.tokens || 0} Tokens · ${s.retries || 0} 次重试${s.fallback ? " · 规则接管" : ""}</p>`).join("")}</details>`,
    );
}

function taskSheet(t) {
  const s = t.sheet,
    h = s.shipping;
  return `<section class="panel"><div class="paneltop row wrap"><h2>${taskId(t.id)}　报价明细</h2>${badge("内部 · USD", "grey")}<small class="push">有效至 ${s.expiry}</small></div>
 <div class="pad stack">
 <div class="taskSum"><div><small>客户报价总额</small><b>${money(s.total_price)}</b></div><div><small>综合成本</small><strong>${money(s.total_cost)}</strong></div><div><small>预计毛利润</small><strong>${money(s.gross_profit)}</strong></div></div>
 <div class="row wrap">${badge(s.lines.length + " 款 · " + number(s.quantity) + " 张")}${badge("目标毛利率 " + s.margin + "%")}${badge(h ? h.title : "仅商品", "grey")}${s.conditions.deadline ? badge("生产 ≤ " + s.conditions.deadline + " 天", "grey") : ""}</div>
 ${s.lines
   .map(
     (
       l,
     ) => `<div class="taskLine"><div class="row wrap"><strong>${l.product.sku} · ${l.product.label}</strong><small>${l.product.dimensions}　× ${number(l.quantity)}</small><strong class="push">${money(l.total_price)}</strong></div>
 <div class="row wrap"><span class="accent">${esc(l.chosen.name)}</span><small>生产 ${l.chosen.days} 天 · 采购 ${money(l.chosen.cost)}/张</small><span class="push">报价 ${money(l.unit_price)}/张</span></div>
 ${l.chosen.source ? `<small>${esc(l.chosen.source)} · 已核实至 ${l.chosen.expiry}　${esc(l.chosen.warning)}</small>` : ""}
 <details><summary>查看 ${l.options.length} 家候选与筛选依据</summary><div class="scroll"><table><thead><tr><th>供应商</th><th>单价</th><th>起订量</th><th>生产</th><th>结果</th></tr></thead><tbody>${l.options.map((o) => `<tr><td>${esc(o.name)}</td><td>${money(o.cost)}</td><td>${o.moq}</td><td>${o.days} 天</td><td>${o.id === l.chosen.id ? badge("选中") : esc(o.reasons.join(" · ") || (s.conditions.arrival_days && o.days + (h?.days || 0) > s.conditions.arrival_days ? "超到港时限" : "备选"))}</td></tr>`).join("")}</tbody></table></div></details></div>`,
   )
   .join("")}
 ${h ? `<div class="hint">整票费用已计入报价　包装 ${money(h.packing)} · 起运 ${money(h.origin)} · 运费 ${money(h.freight)} · 保险 ${money(h.insurance)}${h.days ? " · 运输 " + h.days + " 天" : ""}</div>` : ""}
 ${s.conditions.offer ? `<div class="hint">客户目标 ${money(s.conditions.offer)} / 张 · 已按目标毛利底价和客户价中较高者报价。</div>` : ""}
 ${s.draft ? `<details><summary>英文报价草稿</summary><div class="message">${esc(s.draft)}</div></details>` : ""}
 <div class="row wrap"><small>模拟报价，不会发送给客户。</small><div class="push">${t.confirmed ? batchDownload(t.id) : '<button id="confirmTask" class="primary">确认报价并生成 PDF</button>'}</div></div>
 </div></section>`;
}

const offerState = { approved: "已核实", pending: "待核实", disabled: "已停用", expired: "已过期" };
async function reviewDesk() {
  const el = $("reviewDesk");
  try {
    const { rows, events } = await api("/api/offers");
    if (!el.isConnected || !rows.length) return;
    el.innerHTML = `<div class="paneltop row wrap"><h2>报价审核与历史价格</h2>${badge(rows.filter((r) => r.status === "approved").length + " 条有效")}<div class="push">${btn("前往采购任务 " + icon("go"), "nav", "tasks", "plain accent")}</div></div>
 <div class="pad stack"><small>导入只保存记录。核实供应商、规格、单价、起订量、生产天数及有效期后才可用于采购任务。同一供应商和 SKU 的新审核将替代旧报价。</small><input id="offerFilter" placeholder="筛选供应商或 SKU" aria-label="筛选历史价格"><div id="offerList" class="scroll"></div></div>`;
    const filter = $("offerFilter"),
      list = $("offerList");
    filter.oninput = () => {
      list.innerHTML = `<table><thead><tr><th>供应商 / SKU</th><th>导入时间</th><th>单价</th><th>有效至</th><th>状态</th><th>操作</th></tr></thead><tbody>${rows
        .filter((r) => (r.supplier + " " + r.sku).toLowerCase().includes(filter.value.trim().toLowerCase()))
        .map(
          (r) =>
            `<tr><td>${esc(r.supplier)} · ${r.sku}</td><td>${r.created}</td><td>${money(r.unit_cost)} <small class="docWarning">${esc(r.warning)}</small></td><td>${r.expiry || "—"}</td><td>${badge(offerState[r.status], r.status === "approved" ? "" : "amber")}</td><td><button data-review="${r.id}">审核记录</button></td></tr>`,
        )
        .join("")}</tbody></table>`;
    };
    filter.oninput();
    list.onclick = (e) => {
      const r = rows.find((x) => x.id === Number(e.target.dataset.review));
      if (!r) return;
      modal(
        r.supplier + " · " + r.sku,
        `<div class="stack"><strong>${money(r.unit_cost)} / 张 · MOQ ${r.moq} · ${r.days} 天</strong><div class="docWarning">${esc(r.warning)}</div>
 <details><summary>${esc(r.source)} · ${esc(r.location)}</summary><div class="message">${esc(r.excerpt)}</div></details>
 ${events
   .filter((v) => v.evidence === r.id)
   .map((v) => `<small>${v.created} · ${offerState[v.status]} ${v.expiry || ""} · ${esc(v.note)}</small>`)
   .join("")}
 <label>供应商确认的有效期<input type="date" id="validUntil" value="${r.expiry || ""}"></label>
 <label>审核依据或停用原因<input id="verifyNote" maxlength="200" placeholder="填写核实记录，仅用演示数据"></label>
 <div class="row"><button id="approve" class="primary">核实并启用</button><button id="disableOffer">停用报价</button></div><div id="reviewError" class="docError"></div></div>`,
      );
      const save = async (status) => {
        try {
          await api("/api/offers/review", {
            id: r.id,
            revision: r.revision,
            status,
            expiry: $("validUntil").value,
            note: $("verifyNote").value,
          });
          $("dialog").close();
          await refresh();
          if (el.isConnected) reviewDesk();
          notify("审核记录已更新");
        } catch (err) {
          if ($("reviewError")) $("reviewError").textContent = err.message;
        }
      };
      $("approve").onclick = () => save("approved");
      $("disableOffer").onclick = () => save("disabled");
    };
  } catch (err) {
    notify(err.message);
  }
}

async function benchmarkPage() {
  $("page").innerHTML = '<div class="stack" id="bench">正在读取评测…</div>';
  const el = $("bench");
  try {
    const [report, runs, old] = await Promise.all([
      api("/api/benchmark"),
      api("/api/tasks"),
      api("/api/benchmark/v35"),
    ]);
    const bar = (title, rows) => {
      const pass = rows.filter((r) => r.passed).length;
      return `<div class="evalBar"><span>${esc(title)}</span><progress value="${pass}" max="${rows.length}"></progress><strong>${pass} / ${rows.length}</strong></div>`;
    };
    const groups = [...new Set(report.cases.map((r) => r.group))];
    const m = report.metrics;
    el.innerHTML = `<section class="panel pad stack"><div class="row wrap"><h2>V3.6 固定评测集</h2>${badge(report.mode)}<small class="push">随版本发布的测试结果</small></div>
 <div class="taskSum"><div><small>通过案例</small><b>${report.passed} / ${report.count}</b></div><div><small>平均耗时 / P95</small><strong>${report.mean} / ${report.p95} ms</strong></div><div><small>模型 Token / 回退</small><strong>${number(report.tokens)} / ${report.fallbacks} 次</strong></div></div>
 <small>模板化中英文场景，部分题型重复不同参数。询盘、目录和供应商校验使用规则，手册检索可使用向量，采购任务可由模型建议排序。耗时包含本地数据操作，不含模型启动。</small>
 ${visualScores(report)}<h3>同题回归与新增覆盖</h3>
 ${bar("V3.5 原题", old.cases)}${bar("V3.6 相同题目", report.cases.slice(0, old.count))}${bar("V3.6 新增", report.cases.slice(old.count))}
 <div class="taskSum"><div><small>条件遗漏 · 独立字段核对</small><strong>${m.missing} / ${m.checked}</strong></div><div><small>应拦截却放行</small><strong>${m.required - m.blocked} / ${m.required}</strong></div><div><small>预算内最快方案命中</small><strong>${m.best} / ${m.ranked}</strong></div></div>
 <small>同一组 ${m.ranked} 道限价题中，只比较最高速度和最低成本的基线命中 ${m.pair} 道。该基线按固定演示价格重建。</small>
 <small>新增题单独统计。留出题为手写样例，图片题使用模拟纹样的缩放、加白边、裁切和旋转变体，OCR 使用演示报价。结果仅描述本次运行。</small>
 ${groups
   .map((g) => {
     const rs = report.cases.filter((r) => r.group === g);
     return `<details class="benchGroup"><summary>${esc(g)}　${rs.filter((r) => r.passed).length} / ${rs.length}</summary>${rs.map((r) => `<div class="taskLine">${badge(r.passed ? "通过" : "失败", r.passed ? "" : "amber")} ${esc(r.text)}<br><small>期望 ${esc(r.expected)} · 实际 ${esc(r.actual)} · ${r.ms} ms · ${r.tokens} Tokens</small></div>`).join("")}</details>`;
   })
   .join("")}</section>
 <section class="panel pad stack"><h2>本机采购任务</h2><div>共 ${runs.length} 次 · 待补充 ${runs.filter((t) => t.status === "clarify").length} 次 · 已确认 ${runs.filter((t) => t.confirmed).length} 次 · ${number(runs.reduce((a, r) => a + r.tokens, 0))} Tokens</div><div>${btn("查看任务", "nav", "tasks")}</div></section>`;
  } catch (e) {
    el.textContent = e.message;
  }
}
