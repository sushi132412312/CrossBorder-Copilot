"use strict";
function readPhoto(file) {
  if (!file || file.size > 3 * 1024 * 1024) throw Error("请使用 3 MB 以内的图片。");
  return new Promise((resolve, reject) => {
    const fr = new FileReader();
    fr.onload = () => resolve(fr.result.split(",")[1]);
    fr.onerror = () => reject(Error("无法读取图片"));
    fr.readAsDataURL(file);
  });
}
const photoInput = (id) => `<input hidden type="file" id="${id}" accept="image/jpeg,image/png,image/webp">`;

function setupScreenshot(fail) {
  const text = $("mailText");
  $("extract").parentElement.insertAdjacentHTML(
    "beforeend",
    `<button id="scanMail">${icon("camera")} 识别截图</button>${photoInput("mailImage")}<small>本机 OCR · 请核对数字和币种后再提取</small>`,
  );
  const button = $("scanMail"),
    file = $("mailImage");
  button.onclick = () => file.click();
  file.onchange = async () => {
    if (!file.files.length) return;
    if (text.value && !confirm("用截图识别结果覆盖当前询盘正文？")) {
      file.value = "";
      return;
    }
    button.disabled = true;
    button.textContent = "正在识别…";
    const initial = text.value;
    try {
      const r = await api("/api/vision/ocr", { content: await readPhoto(file.files[0]) });
      if (!text.isConnected) return;
      if (text.value !== initial) throw Error("正文已修改，未覆盖。请重新选择截图。");
      text.value = r.text;
      button.parentElement.querySelector("small").textContent =
        "请核对 SKU、数量、单价、币种与交期。" +
        (r.uncertain?.length ? "低置信片段 · " + r.uncertain.slice(0, 6).join("、") : "");
      text.oninput();
      text.focus();
      notify("已识别截图，请核对原文后点击提取询盘");
    } catch (e) {
      if (text.isConnected) fail(e);
    } finally {
      file.value = "";
      button.disabled = false;
      button.textContent = "识别截图";
    }
  };
}

