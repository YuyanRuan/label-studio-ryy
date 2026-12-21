"""
扫描一个图片文件夹（递归），生成可以直接导入 Label Studio 的 tasks.json。

    python make_tasks.py <图片文件夹> --root <LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT> -o tasks.json

例：pooled_patches/DAPI 下所有子文件夹，只要 *__raw.png，同一 patch 只留一条
    python codes\\label_studio_tile_qc\\make_tasks.py ^
        D:\\local_storage\\Work\\codex_pipeline\\data\\00_artifacts\\pooled_patches\\DAPI ^
        --root D:\\local_storage\\Work\\codex_pipeline\\data ^
        --pattern "*__raw.png" -o codes\\label_studio_tile_qc\\tasks_pooled_DAPI_raw.json

每条任务：
    {"data": {"tile_id": "<slide>_y<Y>_x<X>",
              "image": "/data/local-files/?d=<相对 root 的路径>",
              "src_folders": "good;blank/done",   # 这张图出现过的子文件夹（之前的人工/模型归类）
              "src_name": "<原文件名>"}}

说明：
  * tile_id 只取 slide 名 + 坐标，不带文件名里的模型预测（类别、hiconf、置信度），
    界面顶部显示的就是它，避免标注时被预测结果带偏；
  * 同一 slide + 坐标出现在多个子文件夹时只生成一条任务（默认会核对像素是否一致）；
  * 默认用固定种子打乱顺序，标注时不会一连几百张都是同一类。
图片必须在 --root 之下，否则 Label Studio 拒绝读取。
"""
import argparse
import hashlib
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote

EXTS = {".png", ".jpg", ".jpeg", ".tif", ".tiff"}
SUFFIXES = ("__raw", "__seg", "__comb")  # __comb：左原图、右叠分割轮廓的拼图（DAPI_comb）


def tile_id_of(path):
    """GD-162923-3-202311-2_Scan2__DAPI__low__hiconf__c0.892__y47872_x16640__raw.png
    -> GD-162923-3-202311-2_Scan2_y47872_x16640；解析不了就用去掉后缀的文件名。"""
    stem = path.stem
    for suf in SUFFIXES:
        if stem.endswith(suf):
            stem = stem[: -len(suf)]
    m = re.search(r"__y(\d+)_x(\d+)$", stem)
    if not m:
        return stem
    return f"{stem.split('__')[0]}_y{m.group(1)}_x{m.group(2)}"


def md5(p):
    return hashlib.md5(p.read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", help="图片文件夹（会递归进子文件夹）")
    ap.add_argument("--root", required=True, help="LABEL_STUDIO_LOCAL_FILES_DOCUMENT_ROOT")
    ap.add_argument("-o", "--out", default="tasks.json")
    ap.add_argument("--pattern", default="*", help='文件名通配，例如 "*__raw.png"；默认所有图片')
    ap.add_argument("--no-recursive", action="store_true", help="不进子文件夹")
    ap.add_argument("--keep-duplicates", action="store_true", help="同一 tile_id 出现多次也全部保留")
    ap.add_argument("--no-check", action="store_true", help="去重时不核对像素（快一点）")
    ap.add_argument("--seed", type=int, default=0, help="打乱顺序的随机种子")
    ap.add_argument("--no-shuffle", action="store_true", help="按路径顺序，不打乱")
    args = ap.parse_args()

    folder, root = Path(args.folder).resolve(), Path(args.root).resolve()
    try:
        folder.relative_to(root)
    except ValueError:
        raise SystemExit(f"图片文件夹 {folder} 不在 root {root} 之下，Label Studio 会拒绝读取")

    it = folder.glob(args.pattern) if args.no_recursive else folder.rglob(args.pattern)
    files = sorted(p for p in it if p.is_file() and p.suffix.lower() in EXTS)
    if not files:
        raise SystemExit("没找到符合条件的图片")

    groups = defaultdict(list)
    for p in files:
        key = str(p) if args.keep_duplicates else tile_id_of(p)
        groups[key].append(p)

    tasks, conflicts = [], 0
    for key, ps in groups.items():
        if len(ps) > 1 and not args.no_check and len({md5(p) for p in ps}) > 1:
            conflicts += 1
            print(f"[warn] {key}: 多个文件同坐标但像素不同，只用第一个 {ps[0].relative_to(folder)}", file=sys.stderr)
        p = ps[0]
        folders = sorted({q.parent.relative_to(folder).as_posix() for q in ps})
        tasks.append(
            {
                "data": {
                    "tile_id": tile_id_of(p),
                    # 路径要 URL 编码：文件夹名里的 "+"（如 scanning_blur+tissue_blur）不编码会被服务端解成空格，导致 404
                    "image": f"/data/local-files/?d={quote(p.relative_to(root).as_posix(), safe='/')}",
                    "src_folders": ";".join(folders),
                    "src_name": p.name,
                }
            }
        )

    if not args.no_shuffle:
        random.Random(args.seed).shuffle(tasks)

    Path(args.out).write_text(json.dumps(tasks, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"找到 {len(files)} 个文件，生成 {len(tasks)} 条任务 -> {args.out}")
    if len(files) != len(tasks):
        print(f"  合并了 {len(files) - len(tasks)} 个重复（同 slide + 坐标），像素不一致的 {conflicts} 组")
    print("第一条示例:", json.dumps(tasks[0], ensure_ascii=False))


if __name__ == "__main__":
    main()
