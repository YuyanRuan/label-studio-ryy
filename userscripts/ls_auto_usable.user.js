// ==UserScript==
// @name         Label Studio 标注界面：改 category 自动勾 usable / un-usable
// @namespace    codex_pipeline.label_studio_tile_qc
// @version      1.0
// @description  改动 category 之后自动同步 unsure 列里的 usable / un-usable：选了 clean 勾 usable，选了别的勾 un-usable，一个都没选就两个都去掉。只在你改 category 之后才动，打开一张图时不改已有勾选。从翻页脚本 v1.7 拆出来的独立脚本
// @match        http://localhost:8080/*
// @match        http://127.0.0.1:8080/*
// @grant        none
// @sandbox      raw
// @inject-into  page
// @run-at       document-idle
// ==/UserScript==

// 用法：和翻页脚本一样装进 Tampermonkey（新建脚本，粘贴全部内容保存）。和 ls_next_task.user.js 互不依赖，可以只装其中一个。
//
// 行为（Label All Tasks 和单张模式都有效）：
//   * 改动 category 后：选了 clean -> 勾 usable、去掉 un-usable；选了别的 -> 勾 un-usable、去掉 usable；
//     一个类别都没选 -> 两个都去掉。unsure 那个勾不受影响。
//   * 只在你改动 category 之后才动；打开一张图（或保存后重新载入）时不会改它已有的勾选。
//     所以导入时预填好的 usable / un-usable（比如模型给的初始值）不会被它改掉，直到你自己改了 category。
//   * 配置里没有 usable / un-usable 两个选项的项目（比如第一轮）自动跳过。
//   * 想临时关掉：把下面的 AUTO_USABLE 改成 false，或在 Tampermonkey 里把这个脚本的开关关掉。

(function () {
  "use strict";

  const AUTO_USABLE = true;
  const CATEGORY_NAME = "category"; // <Choices name="category">
  const CLEAN_VALUE = "clean";
  const FLAG_NAME = "unsure"; // <Choices name="unsure">，里面有 unsure / usable / un-usable
  const USABLE = "usable";
  const UNUSABLE = "un-usable";

  // 和翻页脚本共用同一个提示条元素（同一个 id），两个脚本同时开着时提示不会叠在一起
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

  const VERSION = "1.0";
  if (window.__lsAutoUsableInstalled) {
    console.info(`[ls-usable] 已有 v${window.__lsAutoUsableInstalled} 在运行，本次 v${VERSION} 不再重复加载`);
    toast(`自动勾 usable 脚本 v${window.__lsAutoUsableInstalled} 已经在运行（重复安装？）`);
    return;
  }
  window.__lsAutoUsableInstalled = VERSION;
  console.info(`[ls-usable] 已加载 v${VERSION}`);

  /* ---------- 改 category 时自动勾 usable / un-usable ---------- */

  // 编辑器里每个 Choice 用 sel（1.23 里是 _sel）记录选没选；setSelected 改它；
  // 改完要调 Choices 的 updateResult 才会写进标注结果。这些名字在 1.23 打包的 JS 里都在。
  const isSel = (c) => !!(c.sel !== undefined ? c.sel : c._sel);
  const findChoice = (ctl, value) =>
    (ctl.tiedChildren || ctl.children || []).find((c) => c.resultValue === value || c._value === value) || null;
  const valuesOf = (ctl) => {
    try {
      const v = ctl.selectedValues();
      return Array.isArray(v) ? v.map(String) : [];
    } catch (_) {
      return [];
    }
  };

  let usableAnn = null; // 上次看到的标注对象
  let usableKey = null; // 上次看到的 category 选择

  function syncUsable() {
    if (!AUTO_USABLE) return;
    const htx = window.Htx;
    const ann = htx && htx.annotationStore && htx.annotationStore.selected;
    if (!ann || !ann.names || typeof ann.names.get !== "function") {
      usableAnn = null;
      return;
    }
    const cat = ann.names.get(CATEGORY_NAME);
    const flag = ann.names.get(FLAG_NAME);
    if (!cat || !flag || typeof cat.selectedValues !== "function") return;
    const usable = findChoice(flag, USABLE);
    const unusable = findChoice(flag, UNUSABLE);
    if (!usable || !unusable) return; // 这个项目的配置里没有这两个选项

    const cats = valuesOf(cat);
    const key = cats.slice().sort().join("\u0000");
    if (ann !== usableAnn) {
      // 刚打开这张图（或保存后重新载入）：只记下现状，不改已有的勾选
      usableAnn = ann;
      usableKey = key;
      return;
    }
    if (key === usableKey) return;
    usableKey = key;
    if (typeof ann.isReadOnly === "function" && ann.isReadOnly()) return;

    const wantUsable = cats.length > 0 && cats.includes(CLEAN_VALUE);
    const wantUnusable = cats.length > 0 && !wantUsable;
    if (isSel(usable) === wantUsable && isSel(unusable) === wantUnusable) return; // 已经是对的
    if (flag.shouldBeUnselected && typeof flag.resetSelected === "function") flag.resetSelected(); // 单选配置
    usable.setSelected(wantUsable);
    unusable.setSelected(wantUnusable);
    if (typeof flag.updateResult === "function") flag.updateResult();
    toast(wantUsable ? `自动勾选 ${USABLE}` : wantUnusable ? `自动勾选 ${UNUSABLE}` : `类别清空，已取消 ${USABLE} / ${UNUSABLE}`);
  }

  function syncUsableSafe() {
    try {
      syncUsable();
    } catch (err) {
      console.error("[ls-usable]", err);
    }
  }

  /* ---------- 轮询：编辑器没有"选项变了 / 换任务了"的事件可订阅 ---------- */

  setInterval(syncUsableSafe, 150);
  // 点击、按键后立刻查一次，手感更跟手
  document.addEventListener("click", () => setTimeout(syncUsableSafe, 0), true);
  document.addEventListener("keyup", () => setTimeout(syncUsableSafe, 0), true);
  syncUsableSafe();

  // 翻页脚本的启动提示显示约 2 秒，错开一下免得被盖掉
  setTimeout(() => toast(`自动勾 usable 脚本 v${VERSION} 已启用：改 category 时自动勾 usable / un-usable`), 2200);
})();
