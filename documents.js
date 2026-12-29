"use strict";
const documentModes = {
  offers: [
    "供应商报价",
    "PDF / 图片",
    "每页一家供应商，标明 Supplier、SKU、Unit price、MOQ、Lead time。单价与目录成本相差 30% 及以上时提示复核。",
  ],
  products: [
    "商品导入",
    "Excel",
    "下载模板并替换示例行。每个 SKU 只能新增一次，已有商品请到商品目录编辑。",
  ],
  notes: [
    "知识资料",
    "PDF / 图片",
    "按页提取文本，勾选需要检索的段落。仅导入可信内容，避免个人信息和机密资料。",
  ],
  mail: ["询盘邮件", "文本 / 截图", "粘贴一封询盘的正文，识别一款商品的规格、采购数量和待回复的问题。"],
};
const exampleMail =
  "Hi, we need 80 beige polyester rugs, 160 × 230 cm. Could you confirm the MOQ, unit price in USD and lead time?\n\nAlex · buyer@example.com";

function documentCenter(kind = "offers", focusSku = "") {
  const [title, type, help] = documentModes[kind];
  const file = kind === "products" ? "catalog-template.xlsx" : "supplier-example.pdf";
  $("page").innerHTML = `<div id="center" class="stack">
 <section class="panel">
 <div class="docTabs">${Object.entries(documentModes)
   .map(
     ([k, [label, format]]) =>
       `<button data-kind="${k}" aria-pressed="${kind === k}">${icon({ mail: "mail", products: "box", notes: "book", offers: "factory" }[k])} ${label}<small>${format}</small></button>`,
   )
   .join("")}</div>
 <div class="pad stack">
 ${
   kind === "mail"
     ? `<textarea id="mailText" rows="5" aria-label="询盘邮件正文" maxlength="4000" placeholder="Hi, could you quote…"></textarea>
 <div class="row wrap"><button id="extract" class="primary">提取询盘</button><button id="sample">填入示例</button></div>`
     : `<div class="docDrop row wrap" id="drop">
 <div class="docSeal">${icon("folder")}</div>
 <div><h2>选择或拖入${title}文件</h2><small>单次 1 个 · 最多 3 MB · ${type.startsWith("PDF") ? "PDF 最多 30 页（含最多 5 页扫描件）或 JPG / PNG / WebP · 本地 OCR" : "XLSX，最多 500 款，数值不含公式"}</small></div>
 <input type="file" hidden id="upload" accept="${kind === "products" ? ".xlsx" : ".pdf,.png,.jpg,.jpeg,.webp"}">
 <button class="primary push" id="choose">选择文件</button>
 <button id="sample">预览示例</button>
 <a href="/${file}" download class="accent">${icon("download")} ${kind === "products" ? "下载模板" : "样例 PDF"}</a></div>`
 }
 <div class="hint">${help}</div><div id="review" aria-live="polite"></div>
 </div></section>
 <div id="compareDocs"></div>
 <section class="panel"><div class="paneltop row wrap"><h2>导入记录</h2><small>最近 30 批</small><div class="push">${btn("前往知识库 " + icon("go"), "nav", "kb", "plain accent")}</div></div>
 <div id="batches" class="scroll"></div></section></div>`;
  if (kind === "offers")
    $("compareDocs").insertAdjacentHTML("beforebegin", '<section class="panel" id="reviewDesk"></section>');
  if (kind === "offers") reviewDesk();
  const root = $("center"),
    out = $("review");
  root.querySelectorAll("[data-kind]").forEach((b) => (b.onclick = () => documentCenter(b.dataset.kind)));
  const fail = (e) => {
    out.textContent = e.message;
    out.className = "docError";
  };
  if (kind === "mail") {
    setupMail(out, fail);
    setupScreenshot(fail);
  } else {
    const input = $("upload"),
      drop = $("drop"),
      sample = $("sample"),
      choose = $("choose");
    let processing = false;
    async function preview(f) {
      if (processing) return;
      processing = sample.disabled = choose.disabled = true;
      out.className = "";
      out.textContent = "正在读取文件…";
      try {
        const blob = f || (await (await fetch("/" + file)).blob());
        if (blob.size > 3145728) throw Error("文件超过 3 MB，请先拆分。");
        const content = await new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onload = () => resolve(reader.result.split(",")[1]);
          reader.onerror = () => reject(Error("无法读取文件。"));
          reader.readAsDataURL(blob);
        });
        const payload = { kind, content, name: f ? f.name : file };
        const result = await api("/api/documents/preview", payload);
        if (root.isConnected) showReview(out, payload, result);
      } catch (e) {
        fail(e);
      } finally {
        processing = sample.disabled = choose.disabled = false;
        input.value = "";
      }
    }
    choose.onclick = () => input.click();
    input.onchange = () => input.files.length && preview(input.files[0]);
    sample.onclick = () => preview(null);
    drop.ondragover = (e) => {
      e.preventDefault();
      drop.classList.add("over");
    };
    drop.ondragleave = () => drop.classList.remove("over");
    drop.ondrop = (e) => {
      e.preventDefault();
      drop.classList.remove("over");
      if (e.dataTransfer.files.length === 1) preview(e.dataTransfer.files[0]);
      else notify("每次请拖入一个文件");
    };
  }
  api("/api/documents")
    .then(({ batches, skus }) => {
      if (!root.isConnected) return;
      $("batches").innerHTML = batches.length
        ? `<table><thead><tr><th>来源文件</th><th>文档类型</th><th>导入条数</th><th>本地时间</th></tr></thead><tbody>${batches.map((r) => `<tr><td>${esc(r.filename)}</td><td>${documentModes[r.kind][0]}</td><td>${r.count}</td><td>${esc(r.created)}</td></tr>`).join("")}</tbody></table>`
        : '<p class="pad hint">还没有导入记录。预览文件不会修改工作空间。</p>';
      if (kind === "offers") setupComparison(skus, focusSku);
    })
    .catch((e) => notify(e.message));
}

