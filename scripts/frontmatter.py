"""給腳本讀的檔頭：第一行 `---` 到下一個 `---`，中間每行一個 `key: value`，值一律是字串。
不變量：收下的值要跟 YAML 讀出來的文字相同；巢狀、清單、引號、註解這類不支援的寫法報錯並指出行號，不猜。"""
import re

FENCE = "---"
# 這些開頭在 YAML 有別的意思（引號、清單、註解、anchor、多行字串……），當成普通文字讀會跟 YAML 不一樣
RESERVED = tuple("\"'[]{}#&*!|>%@`,~") + ("- ", "? ", ": ")


class FrontmatterError(ValueError):
    def __init__(self, line, message):
        super().__init__(f"第 {line} 行：{message}")


def parse(text, allowed):
    """回傳 {key: (值, 行號)}；開頭沒有 `---`（沒有 frontmatter）回 None；寫錯丟 FrontmatterError。"""
    lines = text.removeprefix("\ufeff").removesuffix("\n").split("\n")
    if lines[0].rstrip() != FENCE:
        first = next((i for i, line in enumerate(lines, 1) if line.strip()), 1)
        if lines[first - 1].strip() == FENCE:
            raise FrontmatterError(first, f"`{FENCE}` 要在檔案第一行、行首不空格，刪掉前面的空行或空白")
        return None
    fields = {}
    for no, raw in enumerate(lines[1:], 2):
        line = raw.rstrip(" \t\r")
        if line == FENCE:
            return fields
        m = re.fullmatch(r"([A-Za-z_][A-Za-z0-9_-]*):(?:[ \t]+(.*))?", line)
        if not m:
            raise FrontmatterError(no, f"不是 `key: value`：{line[:60]!r}；一行一個欄位、行首不空格、用半形冒號加一個空格，"
                                       f"不支援巢狀、清單、註解與空行；欄位寫完要有一行 `{FENCE}` 結尾")
        key, value = m.group(1), m.group(2) or ""
        if key not in allowed:
            raise FrontmatterError(no, f"不認得的欄位 {key!r}，只收 {'、'.join(allowed)}；其他內容寫在內文")
        if key in fields:
            raise FrontmatterError(no, f"{key} 重複，第 {fields[key][1]} 行已經有了，刪掉一行")
        if not value:
            raise FrontmatterError(no, f"{key} 是空的，在同一行的冒號後面補上值")
        if value.startswith(RESERVED) or value in ("-", "?") or not value.isprintable() or re.search(r"[ \t]#|:(?:[ \t]|$)", value):
            raise FrontmatterError(no, f"{key} 的值 {value[:60]!r} 用了不支援的寫法；直接寫文字，不加引號、清單、註解，值裡不放「: 」、tab 與全形空格")
        fields[key] = (value, no)
    raise FrontmatterError(1, f"frontmatter 沒有結尾，在最後一個欄位的下一行補 `{FENCE}`")
