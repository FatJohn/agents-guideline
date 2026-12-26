#!/usr/bin/env python3
"""這套制度的指令入口：安裝（install）、檢查（doctor）、更新（update）、轉呼叫 scripts/ 的腳本。

不變量：安裝清單只取自 sync-profile.py 的 default_mappings；不覆蓋、不刪除不是本 repo 裝的檔；
不寫 ~/.claude/settings.json 與 ~/.codex 的設定檔，只印片段；doctor 唯讀，查不出來不當正常。
"""

from __future__ import annotations

import argparse
import functools
import importlib.util
import json
import os
import platform
import shutil
import socket
import subprocess
import sys
from pathlib import Path

if sys.version_info < (3, 11):
    sys.exit("agl: 需要 Python 3.11 以上（sync-codex-agents.py 用到 tomllib），目前是 " + platform.python_version())

# 預覽與 doctor 不能寫檔，載入同步器時也不留 __pycache__。
sys.dont_write_bytecode = True

SCRIPTS = Path(__file__).resolve().parent
WINDOWS = platform.system() == "Windows"

PASS_THROUGH = {
    "status": ("issue-status.py", "列出 issue worktree 的狀態"),
    "stall": ("stall-check.py", "列出每個 claude session 靜默多久、卡在哪"),
    "clean-check": ("worktree-clean-check.py", "判定 issue worktree 能不能清"),
    "result-check": ("result-check.py", "檢查交付檔格式"),
    "queue": ("queue-diff.py", "檢查票佇列檔格式、與 tracker 比對"),
    "usage": ("dispatch-usage.py", "主對話自寫與派 subagent 的使用率"),
    "sync-profile": ("sync-profile.py", "複本安裝的同步器"),
    "sync-codex": ("sync-codex-agents.py", "Codex agent TOML 的同步器"),
}

# docs/install.md 標「必裝」的登記；settings.snippets.json 其餘的都是選配。
REQUIRED_HOOKS = {"controller-context.sh"}


def _load(filename: str):
    name = filename.removesuffix(".py").replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / filename)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


profile = _load("sync-profile.py")
codex = _load("sync-codex-agents.py")


class AglError(Exception):
    """講得出原因與下一步的錯誤。"""


