"""
把 Label Studio 的 JSON 导出（Export -> JSON）转成 tile 质控标签。

    python export_to_tile_labels.py export.json -o labels.json
    python export_to_tile_labels.py export.json -o labels.json --masks-dir masks --annotator-map 1=A,2=B

输出每条形如：
    {"tile_id": ..., "content": "nuclei", "focus": "heterogeneous", "intensity": "saturated",
     "foreign": ["none"], "uncertain": false, "annotator": "A", "mask_ref": "masks/<tile_id>_focus.png"}

和 label_config.xml 的对应关系：
  * <Choices name="content|focus|intensity|foreign">：from_name 就是 key，choices 就是 value；
  * <Taxonomy name="extra">：结果形如 [["focus", "motion_blur"], ["stain", "weak"]]，
    第 1 级是 key，第 2 级是 value，和上面的 Choices 合并到同一个 key 下；
    标注员在界面上新增的 key / value 会原样出现，脚本不用改；
  * <Choices name="flags">：uncertain；
  * <BrushLabels name="mask">：解码成 PNG，同一 label 的多个区域合并成一张。
SINGLE_KEYS 里的 key 输出字符串（选了多个时保留列表并警告），其余 key（含新增 key）输出列表。
结束时打印所有出现过的 key/value，并标出不在 BASE_SCHEMA 里的"新增类别"，方便回填到 XML。
"""
import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

FLAGS_NAME = "flags"      # <Choices name="flags">
MASK_NAME = "mask"        # <BrushLabels name="mask">
SINGLE_KEYS = {"content", "focus", "intensity"}
BASE_SCHEMA = {
    "content": {"nuclei", "none"},
    "focus": {"in_focus", "uniform_oof", "heterogeneous", "na"},
    "intensity": {"normal", "saturated", "high_background"},
    "foreign": {"none", "dust_fiber", "bubble", "seam"},
}


def warn(msg):
    print(f"[warn] {msg}", file=sys.stderr)


def tile_id_of(task):
    data = task.get("data", {})
    if data.get("tile_id"):
        return data["tile_id"]
    # 用 make_tasks.py 导入的有 tile_id；用"云存储同步"导入的只有图片 url，
    # 而且 key 可能是 image 或 $undefined$，这里都兜住，取文件名（不含扩展名）当 tile_id
    img = data.get("image") or data.get("$undefined$") or ""
    if not img:
        img = next((v for v in data.values() if isinstance(v, str) and "?d=" in v), "")
    return Path(img.split("?d=")[-1]).stem or f"task{task.get('id')}"


def decode_mask(result):
    """BrushLabels 的一个区域 -> (labels, 二值 ndarray)。"""
    import numpy as np
    from label_studio_sdk.converter import brush

    v = result["value"]
    h, w = result["original_height"], result["original_width"]
    arr = np.asarray(brush.decode_rle(v["rle"]), dtype=np.uint8).reshape(h, w, 4)[:, :, 3]
    return v.get("brushlabels") or ["region"], arr > 0


def write_masks(tile_id, masks_dir, acc):
    """acc: label -> 二值 ndarray（同一 label 的多个区域已合并）。返回相对路径列表。"""
    import numpy as np
    from PIL import Image

    refs = []
    for label, m in acc.items():
        p = Path(masks_dir) / f"{tile_id}_{label}.png"
        p.parent.mkdir(parents=True, exist_ok=True)
        Image.fromarray(np.where(m, 255, 0).astype(np.uint8), mode="L").save(p)
        refs.append(p.as_posix())
    return refs


def convert_annotation(task, ann, annotator_map, masks_dir, single_keys, seen):
    tile_id = tile_id_of(task)
    rec = {"tile_id": tile_id}
    kv = defaultdict(list)
    uncertain = False
    mask_acc = {}

    for r in ann.get("result", []):
        t, name, v = r.get("type"), r.get("from_name"), r.get("value", {})
        if t == "choices" and name == FLAGS_NAME:
            uncertain = "uncertain" in v.get("choices", [])
        elif t == "choices":
            # 每个 key 一个 <Choices name="key">
            for val in v.get("choices", []):
                kv[name].append(val)
                seen[name].add(val)
        elif t == "taxonomy":
            for path in v.get("taxonomy", []):
                if len(path) < 2:
                    warn(f"{tile_id}: 选了顶层 key {path} 却没有 value，忽略")
                    continue
                key, val = path[0], path[-1]
                kv[key].append(val)
                seen[key].add(val)
        elif t == "brushlabels" and name == MASK_NAME and masks_dir:
            labels, m = decode_mask(r)
            for label in labels:
                mask_acc[label] = (mask_acc[label] | m) if label in mask_acc else m

    for key, vals in kv.items():
        vals = list(dict.fromkeys(vals))  # 去重保序
        if key in single_keys:
            if len(vals) > 1:
                warn(f"{tile_id}: 单选 key {key!r} 选了多个 {vals}，保留列表")
                rec[key] = vals
            else:
                rec[key] = vals[0]
        else:
            if "none" in vals and len(vals) > 1:
                warn(f"{tile_id}: {key!r} 同时含 none 和 {vals}")
            rec[key] = vals
    for key in single_keys:
        if key not in rec:
            warn(f"{tile_id}: 缺少 {key!r}")
            rec[key] = None
    if "foreign" not in rec:
        rec["foreign"] = []

    rec["uncertain"] = uncertain
    who = ann.get("completed_by")
    rec["annotator"] = annotator_map.get(str(who), str(who))
    if mask_acc:
        refs = write_masks(tile_id, masks_dir, mask_acc)
        rec["mask_ref"] = refs[0] if len(refs) == 1 else refs
    return rec


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("export_json")
    ap.add_argument("-o", "--out", default="labels.json")
    ap.add_argument("--masks-dir", default=None, help="给了就把 BrushLabels 解码成 PNG 放这里")
    ap.add_argument("--annotator-map", default="", help="LS 用户 id -> 标注员代号，例如 1=A,2=B")
    ap.add_argument("--single-keys", default=",".join(sorted(SINGLE_KEYS)), help="输出为字符串的 key，逗号分隔")
    ap.add_argument("--keep-cancelled", action="store_true", help="保留被 skip 的标注")
    args = ap.parse_args()

    amap = dict(kv.split("=", 1) for kv in args.annotator_map.split(",") if "=" in kv)
    single_keys = {k for k in args.single_keys.split(",") if k}
    tasks = json.load(open(args.export_json, encoding="utf-8"))
    seen = defaultdict(set)
    out = []
    for task in tasks:
        for ann in task.get("annotations", []):
            if ann.get("was_cancelled") and not args.keep_cancelled:
                continue
            out.append(convert_annotation(task, ann, amap, args.masks_dir, single_keys, seen))

    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"写出 {len(out)} 条 -> {args.out}")
    print("出现过的类别（* = 不在 BASE_SCHEMA 里，即界面上新增的）：")
    for key in sorted(seen):
        mark = "" if key in BASE_SCHEMA else "*"
        vals = ", ".join(f"{v}{'' if v in BASE_SCHEMA.get(key, set()) else '*'}" for v in sorted(seen[key]))
        print(f"  {mark}{key}: {vals}")


if __name__ == "__main__":
    main()
