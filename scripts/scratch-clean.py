#!/usr/bin/env python3
"""盤點 session 清 issue worktree 時，刪掉它的交付檔宣告的 repo 外暫存副本（worktree-session SKILL §3「暫存副本」，issue #213）。

在 worktree-clean-check.py 通過、session 關掉之後、刪 worktree 之前跑。先重跑一次同一個清理檢查，沒過就一份都不刪；過了才讀
`.worktrees/result.json` 的 `Scratch copies`，逐條檢查、通過的刪掉並回查。宣告代表 session 說這份可以丟：裡面沒 commit 的改動與
獨有的 commit 不檢查。`--user-authorized` 只影響清理檢查，路徑檢查一條都不少。

一條路徑要全部成立才刪，不成立或判不出來就保留並印原因（path_problem、above_problem、scan、in_use）：
  - 絕對路徑、沒有 `.`／`..`、前後沒有空白、沒有不可見字元，在 ROOTS 列的暫存根目錄底下（不能是根目錄本身，也不能是 Claude Code 各 session 共用的上層目錄）；
  - 根目錄以下每一段都和磁碟上的名稱逐字相同、是目錄、不是 symlink、擁有者是自己、和根目錄在同一個檔案系統；
  - 它的上層、它自己、它底下，都不是：家目錄、這個 repo 或開著的 session 所在 repo 的主 checkout 與登記中的 worktree、開著的
    session 的暫存目錄。以 device＋inode 比對，不比字串；讀不到其中一個 repo 的 worktree 清單時全部保留；
  - 它的上層、它自己、它底下，都沒有指到它外面的 gitfile（別的 repo 登記的 worktree），也沒有在它外面還有 worktree 的 repo（那個
    repo 的主 checkout）；
  - 底下沒有掛載點、讀不到的目錄；
  - 沒有 process 的 cwd 或開啟的檔案在裡面。

暫存 clone 本身就是一個獨立 repo，所以「主 checkout」只認上面兩種看得出來的，獨立的 clone 照刪。
開著的 session 的暫存目錄取自它 jsonl 的 `scratchpadDirectory`；有開著的 session 查不到時，Claude Code 暫存根目錄底下的一律保留。
只有兩種情況查不到也不擋（issue #225；macOS、Claude Code 2.1.358 實測的形狀，對不上就照擋）：
  - 背景服務自己的 process（is_service）：常駐服務、終端機代管程序、還沒被認領的備用程序。憑它開著的 unix socket 認，不憑名稱或參數；
  - 移到背景、還沒跑過任何一輪的 session（unstarted_source）：沒有 jsonl、登記檔沒有 `promptedAt`、process 就是登記的那個、查得到它從哪個 session 移過來。
    它的對話是從原 session 複製來的，所以原 session 的暫存目錄一起保護；其他目錄要在別的 session 的 jsonl 裡登記過才刪（recorded），
    因為一個暫存目錄只屬於一個 session（2026-12-25 查 1452 份有登記的 jsonl，沒有兩份登記同一個，也沒有一份登記兩個）。
備用程序隨時可能被認領成 session，所以掃完內容之後重查一次開著的 session，這個目錄牽涉到新的保護目錄或多出查不到的 session 就保留。

已知判不到的形狀：
  - 別的使用者的 process（lsof 不用 root 列不到）；用相對路徑 bind 的 unix socket；只在參數裡提到這個路徑、沒開著檔的 process；
  - 開著的 Codex session：它沒有登記暫存目錄，只靠 process 的 cwd 與開啟的檔案判；
  - 外面的 checkout 靠它底下的 git 資料：`--separate-git-dir` 放在這裡的 git 目錄，或外面的 clone 用 alternates（`--shared`、
    `--reference`）借這裡的物件。從裡面看不出外面有人在用，照刪，外面那份會壞；
  - 開著的 session 的 worktree 整個被刪掉、往上也不在任何 repo 裡：查不出它原本屬於哪個 repo，那個 repo 不會列入保護；
  - 宣告錯：寫成別的、已經結束的 session 的暫存目錄時照刪；
  - 重查之後到刪完之間才開起來的 session：接續（`--resume`）的剛好是這個目錄的 session 時，目錄會被刪掉。
exit code：宣告的都處理完（含保留的）0；清理檢查沒過 1；清理檢查過了但交付檔讀不出可信的宣告 3；參數錯 2。1 與 3 都一份沒刪，差在 1 代表
worktree 也不能清，3 不影響。"""
import argparse
import glob
import importlib.util
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace("-", "_"), Path(__file__).resolve().parent / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


