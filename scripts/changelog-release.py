#!/usr/bin/env python3
"""抽出 CHANGELOG.md 最上面的日期段，給 `.github/workflows/changelog-release.yml` 發成 GitHub Release。

日期段＝行首 `## YYYY-MM-DD` 起、到下一個行首 `## ` 或檔尾為止；開頭的說明文字不算。stdout 印日期，
段內條目（不含標題行，去掉頭尾空行）寫進 `--notes-file`。找不到日期段時 exit 1。
"""
import argparse
import re
import sys
from pathlib import Path

DATE_HEADING = re.compile(r"^## (\d{4}-\d{2}-\d{2})\s*$")


def top_section(text):
    """回傳 (日期, 段內文字)；沒有日期段回傳 None。"""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        m = DATE_HEADING.match(line)
        if not m:
            continue
        body = []
        for following in lines[i + 1:]:
            if following.startswith("## "):
                break
            body.append(following)
        return m.group(1), "\n".join(body).strip("\n") + "\n"
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--changelog", default="CHANGELOG.md")
    parser.add_argument("--notes-file", required=True)
    args = parser.parse_args(argv)
    found = top_section(Path(args.changelog).read_text(encoding="utf-8"))
    if found is None:
        print(f"{args.changelog}: 找不到 `## YYYY-MM-DD` 日期段", file=sys.stderr)
        return 1
    date, body = found
    Path(args.notes_file).write_text(body, encoding="utf-8")
    print(date)
    return 0


if __name__ == "__main__":
    sys.exit(main())
