// ==UserScript==
// @name         Label Studio 标注界面：翻页 / 回上一条 / 跳转
// @namespace    codex_pipeline.label_studio_tile_qc
// @version      1.8.1
// @description  任务列表里打开一张图后：Update/Submit 旁多出上一张、下一张、回上一条按钮和跳转框；Alt+↓ 下一张、Alt+↑ 上一张、Alt+← 回上一条、Alt+→ 再前进、Alt+G 跳转；翻页前自动保存。不改任何标注内容
// @match        http://localhost:8080/*
// @match        http://127.0.0.1:8080/*
// @grant        none
// @sandbox      raw
// @inject-into  page
// @run-at       document-idle
// ==/UserScript==

// 用法（任选其一）：
//   1. 浏览器装 Tampermonkey / Violentmonkey 扩展，新建脚本，把本文件全部内容粘进去保存；以后自动生效。
//   2. 临时：F12 打开控制台，粘贴本文件全部内容回车；刷新页面后失效。
//
// 行为：
//   * 翻页、回上一条、跳转只在"从任务列表点开一张图"的状态下起作用；Label All Tasks 模式里继续用 Ctrl+Enter。
//   * Update / Submit 按钮左边出现"‹ 上一张""下一张 ›""↩ 上一条"三个按钮和一个跳转框，和快捷键效果相同：
//       Alt+↓ 下一张，Alt+↑ 上一张（顺序 = 任务列表当前的筛选和排序，翻到已加载部分的末尾会自动加载下一页）；
//       Alt+← 回到刚才离开的那条（在列表里点来点去也算），Alt+→ 再往前；
//       Alt+G 把光标放进跳转框，填"第几张"回车就跳过去；编号和提示里的"第 n / 共 m 张"是同一套，
//       目标还没加载时会一页页加载到那里。
//     编辑器重绘底栏时按钮可能被冲掉，脚本会自动补回。按钮在 Update 左边，固定蓝色。
//   * 翻页前自动保存：当前图有改动时，先 Update（已有标注）或 Submit（新标注），
//     确认服务器保存成功后才翻页；没通过检查（比如一个类别都没选）、服务器报错或超时都不翻页，并提示原因。
//     不想自动保存就把下面的 AUTO_SAVE 改成 false（有改动时只提示、不翻页）。
//   * 光标在文本输入框里（比如筛选框）时不拦截按键。
//
// 本脚本只管翻页的界面和按键，不会改动任何标注内容。
// 原来 v1.7 里的"改 category 自动勾 usable / un-usable"已拆到另一个脚本 ls_auto_usable.user.js，
// 需要的项目再装它；不装它，预填好的 usable / un-usable 就不会被改。
// （别让旧的 v1.7 和新脚本同时开着：旧版里还带着自动勾选。装本脚本时把旧脚本的内容整个替换掉。）

