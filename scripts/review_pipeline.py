"""
tile 质控标注的 review：分布统计 + 各种缩略图总览，一次跑完。

    python review_pipeline.py <导出的 csv>                          # 网页 Export->CSV 或 export_from_db.py 导出的都行
    python review_pipeline.py <新 csv> --compare <旧 csv>           # 再加一份和旧导出的逐条对比
    python review_pipeline.py <csv> --gain 3                         # 额外增益版用 x3（默认 x5）

输出到 pooled_patches/anno_review/<csv 文件名>/：
    summary.md                 分布统计（category / unsure / 组合 / 粗分 / 主类 / 灰度 / 新旧对比）
    tile_table.csv             每张图的标签 + 灰度统计（mean / median / std / p05 / p95 / p99）
    class_<类别>.png           每个类别一张：上 = 纯（只标了这一类），下 = 和其他类的组合
    combo_gallery.png          所有多标签组合，n >= 3 的单独一段，其余合并
    blank_gallery.png          blank 纯 / blank + 其他 / 含 high_bg_empty 的全部（红框 = blank + high_bg_empty）
    montage_blank_hbg.png      blank + high_bg_empty 全部 vs 两个纯类按 mean 分位各取 5 张
    changes_gallery.png        （有 --compare 时）标签变了的图，按"旧 -> 新"分组
    changes.csv                （有 --compare 时）变了的逐条清单
所有图默认原始灰度显示；blank_gallery / montage 另出一张 _x<gain> 的增益版（只影响显示）。
缩略图左上角 = 原图 mean，? = unsure（橙框），第二行 = 本段标题之外的其他标签缩写。
"""
import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DATA_ROOT = Path(os.environ.get("LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT", "."))
OUT_ROOT = DATA_ROOT / r"00_artifacts\pooled_patches\anno_review"

# 类别显示顺序；数据里出现了这里没有的，按频次接在后面
ORDER = ["clean", "blank", "boundary", "high_bg_empty", "scanning_blur", "tissue_blur",
         "over_expose", "dust", "alignment_error", "external"]
ABBR = {"clean": "clea", "blank": "blan", "boundary": "boun", "high_bg_empty": "hbg",
        "scanning_blur": "scan", "tissue_blur": "tiss", "over_expose": "over", "dust": "dust",
        "alignment_error": "alig", "external": "exte"}
# 粗分用：不在这几组里的都算伪影
COARSE = {"clean": {"clean"}, "无内容": {"blank", "high_bg_empty"}, "边界": {"boundary"}}
MAJOR_MIN = 20       # 纯样本 >= 这么多才算"主类"
MIN_SECTION = 3      # 组合图里 n >= 这么多的组合单独一段

UNSURE_C, BH_C = (255, 160, 40), (255, 80, 80)


# ---------------------------------------------------------------- 读数据

def parse_choices(s):
    if pd.isna(s) or s == "":
        return []
    s = str(s)
    return json.loads(s)["choices"] if s.startswith("{") else [s]


def load(csv_path, with_images=True):
    df = pd.read_csv(csv_path)
    df["labels"] = df["category"].map(parse_choices)
    df["n_labels"] = df["labels"].map(len)
    df["combo"] = df["labels"].map(combo_of)
    df["unsure"] = df["unsure"].map(lambda s: "unsure" in parse_choices(s))
    if not with_images:
        return df
    df["path"] = df["image"].str.replace("/data/local-files/?d=", "", regex=False).map(lambda p: DATA_ROOT / p)
    missing = df[~df["path"].map(Path.exists)]
    if len(missing):
        print(f"[warn] {len(missing)} 张图找不到，跳过：{missing.tile_id.tolist()[:5]} ...")
        df = df[df["path"].map(Path.exists)].copy()

    def gray(p):
        a = np.asarray(Image.open(p))
        return a[..., 0] if a.ndim == 3 else a  # 灰度存成 RGB 时三通道一样
    df["arr"] = df["path"].map(gray)
    for k, f in {"mean": np.mean, "median": np.median, "std": np.std}.items():
        df[k] = df["arr"].map(lambda a: float(f(a)))
    for q in (5, 95, 99):
        df[f"p{q:02d}"] = df["arr"].map(lambda a: float(np.percentile(a, q)))
    return df


def class_order(dfs):
    seen = pd.concat([d["labels"].explode() for d in dfs]).dropna().value_counts()
    return [c for c in ORDER if c in seen.index] + [c for c in seen.index if c not in ORDER]


