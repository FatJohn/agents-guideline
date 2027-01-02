#!/usr/bin/env python3
"""Block commits and `gh` writes that put a private project name into this public repo.

`staged` (pre-commit) scans the path and content of every added, copied,
modified, renamed or type-changed file in the index; `message <file>`
(commit-msg) scans the commit message; `gh` reads a Claude Code PreToolUse JSON
on stdin (global/claude/hooks/block-gh-private-names.sh) and scans the title and
body that a Bash command is about to send to this clone's origin repo. A text
that only exists once the command runs cannot be scanned and is blocked; `gh`
exits 3 for a block so that a crash is never taken for one. The name list is kept outside the repo,
one string per line, matched case-insensitively; its path comes from
`git config privateNames.file`. When that is unset or the file is missing the
check passes with a one-line notice, because clones without the list must still
be able to commit. Output names list entries only by line number, never by text.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path

TAG = "private-names"
CONFIG_KEY = "privateNames.file"
# `git commit -v` appends the diff below this line; git strips it before committing.
SCISSORS = "# ------------------------ >8 ------------------------"


class CheckError(Exception):
    pass


def git(*args: str) -> bytes:
    result = subprocess.run(["git", *args], capture_output=True)
    if result.returncode != 0:
        raise CheckError(f"git {' '.join(args)} failed: {result.stderr.decode('utf-8', 'replace').strip()}")
    return result.stdout


def list_path() -> Path | None:
    result = subprocess.run(["git", "config", "--path", "--get", CONFIG_KEY], capture_output=True)
    value = result.stdout.decode("utf-8", "replace").strip()
    if result.returncode != 0 or not value:
        print(f"{TAG}: {CONFIG_KEY} is not set; check skipped (see docs/install.md)", file=sys.stderr)
        return None
    path = Path(value)
    if not path.is_file():
        print(f"{TAG}: list file not found: {path}; check skipped", file=sys.stderr)
        return None
    return path


def load_names(path: Path) -> list[tuple[int, str]]:
    names = []
    try:
        text = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as error:
        raise CheckError(f"list file {path} is not UTF-8 ({error}); save it as UTF-8") from None
    for number, line in enumerate(text.splitlines(), 1):
        entry = line.strip()
        if entry and not entry.startswith("#"):
            names.append((number, entry.casefold()))
    return names


def hits(text: str, names: list[tuple[int, str]]) -> list[tuple[int, int]]:
    """(line number in text, line number of the matching list entry)."""
    found = []
    for line_no, line in enumerate(text.splitlines(), 1):
        folded = line.casefold()
        for entry_no, entry in names:
            if entry in folded:
                found.append((line_no, entry_no))
    return found


def masked(path: str, names: list[tuple[int, str]]) -> str:
    """The path with every matching entry replaced by its list line number."""
    out, folded = list(path), path.casefold()
    if len(folded) != len(path):  # casefold changed lengths, offsets would not line up
        return "<path hidden>"
    for entry_no, entry in names:
        start = folded.find(entry)
        while start != -1:
            out[start:start + len(entry)] = [f"<list entry {entry_no}>"] + [""] * (len(entry) - 1)
            start = folded.find(entry, start + len(entry))
    return "".join(out)


def staged_findings(names: list[tuple[int, str]]) -> list[str]:
    raw = git("diff", "--cached", "--raw", "-z", "--no-renames", "--diff-filter=ACMRT")
    fields = raw.split(b"\0")
    findings = []
    for meta, path_bytes in zip(fields[0::2], fields[1::2]):
        new_mode, new_sha = meta.split()[1], meta.split()[3]
        path = path_bytes.decode("utf-8", "replace")
        shown = masked(path, names)
        for _, entry_no in hits(path, names):
            findings.append(f"  {shown}: file path (list entry line {entry_no})")
        if new_mode == b"160000":  # submodule commit, no blob to read
            continue
        content = git("cat-file", "blob", new_sha.decode()).decode("utf-8", "replace")
        for line_no, entry_no in hits(content, names):
            findings.append(f"  {shown}:{line_no} (list entry line {entry_no})")
    return findings


def message_findings(message_file: str, names: list[tuple[int, str]]) -> list[str]:
    text = Path(message_file).read_text(encoding="utf-8", errors="replace")
    text = text.split("\n" + SCISSORS, 1)[0]
    return [f"  commit message line {line_no} (list entry line {entry_no})" for line_no, entry_no in hits(text, names)]


# --- `gh` mode: enough shell to know which text a Bash command hands to gh ---
#
# parse() returns a list of Command, "(" and ")". A word is a list of parts:
# str (literal), ("var", name), ("sub", commands) or ("unknown",). Evaluating a
# word gives (text, known); an unknown part leaves a placeholder that is the same
# each time, so `cat > "$F" <<EOF` and `--body-file "$F"` still match.

BLANK, META = " \t", " \t\n;|&()<>"
ASSIGN = re.compile(r"([A-Za-z_]\w*)\+?=")
VAR = re.compile(r"\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})")
REDIRECT = re.compile(r"<<<|<<-?|<>|<&|>>|>&|>\||[<>]")


class Command:
    def __init__(self) -> None:
        self.words: list[list] = []
        self.redirects: list[list] = []  # [operator, fd, word]; a heredoc's word is its body


class Parser:
    def __init__(self, text: str) -> None:
        self.s, self.i = text, 0

    def parse(self, nested: bool = False) -> list:
        """Commands up to the end of the text, or to the ")" that closes a nested one."""
        s, out, cmd, pending, depth = self.s, [], Command(), [], 0
        while self.i < len(s):
            c = s[self.i]
            redirect = re.compile(r"(\d*|&)(?=[<>])").match(s, self.i)
            if c in BLANK or s.startswith("\\\n", self.i):
                self.i += 1 if c in BLANK else 2
            elif c == "#":
                self.i = self.find("\n")
            elif redirect and s[redirect.end():redirect.end() + 2] not in ("<(", ">("):
                self.i = redirect.end()
                self.redirect(cmd, redirect.group(1), pending)
            elif c in "\n;|&()":
                self.i += 1
                out.append(cmd)
                cmd = Command()
                if c == "\n":
                    for item, strip, quoted, end in pending:
                        item[2] = self.heredoc(strip, quoted, end)
                    pending = []
                elif c == "(":
                    depth += 1
                    out.append(c)
                elif c == ")":
                    if depth == 0 and nested:
                        return out
                    depth = max(depth - 1, 0)
                    out.append(c)
            else:
                cmd.words.append(self.word())
        out.append(cmd)
        return out

    def find(self, what: str) -> int:
        at = self.s.find(what, self.i)
        return len(self.s) if at < 0 else at

    def redirect(self, cmd: Command, fd: str, pending: list) -> None:
        op = REDIRECT.match(self.s, self.i).group()
        self.i += len(op)
        while self.s[self.i:self.i + 1] in (" ", "\t"):
            self.i += 1
        start = self.i
        item = [op, fd, self.word()]
        cmd.redirects.append(item)
        if op in ("<<", "<<-"):
            raw = self.s[start:self.i]
            end = re.sub(r"[\\'\"]", "", raw)
            pending.append((item, op == "<<-", end != raw, end))

    def heredoc(self, strip: bool, quoted: bool, end: str) -> list:
        lines = []
        while self.i < len(self.s):
            stop = self.find("\n")
            line = self.s[self.i:stop]
            self.i = stop + 1
            if strip:
                line = line.lstrip("\t")
            if line == end:
                break
            lines.append(line + "\n")
        text = "".join(lines)
        return [text] if quoted else Parser(text).quoted(None)

    def word(self) -> list:
        s, parts = self.s, []
        while self.i < len(s):
            c = s[self.i]
            if s[self.i:self.i + 2] in ("<(", ">("):
                self.i += 2
                self.parse(nested=True)
                parts.append(("unknown",))
            elif c == "(" and parts and isinstance(parts[-1], str) and parts[-1].endswith("="):
                self.i += 1  # array assignment
                self.parse(nested=True)
                parts.append(("unknown",))
            elif c in META:
                break
            elif c == "'":
                self.i += 1
                stop = self.find("'")
                parts.append(s[self.i:stop])
                self.i = stop + 1
            elif c == '"' or s.startswith('$"', self.i):
                self.i += 1 if c == '"' else 2
                parts += self.quoted('"')
            elif s.startswith("$'", self.i):
                body = re.compile(r"\$'((?:[^'\\]|\\.)*)'?", re.S).match(s, self.i)
                self.i = body.end()
                simple = re.sub(r"\\([nt\\'\"])", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), body[1])
                parts.append(("unknown",) if re.search(r"\\[^nt\\'\"]", body[1]) else simple)
            elif c == "\\":
                if s[self.i + 1:self.i + 2] != "\n":
                    parts.append(s[self.i + 1:self.i + 2])
                self.i += 2
            elif c in "$`":
                parts.append(self.expansion())
            elif c == "~" and s[self.i + 1:self.i + 2] in ("/", "", *META) and (
                not parts or (len(parts) == 1 and isinstance(parts[0], str) and ASSIGN.fullmatch(parts[0]))
            ):
                self.i += 1
                parts.append(("var", "HOME"))
            else:
                plain = re.compile(r"[^\s;|&()<>'\"\\$`~]+|.", re.S).match(s, self.i)
                self.i = plain.end()
                parts.append(plain.group())
        return parts

    def quoted(self, closer: str | None) -> list:
        """Double-quoted text up to the closer, or a whole unquoted heredoc body (closer None)."""
        s, parts = self.s, []
        while self.i < len(s) and s[self.i] != closer:
            c, after = s[self.i], s[self.i + 1:self.i + 2]
            if c == "\\":
                if after in ("$", "`", "\\") or after == closer:
                    parts.append(after)
                elif after != "\n":
                    parts.append(c + after)
                self.i += 2
            elif c in "$`":
                parts.append(self.expansion())
            else:
                plain = re.compile(r'[^"\\$`]+|.', re.S).match(s, self.i)
                self.i = plain.end()
                parts.append(plain.group())
        self.i += 1
        return parts

    def expansion(self):
        """One part for the $... or `...` at the cursor."""
        s, name = self.s, VAR.match(self.s, self.i)
        if name:
            self.i = name.end()
            return ("var", name[1] or name[2])
        if s[self.i] == "`":
            self.i += 1
            body = re.compile(r"((?:[^`\\]|\\.)*)`?", re.S).match(s, self.i)
            self.i = body.end()
            return ("sub", Parser(re.sub(r"\\([`$\\])", r"\1", body[1])).parse())
        if s.startswith("$((", self.i):
            self.i = self.find("))") + 2
            return ("unknown",)
        if s.startswith("$(", self.i):
            self.i += 2
            return ("sub", self.parse(nested=True))
        if s.startswith("${", self.i):
            self.i = self.find("}") + 1
            return ("unknown",)
        self.i += 1
        if s[self.i:self.i + 1] and s[self.i] in "0123456789@*#?$!-":
            self.i += 1
            return ("unknown",)
        return "$"


WRAPPERS = {"env", "command", "nohup", "exec", "time", "if", "then", "elif", "else", "while", "until", "do", "!", "{"}
ISSUE_ACTIONS = {"create", "new", "edit", "comment", "close", "reopen"}
ACTIONS = {"issue": ISSUE_ACTIONS, "pr": ISSUE_ACTIONS | {"review"}}
TEXT_FLAGS = {"--title": "title", "-t": "title", "--body": "body", "-b": "body", "--body-file": "file", "-F": "file",
              "--repo": "repo", "-R": "repo"}
URL = re.compile(r"https?://[^/\s]+/([^/\s]+/[^/\s]+)/(?:issues|pull)/\d+")
CANNOT_READ = "cannot be read before the command runs"


def repo_key(value: str) -> str:
    """owner/name in lower case, from a remote URL or a --repo value."""
    return "/".join(re.split(r"[/:]", value.strip().rstrip("/").removesuffix(".git"))[-2:]).lower()


class Shell:
    """Walks the commands in order, tracking literal variables, `cd` and files written on the way."""

    def __init__(self, cwd: str, findings: list[str]) -> None:
        self.cwd = self.repo_dir = cwd  # repo_dir: the last directory known to exist
        self.findings = findings
        self.vars: dict[str, tuple[str, bool]] = {}
        self.files: dict[str, tuple[str, bool]] = {}
        self.edits: list[str] = []  # commands that may rewrite a file they name

    def child(self) -> Shell:
        other = Shell(self.cwd, self.findings)
        other.repo_dir, other.vars, other.files = self.repo_dir, dict(self.vars), dict(self.files)
        other.edits = list(self.edits)
        return other

    def value(self, word: list) -> tuple[str, bool]:
        text, known = "", True
        for part in word:
            if isinstance(part, str):
                text += part
                continue
            got, ok = f"\0{id(part)}\0", False
            if part[0] == "var":
                env = os.environ.get(part[1])
                got, ok = self.vars.get(part[1]) or ((f"\0{part[1]}\0", False) if env is None else (env, True))
            elif part[0] == "sub":
                printed = self.child().run(part[1])
                if printed is not None:
                    got, ok = printed[0].rstrip("\n"), printed[1]
            text, known = text + got, known and ok
        return text, known

    def path(self, text: str) -> str:
        return os.path.normpath(os.path.join(self.cwd, text))

    def read(self, text: str, known: bool) -> tuple[str, bool]:
        path = self.path(text)
        if path in self.files:
            return self.files[path]
        edited = any(os.path.basename(path) in e for e in self.edits)
        if known and not edited and "\0" not in path and os.path.isfile(path):
            try:
                return Path(path).read_text(encoding="utf-8", errors="replace"), True
            except OSError:
                pass
        return "", False

    def stdin(self, cmd: Command, files: bool = False) -> tuple[str, bool]:
        """Text a heredoc or here-string feeds in; with files, also `< file`."""
        for op, fd, word in reversed(cmd.redirects):
            if fd in ("", "0") and op in ("<<", "<<-", "<<<"):
                return self.value(word)
            if fd in ("", "0") and op == "<":
                return self.read(*self.value(word)) if files else ("", False)
        return "", False

    def output(self, cmd: Command, words: list[tuple[str, bool]]) -> tuple[str, bool]:
        """What a command prints, for the few commands used to hand over a text."""
        if not words:
            return self.stdin(cmd, files=True)
        name, args = words[0][0], words[1:]
        if name in ("cat", "tee"):
            sources = [a for a in args if a[0] != "-"] if name == "cat" else []
            texts = [self.read(*a) for a in sources] or [self.stdin(cmd, files=True)]
        elif name in ("echo", "printf"):
            texts = args
        else:
            return "", False
        return " ".join(t for t, _ in texts), all(ok for _, ok in texts)

    def run(self, commands: list) -> tuple[str, bool] | None:
        """Checks every gh write; returns what the commands print when there is exactly one."""
        saved, printed = [], []
        for cmd in commands:
            if cmd == "(":
                saved.append((self.cwd, self.repo_dir))
            elif cmd == ")":
                if saved:
                    self.cwd, self.repo_dir = saved.pop()
            elif cmd.words or cmd.redirects:
                printed.append(self.command(cmd))
        return printed[0] if len(printed) == 1 else None

    def command(self, cmd: Command) -> tuple[str, bool]:
        words = [self.value(w) for w in cmd.words]
        local = {}
        while words:
            text, known = words[0]
            assign = ASSIGN.match(text)
            if assign:
                local[assign[1]] = (text[assign.end():], known and "+=" not in assign[0])
            elif text == "timeout":
                words.pop(0)
            elif text not in WRAPPERS:
                break
            words[:1] = []
        name = os.path.basename(words[0][0]) if words else ""
        if not words:
            self.vars.update(local)
        elif name in ("export", "local", "declare", "readonly", "typeset"):
            for text, known in words[1:]:
                assign = ASSIGN.match(text)
                if assign:
                    self.vars[assign[1]] = (text[assign.end():], known)
        elif name == "for" and len(words) > 2:
            # All the values at once: enough to scan, and never the path of a file.
            self.vars[words[1][0]] = ("\n".join(t for t, _ in words[3:]), all(ok for _, ok in words[3:]))
        elif name == "cd":
            self.change_dir([w for w in words[1:] if not w[0].startswith("-")])
        elif name in ("bash", "sh", "zsh", "eval"):
            code = [w[0] for w in words[1:]]
            if name != "eval":
                at = next((i for i, w in enumerate(code) if re.fullmatch(r"-\w*c", w)), len(code))
                code = code[at + 1:at + 2]
            self.child().run(Parser(" ".join(code)).parse())
        elif name == "gh":
            self.gh(cmd, words[1:], local)
        args = [w[0] for w in words[1:]]
        if (
            name in ("cp", "mv")
            or (name in ("sed", "perl") and any(re.match(r"-\w*i", a) for a in args))
            or (re.match(r"python|node|ruby|perl", name) and (not args or {"-", "-c", "-e"} & set(args)))
        ):
            edit = " ".join(args) + self.stdin(cmd)[0]
            self.edits.append(edit)
            self.files.update({p: ("", False) for p in self.files if os.path.basename(p) in edit})
        printed = self.output(cmd, words)
        targets = [(op, self.value(w)[0]) for op, fd, w in cmd.redirects if fd in ("", "1", "&") and op in (">", ">>", ">|")]
        if name == "tee":
            targets += [(">>" if words[1][0] == "-a" else ">", t) for t, _ in words[1:] if not t.startswith("-")]
        for op, target in targets:
            old = self.read(target, True) if op == ">>" else ("", True)
            self.files[self.path(target)] = (old[0] + printed[0], old[1] and printed[1])
        return printed

    def change_dir(self, args: list[tuple[str, bool]]) -> None:
        self.cwd = self.path(args[0][0] if args else os.path.expanduser("~"))
        if os.path.isdir(self.cwd):
            self.repo_dir = self.cwd

    def gh(self, cmd: Command, words: list[tuple[str, bool]], local: dict) -> None:
        group = words[0][0] if words else ""
        flags: list[tuple[str, tuple[str, bool]]] = []
        plain: list[str] = []
        i, after_flag = 1, False
        while i < len(words):
            text, known = words[i]
            i += 1
            if not text.startswith("-") or text == "-":
                if not after_flag:
                    plain.append(text)
                after_flag = False
                continue
            action = plain[0] if plain else ""
            kinds = TEXT_FLAGS | ({"--comment": "comment", "-c": "comment"} if action in ("close", "reopen") else {})
            after_flag = "=" not in text
            if text.startswith("--"):
                flag, eq, rest = text.partition("=")
            else:  # a cluster such as -cb: leading flags without a value, then one that may take it
                switches = "acr" if action == "review" else "defw"
                cluster = text[1:].lstrip(switches)
                flag, rest = "-" + cluster[:1], cluster[1:]
                eq, rest = rest, rest.removeprefix("=")
            if flag in kinds:
                value = (rest, known) if eq else words[i] if i < len(words) else ("", True)
                i += 0 if eq else 1
                after_flag = False
                flags.append((kinds[flag], value))
        if group not in ACTIONS or not plain or plain[0] not in ACTIONS[group]:
            return
        repos = [v for k, v in flags if k == "repo"][-1:]
        repos = repos or [(m[1], True) for m in map(URL.match, plain[1:2]) if m]
        env = local.get("GH_REPO") or self.vars.get("GH_REPO") or (os.environ.get("GH_REPO", ""), True)
        repos = repos or [env] * bool(env[0])
        os.chdir(self.repo_dir)
        remote = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout
        if repos and repos[0][1] and repo_key(repos[0][0]) != repo_key(remote):
            return
        path = list_path()
        if path is None:
            return
        names = load_names(path)
        for kind, (text, known) in flags:
            if kind == "repo":
                continue
            label = kind
            if kind == "file":
                label = "body"
                text, known = self.stdin(cmd) if text in ("-", "/dev/stdin") else self.read(text, known)
            self.findings += [f"  {label} line {n} (list entry line {entry})" for n, entry in hits(text, names)]
            if not known:
                self.findings.append(f"  {label}: {CANNOT_READ}")


def check_gh(raw: bytes) -> int:
    data = json.loads(raw)
    if data.get("tool_name") != "Bash":
        return 0
    findings: list[str] = []
    try:
        Shell(data.get("cwd") or os.getcwd(), findings).run(Parser(data["tool_input"]["command"]).parse())
    except CheckError as error:
        findings.append(f"  {error}")
    if not findings:
        return 0
    print(f"{TAG}: gh blocked before sending; this repo is public and GitHub keeps the edit history", file=sys.stderr)
    print("\n".join(dict.fromkeys(findings)), file=sys.stderr)
    if any("list entry" in f for f in findings):
        print(
            f"{TAG}: replace the private project name with a codename"
            " (.claude/skills/maintain-guideline/SKILL.md §3), then run it again",
            file=sys.stderr,
        )
    if any(CANNOT_READ in f for f in findings):
        print(
            f"{TAG}: a pipe, `< file`, a command's output or a file made by this same command cannot be checked;"
            " write the text to a file in an earlier call and pass --body-file <path>, or use a heredoc:"
            " --body-file - <<'EOF'",
            file=sys.stderr,
        )
    return 3


def main(argv: list[str]) -> int:
    if argv == ["gh"]:
        return check_gh(sys.stdin.buffer.read())
    if not argv or argv[0] not in {"staged", "message"} or (argv[0] == "message") != (len(argv) == 2):
        print(f"usage: {Path(sys.argv[0]).name} staged | message <file> | gh < hook.json", file=sys.stderr)
        return 2
    path = list_path()
    if path is None:
        return 0
    try:
        names = load_names(path)
        findings = staged_findings(names) if argv[0] == "staged" else message_findings(argv[1], names)
    except CheckError as error:
        print(f"{TAG}: commit blocked: {error}", file=sys.stderr)
        return 1
    if not findings:
        return 0
    what = "staged files contain" if argv[0] == "staged" else "the commit message contains"
    print(f"{TAG}: commit blocked: {what} a private project name from {path}", file=sys.stderr)
    print("\n".join(findings), file=sys.stderr)
    print(
        f"{TAG}: replace it with a codename (.claude/skills/maintain-guideline/SKILL.md §3), then commit again",
        file=sys.stderr,
    )
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