function showReview(out, payload, { rows, expected }) {
  const errors = rows.filter((r) => r.errors.length).length;
  out.innerHTML = `<div class="stack">
 <div class="row wrap"><strong>${esc(payload.name)}</strong>${badge(rows.length + " 条")}${errors ? badge(errors + " 条不可导入", "amber") : ""}<small>逐条核对原文和金额，异常价格默认不勾选</small></div>
 <div class="scroll docReview"><table><thead><tr><th>导入</th><th>来源</th><th>识别结果</th><th>校验</th></tr></thead><tbody>${rows
   .map((r, i) => {
     const details =
       r.text ||
       [
         r.supplier,
         r.sku,
         r.size && `${r.color} ${r.material} · ${r.size.width_cm} × ${r.size.length_cm} cm`,
         r.unit_cost && money(r.unit_cost) + "/张",
         r.moq && "MOQ " + r.moq,
         r.days && r.days + " 天",
       ]
         .filter(Boolean)
         .join("　");
     return `<tr><td><input type="checkbox" aria-label="导入第 ${i + 1} 条" value="${i}" ${r.errors.length ? "disabled" : r.warning ? "" : "checked"}></td><td>${esc(r.location)}</td><td>${esc(details)}${r.excerpt ? `<details><summary>核对原文</summary><div class="message">${esc(r.excerpt)}</div></details>` : ""}</td><td>${r.errors.length ? `<span class="docError">${esc(r.errors.join(" · "))}</span>` : r.warning ? `<span class="docWarning">${esc(r.warning)}</span>` : badge("可导入")}</td></tr>`;
   })
   .join("")}</tbody></table></div>
 <div class="row wrap"><button id="commit" class="primary"></button><button id="cancelReview">取消</button><small>仅保留选中记录、提取的文本和来源。导入后可在知识库检索。</small></div>
 </div>`;
  const commit = $("commit");
  const selected = () => Array.from(out.querySelectorAll("input:checked"), (b) => b.value);
  out.onchange = () => {
    commit.textContent = `确认导入 ${selected().length} 条`;
    commit.disabled = !selected().length;
  };
  out.onchange();
  $("cancelReview").onclick = () => out.replaceChildren();
  commit.onclick = async () => {
    const ids = selected();
    $("center")
      .querySelectorAll("button,input")
      .forEach((b) => (b.disabled = true));
    $("drop").ondrop = (e) => e.preventDefault();
    try {
      const saved = await api("/api/documents/commit", { ...payload, expected, selected: ids.join(",") });
      out.replaceChildren();
      await refresh();
      if (out.isConnected) documentCenter(payload.kind, rows[ids[0]].sku);
      notify(`已导入 ${saved.count} 条，知识库已更新`);
    } catch (e) {
      if (out.isConnected) documentCenter(payload.kind);
      notify(e.message);
    }
  };
}

