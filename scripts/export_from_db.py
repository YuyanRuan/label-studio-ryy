"""
直接从 Label Studio 的 sqlite 库导出标注，格式和网页上 Export -> CSV 完全一致，不需要 token。
库以只读方式打开，服务开着也能跑，不会改库。

    python export_from_db.py --project 16 -o ./exports
    python export_from_db.py --project 16 --limit 2000 -o ./exports
    python export_from_db.py --project 16 --keep-cancelled  # 跳过（Ctrl+Space）的也导出，category 为空

输出 project-<id>-at-<本地时间>-db.csv，列：
    annotation_id, annotator, <每个 Choices 的 name>, created_at, id, <task data 的各字段>, lead_time, updated_at
单选/只选了一个 -> 纯字符串；选了多个 -> {"choices":[...]}（和网页导出一样）。时间是 UTC。
另外在屏幕上列出：跳过的任务、没标的任务、和已提交结果不一致的未提交草稿。
"""
import argparse
import csv
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

DB = Path.home() / r"AppData\Local\label-studio\label-studio\label_studio.sqlite3"
OUT_DIR = Path(".")


def iso(ts):
    # 库里存的是 '2026-10-12 07:49:05.200291'（UTC），网页导出是 '2026-10-12T07:49:05.200291Z'
    return ts.replace(" ", "T") + "Z" if ts else ""


def choices_of(result):
    """标注 result -> {from_name: [choices...]}"""
    kv = {}
    for r in result:
        if r.get("type") == "choices":
            kv.setdefault(r["from_name"], []).extend(r["value"].get("choices", []))
    return kv


def cell(vals):
    if not vals:
        return ""
    return vals[0] if len(vals) == 1 else json.dumps({"choices": vals}, ensure_ascii=False, separators=(",", ":"))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", type=int, required=True, help="Label Studio project ID")
    ap.add_argument("--db", default=str(DB))
    ap.add_argument("-o", "--out-dir", default=str(OUT_DIR))
    ap.add_argument("--limit", type=int, default=0, help="只导出按 task id 升序的前 N 条任务（0 表示全部）")
    ap.add_argument("--keep-cancelled", action="store_true", help="跳过的任务也导出")
    args = ap.parse_args()

    con = sqlite3.connect(f"file:{args.db}?mode=ro", uri=True)
    cur = con.cursor()
    title = cur.execute("select title from project where id=?", (args.project,)).fetchone()
    if not title:
        raise SystemExit(f"库里没有 project {args.project}")
    # 控件名按配置里的顺序（category / unsure / 以后新增的 key）
    cfg = cur.execute("select label_config from project where id=?", (args.project,)).fetchone()[0]
    import re
    ctrl_names = re.findall(r'<Choices\s+name="([^"]+)"', cfg)

    if args.limit > 0:
        rows = cur.execute(
            """select c.id, c.completed_by_id, c.result, c.was_cancelled, c.lead_time, c.created_at, c.updated_at,
                      t.id, t.data
               from task t join task_completion c on c.task_id = t.id
               where t.id in (select id from task where project_id = ? order by id asc limit ?)
               order by t.id asc, c.id asc""",
            (args.project, args.limit),
        ).fetchall()
    else:
        rows = cur.execute(
            """select c.id, c.completed_by_id, c.result, c.was_cancelled, c.lead_time, c.created_at, c.updated_at,
                      t.id, t.data
               from task_completion c join task t on t.id = c.task_id
               where t.project_id = ? order by c.id""",
            (args.project,),
        ).fetchall()

    recs, data_keys, skipped = [], [], []
    for ann_id, who, result, cancelled, lead, created, updated, task_id, data in rows:
        data = json.loads(data)
        if cancelled:
            skipped.append(data.get("tile_id", task_id))
            if not args.keep_cancelled:
                continue
        kv = choices_of(json.loads(result))
        for k in kv:
            if k not in ctrl_names:
                ctrl_names.append(k)  # 配置里删掉了但旧标注里还有的 key
        for k in data:
            if k not in data_keys:
                data_keys.append(k)
        rec = {"annotation_id": ann_id, "annotator": who, "created_at": iso(created), "id": task_id,
               "lead_time": lead, "updated_at": iso(updated)}
        rec.update({k: cell(kv.get(k, [])) for k in ctrl_names})
        rec.update(data)
        recs.append(rec)

    # 列顺序和网页导出一样：按字母排
    cols = sorted({"annotation_id", "annotator", "created_at", "id", "lead_time", "updated_at", *ctrl_names, *data_keys})
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    suffix = f"-first-{args.limit}" if args.limit > 0 else ""
    out = out_dir / f"project-{args.project}{suffix}-at-{datetime.now():%Y-%m-%d-%H-%M}-db.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for r in recs:
            w.writerow({c: r.get(c, "") for c in cols})

    n_task = cur.execute("select count(*) from task where project_id=?", (args.project,)).fetchone()[0]
    unlabeled = [json.loads(d).get("tile_id", i) for i, d in cur.execute(
        """select id, data from task t where project_id=?
           and not exists (select 1 from task_completion c where c.task_id=t.id)""", (args.project,))]
    last = cur.execute("select max(updated_at) from task_completion where project_id=?", (args.project,)).fetchone()[0]
    print(f"project {args.project} 「{title[0]}」：任务 {n_task}，导出 {len(recs)} 条 -> {out}")
    print(f"最后一次修改标注：{last} (UTC)")
    print(f"跳过的 {len(skipped)} 条{'（已导出）' if args.keep_cancelled else '（未导出）'}：{skipped}")
    print(f"没标的 {len(unlabeled)} 条：{unlabeled[:20]}{' ...' if len(unlabeled) > 20 else ''}")

    # 未提交草稿：和对应的已提交标注不一致的才列出来
    drafts = cur.execute(
        """select json_extract(t.data, '$.tile_id'), d.result, d.updated_at, c.result, c.updated_at
           from tasks_annotationdraft d join task t on t.id = d.task_id
           left join task_completion c on c.id = d.annotation_id
           where t.project_id = ?""", (args.project,)).fetchall()
    diff = [(tid, choices_of(json.loads(dr)), du, choices_of(json.loads(cr)) if cr else None, cu)
            for tid, dr, du, cr, cu in drafts
            if cr is None or choices_of(json.loads(dr)) != choices_of(json.loads(cr))]
    print(f"未提交草稿 {len(drafts)} 条，其中和已提交结果不一致 {len(diff)} 条：")
    for tid, dch, du, cch, cu in diff:
        print(f"  {tid}: 草稿 {dch} ({du})  vs 已提交 {cch} ({cu})")


if __name__ == "__main__":
    main()
