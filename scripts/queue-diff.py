#!/usr/bin/env python3
"""票佇列檔的格式檢查與 tracker 比對（盤點 session 用，唯讀）。

格式的權威在 global/shared/skills/worktree-session/references/queue.md，本檔的解析要與它一致。
不變量：佇列檔有任何格式錯誤，或 tracker 回應不完整（張數與 count 不符、前面或後面的頁沒給）時，
不印比對結果、exit 2；清單只在兩邊都讀完整時才印，免得把讀漏的票報成「缺的」或「多的」。
本檔不連 tracker：tracker 的回應由呼叫的 session 用它自己的工具取得後存成 JSON 檔。
"""
import argparse
import json
import re
import sys
from pathlib import Path

STATES = ("ready", "doing", "blocked", "waiting-me")
NEEDS_REASON = ("doing", "blocked", "waiting-me")
HEADER_KEYS = ("涵蓋", "Tracker", "比對")
SEP = " | "


def parse_queue(text):
    """回 (tickets, errors)。tickets 是 [{id, state, title, reason, line}]，照檔內順序。"""
    tickets, errors, header, seen = [], [], {}, {}
    in_body = False
    lines = text.splitlines()
    if not lines or not lines[0].startswith("# "):
        errors.append("第 1 行：要是 `# <標題>`")
    for n, raw in enumerate(lines[1:], start=2):
        line = raw.rstrip()
        if not line:
            continue
        if line.startswith("## "):
            in_body = True
            continue
        if not in_body:
            key, sep, value = line.partition("：")
            if not sep or key not in HEADER_KEYS:
                errors.append(f"第 {n} 行：檔頭只能有 {'、'.join(k + '：' for k in HEADER_KEYS)}，讀到 {line!r}")
            elif key in header:
                errors.append(f"第 {n} 行：檔頭的 {key}： 寫了兩次")
            elif not value.strip():
                errors.append(f"第 {n} 行：{key}： 沒有值")
            elif key == "比對" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}|未比對", value.strip()):
                errors.append(f"第 {n} 行：比對： 要是 YYYY-MM-DD 或「未比對」，讀到 {value.strip()!r}")
            else:
                header[key] = value.strip()
            continue
        if not line.startswith("- "):
            errors.append(f"第 {n} 行：`## <線>` 底下只能是 `- ` 開頭的票，讀到 {line!r}")
            continue
        fields = [f.strip() for f in line[2:].split(SEP)]
        if len(fields) < 3 or len(fields) > 4 or not all(fields):
            errors.append(f"第 {n} 行：要是 `- <票號> | <狀態> | <標題>[ | <擋在哪或等誰>]`，欄位不能空，"
                          f"欄位裡的 ` | ` 改成 `／`；讀到 {len(fields)} 欄")
            continue
        tid, state, title = fields[:3]
        reason = fields[3] if len(fields) == 4 else ""
        if state not in STATES:
            errors.append(f"第 {n} 行：狀態只能是 {'、'.join(STATES)}，讀到 {state!r}")
            continue
        if state in NEEDS_REASON and not reason:
            errors.append(f"第 {n} 行：{state} 的票要有第四欄（擋在哪、等誰，或哪個 session 在做）")
            continue
        if tid in seen:
            errors.append(f"第 {n} 行：票號 {tid} 在第 {seen[tid]} 行已經出現過")
            continue
        seen[tid] = n
        tickets.append({"id": tid, "state": state, "title": title, "reason": reason, "line": n})
    for key in HEADER_KEYS:
        if key not in header:
            errors.append(f"檔頭缺 {key}：")
    return tickets, errors