def git(repo: Path, *args: str, stdin: bytes | None = None) -> subprocess.CompletedProcess:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0"}
    try:
        return subprocess.run(
            ["git", "-C", str(repo), *args], input=stdin, capture_output=True, env=env, timeout=60
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(args, 127, b"", str(exc).encode())


def out(result: subprocess.CompletedProcess) -> str:
    return result.stdout.decode("utf-8", "replace").strip()


def err(result: subprocess.CompletedProcess) -> str:
    lines = [line.strip() for line in result.stderr.decode("utf-8", "replace").splitlines()]
    return " ".join(line for line in lines if line and not line.startswith("hint:")) or f"git exit {result.returncode}"


@functools.cache
def main_checkout() -> Path:
    """安裝來源一律是主 checkout：issue worktree 會被刪，連結指過去就全斷。"""

    here = SCRIPTS.parent
    result = git(here, "worktree", "list", "--porcelain")
    first = out(result).splitlines()[:1]
    if result.returncode != 0 or not first or not first[0].startswith("worktree "):
        return here
    return Path(first[0].removeprefix("worktree ")).resolve()


def require_main_checkout() -> Path:
    repo = main_checkout()
    if not repo.samefile(SCRIPTS.parent):
        raise AglError(f"這裡是 issue worktree，不能當安裝來源；改跑 {python()} {repo / 'scripts' / 'agl.py'}")
    return repo


def python() -> str:
    return "python" if WINDOWS else "python3"


def command() -> str:
    """修法裡要印的指令：agl 還不在 PATH 時印完整路徑。"""

    script = main_checkout() / "scripts" / "agl.py"
    found = shutil.which("agl")
    if found and (WINDOWS or Path(found).resolve() == script):
        return "agl"
    return f'{python()} "{script}"'


class Install:
    """一個 repo 與目前家目錄之間的安裝狀態。"""

    def __init__(self, repo: Path, host_key: str | None = None):
        self.repo = repo
        home = Path.home()
        self.homes = {"claude": home / ".claude", "codex": home / ".codex", "agents": home / ".agents"}
        self.agents_dir = self.homes["codex"] / "agents"
        self.toml_source = repo / "global" / "codex" / "agents"
        self.host_facts = self.homes["claude"] / "host-facts.md"
        self.host_key = host_key or self._installed_host_key()
        if self.host_key is None:
            try:
                self.host_key = profile.detect_host_key()
            except profile.SyncError:
                pass
        if self.host_key is not None:
            profile._validate_host_key(self.host_key, repo)
        self.mappings = [
            mapping
            for mapping in profile.default_mappings(
                repo=repo,
                claude_home=self.homes["claude"],
                codex_home=self.homes["codex"],
                agents_home=self.homes["agents"],
                host_key=self.host_key or "",
            )
            if self.host_key is not None or mapping.destination != self.host_facts
        ]

    def _installed_host_key(self) -> str | None:
        """已裝的是哪一台的本機事實（複本可能是舊版，所以比標題行）；沒裝就找標題寫著這台 hostname 的。"""

        hosts = sorted((self.repo / "global" / "shared" / "hosts").glob("*.md"))
        for facts in hosts:
            if profile._is_owned_link(self.host_facts, facts):
                return facts.stem
        title = _title(self.host_facts)
        same_title = (facts.stem for facts in hosts if title and _title(facts) == title)
        hostname = socket.gethostname().lower()
        return next(same_title, None) or next(
            (facts.stem for facts in hosts if hostname in (_title(facts) or "").lower()), None
        )

    def side(self, mapping) -> str:
        return "claude" if mapping.destination.is_relative_to(self.homes["claude"]) else "codex"

    def files(self, mapping) -> list:
        return [
            entry
            for entry in profile.load_sources([mapping])
            if "__pycache__" not in entry.source.parts and entry.source.name != ".DS_Store"
        ]

    def linked(self, mapping) -> bool:
        return profile._lkind(mapping.destination) == "symlink" and profile._is_owned_link(
            mapping.destination, mapping.source
        )

    def copied(self, mapping) -> bool:
        """形狀像複本安裝：來源的每個檔在目的地都有實體檔（內容可以是舊版）。"""

        return profile._lkind(mapping.destination) in {"regular file", "directory"} and all(
            profile._lkind(entry.destination) == "regular file" for entry in self.files(mapping)
        )

    def is_copy_install(self) -> bool:
        if any(self.linked(mapping) for mapping in self.mappings):
            return False
        return sum(self.copied(mapping) for mapping in self.mappings) * 2 > len(self.mappings)

    def sides(self) -> list[str]:
        """已裝了哪幾側。使用者自己的同名檔不算，所以複本要整體看起來是複本安裝才算。"""

        copy = self.is_copy_install()
        return [
            side
            for side in ("claude", "codex")
            if any(
                self.linked(mapping) or (copy and self.copied(mapping))
                for mapping in self.mappings
                if self.side(mapping) == side
            )
        ]

    def from_this_repo(self, path: Path) -> bool:
        """檔案內容是不是本 repo 某個版本的內容（舊複本），用來和使用者自己的檔分開。"""

        try:
            content = path.read_bytes()
        except OSError:
            return False
        for candidate in {content, content.replace(b"\r\n", b"\n")}:
            blob = git(self.repo, "hash-object", "--stdin", stdin=candidate)
            if blob.returncode == 0 and git(self.repo, "cat-file", "-e", out(blob)).returncode == 0:
                return True
        return False

    def merged(self, mapping) -> bool:
        """使用者保留自己的全域入口檔，並把本 repo 那份的每一行都併進去了。"""

        if mapping.source.name not in {"CLAUDE.md", "AGENTS.md"} or profile._lkind(mapping.destination) != "regular file":
            return False
        ours, theirs = (
            {line.strip() for line in (_read(path) or b"").decode("utf-8", "replace").splitlines()}
            for path in (mapping.source, mapping.destination)
        )
        return bool(ours) and ours - {""} <= theirs

    def differing(self, mappings: list) -> list[Path]:
        """目的地是實體檔、內容和 repo 現在不同的檔。"""

        return [
            entry.destination
            for mapping in mappings
            if not self.linked(mapping)
            for entry in self.files(mapping)
            if profile._lkind(entry.destination) == "regular file" and _read(entry.destination) != entry.content
        ]

    def toml_operations(self) -> list:
        roles = codex.load_roles(self.toml_source)
        return codex.plan_operations(roles, self.toml_source, self.agents_dir, apply=False, update=False)


def _read(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except OSError:
        return None


def _title(path: Path) -> str | None:
    content = _read(path)
    if not content:
        return None
    return content.decode("utf-8", "replace").splitlines()[0].strip()


def host_mismatch(install: Install) -> str | None:
    if install.host_key is None:
        return None
    facts = install.repo / "global" / "shared" / "hosts" / f"{install.host_key}.md"
    if socket.gethostname().lower() in (_title(facts) or "").lower():
        return None
    return (
        f"本機事實用的是 {facts.name}，標題裡沒有這台的 hostname（{socket.gethostname()}）；"
        "別台的檔就照 docs/new-host.md 替這台建一份"
    )


# --- settings.json -----------------------------------------------------------


def _matcher(entry: dict) -> str:
    return "" if entry.get("matcher") in (None, "", "*") else entry["matcher"]


def missing_settings(repo: Path, settings: dict) -> list[tuple[str, bool, dict]]:
    """settings.snippets.json 裡還沒登記的項目：(名稱, 是否必裝, 要併入的片段)。"""

    snippets = json.loads((repo / "global" / "claude" / "settings.snippets.json").read_text(encoding="utf-8"))
    missing = []
    for event, entries in snippets["hooks"].items():
        for entry in entries:
            script = entry["hooks"][0]["command"].rstrip('"').rsplit("/", 1)[-1]
            registered = any(
                f"hooks/{script}" in str(hook.get("command", "")).replace("\\", "/")
                for current in settings.get("hooks", {}).get(event, [])
                if _matcher(current) == _matcher(entry)
                for hook in current.get("hooks", [])
            )
            if not registered:
                missing.append((f"{event} 的 {script}", script in REQUIRED_HOOKS, {"hooks": {event: [entry]}}))
    if "RIPGREP_CONFIG_PATH" not in settings.get("env", {}):
        path = (Path.home() / ".claude" / "ripgreprc").as_posix()
        missing.append(("env 的 RIPGREP_CONFIG_PATH", False, {"env": {"RIPGREP_CONFIG_PATH": path}}))
    if "language" not in settings:
        missing.append(("language", False, {"language": snippets["language"]}))
    return missing


def read_settings() -> dict:
    path = Path.home() / ".claude" / "settings.json"
    try:
        settings = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise AglError(f"讀不懂 {path}：{exc}") from exc
    if not isinstance(settings, dict):
        raise AglError(f"讀不懂 {path}：最外層不是物件")
    return settings


def merge_fragments(fragments: list[dict]) -> dict:
    merged: dict = {}
    for fragment in fragments:
        for key, value in fragment.items():
            if key == "hooks":
                for event, entries in value.items():
                    merged.setdefault("hooks", {}).setdefault(event, []).extend(entries)
            else:
                merged[key] = value
    return merged


def print_settings_fragments(repo: Path) -> None:
    try:
        missing = missing_settings(repo, read_settings())
    except (AglError, AttributeError, TypeError) as exc:
        print(f"\n設定片段查不出來要不要加：{exc}")
        return
    for required, label in ((True, "必裝"), (False, "選配，說明見 docs/install.md")):
        fragments = [fragment for _, is_required, fragment in missing if is_required == required]
        if fragments:
            print(f"\n~/.claude/settings.json 還缺這些（{label}）。本指令不寫這個檔，請手動併入，陣列用追加的：")
            print(json.dumps(merge_fragments(fragments), ensure_ascii=False, indent=2))


# --- install -----------------------------------------------------------------


def launcher_path() -> Path:
    return Path.home() / ".local" / "bin" / ("agl.cmd" if WINDOWS else "agl")


def launcher_state(repo: Path) -> str:
    path = launcher_path()
    if profile._lkind(path) is None:
        return "missing"
    if WINDOWS:
        return "ok" if _read(path) == _windows_launcher(repo) else "foreign"
    return "ok" if profile._is_owned_link(path, repo / "scripts" / "agl.py") else "foreign"


def _windows_launcher(repo: Path) -> bytes:
    return f'@python "{repo / "scripts" / "agl.py"}" %*\r\n'.encode()


def install_launcher(repo: Path, apply: bool) -> bool:
    path = launcher_path()
    state = launcher_state(repo)
    if state == "foreign":
        print(f"略過（已存在，需手動處理）：{path}")
        return False
    if state == "missing":
        print(f"{'已建立' if apply else '會建立'}指令：{path}")
        if apply:
            path.parent.mkdir(parents=True, exist_ok=True)
            if WINDOWS:
                path.write_bytes(_windows_launcher(repo))
            else:
                path.symlink_to(repo / "scripts" / "agl.py")
    if str(path.parent) not in os.environ.get("PATH", "").split(os.pathsep):
        print(f"注意：{path.parent} 不在 PATH，加進去才能直接打 agl")
    return True


def install_links(mappings: list, install: Install, apply: bool) -> bool:
    if apply and WINDOWS:
        import ctypes

        if not ctypes.windll.shell32.IsUserAnAdmin():
            raise AglError("Windows 的連結要用系統管理員建，否則建得起來但讀不到；不能提權就改用 install --copy")
    clean, unchanged = True, 0
    for mapping in mappings:
        target = mapping.destination
        if install.linked(mapping):
            unchanged += 1
        elif install.merged(mapping):
            print(f"保留你自己的檔（本 repo 的內容已併入）：{target}")
        elif profile._lkind(target) is not None:
            print(f"略過（已存在，需手動處理）：{target}")
            clean = False
        else:
            if apply:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.symlink_to(mapping.source, target_is_directory=mapping.kind == "tree")
            print(f"{'已連結' if apply else '會連結'}：{target} -> {mapping.source}")
    print(f"已經連好、不用動：{unchanged} 條")
    return clean


def cmd_install(args: argparse.Namespace) -> int:
    repo = require_main_checkout()
    install = Install(repo, args.host_key)
    copy = args.copy or install.is_copy_install()
    if not copy and args.only is None and len(install.sides()) == 1:
        args.only = install.sides()[0]
        other = {"claude": "codex", "codex": "claude"}[args.only]
        print(f"這台只裝了 {args.only} 側，沿用；另一側要裝就加 --only {other}")
    if install.host_key is None and args.only != "codex":
        raise AglError("這個平台沒有預設的本機事實檔；照 docs/new-host.md 建一份，再加 --host-key <key>")
    if copy and args.only:
        raise AglError("複本安裝一次裝兩側，不能配 --only")
    mappings = [m for m in install.mappings if args.only in (None, install.side(m))]
    with_codex = args.only != "claude"

    print(f"模式：{'寫入' if args.apply else '預覽，不寫入任何檔'}；{'實體檔複本' if copy else 'symlink'}")
    mismatch = host_mismatch(install)
    if mismatch and args.only != "codex":
        print(f"注意：{mismatch}")

    clean = True

    def replaceable(paths: list[Path]) -> bool:
        """update 才換掉不同的檔，而且只換本 repo 裝過的舊版。"""

        nonlocal clean
        if not args.replace_old:
            return False
        foreign = [path for path in paths if not install.from_this_repo(path)]
        for path in foreign:
            print(f"略過（內容不是本 repo 的任何版本，需手動處理）：{path}")
            clean = False
        if foreign:
            print("因為上面的檔，這一批都沒有更新；處理完再跑一次 update")
        return not foreign

    def synchronize(call, **kwargs) -> None:
        nonlocal clean
        try:
            call(apply=args.apply, **kwargs)
        except (OSError, ValueError) as exc:
            print(f"沒有完成：{exc}")
            clean = False

    if copy:
        update = replaceable(install.differing(mappings))
        if clean:
            synchronize(
                profile.sync,
                repo=repo,
                claude_home=install.homes["claude"],
                codex_home=install.homes["codex"],
                agents_home=install.homes["agents"],
                host_key=install.host_key,
                update=update,
            )
    else:
        clean = install_links(mappings, install, args.apply)

    if with_codex:
        print("\nCodex agent TOML（一律是實體檔）")
        try:
            stale = [op.destination for op in install.toml_operations() if op.action == "update-required"]
        except (OSError, ValueError) as exc:
            print(f"沒有完成：{exc}")
            clean = False
        else:
            update = replaceable(stale)
            if update or not (stale and args.replace_old):
                synchronize(
                    lambda **kw: codex.sync(install.toml_source, install.agents_dir, **kw), update=update
                )

    print()
    clean = install_launcher(repo, args.apply) and clean
    if args.only != "codex":
        print_settings_fragments(repo)

    if not args.apply:
        print("\n以上是預覽。要寫入就加 --apply")
        return 0
    print(f"\n裝完用 {command()} doctor 檢查" if clean else "\n有項目沒裝上，處理上面點名的檔再重跑")
    return 0 if clean else 1


# --- update ------------------------------------------------------------------


def cmd_update(_: argparse.Namespace) -> int:
    repo = require_main_checkout()
    branch = git(repo, "symbolic-ref", "--short", "HEAD")
    if out(branch) != "main":
        raise AglError(f"{repo} 不在 main（目前：{out(branch) or '查不出來'}），沒有更新")
    status = git(repo, "status", "--porcelain")
    if status.returncode != 0:
        raise AglError(f"查不出工作區乾不乾淨，沒有更新：{err(status)}")
    if out(status):
        raise AglError(f"{repo} 有還沒 commit 的改動，沒有更新：\n{out(status)}")
    # 裝法要在快轉前判：判斷靠比對 repo 的檔案，快轉後清單就可能和已裝的對不上。
    install = Install(repo)
    sides, copy = install.sides(), install.is_copy_install()
    before = out(git(repo, "rev-parse", "--short", "HEAD"))
    for step in (("fetch", "--quiet", "origin", "main"), ("merge", "--quiet", "--ff-only", "FETCH_HEAD")):
        result = git(repo, *step)
        if result.returncode != 0:
            raise AglError(f"git {step[0]} 失敗，沒有同步：{err(result)}")
    after = out(git(repo, "rev-parse", "--short", "HEAD"))
    print(f"已是最新：{after}" if before == after else f"已更新：{before} -> {after}（改了什麼看 CHANGELOG.md）", flush=True)

    if not sides:
        print(f"這台還沒安裝，只更新了 repo；要裝就跑 {command()} install")
        return 0
    # 開新的行程：剛拉下來的安裝清單與同步器要用新版，不是這個行程已載入的舊版。
    arguments = ["install", "--apply", "--replace-old"]
    if copy:
        arguments.append("--copy")
    if install.host_key:
        arguments += ["--host-key", install.host_key]
    return subprocess.call([sys.executable, str(SCRIPTS / "agl.py"), *arguments])


# --- doctor ------------------------------------------------------------------


class Report:
    def __init__(self) -> None:
        self.ok = self.problems = self.unknowns = 0

    def problem(self, what: str, fix: str) -> None:
        self.problems += 1
        print(f"問題：{what} → 修法：{fix}")

    def unknown(self, what: str) -> None:
        self.unknowns += 1
        print(f"查不出來：{what}")

    def note(self, what: str) -> None:
        print(f"提醒（不算問題）：{what}")


def repair(install: Install, differing: list[Path]) -> str:
    """同步器整批成功或整批不動，所以缺檔、舊檔的修法要看同一批裡還有什麼。"""

    if any(not install.from_this_repo(path) for path in differing):
        return f"先處理內容不是本 repo 任何版本的檔，再跑 {command()} update"
    return f"{command()} update" if differing else f"{command()} install --apply"


def check_mapping(install: Install, mapping, report: Report, copy: bool, copy_fix: str) -> None:
    target = mapping.destination
    apply = f"{command()} install --apply"
    kind = profile._lkind(target)
    if kind is None:
        report.problem(f"缺 {target}", copy_fix if copy else apply)
        return
    if not copy and install.merged(mapping):
        report.ok += 1
        report.note(f"{target} 是你自己的檔，已併入本 repo 的內容；本 repo 之後改了要再併一次")
        return
    if kind == "symlink" and not install.linked(mapping):
        report.problem(
            f"{target} 指到別的地方（{profile._link_target(target)}），應該是 {mapping.source}",
            f"確認不要了就移走它，再跑 {apply}",
        )
        return
    if kind == "unreadable":
        report.unknown(f"{target} 讀不到")
        return

    move_away = f"{target} 裡要留的內容先另存，移走它再跑 {apply}"
    missing, old, foreign, unreadable = [], [], [], []
    for entry in install.files(mapping):
        actual = _read(entry.destination)
        if actual == entry.content:
            continue
        if profile._lkind(entry.destination) is None:
            missing.append(entry.destination)
        elif actual is None:
            unreadable.append(entry.destination)
        else:
            (old if install.from_this_repo(entry.destination) else foreign).append(entry.destination)
    if missing:
        report.problem(f"缺 {_join(missing)}", copy_fix if copy else move_away)
    if old:
        report.problem(f"{_join(old)} 是舊版內容", copy_fix if copy else move_away)
    if foreign:
        if copy:
            key = f" --host-key {install.host_key}" if install.host_key else ""
            fix = f"要留的內容先另存，再跑 {command()} sync-profile --apply --update{key}（會先備份）"
        elif mapping.source.name in {"CLAUDE.md", "AGENTS.md"}:
            fix = f"要保留就把 {mapping.source} 整份併進去；不保留就移走它，再跑 {apply}"
        else:
            fix = move_away
        report.problem(f"{_join(foreign)} 的內容不是本 repo 的任何版本", fix)
    if unreadable:
        report.unknown(f"{_join(unreadable)} 存在但打不開")
    if not (missing or old or foreign or unreadable):
        report.ok += 1


def _join(paths: list[Path], limit: int = 3) -> str:
    more = f" 等 {len(paths)} 個檔" if len(paths) > limit else ""
    return "、".join(str(path) for path in paths[:limit]) + more


def check_toml(install: Install, report: Report) -> None:
    try:
        operations = install.toml_operations()
    except (OSError, ValueError) as exc:
        report.problem(f"Codex agent TOML：{exc}", f"處理點名的檔，再跑 {command()} sync-codex --apply")
        return
    fix = repair(install, [op.destination for op in operations if op.action == "update-required"])
    for operation in operations:
        target = operation.destination
        if operation.action == "unchanged":
            report.ok += 1
        elif operation.action == "install":
            report.problem(f"缺 {target}", fix)
        elif operation.action == "migrate-symlink":
            report.problem(f"{target} 是連結，Codex 要實體檔", fix)
        elif operation.action == "prune-pending":
            report.note(f"{target} 是已停用的角色；不要了就跑 {command()} sync-codex --apply --prune")
        elif install.from_this_repo(target):
            report.problem(f"{target} 是舊版內容", fix)
        else:
            report.problem(
                f"{target} 的內容不是本 repo 的任何版本",
                f"要留的內容先另存，再跑 {command()} sync-codex --apply --update（會先備份）",
            )


def check_leftovers(install: Install, report: Report) -> None:
    planned = {mapping.destination for mapping in install.mappings} | {install.host_facts}
    stale = [op.destination for op in profile.plan_prunes(install.mappings, planned, install.repo)]
    for path in stale:
        if path.exists():
            report.note(f"{path} 連到本 repo，但不在安裝清單裡")
        else:
            report.problem(f"{path} 是斷掉的連結，本 repo 已經沒有這個檔", f"刪掉這條連結：{path}")
    for path in profile.find_legacy(
        claude_home=install.homes["claude"], agents_home=install.homes["agents"], skip=set(stale)
    ):
        report.note(f"{path} 可能是舊版留下的，見 docs/install.md「從 v1 升級」")


def check_settings(install: Install, report: Report) -> None:
    path = install.homes["claude"] / "settings.json"
    try:
        settings = read_settings()
        missing = missing_settings(install.repo, settings)
    except AglError as exc:
        report.unknown(f"hook 登記：{exc}")
        return
    except (AttributeError, TypeError) as exc:
        report.unknown(f"hook 登記：{path} 的 hooks 或 env 形狀不對（{exc}）")
        return
    if settings.get("disableAllHooks"):
        report.problem(f"{path} 設了 disableAllHooks，所有 hook 都不會跑", "拿掉這個設定")
    required = [name for name, is_required, _ in missing if is_required]
    for name in required:
        report.problem(
            f"{path} 沒有登記必要的 hook：{name}（或 matcher 不同）",
            f"把 {command()} install 印出的「必裝」片段併進去",
        )
    if not required:
        report.ok += 1
    optional = [name for name, is_required, _ in missing if not is_required]
    if optional:
        report.note(f"選配設定沒加：{'、'.join(optional)}")


def check_checkout(repo: Path, report: Report) -> None:
    remote = git(repo, "ls-remote", "--exit-code", "origin", "refs/heads/main")
    if remote.returncode != 0:
        report.unknown(f"{repo} 有沒有落後 origin/main：{err(remote)}")
    else:
        sha = out(remote).split()[0]
        fix = f"{command()} update"
        if git(repo, "cat-file", "-e", f"{sha}^{{commit}}").returncode != 0:
            report.problem(f"{repo} 落後 origin/main（還沒抓到 {sha[:7]}）", fix)
        else:
            behind = git(repo, "rev-list", "--count", f"HEAD..{sha}")
            if behind.returncode != 0:
                report.unknown(f"{repo} 有沒有落後 origin/main：{err(behind)}")
            elif out(behind) != "0":
                report.problem(f"{repo} 落後 origin/main {out(behind)} 個 commit", fix)
            else:
                report.ok += 1
    branch = out(git(repo, "symbolic-ref", "--short", "HEAD"))
    if branch != "main":
        report.note(f"{repo} 不在 main（{branch or '沒有分支'}），symlink 安裝用的是目前 checkout 的內容")
    if out(git(repo, "status", "--porcelain")):
        report.note(f"{repo} 有還沒 commit 的改動，{command()} update 會拒絕")


def cmd_doctor(_: argparse.Namespace) -> int:
    repo = main_checkout()
    install = Install(repo)
    report = Report()
    print(f"檢查：{Path.home()} 對 {repo}")
    if repo != SCRIPTS.parent:
        report.note(f"從 issue worktree 執行，對照的是主 checkout {repo}")

    sides = install.sides()
    if not sides:
        report.problem("這台還沒安裝", f"{command()} install 看預覽，再加 --apply")
    for side, name in (("claude", "Claude Code"), ("codex", "Codex")):
        if sides and side not in sides:
            report.note(f"{name} 側沒裝；要裝就跑 {command()} install --only {side} --apply")
    copy = install.is_copy_install()
    copy_fix = repair(install, install.differing(install.mappings)) if copy else ""
    for mapping in install.mappings:
        if install.side(mapping) in sides:
            check_mapping(install, mapping, report, copy, copy_fix)
    if "claude" in sides:
        if install.host_key is None:
            report.unknown(f"{install.host_facts} 該對照哪個 global/shared/hosts/<key>.md")
        mismatch = host_mismatch(install)
        if mismatch:
            report.note(mismatch)
        check_settings(install, report)
    if "codex" in sides:
        check_toml(install, report)
        if b"inventory-session-start.py" not in (_read(install.homes["codex"] / "hooks.json") or b""):
            report.note("選配的 Codex compact hook 沒登記，見 docs/install.md")
    if sides:
        check_leftovers(install, report)
    if launcher_state(repo) != "ok":
        report.note(f"{launcher_path()} 沒裝，或不是本 repo 的 agl；要裝就跑 {command()} install --apply")
    check_checkout(repo, report)

    print(f"結果：正常 {report.ok} 項、問題 {report.problems} 個、查不出來 {report.unknowns} 項")
    return 1 if report.problems or report.unknowns else 0


# --- 入口 --------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    listing = "\n".join(f"  {name:<14}{text}（{script}）" for name, (script, text) in PASS_THROUGH.items())
    parser = argparse.ArgumentParser(
        prog="agl",
        description="安裝、檢查、更新 agents-guideline，並執行常用腳本。",
        epilog=f"轉呼叫腳本（參數與 exit code 原樣）：\n{listing}",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True, metavar="<子指令>")

    install = commands.add_parser("install", help="安裝；預設只預覽，加 --apply 才寫入")
    install.add_argument("--apply", action="store_true", help="真的寫入")
    install.add_argument("--copy", action="store_true", help="寫成實體檔複本，不用 symlink（已是複本安裝時自動採用）")
    install.add_argument("--only", choices=("claude", "codex"), help="只裝一側（symlink 安裝才能用）；預設沿用已裝的，全新安裝裝兩側")
    install.add_argument("--host-key", help="本機事實用哪個 global/shared/hosts/<key>.md；預設依序看已裝的、hostname、平台")
    install.add_argument("--replace-old", action="store_true", help=argparse.SUPPRESS)
    install.set_defaults(run=cmd_install)

    doctor = commands.add_parser("doctor", help="唯讀檢查安裝狀態；有問題或查不出來時 exit 1")
    doctor.set_defaults(run=cmd_doctor)

    update = commands.add_parser("update", help="把主 checkout 快轉到 origin/main，再重跑需要的同步")
    update.set_defaults(run=cmd_update)
    return parser


def main(argv: list[str]) -> int:
    if argv and argv[0] in PASS_THROUGH:
        call = [sys.executable, str(SCRIPTS / PASS_THROUGH[argv[0]][0]), *argv[1:]]
        if WINDOWS:
            return subprocess.call(call)
        os.execv(sys.executable, call)
    args = build_parser().parse_args(argv)
    try:
        return args.run(args)
    except (AglError, OSError, ValueError) as exc:
        print(f"agl: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
