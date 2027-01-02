#!/usr/bin/env python3
"""Block commits and `gh` writes that put a private project name into this public repo.

`staged` (pre-commit) scans the path and content of every added, copied,
modified, renamed or type-changed file in the index; `message <file>`
(commit-msg) scans the commit message; `gh` reads a Claude Code PreToolUse JSON
on stdin (global/claude/hooks/block-gh-private-names.sh) and scans the title and
body that a Bash command is about to send to this repo, from any directory: a
target that is not the origin of the directory it runs in is compared with the
origin of the checkout this script is in, and that checkout's list is used. A
text that only exists once the command runs cannot be scanned and is blocked;
`gh` exits 3 for a block so that a crash is never taken for one. The name list
is kept outside the repo, one string per line, matched case-insensitively; its
path comes from `git config privateNames.file`. When that is unset or the file is missing the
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
CHECKOUT = Path(__file__).resolve().parent.parent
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
# str (literal), ("var", name), ("sub", commands), ("unknown",) or ("many",) for "$@" and arrays. Evaluating a
# word gives (text, known); an unknown part leaves a placeholder that is the same
# each time, so `cat > "$F" <<EOF` and `--body-file "$F"` still match.

BLANK, META = " \t", " \t\n;|&()<>"
ASSIGN = re.compile(r"([A-Za-z_]\w*)\+?=")
VAR = re.compile(r"\$(?:([A-Za-z_]\w*)|\{([A-Za-z_]\w*)\})")
ARITHMETIC = re.compile(r"\(\((?:(?!\)\)|\bgh\b).)*\)\)", re.S)
REDIRECT = re.compile(r"<<<|<<-?|<>|<&|>>|>&|>\||[<>]")


class Command:
    def __init__(self) -> None:
        self.end = ""  # the operator after it: one of \n ; | & ( ) or "&&", "||"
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
            elif c == "(" and not cmd.words and ARITHMETIC.match(s, self.i):
                self.i = ARITHMETIC.match(s, self.i).end()
            elif c in "\n;|&()":
                cmd.end = c * 2 if c in "|&" and s.startswith(c * 2, self.i) else c
                self.i += len(cmd.end)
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
            start, self.i = self.i, self.find("}") + 1
            return ("many",) if re.search(r"\[[@*]\]|^\$\{[@*]", s[start:self.i]) else ("unknown",)
        self.i += 1
        if s[self.i:self.i + 1] and s[self.i] in "0123456789@*#?$!-":
            self.i += 1
            return ("many",) if s[self.i - 1] in "@*" else ("unknown",)
        return "$"


KEYWORDS = {"if", "then", "elif", "else", "while", "until", "do", "!", "{"}
WRAPPERS = {"env", "command", "nohup", "exec", "time", "timeout", "xargs", "sudo", "nice", "caffeinate"}
SHELLS = {"bash", "sh", "zsh"}
# Commands that only read the files they name; after any other one, a file it names counts as rewritten.
READERS = {"", "[", "[[", "cat", "cd", "cmp", "diff", "echo", "export", "file", "for", "gh", "grep", "head", "ls", "mkdir",
           "printf", "rg", "stat", "tail", "test", "wc"}
GIT_READERS = {"add", "commit", "diff", "fetch", "log", "push", "rev-parse", "show", "status"}
ISSUE_ACTIONS = {"create", "new", "edit", "comment", "close", "reopen"}
ACTIONS = {"issue": ISSUE_ACTIONS, "pr": ISSUE_ACTIONS | {"review", "revert"}}
TEXT_FLAGS = {"--title": "title", "-t": "title", "--body": "body", "-b": "body", "--body-file": "file", "-F": "file",
              "--repo": "repo", "-R": "repo"}
URL = re.compile(r"https?://[^/\s]+/([^/\s]+/[^/\s]+)/(?:issues|pull)/\d+")
REPO_URL = re.compile(r"https?://[^/\s]+/([^/\s]+/[^/\s]+)/(?:issues|pull)/")  # the number may be unreadable
# A path from the start of a word to the end of the searched text.
LOCAL_PATH = re.compile(r"""(?:^|[\s=;|&(<>])['"]?(?:\.\.?|~[\w.-]*|\$HOME|\$PWD|\$\{HOME\}|\$\{PWD\})?/[^\s'"`=;|&()<>]*\Z""")
# The first part of a longer owner name; `${R-` and `\n` before an owner are not.
LONGER_OWNER = re.compile(r"""(?:^|[\s'"=/@:])[A-Za-z0-9][\w.-]*\Z""")
NOT_TEXT = re.compile(r"(?:-R|--repo)[ =]\S+|GH_REPO=\S+|(?:~|\$\w+|\$\{\w+\}|\.{1,2})?/[^\s'\"`;]*")
CANNOT_READ = "cannot be read before the command runs"


def repo_key(value: str) -> str:
    """owner/name in lower case, from a remote URL or a --repo value."""
    return "/".join(re.split(r"[/:]", value.strip().rstrip("/").removesuffix(".git"))[-2:]).lower()


def target_key(value: str) -> str:
    """repo_key of an issue or PR URL or a --repo value. Each loop value after the first still has its NAME=, --repo= or -R in front."""
    return repo_key(re.split("/(?:issues|pull)/", re.sub(r"^(?:[^:/]*=|-\w*?R)", "", value))[0])


def names_repo(command: str, key: str) -> bool:
    """Whether owner/name stands anywhere in the command. Only what is certainly something else is left out: a longer
    name, and a path from /, ~, ., $HOME or $PWD. Anything in doubt counts."""
    found = re.finditer(rf"{re.escape(key)}(?![\w-]|\.(?!git\b)\w)", command, re.I)
    return any(not any(other.search(command, 0, m.start()) for other in (LOCAL_PATH, LONGER_OWNER)) for m in found)


def origin_key() -> str:
    remote = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout
    return repo_key(remote)


class Shell:
    """Walks the commands in order, tracking literal variables, `cd` and files written on the way.

    Whatever it is not sure of must come out as "not known", which blocks, never as clean.
    """

    def __init__(self, raw: str, cwd: str, findings: list[str]) -> None:
        self.raw, self.findings = raw, findings
        self.dirs = [cwd]  # where the shell may be by now; the last one is the most likely
        self.previous_dir = cwd
        self.vars: dict[str, tuple[str, bool]] = {}
        self.loops: dict[str, list[tuple[str, bool]]] = {}
        self.files: dict[str, tuple[str, bool]] = {}
        self.edits: list[str] = []  # commands that may rewrite a file they name
        self.depth = 0  # inside if, for, while, until, case or { }

    def child(self) -> Shell:
        """A subshell: its own variables and directory, the same files."""
        other = Shell(self.raw, "", self.findings)
        other.files, other.edits = self.files, self.edits
        other.restore(self.state())
        return other

    def state(self) -> tuple:
        return list(self.dirs), self.previous_dir, dict(self.vars), dict(self.loops)

    def restore(self, state: tuple) -> None:
        self.dirs, self.previous_dir, self.vars, self.loops = state

    def value(self, word: list) -> tuple[str, bool]:
        for part in word:
            if not isinstance(part, str) and part[0] == "var" and part[1] in self.loops:
                return self.each_value(part[1], word)
        text, known = "", True
        for part in word:
            if isinstance(part, str):
                text += part
                continue
            got, ok = f"\0{part[0]}{id(part)}\0", False
            if part[0] == "var" and part[1] == "PWD":
                got, ok = self.dirs[-1], len(self.dirs) == 1
            elif part[0] == "var":
                env = os.environ.get(part[1])
                got, ok = self.vars.get(part[1]) or ((f"\0{part[1]}\0", False) if env is None else (env, True))
            elif part[0] == "sub":
                printed = self.child().run(part[1])
                if printed is not None:
                    got, ok = printed[0].rstrip("\n"), printed[1]
            text, known = text + got, known and ok
        return text, known

    def each_value(self, name: str, word: list) -> tuple[str, bool]:
        """The word once per loop value, one per line: enough to scan, never the path of a file."""
        values, saved = self.loops.pop(name), self.vars.get(name)
        results = []
        for self.vars[name] in values:
            results.append(self.value(word))
        self.loops[name] = values
        if saved:
            self.vars[name] = saved
        return "\n".join(t for t, _ in results), all(ok for _, ok in results)

    def path(self, text: str, base: str | None = None) -> str:
        return os.path.normpath(os.path.join(self.dirs[-1] if base is None else base, text))

    def read(self, text: str, known: bool) -> tuple[str, bool]:
        texts, found = [], False
        for base in self.dirs:
            path, found = self.path(text, base), False
            if path in self.files:
                got, found = self.files[path]
                texts.append(got)
            elif known and "\0" not in path and not self.edited(path) and os.path.isfile(path):
                try:
                    texts.append(Path(path).read_text(encoding="utf-8", errors="replace"))
                    found = True
                except OSError:
                    pass
        return "\n".join(dict.fromkeys(texts)), found

    def edited(self, path: str) -> bool:
        return any(os.path.basename(path) in e for e in self.edits)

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
            sources = [a for a in args if a[0] == "-" or a[0][:1] != "-"] if name == "cat" else []
            texts = [self.stdin(cmd, files=True) if a[0] == "-" else self.read(*a) for a in sources or [("-", True)]]
        elif name == "echo":
            texts = args
        elif name == "printf" and args:
            pieces = args[0][0].split("%s")
            if "%" in "".join(pieces) or len(args) != len(pieces):
                return "", False
            filled = "".join(p + a for p, (a, _) in zip(pieces, [*args[1:], ("", True)]))
            return filled, all(ok for _, ok in args)
        else:
            return "", False
        return " ".join(t for t, _ in texts), all(ok for _, ok in texts)

    def run(self, commands: list) -> tuple[str, bool] | None:
        """Checks every gh write; returns what the commands print when there is exactly one."""
        saved, printed, before = [], [], ""
        for cmd in commands:
            if cmd == "(":
                saved.append(self.state())
            elif cmd == ")":
                if saved:
                    self.restore(saved.pop())
            else:
                if cmd.words or cmd.redirects:
                    # Runs for certain, in this shell: not after && or ||, not in a pipe or a block.
                    sure = before not in ("&&", "||", "|") and cmd.end != "|"
                    printed.append(self.command(cmd, sure))
                elif cmd.end == "\n":
                    continue  # a line break after an operator does not end it
                before = cmd.end
        return printed[0] if len(printed) == 1 else None

    def command(self, cmd: Command, sure: bool) -> tuple[str, bool]:
        words = [self.value(w) for w in cmd.words]
        first = words[0][0] if words else ""
        self.depth += (first in ("if", "for", "while", "until", "case", "{")) - (first in ("fi", "done", "esac", "}"))
        sure = sure and self.depth == 0
        local, piped_args = {}, False
        while words:
            text, known = words[0]
            assign = ASSIGN.match(text)
            if assign:
                local[assign[1]] = (text[assign.end():], known and "+=" not in assign[0])
            elif text in WRAPPERS:
                # Options of the wrapper may take values: jump to the command that matters here.
                at = next((i for i, w in enumerate(words) if os.path.basename(w[0]) in {"gh", *SHELLS}), 0)
                if not at:
                    break
                piped_args = piped_args or text == "xargs"
                local.update({m[1]: (w[0][m.end():], w[1]) for w in words[1:at] if (m := ASSIGN.match(w[0]))})
                words[:at - 1] = []
            elif text not in KEYWORDS:
                break
            words[:1] = []
        name = os.path.basename(words[0][0]) if words else ""
        args = [w[0] for w in words[1:]]
        if not words:
            self.assign(local, sure)
        elif name in ("export", "local", "declare", "readonly", "typeset"):
            self.assign({m[1]: (t[m.end():], ok) for t, ok in words[1:] if (m := ASSIGN.match(t))}, sure)
        elif name == "for" and args:
            self.loops[args[0]] = words[3:]
        elif name in ("cd", "pushd", "popd"):
            self.change_dir(name, args, sure)
        elif name in SHELLS or name == "eval":
            self.nested(cmd, name, args)
        elif name == "gh":
            if piped_args:  # xargs fills in {} and appends words
                words = [(t, ok and "{}" not in t) for t, ok in words]
            self.gh(cmd, words[1:], local)
        if not (name in READERS or name == "git" and next((a for a in args if a[:1] != "-"), "") in GIT_READERS):
            edit = " ".join([name, *args, self.stdin(cmd)[0]])
            self.edits.append(edit)
            self.files.update({p: ("", False) for p in self.files if os.path.basename(p) in edit})
        printed = self.output(cmd, words)
        targets = []
        for op, fd, word in cmd.redirects:
            target = self.value(word)[0]
            if fd in ("", "1", "&") and op in (">", ">>", ">|") or op == ">&" and not re.fullmatch(r"\d+|-", target):
                targets.append((op, target))
        if name == "tee":
            targets += [(">>" if args[0] == "-a" else ">", a) for a in args if not a.startswith("-")]
        for op, target in targets:
            old = self.read(target, True) if op == ">>" else ("", True)
            self.files[self.path(target)] = (old[0] + printed[0], old[1] and printed[1])
        return printed

    def assign(self, new: dict[str, tuple[str, bool]], sure: bool) -> None:
        for name, (text, known) in new.items():
            old = self.vars.get(name)
            if old and not sure:  # may not have run: either value is possible
                text, known = old[0] + "\n" + text, False
            self.vars[name] = (text, known)
            self.loops.pop(name, None)

    def change_dir(self, name: str, args: list[str], sure: bool) -> None:
        back = name == "popd" or "-" in args
        args = [a for a in args if not a.startswith("-")]
        target = self.previous_dir if back else self.path(args[0] if args else os.path.expanduser("~"))
        self.previous_dir = self.dirs[-1]
        if sure and name == "cd" and not back and os.path.isdir(target):
            self.dirs = []
        self.dirs = [d for d in self.dirs if d != target] + [target]

    def nested(self, cmd: Command, name: str, args: list[str]) -> None:
        """bash -c TEXT, bash <<EOF and eval TEXT."""
        at = next((i for i, a in enumerate(args) if re.fullmatch(r"-\w*c", a)), None)
        if name == "eval":
            code = " ".join(args)
        elif at is not None:
            code = " ".join(args[at + 1:at + 2])
        else:
            code = self.stdin(cmd)[0]
        self.child().run(Parser(code).parse())

    def gh(self, cmd: Command, words: list[tuple[str, bool]], local: dict) -> None:
        flags: list[tuple[str, tuple[str, bool]]] = []
        plain: list[str] = []
        after_flags: list[str] = []
        unread = any("\0many" in text for text, _ in words)
        i, after_flag = 0, False
        while i < len(words):
            text, known = words[i]
            i += 1
            if not text.startswith("-") or text == "-":
                if not after_flag or len(plain) < 2 and text in {*ACTIONS, *ACTIONS["pr"]}:
                    plain.append(text)
                else:
                    after_flags.append(text)
                after_flag = False
                continue
            action = plain[1] if len(plain) > 1 else ""
            kinds = TEXT_FLAGS | ({"--comment": "comment", "-c": "comment"} if action in ("close", "reopen") else {})
            if plain[:2] in (["pr", "create"], ["pr", "new"]):
                kinds |= {"--template": "file", "-T": "file"}
            after_flag = "=" not in text
            if text.startswith("--"):
                flag, eq, rest = text.partition("=")
            else:  # a cluster such as -cb: leading flags without a value, then one that may take it
                switches = "acr" if action == "review" else "defw"
                cluster = text[1:].lstrip(switches)
                unread = unread or action in ("create", "new") and "f" in text[1:len(text) - len(cluster)]
                flag, rest = "-" + cluster[:1], cluster[1:]
                eq, rest = rest, rest.removeprefix("=")
            if flag in kinds:
                value = (rest, known) if eq else words[i] if i < len(words) else ("", False)
                i += 0 if eq else 1
                after_flag = False
                flags.append((kinds[flag], value))
            elif flag.startswith("--fill") or flag == "--recover" or re.search(r"\s", flag):
                unread = True  # commit messages, a saved draft, or several words in one variable
        if not plain or plain[0] not in ACTIONS or not ACTIONS[plain[0]] & set(plain[1:2]):
            return
        repos = [v for k, v in flags if k == "repo"][-1:]
        given = repos[:]
        repos = repos or [(m[1], True) for m in map(URL.match, plain[2:3]) if m]
        env = local.get("GH_REPO") or self.vars.get("GH_REPO") or (os.environ.get("GH_REPO", ""), True)
        repos = repos or [env] * bool(env[0])
        # Every repo this may write to; "" is the origin of the current directory. A word holds several values
        # after a loop or an uncertain assignment, and a URL after a flag may be that flag's value or the target.
        targets = " ".join(plain[2:] or after_flags * (plain[1] not in ("create", "new"))).split()
        maybe = set(map(target_key, targets))
        if given or not plain[2:] or not all(map(REPO_URL.match, targets)):
            maybe |= set(map(target_key, (given or [env])[0][0].split() or [""]))
        names = self.names_for(repos[0] if repos else None, maybe)
        if names is None:
            return
        found = []
        for kind, (text, known) in flags:
            if kind == "repo":
                continue
            label = kind
            if kind == "file":
                label = "body"
                text, known = self.stdin(cmd) if text in ("-", "/dev/stdin") else self.read(text, known)
            found += [f"  {label} line {n} (list entry line {entry})" for n, entry in hits(text, names)]
            if not known:
                found.append(f"  {label}: {CANNOT_READ}")
        if unread:
            found.append(f"  title or body: {CANNOT_READ}")
        # Safety net for shell this class misreads: the name is in the command itself, outside paths and --repo.
        rest = NOT_TEXT.sub("", self.raw)
        self.findings += found or [f"  command line {n} (list entry line {entry})" for n, entry in hits(rest, names)]

    def names_for(self, repo: tuple[str, bool] | None, maybe: set[str]) -> list[tuple[int, str]] | None:
        """The name list of the first possible directory whose origin is the target, plus the one of
        CHECKOUT when its origin may be a target or the command names it anywhere; None without either."""
        names, origins = None, set()
        for base in filter(os.path.isdir, reversed(self.dirs)):
            os.chdir(base)
            origin = origin_key()
            origins.add(origin)
            if names is not None or repo and repo[1] and repo_key(repo[0]) != origin:
                continue
            path = list_path()
            if path is not None:
                names = load_names(path)
        os.chdir(CHECKOUT)
        origin = origin_key()
        # Naming this repo is enough: a way of giving the target that this class misreads must not pass unnoticed.
        if origin and (origin in (maybe | origins if "" in maybe else maybe) or names_repo(self.raw, origin)):
            path = list_path()
            if path is not None:
                names = list(dict.fromkeys([*(names or []), *load_names(path)]))
        return names


def check_gh(raw: bytes) -> int:
    data = json.loads(raw)
    if data.get("tool_name") != "Bash":
        return 0
    findings: list[str] = []
    try:
        command = data["tool_input"]["command"]
        Shell(command, data.get("cwd") or os.getcwd(), findings).run(Parser(command).parse())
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
            f"{TAG}: a pipe, `< file`, a command's output, an array of arguments or a file touched by this same command cannot be checked;"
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