wcc = load("worktree-clean-check")
stall = load("stall-check")

# 寫死，不讀 $TMPDIR：它可以被設成任何目錄。第二個是 macOS 每個使用者的 $TMPDIR。
ROOTS = ("/tmp", "/var/folders/*/*/T")
CLAUDE_ROOT_RE = re.compile(r"claude-\d+")
JOBS = Path.home() / ".claude" / "jobs"
SERVICE_DIR = rf"/tmp/cc-daemon-{os.getuid()}/[0-9a-f]+"
SID_RE = re.compile(r"[0-9a-fA-F-]+")
SCRATCH_RE = re.compile(rb'"scratchpadDirectory":("(?:[^"\\]|\\.)*")')


def split_root(path):
    """回 (暫存根目錄的真實路徑, 底下各段)；不在任何根目錄底下回 None。根目錄的兩種寫法（/tmp 與 /private/tmp）都認。"""
    for pattern in ROOTS:
        for root in glob.glob(pattern):
            real = os.path.realpath(root)
            for spelling in (root, real):
                if path == spelling or path.startswith(spelling + "/"):
                    return real, [p for p in path[len(spelling):].split("/") if p]
    return None


def exists(path):
    """symlink 本身也算。只有確定不存在才回 False；沒權限這類讀不到的照丟 OSError，不能當成不存在。"""
    try:
        os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return False
    return True


def key(path):
    st = os.stat(path)
    return st.st_dev, st.st_ino


def scratch_dirs(sid):
    """session sid 的 jsonl 登記的暫存目錄。回 (目錄, 有沒有 jsonl, 是不是每一份都讀得完)。"""
    found, logs, readable = set(), [], True
    if SID_RE.fullmatch(sid):
        logs = list(stall.PROJECTS.glob(f"*/{sid}.jsonl"))
    for log in logs:
        try:
            with open(log, "rb") as lines:
                for line in lines:
                    found.update(json.loads(m) for m in SCRATCH_RE.findall(line))
        except (OSError, ValueError):
            readable = False
    return sorted(found), bool(logs), readable


def unstarted_source(info):
    """info（登記檔）是移到背景、還沒跑過任何一輪的 session 時，回原 session 的暫存目錄；證據不足回 None。呼叫前已確認它沒有 jsonl。"""
    sid, job = str(info["sessionId"]), str(info.get("jobId"))
    if info.get("kind") != "bg" or info.get("status") != "idle" or "promptedAt" in info:
        return None
    if not SID_RE.fullmatch(sid) or not SID_RE.fullmatch(job):  # sid 認不得時 scratch_dirs 沒有去查 jsonl，不等於沒有
        return None
    _, started = wcc.run(["ps", "-o", "lstart=", "-p", str(info["pid"])], env={**os.environ, "LC_ALL": "C", "TZ": "UTC"})
    if not started.split() or started.split() != str(info.get("procStart")).split():  # 登記檔是舊的，pid 已經換人用
        return None
    try:
        state = json.loads((JOBS / job / "state.json").read_text(encoding="utf-8"))
        source = state["movedFromSessionId"]
        if state["sessionId"] != sid or state["resumeSessionId"] != sid or not isinstance(source, str) or source == sid:
            return None
    except (OSError, ValueError, KeyError, TypeError):
        return None
    dirs, _logged, readable = scratch_dirs(source)
    return dirs if dirs and readable else None


