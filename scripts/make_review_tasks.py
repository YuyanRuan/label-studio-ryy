"""
从一个已标完的项目生成"复查项目"的任务文件：上一轮的结果作为预标注（prediction）一起导入，
在新项目里用 Label All Tasks 一路过一遍，打开每张图时已经勾好上一轮的选择。

    python make_review_tasks.py <原项目 Export -> JSON 导出的文件> -o tasks_review.json
    python make_review_tasks.py export.json -o tasks_review_unsure.json --only-unsure
    python make_review_tasks.py export.json -o tasks_review_blur.json --only-category tissue_blur --only-category scanning_blur

复查时"知道自己在哪"：
  * 每条任务多一个 review_info 字段，例如 "复查 12/857 | 上一轮: clean, dust | unsure"，
    配合 label_config_review.xml 显示在图片上方；
  * 新项目里，提交过的 = 已复查，没提交的 = 还没复查（任务列表按 Annotations 筛选即可）；
  * 标注流顶部自带任务计数。

规则：
  * 每个任务取最近一次未被跳过的标注作为预标注；全部被跳过的任务不带预标注，review_info 标"上一轮: 跳过"；
  * 任务顺序按原项目任务 id 排序，和原来标注时的顺序一致；
  * 预标注的 model_version 默认 round1。新项目第一次导入带预标注的任务时，Label Studio 1.23 会
    自动把项目的模型版本设成它，所以导入后不用改设置就会预填。
"""
import argparse
import json
from pathlib import Path

CATEGORY = "category"   # <Choices name="category">
UNSURE = "unsure"       # <Choices name="unsure">
KEEP_KEYS = ("from_name", "to_name", "type", "value")


def latest_annotation(task):
    anns = [a for a in task.get("annotations", []) if not a.get("was_cancelled")]
    if not anns:
        return None
    return max(anns, key=lambda a: (a.get("updated_at") or "", a.get("id") or 0))


def choices_of(result, name):
    for r in result:
        if r.get("from_name") == name and r.get("type") == "choices":
            return list(r.get("value", {}).get("choices", []))
    return []


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export_json", help="原项目 Export -> JSON 得到的文件")
    ap.add_argument("-o", "--out", default="tasks_review.json")
    ap.add_argument("--only-unsure", action="store_true", help="只要上一轮勾了 unsure 的")
    ap.add_argument("--only-category", action="append", default=[], help="只要上一轮含这个类别的，可重复")
    ap.add_argument("--no-skipped", action="store_true", help="不要上一轮被跳过的任务")
    ap.add_argument("--model-version", default="round1")
    args = ap.parse_args()

    tasks = json.load(open(args.export_json, encoding="utf-8"))
    tasks.sort(key=lambda t: t.get("id") or 0)

    picked = []
    for t in tasks:
        ann = latest_annotation(t)
        result = ann.get("result", []) if ann else []
        cats, unsure = choices_of(result, CATEGORY), bool(choices_of(result, UNSURE))
        if ann is None and args.no_skipped:
            continue
        if args.only_unsure and not unsure:
            continue
        if args.only_category and not set(cats) & set(args.only_category):
            continue
        picked.append((t, ann, result, cats, unsure))

    out, n = [], len(picked)
    for i, (t, ann, result, cats, unsure) in enumerate(picked, 1):
        data = dict(t.get("data", {}))
        data.pop("review_info", None)
        prev = "跳过" if ann is None else (", ".join(cats) or "未选类别")
        data["review_info"] = f"复查 {i}/{n} | 上一轮: {prev}" + (" | unsure" if unsure else "")
        data["orig_task_id"] = t.get("id")
        item = {"data": data}
        if ann is not None and result:
            item["predictions"] = [
                {
                    "model_version": args.model_version,
                    "score": 1.0,
                    "result": [{k: r[k] for k in KEEP_KEYS if k in r} for r in result],
                }
            ]
        out.append(item)

    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    n_pred = sum("predictions" in x for x in out)
    print(f"原项目 {len(tasks)} 条任务，选出 {n} 条 -> {args.out}")
    print(f"  带预标注 {n_pred} 条，上一轮跳过（无预标注）{n - n_pred} 条")
    if out:
        print("  第一条 review_info:", out[0]["data"]["review_info"])


if __name__ == "__main__":
    main()