def combo_of(labels):
    """组合名，类别按 ORDER 排，方便读"""
    key = {c: i for i, c in enumerate(ORDER)}
    return " + ".join(sorted(labels, key=lambda c: (key.get(c, 99), c))) or "(空)"


def abbr(c):
    return ABBR.get(c, c[:4])


# ---------------------------------------------------------------- 画图

def _fonts(T):
    try:
        return (ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 11 if T < 100 else 12),
                ImageFont.truetype(r"C:\Windows\Fonts\msyh.ttc", 17))
    except OSError:
        f = ImageFont.load_default()
        return f, f


def _wrap(d, text, font, width):
    """按 + 断行，保证每行不超过缩略图宽度"""
    lines, cur = [], ""
    for tok in text.split("+"):
        cand = tok if not cur else f"{cur}+{tok}"
        if cur and d.textlength(cand, font=font) > width:
            lines.append(cur)
            cur = "+" + tok
        else:
            cur = cand
    return lines + [cur] if cur else lines


def gallery(sections, out, gain=1.0, note=""):
    """sections: [(标题, 子表, extra_fn, frame_fn)]
    extra_fn(row) -> 第二行文字（可为空）；frame_fn(row) -> 边框颜色或 None（默认 unsure 橙框）"""
    sections = [s for s in sections if len(s[1])]
    if not sections:
        return None
    total = sum(len(s[1]) for s in sections)
    cols, T = (16, 90) if total > 250 else (12, 110)
    PAD, HEAD = 6, 34
    font, font_h = _fonts(T)
    H = PAD + sum(-(-len(s[1]) // cols) * (T + PAD) + HEAD for s in sections)
    canvas = Image.new("RGB", (cols * (T + PAD) + PAD, H), (20, 20, 20))
    d = ImageDraw.Draw(canvas)
    disp = "原始灰度" if gain == 1 else f"显示增益 x{gain:g}"
    y = PAD
    for title, sub, extra_fn, frame_fn in sections:
        d.text((PAD, y), f"{title}   n={len(sub)}  unsure={int(sub['unsure'].sum())}   （{disp}{note}）",
               fill=(255, 220, 80), font=font_h)
        y += HEAD
        for i, (_, t) in enumerate(sub.iterrows()):
            r, c = divmod(i, cols)
            x0, y0 = PAD + c * (T + PAD), y + r * (T + PAD)
            a = np.clip(t["arr"].astype(np.float64) * gain, 0, 255).astype(np.uint8)
            canvas.paste(Image.fromarray(a).resize((T, T), Image.BILINEAR).convert("RGB"), (x0, y0))
            lines = [f"{t['mean']:.0f}" + ("?" if t["unsure"] else "")]
            extra = extra_fn(t) if extra_fn else ""
            if extra:
                lines += _wrap(d, extra, font, T - 6)
            for k, ln in enumerate(lines):
                yy = y0 + k * 14
                d.rectangle([x0, yy, x0 + 4 + d.textlength(ln, font=font), yy + 14], fill=(0, 0, 0))
                d.text((x0 + 2, yy + 1), ln, fill=(80, 255, 255), font=font)
            color = frame_fn(t) if frame_fn else None
            if color is None and t["unsure"]:
                color = UNSURE_C
            if color:
                d.rectangle([x0, y0, x0 + T - 1, y0 + T - 1], outline=color, width=2 if color == UNSURE_C else 3)
        y += -(-len(sub) // cols) * (T + PAD)
    canvas.save(out)
    return out


def others_than(cls):
    return lambda t: "+" + "+".join(abbr(l) for l in t["labels"] if l != cls) if len(t["labels"]) > 1 else ""


def by_combo_freq(sub):
    order = sub["combo"].value_counts()
    return sub.assign(_r=sub["combo"].map({c: i for i, c in enumerate(order.index)})).sort_values(["_r", "mean"])


def class_gallery(df, cls, outdir):
    has = df["labels"].map(lambda x: cls in x)
    pure = df[has & (df.n_labels == 1)].sort_values("mean")
    mix = by_combo_freq(df[has & (df.n_labels > 1)])
    return gallery([(f"{cls} 纯（只标了这一类）", pure, None, None),
                    (f"{cls} + 其他（{mix['combo'].nunique()} 种组合）", mix, others_than(cls), None)],
                   outdir / f"class_{cls}.png")


def combo_gallery(df, outdir):
    multi = df[df.n_labels > 1]
    vc = multi["combo"].value_counts()
    big, rare = [c for c in vc.index if vc[c] >= MIN_SECTION], [c for c in vc.index if vc[c] < MIN_SECTION]
    secs = [(c, multi[multi.combo == c].sort_values("mean"), None, None) for c in big]
    if rare:
        sub = by_combo_freq(multi[multi.combo.isin(rare)])
        secs.append((f"稀有组合 n<{MIN_SECTION}（{len(rare)} 种）", sub,
                     lambda t: "+".join(abbr(l) for l in t["labels"]), None))
    return gallery(secs, outdir / "combo_gallery.png")


def is_bh(t):
    return "blank" in t["labels"] and "high_bg_empty" in t["labels"]


def blank_gallery(df, outdir, gain):
    has = lambda k: df["labels"].map(lambda x: k in x)
    secs = [("blank 纯", df[has("blank") & (df.n_labels == 1)].sort_values("mean"), None, None),
            ("blank + 其他（不含 high_bg_empty）", df[has("blank") & ~has("high_bg_empty") & (df.n_labels > 1)].sort_values("mean"),
             others_than("blank"), None),
            ("含 high_bg_empty（全部；红框 = blank + high_bg_empty）", df[has("high_bg_empty")].sort_values("mean"),
             others_than("high_bg_empty"), lambda t: BH_C if is_bh(t) else None)]
    outs = [gallery(secs, outdir / "blank_gallery.png")]
    outs.append(gallery(secs, outdir / f"blank_gallery_x{gain:g}.png", gain=gain))
    return outs


def montage_blank_hbg(df, outdir, gain):
    def quantile_pick(sub, k=5):
        sub = sub.sort_values("mean")
        idx = sorted({round(q * (len(sub) - 1)) for q in np.linspace(0, 1, k)})
        return sub.iloc[idx]
    bh = df[df["labels"].map(lambda x: "blank" in x and "high_bg_empty" in x)].sort_values("mean")
    secs = [("blank + high_bg_empty（全部）", bh, None, lambda t: BH_C),
            ("blank 纯（按 mean 取 最低 / 25% / 中位 / 75% / 最高）", quantile_pick(df[df.combo == "blank"]), None, None),
            ("high_bg_empty 纯（同上）", quantile_pick(df[df.combo == "high_bg_empty"]), None, None)]
    return [gallery(secs, outdir / "montage_blank_hbg.png"),
            gallery(secs, outdir / f"montage_blank_hbg_x{gain:g}.png", gain=gain)]


def changes_gallery(ch, outdir):
    ch = ch[ch.combo_old != ch.combo].copy()
    if ch.empty:
        return None
    ch["trans"] = ch["combo_old"] + "  →  " + ch["combo"]
    vc = ch["trans"].value_counts()
    big, rare = [c for c in vc.index if vc[c] >= MIN_SECTION], [c for c in vc.index if vc[c] < MIN_SECTION]
    secs = [(t, ch[ch.trans == t].sort_values("mean"), None, None) for t in big]
    if rare:
        sub = ch[ch.trans.isin(rare)].assign(_r=lambda x: x.trans.map({c: i for i, c in enumerate(rare)}))
        secs.append((f"其他变化 n<{MIN_SECTION}（{len(rare)} 种）", sub.sort_values(["_r", "mean"]),
                     lambda t: "+".join(abbr(l) for l in t["labels_old"]) + ">" + "+".join(abbr(l) for l in t["labels"]),
                     None))
    return gallery(secs, outdir / "changes_gallery.png", note="；? 和橙框是新标注的 unsure")


# ---------------------------------------------------------------- 统计

def md(df, index=True):
    df = df.reset_index() if index else df
    cols = [str(c) for c in df.columns]
    rows = ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
    rows += ["| " + " | ".join("" if pd.isna(v) else str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


def iqr(s):
    q = s.quantile([.25, .5, .75])
    return f"{q[.5]:.1f} [{q[.25]:.1f}, {q[.75]:.1f}]"


def coarse(labels):
    s = set(labels)
    if s == {"clean"}:
        return "clean only"
    if "clean" in s:
        return "clean + 其他"
    groups = [g for g, members in COARSE.items() if s & members] + (["伪影"] if s - set().union(*COARSE.values()) else [])
    return " + ".join(groups) + (" only" if len(groups) == 1 else "")


def summarize(df, classes, csv_path, old=None, old_path=None):
    N = len(df)
    L = [f"# Tile QC 标注 review：{Path(csv_path).name}", "",
         f"生成时间 {datetime.now():%Y-%m-%d %H:%M}；{N} 张图，标注员 {sorted(df.annotator.unique().tolist())}，"
         f"标注时间（UTC）{df.created_at.min()[:16]} ~ {df.updated_at.max()[:16]}", ""]

    L += ["## unsure", "", md(pd.DataFrame({"n": df["unsure"].value_counts().rename({True: "unsure", False: "未勾"})})
                                .assign(**{"%": lambda x: (x.n / N * 100).round(1)})), ""]
    L += ["## 每张图选了几个类别", "", md(df["n_labels"].value_counts().sort_index().rename("n").to_frame()
                                    .assign(**{"%": lambda x: (x.n / N * 100).round(1)})), ""]

    ex = df.explode("labels")
    tab = pd.DataFrame({"出现": ex["labels"].value_counts(),
                        "纯": df[df.n_labels == 1]["combo"].value_counts(),
                        "unsure": ex[ex.unsure]["labels"].value_counts(),
                        "纯 mean": {c: iqr(df[df.combo == c]["mean"]) for c in classes if (df.combo == c).any()},
                        }).reindex(classes)
    tab[["出现", "纯", "unsure"]] = tab[["出现", "纯", "unsure"]].fillna(0).astype(int)
    tab.insert(1, "占比%", (tab["出现"] / N * 100).round(1))
    tab.insert(3, "组合中", tab["出现"] - tab["纯"])
    tab.insert(5, "unsure率%", (tab["unsure"] / tab["出现"] * 100).round(1))
    tab["主类"] = np.where(tab["纯"] >= MAJOR_MIN, "✓", "")
    majors = tab.index[tab["纯"] >= MAJOR_MIN].tolist()
    L += ["## 各类别（多选拆开计；占比分母 = 总图数）", "",
          f"主类 = 纯样本 >= {MAJOR_MIN}：**{len(majors)} 个**（{', '.join(majors)}）。"
          f"纯 mean = 只标了该类的图的原图 mean，中位数 [IQR]。", "", md(tab.rename_axis("category")), ""]

    vc = df["combo"].value_counts()
    combo_tab = pd.DataFrame({"n": vc, "%": (vc / N * 100).round(1),
                              "unsure": df[df.unsure]["combo"].value_counts().reindex(vc.index).fillna(0).astype(int),
                              "类数": [c.count("+") + 1 for c in vc.index]})
    multi = df[df.n_labels > 1]
    L += ["## 组合（value_counts）", "",
          f"共 {vc.size} 种组合；多标签 {len(multi)} 张 / {multi.combo.nunique()} 种"
          + "（" + "，".join(f"{k} 类 {multi[multi.n_labels == k].combo.nunique()} 种" for k in sorted(multi.n_labels.unique())) + "）",
          "", md(combo_tab.rename_axis("combo")), ""]

    ct = pd.crosstab(df["labels"].map(coarse), df["unsure"].map({True: "unsure", False: "sure"}),
                     margins=True, margins_name="合计")
    L += ["## 粗分", "", "伪影 = " + ", ".join(c for c in classes if c not in set().union(*COARSE.values()))
          + "；无内容 = blank, high_bg_empty；边界 = boundary", "", md(ct.rename_axis("粗分")), ""]

    # blank vs high_bg_empty 灰度
    def grp(x):
        s = set(x)
        if s == {"clean"}: return "clean 纯（参考）"
        if {"blank", "high_bg_empty"} <= s: return "blank + high_bg_empty"
        if s == {"blank"}: return "blank 纯"
        if s == {"high_bg_empty"}: return "high_bg_empty 纯"
        if "high_bg_empty" in s: return "high_bg_empty + 其他"
        if "blank" in s: return "blank + 其他"
    g = df["labels"].map(grp)
    rows = []
    for name in ["blank 纯", "blank + high_bg_empty", "high_bg_empty 纯", "high_bg_empty + 其他", "blank + 其他", "clean 纯（参考）"]:
        sub = df[g == name]
        if len(sub):
            rows.append({"组": name, "n": len(sub), **{k: iqr(sub[k]) for k in ("mean", "median", "std", "p95")}})
    L += ["## blank vs high_bg_empty 灰度", "", "每张图先算统计量，再取组内中位数 [IQR]；8-bit raw PNG 上的值。", "",
          md(pd.DataFrame(rows), index=False), ""]
    b, h = df[df.combo == "blank"]["mean"], df[df.combo == "high_bg_empty"]["mean"]
    if len(b) and len(h):
        from scipy.stats import mannwhitneyu
        p = mannwhitneyu(h, b, alternative="greater").pvalue
        L += [f"- 纯 blank mean 范围 {b.min():.1f}–{b.max():.1f}，纯 high_bg_empty {h.min():.1f}–{h.max():.1f}；"
              f"Mann-Whitney（high_bg_empty > blank）p = {p:.1e}",
              f"- 纯 blank 里 mean 高于纯 high_bg_empty 中位数（{h.median():.1f}）的：{(b > h.median()).sum()}/{len(b)}；"
              f"纯 high_bg_empty 里低于纯 blank 中位数（{b.median():.1f}）的：{(h < b.median()).sum()}/{len(h)}", ""]
    bh = df[g == "blank + high_bg_empty"]
    if len(bh):
        L += ["blank + high_bg_empty 逐张：", "",
              md(bh[["tile_id", "unsure", "src_folders", "mean", "median", "std", "p95"]].round(1), index=False), ""]

    ch = None
    if old is not None:
        m = df.merge(old[["tile_id", "labels", "combo", "unsure"]], on="tile_id", how="left", suffixes=("", "_old"))
        m["combo_old"] = m["combo_old"].fillna("(旧导出没有)")
        m["labels_old"] = m["labels_old"].map(lambda x: x if isinstance(x, list) else [])
        m["unsure_old"] = m["unsure_old"].astype("boolean").fillna(False).astype(bool)
        cat_ch, uns_ch = m.combo != m.combo_old, m.unsure != m.unsure_old
        ch = m[cat_ch | uns_ch]
        cls_all = class_order([df, old])
        cmp = pd.DataFrame({"旧": old.explode("labels")["labels"].value_counts(),
                            "新": ex["labels"].value_counts(),
                            "旧 纯": old[old.n_labels == 1]["combo"].value_counts(),
                            "新 纯": df[df.n_labels == 1]["combo"].value_counts()}).reindex(cls_all).fillna(0).astype(int)
        cmp.insert(2, "变化", cmp["新"] - cmp["旧"])
        trans = (m[cat_ch]["combo_old"] + "  →  " + m[cat_ch]["combo"]).value_counts()
        L += [f"## 和旧导出对比：{Path(old_path).name}", "",
              f"旧 {len(old)} 条 / 新 {len(df)} 条；category 变了 {int(cat_ch.sum())} 张，unsure 变了 {int(uns_ch.sum())} 张"
              f"（新勾 {int((m.unsure & ~m.unsure_old).sum())}，取消 {int((~m.unsure & m.unsure_old).sum())}），"
              f"合计 {len(ch)} 张有改动 → changes.csv / changes_gallery.png", "",
              md(cmp.rename_axis("category")), "", "### category 变化（旧 → 新）", "",
              md(trans.rename("n").to_frame().rename_axis("旧 → 新")), ""]
    return "\n".join(L), ch, majors


# ---------------------------------------------------------------- main

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv")
    ap.add_argument("--compare", help="旧的导出 csv，给了就做逐条对比")
    ap.add_argument("--gain", type=float, default=5, help="增益版的显示增益（默认 5）")
    ap.add_argument("-o", "--out-dir", help=f"默认 {OUT_ROOT}\\<csv 文件名>")
    args = ap.parse_args()

    outdir = Path(args.out_dir) if args.out_dir else OUT_ROOT / Path(args.csv).stem
    outdir.mkdir(parents=True, exist_ok=True)
    df = load(args.csv)
    old = load(args.compare, with_images=False) if args.compare else None
    classes = class_order([df])
    print(f"读入 {len(df)} 张，类别 {classes} -> {outdir}")

    text, ch, majors = summarize(df, classes, args.csv, old, args.compare)
    (outdir / "summary.md").write_text(text, encoding="utf-8")
    keep = ["tile_id", "combo", "n_labels", "unsure", "src_folders", "src_name",
            "mean", "median", "std", "p05", "p95", "p99", "annotation_id", "updated_at"]
    df[keep].round(2).to_csv(outdir / "tile_table.csv", index=False, encoding="utf-8-sig")

    outs = [class_gallery(df, c, outdir) for c in classes]
    outs.append(combo_gallery(df, outdir))
    outs += blank_gallery(df, outdir, args.gain)
    outs += montage_blank_hbg(df, outdir, args.gain)
    if ch is not None:
        ch[["tile_id", "combo_old", "combo", "unsure_old", "unsure", "src_folders", "mean", "updated_at"]] \
            .rename(columns={"combo": "combo_new", "unsure": "unsure_new"}) \
            .round(1).to_csv(outdir / "changes.csv", index=False, encoding="utf-8-sig")
        outs.append(changes_gallery(ch, outdir))
    print(text)
    print("\n图：")
    for o in outs:
        if o:
            print(f"  {o.name}  {Image.open(o).size}")


if __name__ == "__main__":
    main()