def is_service(pid):
    """pid 是不是背景服務自己的 process，不是 session。名稱或參數誰都寫得出來，所以要它真的開著背景服務目錄裡對應的 unix socket。"""
    _, comm = wcc.run(["ps", "-o", "comm=", "-p", str(pid)])
    _, args = wcc.run(["ps", "-o", "args=", "-p", str(pid)])
    comm, args = comm.strip(), args.strip()
    _, out = wcc.run(["lsof", "-a", "-n", "-P", "-p", str(pid), "-Fftn"], env={**os.environ, "LC_ALL": "C"})
    cwd, sockets, num, kind = None, set(), None, None
    for line in out.splitlines():
        tag, val = line[:1], line[1:]
        if tag == "f":
            num, kind = val, None
        elif tag == "t":
            kind = val
        elif tag == "n" and num == "cwd":
            cwd = val
        elif tag == "n" and kind == "unix":
            sockets.add(val)
    if os.path.basename(comm) == "claude" and re.match(r"\S*claude daemon run( |$)", args):
        return any(re.fullmatch(SERVICE_DIR + r"/control\.sock", s) for s in sockets)
    m = re.match(rf"claude bg-pty-host --bg-pty-host ({SERVICE_DIR}/spare/[0-9a-f]+\.pty\.sock) ", args)
    if comm == "claude bg-pty-host" and m:
        return m[1] in sockets
    m = re.fullmatch(rf"claude bg-spare --bg-spare ({SERVICE_DIR}/spare/[0-9a-f]+\.claim\.sock)", args)
    if comm == "claude bg-spare" and m:  # 被認領後 cwd 換到 session 的目錄，claim.sock 也不見
        return m[1] in sockets and cwd == os.path.realpath(os.path.dirname(m[1])) and exists(m[1])
    return False


def live_sessions():
    """回 (開著的 claude session 的 cwd, 它們的暫存目錄, 查不到暫存目錄的 pid, 還沒跑過任何一輪的背景 session 的 pid)。"""
    cwds, dirs, unknown, unstarted, seen = [], [], [], [], set()
    for f in sorted(stall.SESSIONS.glob("*.json")):
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
            pid, sid = int(info["pid"]), str(info["sessionId"])
        except (OSError, ValueError, KeyError, TypeError):
            unknown.append(f.name)
            continue
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            continue
        except PermissionError:
            pass
        except OverflowError:
            unknown.append(f.name)
            continue
        seen.add(pid)
        cwds.append(str(info.get("cwd") or ""))
        found, logged, readable = scratch_dirs(sid)
        dirs += found
        if found and readable:
            continue
        source = None if logged else unstarted_source(info)
        if source is None:
            unknown.append(str(pid))
        else:
            dirs += source
            unstarted.append(str(pid))
    for pid, cwd, _started in stall.running_claude_processes():
        if pid not in seen and not is_service(pid):
            cwds.append(cwd)
            unknown.append(str(pid))
    return cwds, dirs, unknown, unstarted


def recorded(top):
    """top（…/s/<數字>）有沒有在哪個 session 的 jsonl 登記過。讀不到的 jsonl 略過：少一份證據只會多保留。"""
    for log in stall.PROJECTS.glob("*/*.jsonl"):
        try:
            with open(log, "rb") as lines:
                m = next(filter(None, map(SCRATCH_RE.search, lines)), None)
            if m and os.path.dirname(os.path.realpath(json.loads(m[1]))) == top:
                return True
        except (OSError, ValueError):
            continue
    return False


def repo_checkouts(where):
    """where 所在 repo 的 checkout，主 checkout 在前。確定不在任何 repo 裡回 []；讀不到清單丟 OSError。"""
    if not os.path.isabs(where):
        raise OSError(f"不知道 session 的 cwd：{where!r}")
    while not exists(where):  # session 的 cwd 可能已經被刪掉
        where = os.path.dirname(where)
    entries = wcc.worktree_entries(where)
    if entries:
        return [path for path, _branch in entries]
    d = os.path.realpath(where)
    while True:
        if exists(os.path.join(d, ".git")) or {"HEAD", "objects"} <= set(os.listdir(d)):
            raise OSError(f"讀不到 {d} 的 worktree 清單")
        if d == os.path.dirname(d):
            return []
        d = os.path.dirname(d)