(function () {
  "use strict";

  /* 想换按键就改这里（都是和 Alt 一起按） */
  const KEYS = { next: "ArrowDown", prev: "ArrowUp", back: "ArrowLeft", forward: "ArrowRight", jump: "g" };
  /* 翻页前有改动就自动保存 */
  const AUTO_SAVE = true;
  const SAVE_TIMEOUT_MS = 15000;

  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

  function toast(msg) {
    let el = document.getElementById("ls-nav-toast");
    if (!el) {
      el = document.createElement("div");
      el.id = "ls-nav-toast";
      el.style.cssText =
        "position:fixed;right:16px;bottom:96px;z-index:99999;padding:8px 14px;border-radius:6px;" +
        "background:rgba(30,30,30,.88);color:#fff;font:14px/1.4 sans-serif;pointer-events:none;" +
        "transition:opacity .3s;opacity:0";
      document.body.appendChild(el);
    }
    el.textContent = msg;
    el.style.opacity = "1";
    clearTimeout(el._timer);
    el._timer = setTimeout(() => (el.style.opacity = "0"), 1800);
  }

  const VERSION = "1.8.1";
  if (window.__lsNavInstalled) {
    console.info(`[ls-nav] 已有 v${window.__lsNavInstalled} 在运行，本次 v${VERSION} 不再重复加载`);
    toast(`翻页脚本 v${window.__lsNavInstalled} 已经在运行（重复安装？）`);
    return;
  }
  window.__lsNavInstalled = VERSION;
  console.info(`[ls-nav] 已加载 v${VERSION}`);

  function hasUnsavedChanges() {
    const ann = window.Htx && window.Htx.annotationStore && window.Htx.annotationStore.selected;
    return !!(ann && ann.history && ann.history.canUndo);
  }

  /**
   * 有改动就保存。返回 "clean"（本来没改动）/ "saved"（已保存）/ false（没保存成功，不要翻页）。
   * 1.23 的编辑器保存动作不返回 Promise，所以这样判断：
   *   - 调用后"正在提交"标记没有立刻变真 = 没通过检查，保存根本没开始；
   *   - 已有标注：任务列表在服务器返回后发出 updateAnnotation 事件，带状态码；
   *   - 新标注：保存成功后标注会拿到服务器分配的编号（pk）；
   *   - 两种情况保存后编辑器都会重新载入任务，改动标记清零。
   */
  async function saveIfDirty() {
    if (!hasUnsavedChanges()) return "clean";
    if (!AUTO_SAVE) {
      toast("有未保存的修改：先按 Ctrl+Enter 保存，再翻页");
      return false;
    }
    const htx = window.Htx;
    const ann = htx.annotationStore.selected;
    if (typeof ann.isReadOnly === "function" && ann.isReadOnly()) {
      toast("这条标注是只读的，不能保存");
      return false;
    }
    if (htx.isSubmitting) {
      toast("正在保存，请稍候");
      return false;
    }

    const sdk = window.DM && window.DM.SDK;
    let status = null;
    const onUpdated = (_ls, _ann, resp) => {
      status = (resp && resp.$meta && resp.$meta.status) || 200;
    };
    if (sdk && sdk.on) sdk.on("updateAnnotation", onUpdated);
    const hadPk = !!ann.pk;
    try {
      toast("保存中…");
      if (typeof ann.submissionInProgress === "function") ann.submissionInProgress();
      if (hadPk) htx.updateAnnotation();
      else htx.submitAnnotation();
      if (!htx.isSubmitting) {
        toast("没有保存：请检查是否至少选了一个类别");
        return false;
      }
      const t0 = Date.now();
      while (Date.now() - t0 < SAVE_TIMEOUT_MS) {
        await sleep(100);
        if (status !== null && status >= 400) {
          toast(`保存失败（服务器返回 ${status}），没有翻页`);
          return false;
        }
        const ds = window.DM && window.DM.dataStore;
        const settled = !htx.isSubmitting && !(ds && ds.loadingItem);
        const sel = htx.annotationStore && htx.annotationStore.selected;
        const created = !hadPk && !!(sel && sel.pk);
        if (settled && (status !== null || created || !hasUnsavedChanges())) return "saved";
      }
      toast("保存超时，没有翻页：请检查网络或刷新页面后再试");
      return false;
    } finally {
      if (sdk && sdk.off) sdk.off("updateAnnotation", onUpdated);
    }
  }

  /* ---------- 列表里的位置（任务列表是分页加载的） ---------- */

  // 记录带 &task=xxx 刷新时单拉进来的"游离任务"，避免追加下一页后把它误算成第 31 条
  const strayIds = new Set();

  // 当前视图是否是"无筛选、默认 ID 升序"（这种情况下任务的 inner_id 就是列表里的第几张）
  function isDefaultOrder() {
    const view = window.DM && window.DM.viewsStore && window.DM.viewsStore.selected;
    if (!view) return false;
    if (view.filtersApplied || (view.filters && view.filters.length)) return false;
    const ord = view.ordering ? Array.from(view.ordering) : [];
    return ord.length === 0 || (ord.length === 1 && (ord[0] === "tasks:id" || ord[0] === "tasks:inner_id"));
  }

  // 任务列表里放着连续的若干页，最后一页是 ds.page；由此算出列表第一条前面还有几条。
  // 正常从第 1 页往下翻时 offset = 0；只有在表格里先翻到了某一页再点开图片时才不为 0。
  // 按编号单独取回来的任务不在连续范围里，记录到 strayIds 并从位置计算里剔除。
  function listInfo() {
    const ds = window.DM && window.DM.dataStore;
    if (!ds) return null;
    const rawList = ds.list || [];
    const total = ds.total || rawList.length;
    const pageSize = ds.pageSize || rawList.length || 1;
    const page = ds.page || 1;
    const contiguous = Math.min(page * pageSize, total); // 从第 1 页连续加载到 ds.page 应有的条数

    if (rawList.length <= contiguous) {
      // 游离任务已被真实页吸收或列表已干净重载
      if (strayIds.size) strayIds.clear();
    } else {
      const extra = rawList.length - contiguous - strayIds.size;
      if (extra > 0) {
        const selId = ds.selected && ds.selected.id;
        let added = 0;
        if (selId != null && !strayIds.has(selId) && rawList.some((t) => t && t.id === selId)) {
          strayIds.add(selId);
          added++;
        }
        for (let i = rawList.length - 1; i >= 0 && added < extra; i--) {
          const id = rawList[i] && rawList[i].id;
          if (id != null && !strayIds.has(id)) {
            strayIds.add(id);
            added++;
          }
        }
      }
    }

    const list = strayIds.size ? rawList.filter((t) => t && !strayIds.has(t.id)) : rawList;
    const inWindow = Math.min(list.length, contiguous);
    const offset = Math.max(0, contiguous - list.length);
    return { ds, list, total, pageSize, offset, inWindow, first: offset + 1, last: offset + inWindow };
  }

  // 某条任务是"第几张"（1 起）；不在已加载的连续范围里返回 0
  function posOf(id) {
    const li = listInfo();
    if (!li) return 0;
    const i = li.list.findIndex((t) => t.id === id);
    return i < 0 || i >= li.inWindow ? 0 : li.offset + i + 1;
  }

  async function waitNotLoading(ds) {
    for (let i = 0; i < 100 && ds.loading; i++) await sleep(100);
  }

  // 让某条任务进入已加载的连续范围：一页页往下加载直到找到它。返回它是第几张，找不到返回 0。
  // （列表只能追加、不能整页替换：1.23 里"当前选中的任务"是按编号到列表里找的，整页替换会把它弄丢）
  async function locate(id, label) {
    let li = listInfo();
    let pos = posOf(id);
    for (let guard = 0; !pos && li.ds.hasNextPage && guard < 200; guard++) {
      toast(`${label}… 已加载 ${li.last} / ${li.total}`);
      const before = li.list.length;
      await li.ds.fetch({ interaction: "scroll" });
      await waitNotLoading(li.ds);
      li = listInfo();
      pos = posOf(id);
      if (!pos && li.list.length === before) break;
    }
    return pos;
  }

  /* ---------- 浏览历史：回到上一条 / 再往前 ---------- */

  const backStack = [];
  const fwdStack = [];
  let lastSeenId = null; // 轮询上次看到的选中任务
  let lastOpenId = null; // 上一次打开过的任务（关掉图片后再点开别的，也能回去）
  let expectId = null; // 脚本自己正在打开的任务：到达之前不把"换任务"记成用户的点击
  let expectFrom = null; // 出发时的任务
  let expectAt = 0;

  function pushStack(stack, id) {
    if (id == null || stack[stack.length - 1] === id) return;
    stack.push(id);
    if (stack.length > 200) stack.shift();
  }

  // 轮询：用户在列表里点开另一张也记进历史
  function trackSelection() {
    const ds = window.DM && window.DM.dataStore;
    if (!ds) return;
    const cur = ds.selected ? ds.selected.id : null;
    if (expectId != null) {
      const onTheWay = cur === expectFrom;
      if (onTheWay && Date.now() - expectAt <= 10000) return; // 还没切过去
      expectId = null;
      if (onTheWay) {
        // 超时还没打开：当作没动过
        lastSeenId = cur;
        return;
      }
      // 到了目标（cur === lastSeenId，下面直接返回），或者用户已经又点开了别的（下面按正常流程记录）
    }
    if (cur === lastSeenId) return;
    if (cur != null) {
      const prev = lastSeenId != null ? lastSeenId : lastOpenId;
      if (prev != null && prev !== cur) {
        pushStack(backStack, prev);
        fwdStack.length = 0;
      }
      lastOpenId = cur;
    }
    lastSeenId = cur;
  }

  // 打开某条任务。不在已加载的列表里时（比如改过设置回来、列表被重新加载成第 1 页），
  // 先一页页加载到它所在的位置。整个列表都没有它（筛选变了？）就不打开：
  // 按编号单独取回来会追加在列表末尾，把后面的顺序弄乱，反而上下翻页都不对。
  async function openTask(id) {
    const dm = window.DM;
    const ds = dm.dataStore;
    let item = ds.list.find((t) => t.id === id);
    if (!item) {
      await locate(id, `正在找回任务 ${id}`);
      item = ds.list.find((t) => t.id === id);
    }
    if (!item) {
      toast(`任务 ${id} 不在当前列表里（筛选变了？），已跳过；再按一次回到更早的那条`);
      return false;
    }
    expectId = id;
    expectFrom = ds.selected ? ds.selected.id : null;
    expectAt = Date.now();
    lastSeenId = id;
    lastOpenId = id;
    dm.startLabeling(item);
    return true;
  }

  /* ---------- 翻页 / 跳转 ---------- */

  let busy = false;

  // 各种翻页动作的公共部分：检查状态、先保存、再执行
  async function withNav(fn) {
    const dm = window.DM;
    if (!dm || !dm.dataStore) return toast("没找到任务列表：请在项目的任务列表页面使用");
    if (dm.isLabelStreamMode) return toast("Label All Tasks 模式下请用 Ctrl+Enter 提交并进入下一张");
    if (busy) return toast("正在处理上一次翻页，请稍候");
    if (dm.dataStore.loadingItem) return toast("图片还在载入，请稍候");
    busy = true;
    try {
      const saved = dm.dataStore.selected ? await saveIfDirty() : "clean";
      if (!saved) return;
      await fn(saved === "saved" ? "已保存 · " : "");
    } catch (err) {
      console.error("[ls-nav]", err);
      toast("翻页出错，详见 F12 控制台");
    } finally {
      busy = false;
    }
  }

  // 跳到第 n 张（1 起）。目标还没加载时一页页往下加载（列表只能追加，不能整页替换：
  // 1.23 里"当前选中的任务"是按编号到列表里找的，整页替换会把它弄丢）。
  async function jumpTo(n, prefix, verb) {
    let li = listInfo();
    const total = li.total;
    if (!total) return toast("列表是空的");
    if (n < 1) return toast("已经是第一张");
    if (n > total) return toast(`已经是最后一张（共 ${total} 张）`);
    if (n < li.first) return toast(`第 ${n} 张不在已加载的范围里（当前从第 ${li.first} 张起）：回到任务列表第 1 页再打开图片`);
    for (let guard = 0; n > li.last && li.ds.hasNextPage && guard < 200; guard++) {
      toast(`加载中… 已加载 ${li.last} / ${total}`);
      const before = li.list.length;
      await li.ds.fetch({ interaction: "scroll" });
      await waitNotLoading(li.ds);
      li = listInfo();
      if (li.list.length === before) break;
    }
    if (n > li.last) return toast(`没能加载到第 ${n} 张，请刷新页面再试`);
    const target = li.list[n - li.first];
    const cur = li.ds.selected;
    if (cur && cur.id === target.id) return toast(`已经在第 ${n} 张`);
    if (cur) {
      pushStack(backStack, cur.id);
      fwdStack.length = 0;
    }
    if (!(await openTask(target.id))) return;
    toast(`${prefix}${verb || ""}第 ${n} / ${total} 张`);
  }

  function go(step) {
    return withNav(async (prefix) => {
      const ds = window.DM.dataStore;
      const cur = ds.selected;
      if (!cur) return toast("先在任务列表里点开一张图");
      let pos = posOf(cur.id);
      if (!pos) pos = await locate(cur.id, "正在定位当前任务");
      if (!pos) return toast("这条任务不在当前列表的顺序里（筛选变了？），没法按顺序翻页；可用 Alt+← / Alt+→ 回到之前的");
      await jumpTo(pos + step, prefix);
    });
  }

  const goAbs = (n) => withNav((prefix) => jumpTo(n, prefix, "跳到"));

  // dir = -1 回到上一条，+1 再往前
  function goHistory(dir) {
    return withNav(async (prefix) => {
      const from = dir < 0 ? backStack : fwdStack;
      const to = dir < 0 ? fwdStack : backStack;
      const ds = window.DM.dataStore;
      const curId = ds.selected ? ds.selected.id : null;
      let id = null;
      while (from.length) {
        id = from.pop();
        if (id !== curId) break;
        id = null;
      }
      if (id == null) return toast(dir < 0 ? "没有可以回去的上一条" : "没有可以前进的下一条");
      if (curId != null) pushStack(to, curId);
      if (!(await openTask(id))) return;
      const pos = posOf(id);
      toast(`${prefix}${dir < 0 ? "回到" : "前进到"}${pos ? `第 ${pos} / ${listInfo().total} 张` : `任务 ${id}`}`);
    });
  }

  function focusJump() {
    const el = document.getElementById(JUMP_ID);
    if (!el) return toast("先在任务列表里点开一张图");
    el.focus();
    el.select();
  }

  window.addEventListener(
    "keydown",
    (e) => {
      if (!e.altKey || e.ctrlKey || e.shiftKey || e.metaKey) return;
      const k = e.key;
      const action =
        k === KEYS.next ? () => go(1)
        : k === KEYS.prev ? () => go(-1)
        : k === KEYS.back ? () => goHistory(-1)
        : k === KEYS.forward ? () => goHistory(1)
        : k.toLowerCase() === KEYS.jump ? focusJump
        : null;
      if (!action) return;
      const t = e.target;
      const typing =
        t &&
        ((t.tagName === "INPUT" && !["checkbox", "radio", "button"].includes(t.type)) ||
          t.tagName === "TEXTAREA" ||
          t.isContentEditable);
      if (typing) return;
      e.preventDefault();
      e.stopPropagation();
      action();
    },
    true, // 捕获阶段，先于 Label Studio 自己的快捷键处理
  );

  /* ---------- Update / Submit 旁边的按钮和跳转框 ---------- */

  const BAR_ID = "ls-nav-buttons";
  const JUMP_ID = "ls-nav-jump";
  const POS_ID = "ls-nav-pos";
  const ANCHOR_SEL = '[data-testid="bottombar-update-button"], [data-testid="bottombar-submit-button"]';
  const ACCENT = "#3b5bdb";

  function navActive() {
    const dm = window.DM;
    return !!(dm && dm.dataStore && dm.dataStore.selected && !dm.isLabelStreamMode);
  }

  function makeButton(text, title, onClick, ref) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = text;
    b.title = title;
    // 尺寸、圆角、字体跟 Update 一致；颜色用固定的蓝色，
    // 不跟随 Update（Update 没改动时是灰色禁用态，跟着会几乎看不见）
    const cs = getComputedStyle(ref);
    b.style.cssText =
      `height:${ref.offsetHeight || 40}px;padding:0 12px;margin-right:8px;cursor:pointer;white-space:nowrap;` +
      `border:1px solid ${ACCENT};color:${ACCENT};background:#fff;font-weight:600;` +
      `border-radius:${cs.borderRadius || "6px"};font-size:${cs.fontSize || "14px"};font-family:${cs.fontFamily || "sans-serif"};`;
    // 不让点击把焦点留在按钮上，也不触发 Label Studio 的其它处理
    b.addEventListener("mousedown", (e) => e.preventDefault());
    b.addEventListener("click", (e) => {
      e.preventDefault();
      e.stopPropagation();
      onClick();
    });
    return b;
  }

  // 跳转框 + "第几张 / 共几张"
  function makeJump(ref) {
    const cs = getComputedStyle(ref);
    const wrap = document.createElement("span");
    wrap.style.cssText = `display:inline-flex;align-items:center;margin-right:8px;white-space:nowrap;font-family:${cs.fontFamily || "sans-serif"};font-size:${cs.fontSize || "14px"};color:#555`;
    const input = document.createElement("input");
    input.type = "number";
    input.min = "1";
    input.id = JUMP_ID;
    input.placeholder = "跳到";
    input.title = "填第几张后回车跳转（Alt+G 把光标放进来）";
    input.style.cssText =
      `width:4.5em;height:${ref.offsetHeight || 40}px;box-sizing:border-box;padding:0 6px;margin-right:6px;` +
      `border:1px solid #bbb;border-radius:${cs.borderRadius || "6px"};font-size:${cs.fontSize || "14px"};text-align:right`;
    // 在框里按的键不传给 Label Studio（数字键会切换类别，回车会提交）
    input.addEventListener("keydown", (e) => {
      e.stopPropagation();
      if (e.key === "Enter") {
        e.preventDefault();
        const n = parseInt(input.value, 10);
        input.blur();
        if (!n) return toast("请填第几张");
        input.value = "";
        goAbs(n);
      } else if (e.key === "Escape") {
        input.blur();
      }
    });
    input.addEventListener("keyup", (e) => e.stopPropagation());
    input.addEventListener("keypress", (e) => e.stopPropagation());
    const pos = document.createElement("span");
    pos.id = POS_ID;
    pos.title = "当前是第几张 / 共几张（按列表当前的筛选和排序）";
    wrap.append(input, pos);
    return wrap;
  }

  function updatePos() {
    const el = document.getElementById(POS_ID);
    if (!el) return;
    const li = listInfo();
    const cur = li && li.ds.selected;
    let pos = cur ? posOf(cur.id) : 0;
    // reload 带 &task=xxx 时列表只加载了第 1 页，在默认排序无筛选下直接用 inner_id 显示真实位置
    if (!pos && cur && isDefaultOrder() && cur.inner_id >= 1 && cur.inner_id <= li.total) {
      pos = cur.inner_id;
    }
    const txt = `${pos || "?"} / ${li ? li.total : "?"}`;
    if (el.textContent !== txt) el.textContent = txt;
  }

  function ensureButtons() {
    const existing = document.getElementById(BAR_ID);
    const anchor = document.querySelector(ANCHOR_SEL);
    if (!anchor || !navActive()) {
      if (existing) existing.remove();
      return;
    }
    // 插在 Update/Submit 外层容器（带下拉箭头的按钮组）左边：Update 在屏幕最右，放右边会被截断
    const block = anchor.closest('[class*="controls__tooltip-wrapper"]') || anchor.parentElement;
    if (existing && existing.nextElementSibling === block) return;
    if (existing) existing.remove();
    const bar = document.createElement("span");
    bar.id = BAR_ID;
    bar.style.cssText = "display:inline-flex;align-items:center;flex:none";
    bar.appendChild(makeButton("‹ 上一张", "上一张（Alt+↑）", () => go(-1), anchor));
    bar.appendChild(makeButton("下一张 ›", "下一张（Alt+↓）", () => go(1), anchor));
    bar.appendChild(makeButton("↩ 上一条", "回到刚才离开的那条（Alt+←；Alt+→ 再往前）", () => goHistory(-1), anchor));
    bar.appendChild(makeJump(anchor));
    block.insertAdjacentElement("beforebegin", bar);
    updatePos();
  }

  let scheduled = false;
  new MutationObserver(() => {
    if (scheduled) return;
    scheduled = true;
    // 用短延时合并一连串的页面变化（不用 requestAnimationFrame：后台标签页里它不触发）
    setTimeout(() => {
      scheduled = false;
      try {
        ensureButtons();
      } catch (err) {
        console.error("[ls-nav]", err);
      }
    }, 30);
  }).observe(document.body, { childList: true, subtree: true });
  ensureButtons();

  /* ---------- 轮询：编辑器没有"换任务了"的事件可订阅 ---------- */

  function tick() {
    try {
      trackSelection();
    } catch (err) {
      console.error("[ls-nav] history", err);
    }
    try {
      updatePos();
    } catch (_) {}
  }
  setInterval(tick, 150);
  // 点击、按键后立刻查一次，手感更跟手
  document.addEventListener("click", () => setTimeout(tick, 0), true);
  document.addEventListener("keyup", () => setTimeout(tick, 0), true);
  tick();

  toast(`翻页脚本 v${VERSION} 已启用：Alt+↓/↑ 翻页，Alt+← 回上一条，Alt+G 跳转`);
})();