function setupMail(out, fail) {
  const text = $("mailText");
  let version = 0;
  text.oninput = () => {
    version++;
    out.replaceChildren();
  };
  $("sample").onclick = () => {
    text.value = exampleMail;
    text.oninput();
  };
  $("extract").onclick = async () => {
    const run = ++version;
    out.className = "";
    try {
      const {
        fields: f,
        missing,
        requested,
        email,
        restricted,
      } = await api("/api/documents/inquiry", { text: text.value });
      if (run !== version || !out.isConnected) return;
      const item = [
        f.sku,
        f.quantity,
        f.color,
        f.material_pct && f.material ? f.material_pct + "% " + f.material : f.material,
        "rugs",
        f.size && `${f.size.width_cm} × ${f.size.length_cm} cm`,
        f.required_mode === "INCLUDED" ? "含运费" : f.required_mode === "AIR" ? "空运" : f.required_mode,
        f.destination,
        f.deposit_pct && f.deposit_pct + "% 定金",
        f.deadline && f.deadline + " 天内生产",
        f.arrival_days && f.arrival_days + (f.arrival_scope === "port" ? " 天内到港" : " 天内到货"),
        f.transit_days && f.transit_days + " 天运输",
        f.offer && "每张 USD " + f.offer,
        f.margin_pct && f.margin_pct + "% 毛利率",
      ]
        .filter(Boolean)
        .join(" ");
      out.innerHTML = `<div class="stack"><div class="row wrap">${badge("提取结果")} <strong>${esc(item)}</strong>${esc(email)}</div>
 <div>客户询问　${esc(requested.join("、") || "未明确")}　${missing.length ? badge("待补充 " + missing.join("、"), "amber") : badge("规格与数量齐全")}</div>
 <div class="row wrap"><button id="toChat" class="primary">带入询盘工作台</button><button id="toTask">带入采购任务</button><small>带入已识别的条件，不含邮箱，执行前可修改。</small></div></div>`;
      if (restricted) {
        $("toChat").disabled = true;
        out.querySelector("small").textContent =
          "含采购限制，带入去除邮箱的原文。请核对全部条件及其他个人信息。";
      }
      if (f.unsupported_terms || f.clarification || (f.shipping && !f.lane)) {
        $("toChat").disabled = $("toTask").disabled = true;
        return;
      }
      $("toTask").onclick = () => {
        view("tasks", false);
        taskPage(restricted || item);
      };
      $("toChat").onclick = () => {
        thread = null;
        turns = [];
        view("chat");
        $("prompt").value =
          item + (requested.length ? "，请确认" + requested.join("、").replace("美元单价", "单价") : "");
        $("prompt").focus();
      };
    } catch (e) {
      if (run === version) fail(e);
    }
  };
}

function setupComparison(skus, sku) {
  const host = $("compareDocs");
  if (!skus.length) {
    host.innerHTML = `<div class="panel pad row wrap">${icon("factory")} <strong>供应商比价</strong><span class="hint">先预览示例，确认导入后即可按数量和生产期限比较同款报价。</span></div>`;
    return;
  }
  host.innerHTML = `<section class="panel"><div class="paneltop row wrap"><h2>供应商比价</h2>${badge("PDF · 含待核实记录", "amber")}<small>仅供初筛，每家显示最新导入价。正式模拟报价请前往采购任务。</small></div>
 <form class="row wrap pad" id="docForm"><label>商品编号<select id="documentSku">${skus.map((s) => `<option ${s === sku ? "selected" : ""}>${esc(s)}</option>`).join("")}</select></label>
 <label>采购数量（张）<input type="number" min="1" max="999999999" id="docQty" required value="500"></label>
 <label>最长生产天数<input type="number" min="1" max="999999999" id="docDays" placeholder="不限" value="20"></label>
 <button class="primary">重新比价</button></form>
 <div id="docResult" class="scroll" aria-live="polite"></div></section>`;
  const form = $("docForm"),
    result = $("docResult");
  let version = 0;
  form.oninput = () => {
    version++;
    result.textContent = "";
  };
  form.onsubmit = async (e) => {
    e?.preventDefault();
    const run = ++version;
    try {
      const rows = await api("/api/documents/compare", {
        sku: $("documentSku").value,
        quantity: $("docQty").value,
        days: $("docDays").value,
      });
      if (run !== version) return;
      result.innerHTML = `<table><thead><tr><th>供应商 / 原文</th><th>单价</th><th>起订量</th><th>交期</th><th>货值合计</th><th>筛选结果</th></tr></thead><tbody>${rows.map((r, i) => `<tr><td><strong>${esc(r.supplier)}</strong><details><summary>${esc(r.source)} · ${esc(r.location)}</summary><div class="message">${esc(r.excerpt)}</div></details></td><td>${money(r.unit_cost)}${r.warning ? `<div class="docWarning">${esc(r.warning)}</div>` : ""}</td><td>${number(r.moq)} 张</td><td>${r.days} 天</td><td>${money(r.total)}</td><td>${r.reasons.length ? badge(r.reasons.join(" · "), "grey") : badge(i === 0 ? "符合 · 货值最低" : "符合")}</td></tr>`).join("")}</tbody></table>`;
    } catch (err) {
      if (run === version) result.textContent = err.message;
    }
  };
  form.onsubmit();
}