def protected_dirs(repo, cwds, dirs):
    """回 (不能刪的目錄 {(device, inode): 說明}, 有哪個查不到)。後者不是 None 時每一條宣告都判不出來。"""
    found, problem = {}, None

    def add(path, why):
        try:
            found.setdefault(key(path), f"{why}（{path}）")
        except (FileNotFoundError, NotADirectoryError):  # 不存在的不用保護
            pass

    try:
        add(os.path.expanduser("~"), "家目錄")
        for d in dirs:
            add(d, "還開著的 session 的暫存目錄")
            parent = os.path.dirname(d)
            if os.path.basename(parent).isdigit():  # …/s/<數字>/scratchpad：整個 <數字> 目錄都屬於那個 session
                add(parent, "還開著的 session 的暫存目錄")
        for where in dict.fromkeys([os.path.abspath(repo), *cwds]):
            for i, path in enumerate(repo_checkouts(where)):
                add(path, "登記中的 worktree" if i else "repo 的主 checkout")
    except (OSError, ValueError) as e:
        problem = f"查不到要保護哪些目錄，判不出來：{e}"
    return found, problem


def path_problem(path, protected, unknown, unstarted):
    """回 (可以往下檢查的真實路徑, 原因)；路徑合格但不存在時兩個都是 None。"""
    if not path.strip():
        return None, "空字串"
    if not os.path.isabs(path):
        return None, "不是絕對路徑"
    if not wcc.scratch_path_ok(path):
        return None, "前後有空白，或含不可見字元"
    if {".", ".."} & set(path.split("/")):
        return None, "路徑含 . 或 .."
    where = split_root(path)
    if where is None:
        return None, f"不在允許的暫存根目錄底下（{'、'.join(ROOTS)}）"
    root, parts = where
    if not parts:
        return None, "是暫存根目錄本身"
    if CLAUDE_ROOT_RE.fullmatch(parts[0]):
        if len(parts) < 3 or parts[1] != "s" or not parts[2].isdigit():
            return None, "是 Claude Code 各 session 共用的目錄，只收 …/s/<數字>/ 這一層以下"
        if unknown:
            return None, f"有開著的 session 查不到暫存目錄，判不出這是不是它的：{unknown}"
    cur = root
    for part in parts:
        try:
            exact = part in os.listdir(cur)
            cur = os.path.join(cur, part)
            if not exists(cur):
                return None, None
            st = os.lstat(cur)
            root_dev = os.lstat(root).st_dev
        except (OSError, ValueError) as e:
            return None, f"讀不到 {cur}：{e}"
        if not exact:
            return None, f"寫法和磁碟上的名稱不同：{part!r}"
        if stat.S_ISLNK(st.st_mode):
            return None, f"經過 symlink：{cur}"
        if not stat.S_ISDIR(st.st_mode):
            return None, f"不是目錄：{cur}"
        if st.st_uid != os.getuid():
            return None, f"擁有者不是自己：{cur}"
        if st.st_dev != root_dev:
            return None, f"在掛載點裡，或就是掛載點：{cur}"
        if (st.st_dev, st.st_ino) in protected:
            return None, f"在{protected[st.st_dev, st.st_ino]}裡，或就是它"
    if unstarted and CLAUDE_ROOT_RE.fullmatch(parts[0]) and not recorded(os.path.join(root, *parts[:3])):
        return None, f"有還沒跑過任何一輪的背景 session，這個目錄又沒有別的 session 登記過，判不出是不是它的：{unstarted}"
    return cur, None


def inside(path, top):
    return wcc.under(os.path.realpath(path), top)


def linked_outside(gitdir, top):
    """git 目錄 gitdir 登記的 worktree 裡，第一個在 top 外面而且還在的；沒有回 None。"""
    try:
        ids = os.listdir(os.path.join(gitdir, "worktrees"))
    except (FileNotFoundError, NotADirectoryError):
        return None
    for name in ids:
        base = os.path.join(gitdir, "worktrees", name)
        try:
            text = Path(base, "gitdir").read_text(encoding="utf-8", errors="surrogateescape").strip()
        except (FileNotFoundError, NotADirectoryError):
            continue
        linked = os.path.join(base, text)
        if not inside(linked, top) and exists(linked):
            return os.path.dirname(linked)
    return None