function visualPage() {
  $("page").innerHTML = `<div class="stack">
  <section class="panel pad photoTools">
    <button id="dropPhoto" class="dropPhoto"><span id="probe">${icon("camera")}</span><span><strong>上传或拖入参考图</strong><br><small>最多 3 张 · 每张 ≤ 3 MB<br>JPG / PNG / WebP</small></span></button>${photoInput("queryPhoto")}
    <form id="findRug" class="stack">
      <div class="row wrap"><h2>图文找款</h2>${badge("本机检索")}<button id="tryPhoto" type="button" class="plain accent push">试用示例图</button></div>
      <input id="specPhoto" aria-label="选品条件" maxlength="120" placeholder="风格或规格，如 北欧几何、米色 涤纶 160×230">
      <input id="buyText" aria-label="采购条件" maxlength="500" placeholder="选款后带入采购任务，如 发往洛杉矶，最快到港，总预算 USD 19000">
      <div class="row wrap"><button class="primary">检索商品</button><button id="resetPhoto" type="button">重置</button><small>不保存参考图 · 材质与尺寸来自目录 · 分数不是概率</small></div>
    </form>
  </section>
  <div class="row wrap"><h2 id="photoTitle" aria-live="polite">正在加载图库…</h2><small id="photoFilters"></small><small class="push">默认图为模拟纹样 · 可替换为本机商品图</small></div>
  <div id="searchNote" class="hint" hidden></div><div id="photoGrid"></div></div>`;
  const grid = $("photoGrid"),
    query = $("specPhoto"),
    drop = $("dropPhoto"),
    file = $("queryPhoto"),
    title = $("photoTitle"),
    filters = $("photoFilters");
  file.multiple = true;
  let content = [],
    version = 0;
  async function run(imageFile) {
    const current = ++version;
    grid.replaceChildren();
    title.textContent = "检索中…";
    filters.textContent = "";
    try {
      const files = imageFile instanceof Blob ? [imageFile] : imageFile;
      if (files?.length > 3) throw Error("一次最多选择 3 张图片。");
      const candidate = files ? await Promise.all(Array.from(files, readPhoto)) : content;
      if (current !== version) return;
      if (imageFile) {
        content = candidate;
        $("probe").innerHTML = content
          .map((v, i) => `<img src="data:image/jpeg;base64,${v}" alt="参考图 ${i + 1}">`)
          .join("");
      }
      const r = await api("/api/vision/search", {
        content: content[0],
        content2: content[1],
        content3: content[2],
        query: query.value,
      });
      if (current !== version || !grid.isConnected) return;
      title.textContent = (r.visual ? "相似款" : "商品图库") + " · " + r.matches.length;
      const labels = {
        sku: "SKU",
        material: "材质",
        color: "颜色",
        size: "尺寸",
        style: "纹样",
        semantic: "风格语义",
      };
      $("searchNote").hidden = !(r.references || query.value);
      $("searchNote").textContent = [
        r.engine,
        r.references ? `${r.references} 张参考图` : "",
        r.crops ? `${r.crops} 张已去除外边框` : "",
        r.notice,
      ]
        .filter(Boolean)
        .join("　·　");
      filters.textContent = r.filtered.length
        ? "已筛选 " + r.filtered.map((k) => labels[k]).join("、")
        : "";
      grid.innerHTML =
        r.matches
          .map(({ sku, style, score, parts }) => {
            const p = data.products.find((x) => x.sku === sku);
            return `<article class="panel photoCard">
        <div class="photoArt">${rug(p)}${score !== null ? badge("相似度 " + score.toFixed(1)) : ""}</div>
        <div class="stack"><div class="row wrap"><strong>${esc(p.label)}</strong><small class="push">${esc(style)}</small></div>
        <small>${esc(sku)} · ${esc(p.dimensions)} · ${p.moq} 张起</small>
        ${
          Object.keys(parts).length
            ? `<details class="similarity"><summary>匹配依据</summary>${Object.entries(parts)
                .map(
                  ([k, v]) =>
                    `<div class="row">${{ color: "颜色", texture: "纹理与布局", clip: "视觉语义", text: "图文余弦相似度" }[k]} <strong class="push">${v}</strong></div>`,
                )
                .join("")}</details>`
            : ""
        }
        <div class="row wrap"><button data-order="${sku}" class="primary">采购询价</button><button data-bind="${sku}" class="plain accent push">管理图片</button></div></div>
        </article>`;
          })
          .join("") ||
        '<div class="hint">' + esc(r.reason || "没有符合条件的商品，请减少筛选条件。") + "</div>";
    } catch (e) {
      if (current === version) title.textContent = e.message;
    }
  }
  drop.onclick = () => file.click();
  drop.ondragover = (e) => {
    e.preventDefault();
    drop.classList.add("over");
  };
  drop.ondragleave = () => drop.classList.remove("over");
  drop.ondrop = (e) => {
    e.preventDefault();
    drop.classList.remove("over");
    if (e.dataTransfer.files.length) run([...e.dataTransfer.files]);
  };
  file.onchange = () => {
    if (file.files.length) run([...file.files]);
    file.value = "";
  };
  $("findRug").onsubmit = (e) => {
    e.preventDefault();
    run();
  };
  $("resetPhoto").onclick = visualPage;
  $("tryPhoto").onclick = async () => {
    try {
      const r = await fetch("/api/photos/DEMO-01");
      if (!r.ok) throw Error("无法读取示例图");
      if (grid.isConnected) {
        query.value = "";
        run(await r.blob());
      }
    } catch (e) {
      notify(e.message);
    }
  };
  grid.onclick = (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    const sku = b.dataset.order || b.dataset.bind;
    if (b.dataset.order) {
      modal(
        "带入采购任务",
        `<form id="orderPhoto" class="stack"><strong>${sku}</strong><label>客户需求数量（张）<input id="photoQty" type="number" min="1" max="999999999" required></label><button class="primary">填写采购条件</button></form>`,
      );
      $("orderPhoto").onsubmit = (ev) => {
        ev.preventDefault();
        const msg = sku + " " + $("photoQty").value + " 张，" + $("buyText").value.trim();
        view("tasks", false);
        taskPage(msg);
      };
      return;
    }
    modal(
      sku + " · 管理图片",
      `<div class="stack"><p>新图会保存到本机数据库，替换该商品的展示图和检索样本。恢复默认图会移除已保存图片。</p><input aria-label="新商品图" id="replacement" type="file" accept="image/jpeg,image/png,image/webp"><div class="row wrap"><button class="primary" id="savePhoto">确认替换</button><button id="restorePhoto">恢复默认图</button></div></div>`,
    );
    const save = $("savePhoto"),
      restore = $("restorePhoto");
    async function change(reset) {
      if (reset && !confirm("移除 " + sku + " 的本机图片并恢复模拟图？")) return;
      save.disabled = restore.disabled = true;
      try {
        const body = reset
          ? { sku, restore: true }
          : { sku, content: await readPhoto($("replacement").files[0]) };
        await api("/api/vision/bind", body);
        if (save.isConnected) $("dialog").close();
        if (grid.isConnected) run();
        notify("商品图已更新");
      } catch (err) {
        notify(err.message);
      } finally {
        save.disabled = restore.disabled = false;
      }
    }
    save.onclick = () => change(false);
    restore.onclick = () => change(true);
  };
  run();
}
