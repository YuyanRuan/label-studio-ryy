"""
给标注配置加一个类别。加完就是默认选项，所有标注员刷新页面后都能直接勾。

    # 给已有 key 加 value（直接改服务器上的项目）
    python add_choice.py --project 2 --key focus --value motion_blur
    # 新 key（默认多选方框；--single 改成单选圆钮）
    python add_choice.py --project 2 --key stain --value weak --single
    # 先看改成什么样，不真的提交
    python add_choice.py --project 2 --key focus --value motion_blur --dry-run
    # 只改本地 xml 文件，不连服务器
    python add_choice.py --file label_config.xml --key focus --value motion_blur

连服务器需要 token：右上角头像 -> Account & Settings -> Personal Access Token（或 Legacy Token），
用 --token 或环境变量 LS_TOKEN 传入；地址默认 http://localhost:8080（--url 可改）。
project id 看项目页面的网址：/projects/<id>/ 。
"""
import argparse
import difflib
import os
import re
import sys

NEW_KEY_ANCHOR = "<!-- new-keys-here -->"
# Label Studio 自己占用的单字母快捷键，别用
RESERVED_HOTKEYS = set("uhoemkwprvb")


def pick_hotkey(cfg, want):
    if want in (None, "", "none"):
        return ""
    used = set(re.findall(r'hotkey="(\w)"', cfg))
    if want != "auto":
        if want in used or want in RESERVED_HOTKEYS:
            raise SystemExit(f"快捷键 {want!r} 已被占用或是 Label Studio 保留键")
        return want
    for ch in "abcdefghijklmnopqrstuvwxyz":
        if ch not in used and ch not in RESERVED_HOTKEYS:
            return ch
    return ""


def add_choice(cfg, key, value, single=False, hotkey=None):
    """返回加好的新配置字符串。key 不存在就新建一组。"""
    hk = pick_hotkey(cfg, hotkey)
    hk_attr = f' hotkey="{hk}"' if hk else ""

    m = re.search(rf'<Choices\s+name="{re.escape(key)}"[^>]*>(.*?)(\s*)</Choices>', cfg, re.DOTALL)
    if m:
        if re.search(rf'<Choice\s+value="{re.escape(value)}"', m.group(1)):
            raise SystemExit(f"{key!r} 里已经有 {value!r} 了")
        lines = [ln for ln in m.group(1).splitlines() if "<Choice" in ln]
        indent = re.match(r"\s*", lines[-1]).group(0) if lines else "    "
        new_line = f"\n{indent}<Choice value=\"{value}\"{hk_attr}/>"
        insert_at = m.start(2)
        return cfg[:insert_at] + new_line + cfg[insert_at:]

    to_name = (re.search(r'<Choices[^>]*toName="(\w+)"', cfg) or re.search(r'<Image\s+name="(\w+)"', cfg))
    to_name = to_name.group(1) if to_name else "img"
    kind = "single-radio" if single else "multiple"
    title = key if single else f"{key} (可多选)"
    block = (
        f"    <View>\n"
        f"      <Header value=\"{title}\" size=\"5\"/>\n"
        f"      <Choices name=\"{key}\" toName=\"{to_name}\" choice=\"{kind}\">\n"
        f"        <Choice value=\"{value}\"{hk_attr}/>\n"
        f"      </Choices>\n"
        f"    </View>\n"
    )
    m = re.search(rf"[ \t]*{re.escape(NEW_KEY_ANCHOR)}", cfg)
    if m:
        # 把新块插在标记那一行之前，标记行连同它的缩进原样保留
        return cfg[: m.start()] + block + cfg[m.start():]
    m = re.search(r'[ \t]*<Choices\s+name="flags"', cfg)
    if m:
        return cfg[: m.start()] + block + "\n" + cfg[m.start():]
    i = cfg.rfind("</View>")
    return cfg[:i] + block + cfg[i:]


def validate(cfg):
    from label_studio_sdk.label_interface import LabelInterface

    LabelInterface(cfg)  # 解析不过会抛异常


def show_diff(old, new):
    for ln in difflib.unified_diff(old.splitlines(), new.splitlines(), "before", "after", lineterm="", n=2):
        print(ln)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--key", required=True, help="类别所属的 key，例如 focus；不存在就新建")
    ap.add_argument("--value", required=True, help="新的 value，例如 motion_blur")
    ap.add_argument("--single", action="store_true", help="新建 key 时做成单选圆钮（默认多选方框）")
    ap.add_argument("--hotkey", default=None, help="快捷键：一个字母 / auto（自动挑一个没用过的）/ 不给则没有")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--project", type=int, help="Label Studio 项目 id")
    src.add_argument("--file", help="本地 label_config.xml，不连服务器")
    ap.add_argument("--url", default=os.environ.get("LS_URL", "http://localhost:8080"))
    ap.add_argument("--token", default=os.environ.get("LS_TOKEN"))
    ap.add_argument("--dry-run", action="store_true", help="只打印改动，不写回")
    args = ap.parse_args()

    if args.file:
        old = open(args.file, encoding="utf-8").read()
    else:
        if not args.token:
            raise SystemExit("需要 --token 或环境变量 LS_TOKEN")
        from label_studio_sdk.client import LabelStudio

        ls = LabelStudio(base_url=args.url, api_key=args.token)
        old = ls.projects.get(args.project).label_config

    new = add_choice(old, args.key, args.value, args.single, args.hotkey)
    validate(new)
    show_diff(old, new)
    if args.dry_run:
        print("\n(dry-run，没有写回)")
        return

    if args.file:
        open(args.file, "w", encoding="utf-8", newline="\n").write(new)
        print(f"\n已写回 {args.file}")
    else:
        ls.projects.update(args.project, label_config=new)
        print(f"\n项目 {args.project} 已更新；正在标注的人刷新一下页面就能看到。")


if __name__ == "__main__":
    main()
