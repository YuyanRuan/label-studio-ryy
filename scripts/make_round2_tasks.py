"""
根据 round2_candidates/manifest.csv 生成 DAPI_comb 风格的导入 json（只用 *__comb.png），
并把各模型的预测写成"已提交标注"（annotations）作为初始值。

    python make_round2_tasks.py <manifest.csv> --root <LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT> \
        -o tasks_round2_candidates_comb.json

初始化规则（2026-10-29 和用户确认）：
  * category：主模型 vit_cls 对 7 个类别的概率 >= 0.5 的全部选上（可多选）；
    一个都没过线就取概率最高的那个。模型没有 high_bg_empty / alignment_error，这两项不会被预填。
  * unsure 列：不勾 unsure；usable / un-usable 按 vit_cls 的 usable 概率（>= 0.5 → usable）。
    加 --usable-rule clean 则改成和项目 10 一样的规则：选了 clean → usable，否则 un-usable。
  * rare / disagree / random 三层全部预填。
每条任务：
    {"data": {"tile_id": "<slide>_y<Y>_x<X>", "image": "/data/local-files/?d=<相对 root 的路径>",
              "src_folders": "disagree/clean", "src_name": "<comb 文件名>",
              "stratum": ..., "cand_label": ..., "bin": ..., "score": ..., "mask_source": ...,
              "votes_<类别>": 0-4, "prefill_category": "clean;boundary", "prefill_usable": "usable"},
     "annotations": [{"result": [...], "was_cancelled": false, "ground_truth": false}]}
说明：
  * 界面顶部只显示 tile_id（不含模型预测）；stratum / bin / votes 等只在 Data Manager 的列里可见，
    方便筛选；prefill_* 记录最初的预填值，以后可对比人工改了哪些；
  * 图片必须在 --root 之下；路径做了 URL 编码（文件夹名里有 "+"，如 clean+dust）；
  * 默认用固定种子打乱顺序。
"""
import argparse
import csv
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import quote

# 模型输出的 7 个类别，顺序同标注配置里的 Choice 顺序
CLASSES = ["clean", "blank", "boundary", "tissue_blur", "scanning_blur", "dust", "over_expose"]
PRIMARY = "vit_cls"
THRESH = 0.5


def tile_id_of(comb_name, slide, y0, x0):
    m = re.search(r"__y(\d+)_x(\d+)__comb\.png$", comb_name)
    assert m and (m.group(1), m.group(2)) == (str(y0), str(x0)), f"文件名坐标和 manifest 对不上: {comb_name}"
    return f"{slide}_y{y0}_x{x0}"


def prefill(row, usable_rule):
    p = {c: float(row[f"{PRIMARY}__{c}"]) for c in CLASSES}
    cats = [c for c in CLASSES if p[c] >= THRESH] or [max(CLASSES, key=p.get)]
    if usable_rule == "clean":
        usable = "clean" in cats
    else:
        usable = float(row[f"{PRIMARY}__usable"]) >= THRESH
    return cats, "usable" if usable else "un-usable"


def choice_result(name, choices):
    return {"from_name": name, "to_name": "img", "type": "choices", "value": {"choices": choices}}


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manifest")
    ap.add_argument("--root", required=True, help="LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT")
    ap.add_argument("-o", "--out", default="tasks_round2_candidates_comb.json")
    ap.add_argument("--usable-rule", choices=["vit", "clean"], default="vit")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--no-shuffle", action="store_true")
    ap.add_argument("--no-annotations", action="store_true", help="只生成任务，不带初始标注")
    args = ap.parse_args()

    manifest = Path(args.manifest).resolve()
    folder, root = manifest.parent, Path(args.root).resolve()
    try:
        folder.relative_to(root)
    except ValueError:
        raise SystemExit(f"{folder} 不在 root {root} 之下，Label Studio 会拒绝读取")

    rows = list(csv.DictReader(open(manifest, encoding="utf-8")))
    tasks, seen, stat = [], {}, Counter()
    for r in rows:
        comb = folder / r["file"].replace("__raw.png", "__comb.png")
        if not comb.is_file():
            raise SystemExit(f"找不到 comb 图: {comb}")
        tid = tile_id_of(comb.name, r["slide"], r["y0"], r["x0"])
        if tid in seen:
            print(f"[warn] 重复 tile_id {tid}: {seen[tid]} 和 {r['file']}", file=sys.stderr)
        seen[tid] = r["file"]

        cats, use = prefill(r, args.usable_rule)
        data = {
            "tile_id": tid,
            # 路径要 URL 编码：文件夹名里的 "+"（clean+dust）不编码会被服务端解成空格，导致 404
            "image": f"/data/local-files/?d={quote(comb.relative_to(root).as_posix(), safe='/')}",
            "src_folders": comb.parent.relative_to(folder).as_posix(),
            "src_name": comb.name,
            "stratum": r["stratum"],
            "cand_label": r["label"],
            "bin": r["bin"],
            "mask_source": r["mask_source"],
        }
        if r["score"]:
            data["score"] = round(float(r["score"]), 4)
        for c in CLASSES + ["usable"]:
            data[f"votes_{c}"] = int(r[f"votes__{c}"])
        data["prefill_category"] = ";".join(cats)
        data["prefill_usable"] = use

        task = {"data": data}
        if not args.no_annotations:
            task["annotations"] = [
                {
                    "result": [choice_result("category", cats), choice_result("unsure", [use])],
                    "was_cancelled": False,
                    "ground_truth": False,
                }
            ]
        tasks.append(task)
        stat[r["stratum"], "+".join(cats)] += 1

    if not args.no_shuffle:
        random.Random(args.seed).shuffle(tasks)
    Path(args.out).write_text(json.dumps(tasks, ensure_ascii=False, indent=1), encoding="utf-8")

    print(f"manifest {len(rows)} 行，生成 {len(tasks)} 条任务 -> {args.out}")
    print("预填 category 分布（按层）:")
    for (stratum, cats), n in sorted(stat.items(), key=lambda kv: (kv[0][0], -kv[1])):
        print(f"  {stratum:9s} {cats:40s} {n}")
    print("usable 分布:", dict(Counter(t["data"]["prefill_usable"] for t in tasks)))
    print("第一条示例:", json.dumps(tasks[0], ensure_ascii=False))


if __name__ == "__main__":
    main()