def load_tracker(paths):
    """回 (tasks, errors)。tasks 是 [{id, custom_id, name}]，以 id 去重。"""
    tasks, errors, pages, wanted = {}, [], set(), []
    for path in paths:
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            errors.append(f"{path}：讀不了（{e}）")
            continue
        if isinstance(data, dict):
            items = data.get("tasks")
            if not isinstance(items, list):
                errors.append(f"{path}：物件要有 `tasks` 陣列")
                continue
            count = data.get("count")
            if count is not None and count != len(items):
                errors.append(f"{path}：`count` 是 {count}，`tasks` 有 {len(items)} 張，存檔時漏了或多了")
            if data.get("page") is not None:
                if type(data["page"]) is not int or data["page"] < 0:
                    errors.append(f"{path}：`page` 要是 0 以上的整數，讀到 {data['page']!r}")
                    continue
                pages.add(data["page"])
            if data.get("has_more"):
                wanted.append((path, data.get("next_page")))
        elif isinstance(data, list):
            items = data
        else:
            errors.append(f"{path}：要是 tracker 回應的物件（含 `tasks`）或票的陣列")
            continue
        for i, item in enumerate(items):
            tid = item.get("id") if isinstance(item, dict) else None
            if not isinstance(tid, str) or not tid:
                errors.append(f"{path}：第 {i + 1} 張票沒有字串的 `id`")
                continue
            custom = item.get("custom_id")
            name = item.get("name")
            tasks[tid] = {"id": tid, "custom_id": custom if isinstance(custom, str) and custom else None,
                          "name": name if isinstance(name, str) else ""}
    for path, nxt in wanted:
        if nxt not in pages:
            errors.append(f"{path}：`has_more` 是 true，沒有給第 {nxt} 頁的回應")
    for absent in sorted(set(range(max(pages, default=-1) + 1)) - pages):
        errors.append(f"給了第 {max(pages)} 頁，沒有給第 {absent} 頁的回應")
    return list(tasks.values()), errors


def diff(tickets, tasks):
    """回 (missing, extra)：missing 是 tracker 有而佇列檔沒有的 task，extra 是佇列檔有而 tracker 沒有的票。"""
    queued = {t["id"] for t in tickets}
    known = {k for task in tasks for k in (task["id"], task["custom_id"]) if k}
    missing = [task for task in tasks if task["id"] not in queued and task["custom_id"] not in queued]
    extra = [t for t in tickets if t["id"] not in known]
    return missing, extra


def main(argv=None):
    ap = argparse.ArgumentParser(description="檢查票佇列檔的格式；給 --tickets 時再與 tracker 的回應比對。")
    ap.add_argument("--queue", required=True, help="佇列檔路徑")
    ap.add_argument("--tickets", nargs="+", metavar="JSON",
                    help="tracker 回應存成的 JSON 檔，一頁一個；不給就只檢查格式")
    args = ap.parse_args(argv)

    try:
        text = Path(args.queue).read_text(encoding="utf-8")
    except (OSError, ValueError) as e:
        print(f"error: 讀不了佇列檔 {args.queue}（{e}）")
        return 2
    tickets, errors = parse_queue(text)
    tasks = []
    if args.tickets:
        tasks, tracker_errors = load_tracker(args.tickets)
        errors += tracker_errors
    if errors:
        for e in errors:
            print(f"error: {e}")
        print("沒有比對：先修正上面各項再跑。")
        return 2

    counts = "、".join(f"{s} {sum(t['state'] == s for t in tickets)}" for s in STATES)
    print(f"佇列檔：{len(tickets)} 張（{counts}）")
    if not args.tickets:
        return 0
    missing, extra = diff(tickets, tasks)
    print(f"tracker：{len(tasks)} 張（{len(args.tickets)} 個檔）")
    print(f"檔裡缺的票（tracker 有、佇列檔沒有）：{len(missing)}")
    for task in missing:
        print(f"- {task['custom_id'] or task['id']} | {task['name']}")
    print(f"檔裡多的票（佇列檔有、tracker 沒有）：{len(extra)}")
    for t in extra:
        print(f"- {t['id']} | {t['state']} | {t['title']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