def git_problem(d, names, top):
    """d（top 自己、它的上層或底下）裡的 git 資料有沒有牽連 top 外面的 checkout。"""
    for name in names:
        if name.casefold() != ".git":
            continue
        p = os.path.join(d, name)
        if os.path.islink(p):
            return f"{p} 是 symlink，判不出是哪個 repo"
        if os.path.isfile(p):
            text = Path(p).read_text(encoding="utf-8", errors="surrogateescape").strip()
            if not text.startswith("gitdir: ") or not inside(os.path.join(d, text[len("gitdir: "):]), top):
                return f"{d} 是別的 repo 登記的 worktree（或 git 目錄在外面）"
        elif linked := linked_outside(p, top):
            return f"{d} 是主 repo，外面還有登記中的 worktree：{linked}"
    if {"HEAD", "objects", "worktrees"} <= names and (linked := linked_outside(d, top)):
        return f"{d} 是主 repo，外面還有登記中的 worktree：{linked}"
    return None


def above_problem(top):
    """top 是不是在別的 repo 的 checkout 或 git 目錄裡面：從上一層一路看到暫存根目錄。"""
    root, d = split_root(top)[0], top
    try:
        while d != root:
            d = os.path.dirname(d)
            why = git_problem(d, set(os.listdir(d)), top)
            if why:
                return why
    except (OSError, ValueError) as e:
        return f"讀不到上層的內容：{e}"
    return None


def scan(top, protected):
    """走過 top 底下每個目錄（不跟 symlink）。回 (原因, 要先補寫入權限才刪得掉的目錄)。"""
    locked, stack = [], [top]
    try:
        dev = os.lstat(top).st_dev
        while stack:
            d = stack.pop()
            st = os.lstat(d)
            if st.st_dev != dev:
                return f"裡面有掛載點：{d}", []
            if (st.st_dev, st.st_ino) in protected:
                return f"裡面有{protected[st.st_dev, st.st_ino]}", []
            if stat.S_IMODE(st.st_mode) & 0o700 != 0o700:  # Go module cache 的目錄是唯讀的
                locked.append((d, stat.S_IMODE(st.st_mode) | 0o700))
            names = set()
            with os.scandir(d) as entries:
                for e in entries:
                    names.add(e.name)
                    if e.is_dir(follow_symlinks=False):
                        stack.append(e.path)
            why = git_problem(d, names, top)
            if why:
                return why, []
    except (OSError, ValueError) as e:
        return f"讀不完裡面的內容：{e}", []
    return None, locked


def in_use(top):
    """有沒有 process 的 cwd 或開啟的檔案在 top 裡。自己先開著 top：lsof 列得出這一筆，才證明它看得到這個路徑。"""
    try:
        fd = os.open(top, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except OSError as e:
        return f"打不開：{e}"
    try:
        _, out = wcc.run(["lsof", "-n", "-P", "-Fpcftn"], env={**os.environ, "LC_ALL": "C"})
    finally:
        os.close(fd)
    users, seen_self, pid, comm, num, kind = {}, False, None, None, None, None
    for line in out.splitlines():
        tag, val = line[:1], line[1:]
        if tag == "p":
            pid, comm = val, None
        elif tag == "c":
            comm = val
        elif tag == "f":
            num, kind = val, None
        elif tag == "t":
            kind = val
        elif tag == "n":
            name = wcc.lsof_name(val)
            # unix socket 的名稱是 bind 時給的寫法（可能是 /tmp/…），其他是 kernel 給的真實路徑
            if not (inside(name, top) if kind == "unix" and name.startswith("/") else wcc.under(name, top)):
                continue
            if pid == str(os.getpid()) and num == str(fd):
                seen_self = True
            else:
                users[pid] = comm
    if not seen_self:
        return "lsof 沒有列出自己開著的這個目錄，判不出有沒有 process 在用"
    if users:
        return "有 process 在用：" + "、".join(f"{p} {c}" for p, c in sorted(users.items())[:5])
    return None


def open_dir(path):
    """從暫存根目錄逐層開到 path，任何一層是 symlink 就丟 OSError。"""
    root = split_root(path)[0]
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    for part in os.path.relpath(path, root).split("/"):
        try:
            deeper = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
        finally:
            os.close(fd)
        fd = deeper
    return fd


def delete(real, checked, locked):
    """刪掉 real。檢查到這裡之間路徑可能被換掉：全程用逐層開出來的 fd，並核對還是檢查過的那個目錄（checked 是它的 device＋inode）。"""
    for d, mode in locked:
        fd = open_dir(d)
        try:
            os.fchmod(fd, mode)
        finally:
            os.close(fd)
    parent, name = os.path.split(real)
    fd, back = open_dir(parent), os.open(".", os.O_RDONLY)
    try:
        st = os.lstat(name, dir_fd=fd)
        if (st.st_dev, st.st_ino) != checked:
            raise OSError("檢查之後被換成別的目錄")
        os.fchdir(fd)
        shutil.rmtree(name)
    finally:
        os.fchdir(back)
        os.close(back)
        os.close(fd)


def survey(repo):
    """回 (protected, blocked, unknown, unstarted)：現在開著的 session 要保護什麼、有哪些判不出來。"""
    cwds, dirs, unknown, unstarted = live_sessions()
    return *protected_dirs(repo, cwds, dirs), unknown, unstarted


def changed_since(repo, path, real, protected):
    """掃完內容之後重查開著的 session：檢查期間可能有備用程序被認領，或有新的 session 開起來。in_use 仍排在它後面當最後一關。"""
    now, blocked, unknown, unstarted = survey(repo)
    if blocked:
        return blocked
    why = path_problem(path, now, unknown, unstarted)[1]
    if why is None and now.keys() - protected.keys():  # 多出來的可能在裡面，要重掃才知道
        why = scan(real, now)[0]
    return why


def clean_one(path, repo, protected, blocked, unknown, unstarted):
    """回一行結果。"""
    real, why = path_problem(path, protected, unknown, unstarted)
    if real is None and why is None:
        return f"已不存在：{path}"
    locked, checked = [], None
    why = why or blocked
    if why is None:
        try:
            checked = key(real)
        except OSError as e:
            why = f"讀不到：{e}"
    if why is None:
        why = above_problem(real)
    if why is None:
        why, locked = scan(real, protected)
    if why is None:
        why = changed_since(repo, path, real, protected)
    if why is None:
        why = in_use(real)
    if why is not None:
        return f"保留：{path!r}：{why}"
    try:
        delete(real, checked, locked)
    except OSError as e:
        return f"保留：{path!r}：刪除失敗，可能只剩部分內容：{e}"
    return f"保留：{path!r}：刪除後路徑還在" if os.path.lexists(real) else f"已刪除：{path}"


def main():
    ap = argparse.ArgumentParser(description="刪掉 issue worktree 的交付檔宣告的暫存副本（清 worktree 之前跑）。")
    ap.add_argument("--repo", required=True, help="該 worktree 所屬 repo 的路徑")
    ap.add_argument("--worktree", required=True, help="要清的 worktree 絕對路徑")
    ap.add_argument("--user-authorized", action="store_true", help="與 worktree-clean-check.py 同一個旗標，條件相同")
    a = ap.parse_args()
    problems, _ = wcc.evaluate(a.repo, a.worktree, authorized=a.user_authorized)
    if problems:
        print("清理檢查沒過，暫存副本一份都不刪：")
        for p in problems:
            print(f"- {p}")
        return 1
    wt = os.path.realpath(a.worktree)
    result, fields, problems = wcc.read_result(wt)
    if result is None or result.name != "result.json":
        print("沒有 result.json，沒有暫存副本的宣告：不刪")
        return 0
    # --user-authorized 的清理檢查不看交付檔的自報：寫法不合格或不是這個 worktree 的，不能拿來決定刪什麼
    if problems or fields.get("Worktree") != wt or wcc.SCRATCH_KEY not in fields:
        print(f"result.json 不合格、不是這個 worktree 的，或沒有 {wcc.SCRATCH_KEY}：一份都不刪")
        return 3
    paths = wcc.scratch_paths(fields[wcc.SCRATCH_KEY])
    if not paths:
        print("交付檔宣告沒有暫存副本")
        return 0
    state = survey(a.repo)
    for path in paths:
        print(clean_one(path, a.repo, *state))
    return 0


if __name__ == "__main__":
    sys.exit(main())
