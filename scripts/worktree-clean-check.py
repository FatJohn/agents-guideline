#!/usr/bin/env python3
"""判定盤點 session 能不能不問使用者就清掉一個 issue worktree（worktree-session SKILL §3「直接清」）。

規則是 fail-closed：任何檢查失敗、工具不在、輸出讀不懂、欄位不符，一律回 exit 1，由盤點 session 保留
worktree 並回報。全部檢查都會跑完，一次列出所有原因。exit 0 只代表「可以開始關 session」，不代表已清。

只讀：`git fetch` 只更新遠端 ref，其餘是 git／gh／lsof／ps 的查詢與 `stall-check.py --json`，不關 session、
不刪任何東西。

交付檔是 `.worktrees/result.json`（issue #127：parse_result_json，Python 內建 JSON 解析、重複 key 擋）或過渡期的 result.md
（parse_result，逐行解析，下面各段說的 result.md 寫法規則只適用它）；兩份同時存在就擋（read_result）。

result.md 裡能從 git 與 PR 算出來的欄位（DERIVED：Branch、Base SHA、Candidate SHA、Dirty、Merged）不讀、不比對，缺了或
寫錯都不擋（重複或後面接延續行照擋）：branch 取 `git worktree list`，交付清單的起點取 HEAD 與同 branch 各 MERGED PR（head
在 HEAD 歷史上的）baseRefOid 的 merge-base，HEAD 由「PR head 等於 HEAD」綁定，dirty 由 git status 判，merge commit 取 PR read-back。
來源證明只留 `Worktree` 欄等於這個 worktree、`Issue` 有值、整份寫法合格，以及 result.md 的 mtime 晚於 worktree HEAD 最後
一筆 reflog 的那一秒（2026-11-30，issue #92）。

session 自報的收尾只有 `Status: done`（舊寫法 `merged` 照認），PR 有沒有 merge 由腳本推導，不要求 session 在 merge 後回頭改
result.md（issue #104）：每條 branch（現在這條，加上這個 worktree 的 HEAD reflog 切換過、還在的本機 branch）都要沒有 OPEN 的
PR，且有 head 等於 tip 的 MERGED PR、完整交付 diff 都在 PR 的 base 上，或沒有這種 PR、tip 是 origin 預設 branch 的祖先。
交付 diff 與 base 不同的檔，PR 的 merge commit 裡的版本就是 HEAD 的版本、之後 base 又改過同一個檔的照放行（issue #141，見 changed_after_merge）；
只放寬有 head 等於 tip 的 MERGED PR 這條路徑，沒有這種 PR 的（head_in_default_base）照舊要求內容相同。

`--user-authorized`（SKILL §3「使用者說『做完』或授權清」）：使用者當次對這個 worktree 說做完或授權清時才帶。
result.json 與 result.md 同時存在、或交付檔不是一般檔時這個模式照擋。
不看 result.md 的自報欄位、`Keep ignored`、字元白名單與 HTML entity，沒有 result.md 也可以；PR read-back、交付內容
在 base、工作區乾淨、閒置、憑證形狀、巢狀 repo 照擋。result.md 只剩 `Disposable secrets` 會被採用（條件見 evaluate）。

已知判不到的形狀（都是用 cwd 與 git 狀態判定的固有限制）：
  - cwd 在別處、但開著 worktree 內檔案寫入的 process；
  - 只留在 worktree reflog 或 `refs/worktree/*` 的 commit（`git reset` 丟掉的）；進行中的 merge；
  - 手寫的 result.md：來源是交付檔的自報；result.md 模板之外的備註不判讀語意，只擋白名單外的字元、HTML entity 與第二個近似 `Keep ignored` 的字串；
    可推導欄位同一行的值、隔一個空行或 `#` 行之後的自由文字（「先別清」）也一樣不判讀（issue #92 要求這幾欄格式不對不擋）；
  - result.md 的新舊只看 mtime：上一輪的 result.md 在這一輪 merge 之後又被編輯過（任何一行），就當成這一輪的自報；
    reflog 只讀 `git reflog HEAD`：worktree 的 logs/HEAD 被刪又關掉 logAllRefUpdates 時會退回讀 branch 的 reflog、帶
    GIT_COMMITTER_DATE 的 checkout 會寫進假時間、從別的 checkout `update-ref` 移動 branch 不寫這個 worktree 的 HEAD reflog；
  - 同一個 worktree 換了 branch 名再開下一個 PR，而舊 branch 已經刪掉：舊 branch 只從 HEAD reflog 的 `checkout: moving from`
    找，本機 ref 不在就不查它的 PR，舊 PR 在 base 被 revert 時交付清單會漏掉它的 commit；
  - 沒有 head 等於 HEAD 的 MERGED PR 時，HEAD 是 origin 預設 branch 的祖先就算交付已在 base：直接 push 進預設 branch、之後被
    revert 的 commit 判不到；base 不是預設 branch 的 stacked 工作照擋（偏保守）；預設 branch 取 `git ls-remote --symref
    origin HEAD`，origin URL 被換成別的 remote 時照單全收（gh 也查同一個 remote）；
  - head 等於 HEAD 的 MERGED PR 那條路徑不查 worktree HEAD reflog（amend 掉的舊 commit 太常見）：`--user-authorized` 下，
    寫完 result.md 之後在 detached HEAD 做的 commit 判不到（自動模式由 result.md 比 reflog 新那條擋）；
  - stash 只認這個 worktree 用過、本機還在的 branch 上的 `WIP on <b>:`／`On <b>:`，且只在有 branch 走
    沒有 MERGED PR 的路徑時查：detached HEAD 或已刪 branch 上的 stash、每條 branch 都走 MERGED PR 路徑時的 stash 都判不到；refs/stash 是整個 repo 共用的，清 worktree 不會刪掉它，只是沒人提醒它還在；
  - 工具專屬產物目錄（REBUILDABLE 等舊白名單）的內容不逐檔檢查；其他 ignored 目錄逐檔比對檔名，只認得
    CREDENTIAL_PATTERNS 列的憑證形狀與巢狀 `.git`，內容不判讀：憑證改了名字、使用者手寫的筆記、本地設定，
    都要靠 issue session 在 `Keep ignored` 欄宣告；檔名長成編譯產物（`*.class`、`*.dex`、Xcode 索引
    `records/<ID 末兩碼>/<原始檔>-<ID>`）的不比對 `*credential*`，取了這種名字的憑證判不到；
  - 根目錄 `.venv`、`.pytest_cache`、`.husky/_` 內「沒有 tracked 檔」的比對（fold_path）只在 APFS 窮舉過：HFS+ 會忽略零寬字元，
    commit 路徑 `.ve<U+200C>nv/t` 比對不到；ext4 casefold、ZFS、NTFS 未驗；
  - result.md 備註或其他欄裡用白名單內字元寫成的第二份 Keep 宣告：數字或 CJK 同形字代字母（`Keep ign0red`、
    `ign〇red`）、沒有分號的 HTML entity（`Keep&nbspignored`）；腳本只採用行首嚴格的 `Keep ignored:` 那一行
    （2026-11-11 使用者決定接受這個殘留，不再列舉）；
  - 讀不到的目錄：git status 只在 stderr 警告、不列出它（ignored 目錄底下讀不到的子目錄另會擋）；
  - 互動 shell 只跑 builtin 迴圈、沒有子程序時，看起來和閒置相同；
  - idle session 的 helper（見 session_helper）：留在 session 的 process group 卻忽略或攔截 SIGHUP（nohup）的子孫，關 session
    後不會跟著結束（macOS 的 ps 沒有 sigignore／sigcatch 欄，讀不到）；session、MCP server 或 LSP 直接起、執行檔名在
    HELPER_NAMES 裡的工作（例如 `node build.js`、`python3 -m http.server`），看起來和 helper 相同；名稱取自 ps 的 comm，
    process 自己改過的 title 或 `exec -a` 給的 argv[0] 都會照單全收；
  - `Blocker` 之後第一個行首 `Open questions:`／`Notes:` 起到檔尾不解析欄位（寫在那裡的必填欄等於沒寫，欄位行數仍數全檔）；
    `Open questions` 只比對整段是不是「無」，不判讀題目內容；
  - 非判定欄同一行用單一空白接 `Blocker:`／`Pending authorization:`（`Verification: x Blocker: …`）：只認行首與 INLINE 的
    兩個空白分隔，不判讀這種寫法；
  - session 在等使用者回答時，stall-check 的狀態也是 idle；
  - 開發工具 daemon（見 tool_daemon）：名稱取自 ps 的 comm、參數取自 args，`exec -a adb` 改名並帶上 server 參數的工作也會
    放行（和 HELPER_NAMES 一樣只認名稱，不驗執行檔）；args 以空白切開，參數值本身含空白（例如 `-L` 的值）時切出來的片段會被當成參數，看起來像 server／hostagent 的呼叫法；
    worktree 內 bind 的 unix socket 檔名本身取成 `->0x<hex>` 時，和未綁定 socket 分不出來；刪掉 worktree 後
    daemon 照常運作，但 colima VM 裡掛載 worktree 的 container 會失去檔案（cwd 判不到掛載，這條擋法本來就只在 colima 從
    worktree 內啟動時才碰巧生效）；
  - merge 後 base 又改過的交付檔（見 changed_after_merge）：只認整檔改回 branch 之前內容或刪掉的 revert；部分 revert、
    revert 後又改過的照放行；base 刪掉 branch 新增的檔（例如換成新版圖檔）也當成撤回照擋；`git replace` 換掉的物件照單全收；
  - stacked PR：內容核對的對象是該 PR 的 base branch，不一定是 main；
  - `--user-authorized`：`Pending authorization` 真的列了還沒做的事也不擋；`Keep ignored` 宣告要保留的 ignored 檔
    會跟著刪（2026-11-23 使用者決定接受：交付已合併就夠）。
exit code：可清 0；不可清 1；參數錯 2。"""
import argparse
import fnmatch
import json
import os
import re
import stat
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path

STALL_CHECK = Path(__file__).resolve().parent / "stall-check.py"
TIMEOUT = 60
PR_LIMIT = 20  # 回傳數到上限就當清單可能被截斷，擋：較舊的 MERGED PR 會從交付清單的起點漏掉
SHELLS = {"zsh", "bash", "sh", "fish", "dash"}  # 只有 idle 的 claude 當子程序時也算閒置：Orca 的分頁是 `-zsh -l` → `claude`
# idle session helper 鏈上每個 process 的執行檔名（ps `comm` 欄的 basename，不分大小寫）都要在這裡，認不得的一律不算 helper：
# shell、sudo、env、caffeinate、make 與另一個 claude 會執行任意指令，列舉不完（2026-11-30 對抗性探測：ksh、pwsh、
# `busybox sh`、路徑含空白的 bash 都繞過了 shell 名單）。名稱來自實測與被擋紀錄（node、sourcekit-lsp、dart）與常見的
# LSP／MCP 啟動方式；沒列到的 helper 只是照擋。
HELPER_NAMES = {"node", "bun", "deno", "python", "python3", "uv", "uvx", "dart", "java", "gopls", "rust-analyzer", "clangd"}
HELPER_NAME_RE = re.compile(r"python3\.\d+|.*(?:-lsp|language-?server|langserver)")
# `npx -y <pkg>` 起的 MCP server：npm 把 process title 改成 `npm exec <pkg>`，comm 讀到的就是這串（2026-11-30 實測
# `npm exec @mobilenext/mobile-mcp@latest` → `node …/mcp-server-mobile`）。它底下的子程序照樣逐一比對名單。
NPM_EXEC_RE = re.compile(r"npm exec \S+")
# 開發工具的常駐 daemon（issue #141，2026-12-08～10 擋下紀錄：adb server、Android 模擬器、Xcode 的 DTServiceHub、colima 的
# limactl）：第一次從 worktree 內啟動時繼承了 cwd，之後轉給 launchd（ppid 1）常駐，不屬於任何 session，刪掉 worktree 後照常運作
# （2026-12-08 colima 的 limactl 在 cwd 那個 worktree 刪掉後仍在跑）。根（ppid 1 那個）的執行檔名要在 DAEMON_ROOTS，它底下的
# 子孫要在 DAEMON_ROOTS 或 DAEMON_CHILDREN（limactl 起的 ssh、模擬器的 crashpad_handler／netsimd）；比對 comm 的 basename、
# 分大小寫。鏈上任何一個開著 worktree 內 cwd 以外的檔（含執行檔本身）就不算。名單外的 daemon 照擋。
DAEMON_ROOTS = {"adb", "DTServiceHub", "limactl", "qemu-system-aarch64"}
DAEMON_CHILDREN = {"ssh", "crashpad_handler", "netsimd"}
# 同名但不是 daemon 的用法照擋：adb 只認 server（`adb -L tcp:5037 fork-server server --reply-fd 4`，fork-server 前只能是 `-a`
# 與 `-L <值>`，adb client 起 server 時只帶這兩種），nohup 的 `adb shell am instrument …`、`adb -e shell …` 不算；limactl 只認 `limactl hostagent …`／`limactl usernet …`。
# 以空白切 args：執行檔路徑含空白時切不準，照擋。
ADB_SERVER = ("fork-server", "server")
ADB_PRE_RE = re.compile(r"(?:(?:-a|-L \S+)(?: |$))*")
LIMA_DAEMONS = {"hostagent", "usernet"}
COMM_RE = re.compile(r"\s*(\d+) (.*)$")
# 舊白名單：工具專屬、重建得回來的 ignored 目錄，整包放行、不逐檔看。build、bin、out 這類泛用名不列：常是一般目錄，
# 裡面可能放密鑰或本地 commit，所以走下面 CREDENTIAL_PATTERNS 的逐檔比對。比對 status 回報為目錄（尾 `/`）的最後一段，
# 或 self_ignoring_root 認得的自我忽略目錄。
REBUILDABLE = {"node_modules", "DerivedData", "Pods", ".dart_tool", ".gradle", ".next", ".venv", "__pycache__", ".pytest_cache"}
REBUILDABLE_NAMES = {".DS_Store"}
# 巢狀在別的 ignored 目錄底下也整包放行、不往下找的產物目錄（比對路徑尾段，分大小寫）。2026-11 Flutter 外掛的 worktree 實測：
# `example/build/ios/SourcePackages/` 是 Xcode 放 SwiftPM 依賴的地方（DerivedData 底下同一個目錄），每個 checkout 都帶 `.git`；
# `example/ios/Flutter/ephemeral/` 是 flutter 工具產生的，裡面有 `flutter_native_integration.env`。只有 `ephemeral` 一段不放行：名稱太泛用。
# 底下有 tracked 檔、或本身是 git repo 的不算（nested_rebuildable）。
NESTED_REBUILDABLE = (("SourcePackages",), ("Flutter", "ephemeral"))
# husky 在 .husky/_ 產生的檔名（實測本機 husky 目錄）；這裡以外的東西可能是使用者放的，不放行
HUSKY_GENERATED = {".gitignore", "h", "husky.sh", "applypatch-msg", "commit-msg", "post-applypatch", "post-checkout", "post-commit",
                   "post-merge", "post-rewrite", "pre-applypatch", "pre-auto-gc", "pre-commit", "pre-merge-commit", "pre-push",
                   "pre-rebase", "prepare-commit-msg"}
MARKER_MAX_BYTES = 4096
SELF_IGNORING = {".pytest_cache", ".venv", ".husky/_"}  # 實測過會在目錄內放 `*` 的 .gitignore 的工具（相對 worktree 根目錄）；其他路徑沒有這個形狀，不放行
# 上面的舊白名單之外，ignored 檔預設可清（2026-11-11 使用者決定）：issue session 要保留的寫在 result.md 的
# `Keep ignored` 欄，非「無」就擋；欄位缺就擋。下列憑證形狀（比對路徑每一段，NFKC＋去掉格式字元＋casefold＋
# 去尾端空白與點，所以 `.ENV`、`Foo.PEM`、`.e<U+200B>nv` 都算）照擋，除非逐條列在 `Disposable secrets` 欄。
CREDENTIAL_PATTERNS = (
    ".env*", "*.env", "*.env[.~]*",  # dotenv，含 .env.local、.envrc、prod.env.local
    # 私鑰與憑證包（p8 是 Apple APNs／App Store Connect API key），含 `.bak`、`.old`、`~` 這類備份或改名後綴
    "*.pem", "*.key", "*.p12", "*.pfx", "*.p8", "*.ppk", "*.pem[.~]*", "*.key[.~]*", "*.p12[.~]*", "*.pfx[.~]*",
    "*.keystore", "*.jks", "*.keystore[.~]*", "*.jks[.~]*", "key.properties", "keystore.properties",  # Android／Java 簽章
    "*credential*", "client_secret*", "*service-account*", "*service_account*", "*serviceaccount*",  # 雲端與 OAuth 憑證
    "secret.*", "secrets.*", "*.secret", "*.secrets", "token.json",  # 慣用的密鑰設定檔名
    "id_rsa*", "id_dsa*", "id_ecdsa*", "id_ed25519*",  # 沒有副檔名的 SSH 私鑰
    ".npmrc", ".netrc", ".pypirc", ".pgpass", ".htpasswd", "*kubeconfig*", "*.ovpn", "*.kdbx",  # token、密碼、連線設定
    "*.tfstate*", "*.tfvars",  # Terraform state 與變數檔常含明文密鑰
)
# 編譯產物的檔名照抄原始碼的型別名，`*credential*` 會命中 SDK 的型別（issue #115，2026-12-04～08 實測擋下的兩類）：
# JVM／Android 的 `InternalAuthCredential$Companion.class`／`.dex`，與 Xcode 索引的 `records/<ID 末兩碼>/ASCredentialIdentity.h-<ID>`。
# 只有路徑最後一段長成這兩種形狀時，才不比對 `*credential*`，其他憑證形狀與目錄段照比；形狀比對原始檔名、分大小寫、
# 不做 NFKC，全形或尾端空白的變形照擋。
COMPILED_EXEMPT_PATTERNS = ("*credential*",)
COMPILED_NAME_RE = re.compile(r"[A-Za-z0-9_$]+\.(?:class|dex)")
XCODE_RECORD_DIR_RE = re.compile(r"[0-9A-Z]{2}")
XCODE_RECORD_NAME_RE = re.compile(r"[A-Za-z0-9_+]+\.(?:h|hh|hpp|m|mm|c|cc|cpp|swift)-[0-9A-Z]+")
# session 自報做完的值。merged 是 #104 之前的寫法（merge 後才寫），已開著的 session 還會寫，照認、判定與 done 相同。
DONE_STATUSES = ("done", "merged")
# SKILL §2 模板的 Status 值（給 result-check.py 自查用；merged 是舊寫法，新寫一律用 done）
STATUSES = ("working", "blocked", "awaiting verification", "ready for authorization", "done", "unknown")
PS_FORMAT = "pid=,ppid=,pgid=,tpgid=,args="
PS_RE = re.compile(r"\s*(\d+)\s+(\d+)\s+(\d+)\s+(-?\d+)(?:\s(.*))?$")
KEYS = ("Issue", "Status", "Worktree", "Branch", "Base SHA", "Candidate SHA", "Dirty", "Files changed", "Keep ignored",
        "Verification", "PR / CI", "Cross-issue risk", "Pending authorization", "Blocker", "Merged")
OPTIONAL = ("Disposable secrets",)  # 可省略；出現就只能一行
# 兩個判定欄只收這兩個值（issue #124）：補充說明寫在 FREE_KEYS，不寫進值裡。舊寫法整欄只寫「無」照過，其他照擋。
FIXED_VALUES = ("無", "有")
# 給人看、不判讀的欄。第一個 Blocker 行之後、行首是這兩欄之一的那一行起到檔尾都不解析欄位（備註段），只做全文的
# 字元白名單、HTML entity 與 Keep ignored 次數檢查；出現在 Blocker 之前的同名行照一般文字處理。
FREE_KEYS = ("Open questions", "Notes")
# 可由 git 與 PR 算出、腳本不讀的欄位（docstring）：缺、格式不對都不擋；重複與行首是這些欄的延續行照擋，免得它們成了
# 判定欄之外寫「還要等授權」的地方（2026-11-30 對抗性探測）。仍列在 KEYS 裡，供分辨「下一行是不是欄位」。
DERIVED = ("Branch", "Base SHA", "Candidate SHA", "Dirty", "Merged")
# 模板裡只有這兩行是同一行多欄；其他欄的值就是整行剩下的內容，判定欄不能藏在別的欄後面。
INLINE = {"Worktree": ("Branch",), "Base SHA": ("Candidate SHA", "Dirty")}
LINE_START_RE = re.compile(r"^(?:" + "|".join(re.escape(k) for k in KEYS + OPTIONAL) + r"):")
INVISIBLE_RE = re.compile("[\ufeff\u200b-\u200f\u2060]")
LOCKED = object()
HEX_RE = re.compile(r"[0-9a-fA-F]{7,40}|[0-9a-fA-F]{64}")
FULL_SHA_RE = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")  # gh 回的 oid 交給 git 前要是完整 SHA：縮寫會先被當成 ref 名解析
KEEP_LOOSE_RE = re.compile("[\\W_]*".join("keep") + "[\\W_]*" + "[\\W_]*".join("ignored"))  # 字母之間可夾任何非字母
# result.md 的字元白名單（2026-11-11 使用者決定）：同形字、組合字元、HTML entity 列舉不完，白名單外一律擋。
# ASCII、§·×、一般標點（U+2010–2027：破折號、引號、刪節號）、箭頭、CJK 標點與假名、注音、CJK 漢字、全形字與半形片假名
# （NFKC 後再比）；半形韓文 U+FFA0–FFDC 不收。
ALLOWED_RANGES = ((0x20, 0x7E), (0xA7, 0xA7), (0xB7, 0xB7), (0xD7, 0xD7), (0x2010, 0x2027), (0x2190, 0x21FF),
                  (0x3000, 0x30FF), (0x3100, 0x312F), (0x3400, 0x4DBF), (0x4E00, 0x9FFF), (0xFF01, 0xFF9F), (0xFFE0, 0xFFEF))
ENTITY_RE = re.compile(r"&#?\w+;")
# result.json（issue #127）：key 與 result.md 的欄位名相同，值一律是字串、逐字比對（不去空白、不去不可見字元，寫錯就是
# 不等於「無」或 done，照擋），所以不需要 result.md 的字元白名單、HTML entity 與 Keep ignored 次數檢查；Notes 等自由文字
# 寫什麼都不影響判定。重複的 key、模板外的 key、缺必要欄位、值不是字串都擋。
JSON_REQUIRED = tuple(k for k in KEYS if k not in DERIVED) + ("Open questions",)
# session 在 repo 外建的暫存副本（issue #213）：「無」，或一行一個絕對路徑。必填，但缺了由 scratch_problems 判、不由 parse_result_json
# 判：issue-status.py 用同一個解析，缺欄的交付檔（例如改版前起的 session）要照樣報交付，再由清理檢查擋下、指出缺哪一欄。
SCRATCH_KEY = "Scratch copies"
JSON_OPTIONAL = DERIVED + OPTIONAL + ("Notes", SCRATCH_KEY)
# 兩份同時存在時判不出哪份是這一輪的自報：一律擋，不挑一份用。
RESULT_NAMES = ("result.json", "result.md")


class DuplicateKey(ValueError):
    pass


def no_duplicates(pairs):
    seen = set()
    for key, _ in pairs:
        if key in seen:
            raise DuplicateKey(key)
        seen.add(key)
    return dict(pairs)


def parse_result_json(raw):
    """result.json 的 bytes -> (fields, problems)，fields 的形狀與 parse_result 相同。只檢查結構（與 parse_result 一樣不判讀
    兩個旗標與 Status 的值，那些由 self_report_problems／value_problems 判）。"""
    try:
        data = json.loads(raw.decode("utf-8"), object_pairs_hook=no_duplicates)
    except DuplicateKey as e:
        return {}, [f"result.json 的 key {e.args[0]!r} 出現不只一次：每個欄位只能寫一次"]
    except UnicodeDecodeError:
        return {}, ["result.json 不是 UTF-8"]
    except (ValueError, RecursionError) as e:
        return {}, [f"result.json 不是合法的 JSON：{e}"]
    if not isinstance(data, dict):
        return {}, ["result.json 最外層要是一個物件（{…}）"]
    problems = []
    for key, value in data.items():
        try:
            key.encode("utf-8")
            if isinstance(value, str):
                value.encode("utf-8")
        except UnicodeEncodeError:  # 孤立 surrogate（`"\ud800"`）：json.loads 照收，印出時會讓 issue-status.py 崩潰
            return {}, [f"result.json 的 {key!r} 含無效的 Unicode（孤立的 \\ud800–\\udfff 跳脫）"]
    unknown = [k for k in data if k not in JSON_REQUIRED + JSON_OPTIONAL]
    if unknown:
        problems.append(f"result.json 有模板外的 key：{unknown}；可用的 key 跑 result-check.py --template 看")
    missing = [k for k in JSON_REQUIRED if k not in data]
    if missing:
        problems.append(f"result.json 缺必要欄位：{missing}")
    for key, value in data.items():
        if key in JSON_REQUIRED + JSON_OPTIONAL and not isinstance(value, str):
            problems.append(f"result.json 的 {key} 要是字串，實際是 {type(value).__name__}")
    return {k: v for k, v in data.items() if k in JSON_REQUIRED + JSON_OPTIONAL and isinstance(v, str)}, problems


def read_result(wt):
    """回 (path, fields, problems)：採用 `.worktrees/` 底下哪一份交付檔。沒有就 (None, None, [])；result.json 與 result.md
    同時存在就 (None, None, [原因])。存在卻不是一般檔的（目錄、斷掉的 symlink）當成沒有，由呼叫端決定擋不擋。"""
    d = Path(wt) / ".worktrees"
    present = [d / n for n in RESULT_NAMES if os.path.lexists(d / n)]
    if len(present) > 1:
        return None, None, ["result.json 與 result.md 同時存在，判不出哪份是這一輪的自報：只留一份（新寫的用 result.json，刪掉 result.md）"]
    path = next((p for p in present if p.is_file()), None)
    if path is None:
        return None, None, []
    if path.name == "result.json":
        fields, problems = parse_result_json(path.read_bytes())
    else:
        fields, problems = parse_result(path.read_text(encoding="utf-8", errors="replace"))
    return path, fields, problems


def blank_issue(value):
    """Issue 是空的或 unknown（去掉不可見字元與空白後判）：result.json 的值不去空白，`" "`、`" unknown"` 也要擋。"""
    value = INVISIBLE_RE.sub("", value or "").strip()
    return not value or value.lower().startswith("unknown")


def value_problems(fields, wt=None):
    """給 issue session 寫完自查（result-check.py）：不管做完沒，值寫得對不對。Status 是不是 done 不在這裡判。"""
    problems = []
    if blank_issue(fields.get("Issue")):
        problems.append("Issue 是空的或 unknown：填 tracker 連結或編號")
    status = fields.get("Status")
    if status is not None and status not in STATUSES + ("merged",):  # merged 是舊寫法，清理檢查照認
        problems.append(f"Status 只能填 {' | '.join(STATUSES)}，實際 {status!r}")
    if wt is not None and fields.get("Worktree") is not None and fields["Worktree"] != wt:
        problems.append(f"Worktree 要是這個 worktree 的絕對路徑 {wt}，實際 {fields['Worktree']!r}")
    for key in ("Pending authorization", "Blocker"):
        if key in fields and fields[key] not in FIXED_VALUES:
            problems.append(f"{key} 只能填「無」或「有」，實際 {fields[key]!r}；補充說明寫在 Notes")
    if fields.get("Open questions") not in (None, "無") and fields.get("Pending authorization") == fields.get("Blocker") == "無":
        problems.append("Open questions 還有題目，但 Pending authorization 與 Blocker 都是「無」：有待答題就把對應欄填「有」")
    return problems


def scratch_paths(value):
    """Scratch copies 欄的值 -> 宣告的路徑，原樣不去空白。"""
    return [] if value == "無" else value.split("\n")


def scratch_path_ok(path):
    """絕對路徑、前後沒有空白、沒有不可見字元。多一個空白就是另一個路徑，會被當成已不存在，真的那份留在磁碟上。"""
    return os.path.isabs(path) and path == path.strip() and path.isprintable()


def scratch_problems(fields, name):
    """Scratch copies 有沒有宣告、寫法對不對。路徑能不能刪由 scratch-clean.py 判，不影響 worktree 能不能清。
    result.md 沒有這一欄（過渡期照舊判定，宣告不了也不刪任何暫存副本）。"""
    if name != "result.json":
        return []
    if SCRATCH_KEY not in fields:
        return [f"result.json 缺必要欄位：['{SCRATCH_KEY}']；填這個 session 用過的 repo 外暫存副本與探針目錄，沒有寫「無」"]
    bad = [p for p in scratch_paths(fields[SCRATCH_KEY]) if not scratch_path_ok(p)]
    return [f"{SCRATCH_KEY} 只能填「無」或一行一個絕對路徑（前後不留空白、沒有不可見字元），不對的行：{bad[:5]}"] if bad else []


def run(cmd, cwd=None, env=None):
    """回 (returncode, stdout)；找不到指令回 127，逾時回 124。"""
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT, cwd=cwd, env=env, errors="replace")
    except FileNotFoundError:
        return 127, ""
    except subprocess.TimeoutExpired:
        return 124, ""
    except OSError:  # 例如路徑太多超過 ARG_MAX
        return 126, ""
    return p.returncode, p.stdout


def git(path, *args):
    return run(["git", "--no-optional-locks", "-C", str(path), *args])


def free_region_start(lines):
    """FREE_KEYS 備註段開始的行號；沒有就回 len(lines)。只認第一個 `Blocker:` 行之後的行首寫法。"""
    blocker = next((i for i, ln in enumerate(lines) if ln.startswith("Blocker:")), None)
    if blocker is None:
        return len(lines)
    free = re.compile(r"(?:" + "|".join(map(re.escape, FREE_KEYS)) + r"):")
    return next((i for i in range(blocker + 1, len(lines)) if free.match(lines[i])), len(lines))


def open_questions(free):
    """備註段裡 `Open questions:` 到下一個 `Notes:` 行（或檔尾）的文字，去頭尾空白；沒有這欄回 None。"""
    start = next((i for i, ln in enumerate(free) if ln.startswith("Open questions:")), None)
    if start is None:
        return None
    end = next((i for i in range(start + 1, len(free)) if free[i].startswith("Notes:")), len(free))
    return "\n".join([free[start][len("Open questions:"):]] + free[start + 1:end]).strip()


def parse_result(text):
    """回 (fields, problems)。先去掉不可見字元；欄位只認行首，同一行多欄只限 INLINE。模板每欄要恰好出現一次（大小寫、
    條列、粗體、全形冒號的變形都算同一欄），判定用的值後面不能接延續行。白名單外的字元與 HTML entity 一律擋。"""
    problems = []
    bad = sorted({c for c in text.removeprefix("\ufeff") if not allowed_char(c)})
    if bad:
        problems.append(f"result.md 有白名單外的字元，判不出寫法：{[f'U+{ord(c):04X}' for c in bad][:10]}")
    if ENTITY_RE.search(text):
        problems.append("result.md 有 HTML entity（&…;），判不出寫法")
    text = INVISIBLE_RE.sub("", text)
    all_lines = text.splitlines()
    cut = free_region_start(all_lines)
    lines = all_lines[:cut]
    fields = {}
    for line in lines:
        if not LINE_START_RE.match(line):
            continue
        first, rest = line.split(":", 1)
        allowed = INLINE.get(first, ())
        pieces = re.split(r"(?:\s{2,}|\t+)(" + "|".join(map(re.escape, allowed)) + r"):", rest) if allowed else [rest]
        fields.setdefault(first, pieces[0].strip())
        for key, value in zip(pieces[1::2], pieces[2::2]):
            fields.setdefault(key, value.strip())
    for key in KEYS + OPTIONAL:
        loose = re.compile(r"(?:^\s*(?:[-*>#\d.]+\s*)?(?:\*\*)?|\s\s|\t)" + re.escape(key) + r"(?:\*\*)?\s*[:：]", re.IGNORECASE)
        hits = sum(1 for ln in all_lines if loose.search(ln))
        if key in OPTIONAL + DERIVED and hits > 1:
            problems.append(f"result.md 的 {key} 欄最多一行，實際 {hits} 行")
        elif key not in OPTIONAL + DERIVED and hits != 1:
            problems.append(f"result.md 的 {key} 欄應恰好一行，實際 {hits} 行")
    for i, ln in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        at_end = not any(rest.strip() for rest in lines[i + 1:])
        if re.match(r"(?:Status|Pending authorization|Blocker|Keep ignored):", ln) and not LINE_START_RE.match(nxt) \
                and not at_end:
            problems.append(f"result.md 的 {ln.split(':')[0]} 欄後面不是下一個欄位")
        if re.match(r"(?:" + "|".join(map(re.escape, DERIVED + OPTIONAL)) + r"):", ln) and nxt.strip() and not LINE_START_RE.match(nxt) \
                and not nxt.startswith("#"):
            problems.append(f"result.md 的 {ln.split(':')[0]} 欄後面有延續行")
    # Keep ignored 決定刪不刪：正規化後任何近似寫法（`Keep-ignored`、`KeepIgnored`、全形）在任何位置再出現一次就判不出，擋
    if len(KEEP_LOOSE_RE.findall(norm_name(text))) > 1:
        problems.append("result.md 的 Keep ignored 出現不只一次")
    # 交叉檢查只讀第一段 Open questions：任何近似寫法（條列、粗體、標題、大小寫、沒有冒號）再出現一次就判不出，擋
    oq_loose = re.compile(r"^\s*(?:[-*>#\d.]+\s*)?(?:\*\*)?open\s*questions\b", re.IGNORECASE)
    if sum(1 for ln in all_lines if oq_loose.search(ln)) > 1:
        problems.append("result.md 的 Open questions 出現不只一次")
    fields["Open questions"] = open_questions(all_lines[cut:])
    return fields, problems


def allowed_char(c):
    if c in "\t\n\r":
        return True
    if unicodedata.category(c) in ("Mn", "Me", "Cf", "Cc", "Co", "Cn", "Cs"):  # 範圍內的組合字元（如假名濁點）也擋
        return False
    return any(lo <= ord(c) <= hi for lo, hi in ALLOWED_RANGES)


def worktree_entries(repo):
    """回 [(path, branch)]，第一筆是 main worktree；讀不到回 None。"""
    rc, out = git(repo, "worktree", "list", "--porcelain")
    if rc != 0:
        return None
    entries, path, branch = [], None, None
    for line in out.splitlines() + [""]:
        if line.startswith("worktree "):
            path = line[len("worktree "):]
        elif line.startswith("branch refs/heads/"):
            branch = line[len("branch refs/heads/"):]
        elif line == "locked" or line.startswith("locked "):
            branch = LOCKED
        elif not line.strip() and path:
            entries.append((os.path.realpath(path), branch))
            path, branch = None, None
    return entries or None


def is_full_oid(value, head):
    """gh 回的 oid 是不是這個 repo 的完整 SHA：長度要和 worktree 的 HEAD 相同，另一種長度在這個 repo 只會是縮寫或 ref 名。"""
    return isinstance(value, str) and len(value) == len(head) and bool(FULL_SHA_RE.fullmatch(value))


def parse_slug(url):
    m = re.match(r"^(?:[A-Za-z][A-Za-z0-9+.-]*://)?(?:[^@/]+@)?([^/:]+)[:/]+([^/]+)/([^/]+?)(?:\.git)?/?$", url.strip())
    if not m:
        return None
    host, owner, repo = m.groups()
    return f"{owner}/{repo}" if host == "github.com" else f"{host}/{owner}/{repo}"


def query_prs(repo, branch):
    """該 head branch 的 PR 陣列；查不到回 None。測試時 patch 這個函式。"""
    rc, url = git(repo, "remote", "get-url", "origin")
    slug = parse_slug(url) if rc == 0 else None
    if not slug:
        return None
    rc, out = run(["gh", "-R", slug, "pr", "list", "--head", branch, "--state", "all", "--limit", str(PR_LIMIT),
                   "--json", "number,state,headRefOid,baseRefName,baseRefOid,mergeCommit,mergedAt,url,files,changedFiles"])
    if rc != 0:
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    return data if isinstance(data, list) else None


def self_report_problems(fields, name="result.md"):
    """第 2 條裡 issue session 自報、算不出來的欄位。name 是採用的交付檔檔名，只用在訊息。"""
    problems = []
    if blank_issue(fields.get("Issue")):  # §2 規定填不出來時寫「unknown＋原因」
        problems.append(f"{name} 的 Issue 欄是空的或 unknown")
    if fields.get("Status") not in DONE_STATUSES:
        problems.append(f"Status 是 {fields.get('Status')!r}，不是 done")
    for key in ("Pending authorization", "Blocker"):
        value = fields.get(key)
        if value == "有":
            problems.append(f"{key} 是「有」：還有題目在等使用者（題號寫在 Open questions）")
        elif value not in FIXED_VALUES:
            problems.append(f"{key} 格式不對：只能填「無」或「有」，實際 {value!r}；補充說明寫在 Notes")
    # 題目寫在 Open questions、擋清理靠兩個旗標：忘了把旗標改成「有」不能變成可清
    if fields.get("Open questions") not in (None, "無") and fields.get("Pending authorization") == fields.get("Blocker") == "無":
        problems.append("Open questions 還有題目，但 Pending authorization 與 Blocker 都是「無」：有待答題就把對應欄填「有」")
    return problems


def head_moved_at(wt):
    """worktree HEAD 最新一筆 reflog 的時間（切換 branch、commit、reset 都會寫）；讀不到回 None。result.md 要比它新：
    切到一個更早 merge 的 branch 時 mergedAt 比不出來（2026-11-30 對抗性探測）。"""
    rc, out = git(wt, "reflog", "-1", "--date=unix", "--format=%gd", "HEAD")
    m = re.fullmatch(r"HEAD@\{(\d+)\}", out.strip()) if rc == 0 else None
    return int(m[1]) if m else None


def other_branches(wt, branch, entries):
    """這個 worktree 的 HEAD reflog 切換過、現在還在的其他本機 branch：[(名稱, tip)]；讀不到 reflog 回 None。
    別的 worktree 正 checkout 著的 branch 不算（main worktree 的 main 也在這裡排除）。同一個 worktree 先後開過多條 branch
    時，清 worktree 只刪現在這條，舊 branch 的 PR 還開著或 commit 沒進 base 就是還沒做完（issue #104）。"""
    rc, out = git(wt, "reflog", "--format=%gs", "HEAD")
    if rc != 0:
        return None
    names = set()
    for line in out.splitlines():
        m = re.fullmatch(r"checkout: moving from (\S+) to (\S+)", line)
        if m:
            names.update(m.groups())
    checked = {b for _, b in entries if isinstance(b, str)}
    found = []
    for name in sorted(names - checked - {branch}):
        rc, tip = git(wt, "rev-parse", "--verify", "-q", f"refs/heads/{name}^{{commit}}")
        if rc == 0 and FULL_SHA_RE.fullmatch(tip.strip()):
            found.append((name, tip.strip()))
    return found


def fetch_base(repo, base_ref, fetch):
    """回 fetch 過的 `refs/remotes/origin/<base_ref>`；fetch 失敗回 None。完整 ref：本機同名 branch／tag 蓋不掉；
    fetch 明寫 refspec：窄 refspec 的 clone 也會更新。"""
    target = f"refs/remotes/origin/{base_ref}"
    if fetch and git(repo, "fetch", "-q", "origin", f"+refs/heads/{base_ref}:{target}")[0] != 0:
        return None
    return target


def pr_files(pr):
    """PR 的檔案清單；空的或筆數對不上 changedFiles（被截斷）回 None。"""
    files = [f.get("path") for f in (pr.get("files") or []) if f.get("path")]
    return files if files and len(files) == pr.get("changedFiles") else None


def head_in_default_base(repo, wt, head, prs, fetch, covered=False, ctx=None):
    """沒有 head 等於 HEAD 的 MERGED PR（沒開過 PR、PR 關掉沒 merge、merge 後 reset 到 base）時的交付判定：HEAD 要是
    origin 預設 branch 的祖先，也就是 branch 上沒有不在 base 的 commit。這個 branch 以前 MERGED 的 PR 的檔案仍要和
    base 相同：merge 後 reset 到 base、之後 base 又 revert 那個 PR 時，HEAD 還是祖先，但交付已不在 base 上。
    covered：舊 branch 的 tip 在現在的 HEAD 歷史上（換名開 PR），它的 commit 由現在這條 branch 的交付判定涵蓋，不另要求在預設
    branch 上（code-review）。走這條路徑時把預設 branch 記進 ctx["fallback"]，由 check_delivery 另查 reflog 與 stash。"""
    rc, out = git(repo, "ls-remote", "--symref", "origin", "HEAD")
    m = re.search(r"^ref: refs/heads/(\S+)\tHEAD$", out, re.M) if rc == 0 else None
    if not m:
        return ["沒有 head 等於 HEAD 的 MERGED PR，又讀不到 origin 的預設 branch"]
    base_ref = m[1]
    if ctx is not None and base_ref in ctx["branches"]:  # origin 的 HEAD 指到這個 worktree 自己的 branch（對抗性探測 P07）
        return [f"origin 的預設 branch {base_ref} 是這個 worktree 用過的 branch，不能拿來證明交付"]
    target = fetch_base(repo, base_ref, fetch)
    if target is None:
        return [f"git fetch origin {base_ref} 失敗"]
    if ctx is not None:
        ctx["fallback"].add(target)
    if not covered and git(wt, "merge-base", "--is-ancestor", head, target)[0] != 0:
        return [f"沒有 head 等於 HEAD 的 MERGED PR，且 HEAD 有不在 origin/{base_ref} 的 commit"]
    paths = set()
    for p in prs:
        if p.get("state") != "MERGED":
            continue
        files = pr_files(p)
        if files is None:
            return [f"PR #{p.get('number')} 的檔案清單是空的或不完整，算不出交付清單"]
        if p.get("baseRefName") != base_ref:
            return [f"PR #{p.get('number')} 的 base 不是 {base_ref}，判不出它的交付還在不在"]
        paths.update(files)
    if not paths:
        return []
    if undecodable(paths):
        return [undecodable(paths)]
    rc, out = run(["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(wt), "diff", "--name-only",
                   "--no-renames", "--ignore-submodules=none", target, head, "--", *sorted(paths)])
    if rc != 0:
        return [f"無法比對 origin/{base_ref} 與 HEAD"]
    if out.strip():
        return [f"交付內容與 origin/{base_ref} 不同：{', '.join(out.split())[:200]}"]
    return []


def branch_delivery(repo, wt, branch, head, fetch=True, covered=False, ctx=None):
    """第 4 條（與第 2 條的 PR read-back）：一條 branch 的交付由 PR 與 git 推導，不讀 result.md。沒有 OPEN 的 PR，且
    有恰好一個 head 等於 head 的 MERGED PR、完整交付 diff 都在它的 base 上；或沒有這種 PR、head 的 commit 都已在
    origin 預設 branch（head_in_default_base）。不以「恰好一個 PR」為前提：同 branch 先後 merge 的 PR 都算進交付清單。"""
    prs = query_prs(repo, branch)
    if prs is None:
        return ["PR 查不到（gh 失敗或 origin 解析不了）"]
    if len(prs) >= PR_LIMIT:
        return [f"這個 branch 的 PR 有 {len(prs)} 個以上，清單可能被截斷"]
    odd = [p for p in prs if not isinstance(p, dict) or p.get("state") not in ("OPEN", "CLOSED", "MERGED")]
    if odd:  # 缺 state 或寫法不對（小寫 open）時判不出還有沒有開著的 PR（對抗性探測 P08）
        return ["PR 清單裡有讀不懂 state 的項目，判不出還有沒有開著的 PR"]
    if ctx is not None:
        ctx["heads"].update(p["headRefOid"] for p in prs if p.get("state") == "MERGED"
                            and is_full_oid(p.get("headRefOid"), head))
    problems = []
    open_prs = [p for p in prs if p.get("state") == "OPEN"]
    if open_prs:
        problems.append("這個 branch 還有 OPEN 的 PR：" + "、".join(f"#{p.get('number')} {p.get('url')}" for p in open_prs))
    merged = [p for p in prs if p.get("state") == "MERGED" and p.get("headRefOid") == head]
    if not merged:
        return problems + head_in_default_base(repo, wt, head, prs, fetch, covered, ctx)
    if len(merged) != 1:
        return problems + ["沒有恰好一個 MERGED 且 head 等於 worktree HEAD 的 PR"]
    pr = merged[0]
    merge_oid = (pr.get("mergeCommit") or {}).get("oid")
    merge_oid = merge_oid if is_full_oid(merge_oid, head) else ""
    base_ref = pr.get("baseRefName")
    if not base_ref:
        return problems + ["PR 沒有 baseRefName"]
    target = fetch_base(repo, base_ref, fetch)
    if target is None:
        return problems + [f"git fetch origin {base_ref} 失敗"]
    if not merge_oid:
        problems.append("PR 沒有 merge commit（或不是完整 SHA）")
    elif git(repo, "merge-base", "--is-ancestor", merge_oid, target)[0] != 0:
        problems.append(f"merge commit 不在 origin/{base_ref} 上（可能被改寫歷史）")
    files = pr_files(pr)
    if files is None:
        return problems + ["PR 的檔案清單是空的或不完整，算不出交付清單"]
    # 起點取 PR 的 baseRefOid（merge 前的 base）與 HEAD 的 merge-base，不取 origin/<base>：一般 merge commit 合併後
    # HEAD 已是 base 的祖先，merge-base 就是 HEAD，diff 是空的，更名前的舊路徑會漏掉（gh 的 files 只列新路徑）。
    # 同 branch 每個 head 在 HEAD 歷史上的 MERGED PR，baseRefOid 都算進去（octopus）：PR#1 merge 後在 base 被 revert、
    # PR#2 再 merge 時，PR#2 的 base 已含 C1，只看它會漏掉 C1 的檔（2026-11-30 對抗性探測）。head 不在 HEAD 歷史上的
    # （squash／rebase merge 後 branch 重設到新的 base 再做一輪、同名 branch 以前的 PR）不算進起點：它的 base 會把 base 上
    # 別人的改動吸進清單（code-review）；改把它的 files 併進比對清單，它在 base 被 revert 時照擋（第三輪對抗性探測）。
    base_oids, other_files = [], set()
    for p in prs:
        if p.get("state") != "MERGED":
            continue
        h = p.get("headRefOid")
        if is_full_oid(h, head) and git(wt, "merge-base", "--is-ancestor", h, head)[0] == 0:
            base_oids.append(p.get("baseRefOid"))
            continue
        more = pr_files(p)
        if more is None:
            return problems + [f"PR #{p.get('number')} 的檔案清單是空的或不完整，算不出交付清單"]
        other_files.update(more)
    full = all(is_full_oid(b, head) for b in base_oids)
    rc, out = git(wt, "merge-base", "--octopus", head, *base_oids) if full else (1, "")
    base = out.strip()
    if rc != 0 or not HEX_RE.fullmatch(base) or base == head:
        return problems + ["算不出 HEAD 與各 MERGED PR baseRefOid 的 merge-base（或它就是 HEAD），算不出交付清單"]
    rc, out = git(wt, "diff", "--name-only", "--no-renames", "--ignore-submodules=none", "-z", base, head)
    if rc != 0:
        return problems + ["讀不到交付清單"]
    # 併入 PR 的 files 與 head 不在 HEAD 歷史上的 MERGED PR 的 files；git diff 補上更名前的舊路徑。
    paths = sorted(set(files) | other_files | {p for p in out.split("\0") if p})
    if undecodable(paths):
        return problems + [undecodable(paths)]
    rc, out = git_paths(wt, "diff", "--name-only", "--no-renames", "--ignore-submodules=none", "-z", target, head, "--",
                        *paths)
    if rc != 0:
        problems.append(f"無法比對 origin/{base_ref} 與 HEAD")
        return problems
    differ = [p for p in out.split("\0") if p]
    if not differ:
        return problems
    left, reverted = changed_after_merge(wt, base, merge_oid, pr.get("baseRefOid"), head, target, differ, other_files)
    if left:
        problems.append(f"交付內容與 origin/{base_ref} 不同：{', '.join(left)[:200]}（PR 的 merge commit 裡這些檔和 HEAD "
                        f"不同（merge 前 base 已改過同一個檔），或不是這個 branch 改的檔：先查有沒有還沒交付的改動）")
    if reverted:
        problems.append(f"交付內容與 origin/{base_ref} 不同：{', '.join(reverted)[:200]}（base 已把這些檔改回這個 branch 之前的"
                        f"內容，像是被 revert：問使用者這次交付是不是刻意撤回）")
    return problems


def undecodable(paths):
    """run() 把解不開的位元組換成 U+FFFD，這種路徑傳回 git 對不到 tree 裡那一筆，比對會漏掉它（issue #150）：照擋。"""
    bad = [p for p in paths if "\ufffd" in p]
    return f"交付清單有 UTF-8 解不開的路徑，無法原樣傳回 git 比對：{', '.join(bad)[:200]}" if bad else ""


def git_paths(path, *args):
    """git 指令的路徑參數照字面比對（不當成 glob 或 pathspec magic）。"""
    return run(["git", "--no-optional-locks", "--literal-pathspecs", "-C", str(path), *args])


def tree_entries(wt, rev, paths):
    """rev 裡 paths 各自的 (mode, oid)；不在 rev 裡的路徑沒有 key。讀不到回 None。"""
    rc, out = git_paths(wt, "ls-tree", "-z", "--full-tree", rev, "--", *paths)
    if rc != 0:
        return None
    entries = {}
    for line in out.split("\0"):
        meta, tab, path = line.partition("\t")
        fields = meta.split()
        if line and (not tab or len(fields) != 3):
            return None
        if line:
            entries[path] = (fields[0], fields[2])
    return entries


def clean_git_env():
    """給 merge proof 用的 Git 環境：不繼承任何會注入設定或替換 repo 的環境變數。"""
    env = dict(os.environ)
    for key in list(env):
        if key == "GIT_CONFIG" or key.startswith("GIT_CONFIG_"):
            env.pop(key, None)
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY",
                "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_INDEX_FILE", "GIT_TEMPLATE_DIR",
                "GIT_DEFAULT_HASH", "GIT_DEFAULT_REF_FORMAT", "GIT_ATTR_SOURCE"):
        env.pop(key, None)
    env.update({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
                "GIT_CONFIG_NOSYSTEM": "1", "GIT_ATTR_NOSYSTEM": "1"})
    return env


def object_dir(wt):
    """回 repo 實際 object directory 的絕對路徑；讀不到就回 None。"""
    rc, path = git(wt, "rev-parse", "--path-format=absolute", "--git-path", "objects")
    if rc != 0 or not path.strip():
        rc, path = git(wt, "rev-parse", "--git-path", "objects")
    if rc != 0 or not path.strip():
        return None
    path = Path(path.strip())
    return path if path.is_absolute() else (Path(wt) / path).resolve()


def merge_tree_matches(wt, merge_oid, base_parent, head):
    """只有實際 merge commit 是這兩個 parent 的無衝突重建結果時才回傳 True。"""
    if not all(isinstance(value, str) and FULL_SHA_RE.fullmatch(value)
               for value in (merge_oid, base_parent, head)):
        return False
    objects = object_dir(wt)
    if objects is None or not objects.is_dir():
        return False
    rc, object_format = git(wt, "rev-parse", "--show-object-format")
    object_format = object_format.strip()
    if rc != 0 or object_format not in ("sha1", "sha256"):
        return False
    env = clean_git_env()
    try:
        temporary = tempfile.TemporaryDirectory(prefix="worktree-clean-merge-")
    except OSError:
        return False
    with temporary as temp:
        try:
            template = Path(temp) / "template"
            template.mkdir()
            (Path(temp) / "home").mkdir()
            (Path(temp) / "xdg").mkdir()
        except OSError:
            return False
        env["HOME"] = str(Path(temp) / "home")
        env["XDG_CONFIG_HOME"] = str(Path(temp) / "xdg")
        env["GIT_TEMPLATE_DIR"] = str(template)
        init = ["git", "init", "--bare", "-q", f"--object-format={object_format}",
                "--template", str(template), temp]
        rc, _ = run(init, env=env)
        if rc != 0:
            return False
        alternates = Path(temp) / "objects" / "info" / "alternates"
        try:
            alternates.write_text(str(objects) + "\n", encoding="utf-8")
        except OSError:
            return False
        rc, out = run(["git", "-C", temp, "rev-list", "--parents", "-n", "1", merge_oid], env=env)
        parents = out.split() if rc == 0 else []
        if (len(parents) != 3 or parents[0] != merge_oid or parents[1] == parents[2]
                or set(parents[1:]) != {base_parent, head}):
            return False
        rc, rebuilt = run(["git", "-C", temp, "merge-tree", "--write-tree", base_parent, head], env=env)
        if rc != 0:
            return False
        rc, actual = run(["git", "-C", temp, "rev-parse", f"{merge_oid}^{{tree}}"], env=env)
        rebuilt = rebuilt.strip()
        actual = actual.strip()
        return rc == 0 and bool(FULL_SHA_RE.fullmatch(rebuilt)) and rebuilt == actual


def changed_after_merge(wt, base, merge_oid, base_parent, head, target, paths, other_files=()):
    """paths 是 HEAD 與 origin/<base> 內容不同的交付路徑。回 (仍擋的, 像被 revert 的)；其餘是 PR 的 merge commit 裡的版本
    就是 HEAD 的版本、之後 base 又改過的，交付內容已在 base 的歷史上（issue #141：兩個 PR 先後改同一個檔，先 merge 的那個）。
    內容判定只比 git 物件（ls-tree 的 mode 與 oid）；額外的 merge-tree 證明在沒有原 repo 設定、info attributes
    或 external merge driver 的暫時 bare repo 中執行，只接受兩親、無衝突且重建 tree 完全相同的 merge commit。任何重建
    失敗或 tree 不一致都照擋；不能用目前設定的結果替代實際 merge tree。放行要全部成立：
    - 這條路徑是 HEAD 從 base（交付清單的起點）以來改過的，也不是 head 不在 HEAD 歷史上的同 branch 舊 PR 的檔（other_files：
      它的改動不在這個 merge commit 裡，證明不了它還在）；
    - merge commit 裡這條路徑的 mode 與 oid 等於 HEAD 的（HEAD 刪掉的，merge commit 裡也沒有），或 merge commit 是
      `base_parent` 與 HEAD 的無衝突 `merge-tree --write-tree` 完整重建結果。後者允許 merge 前 base 與 HEAD 在同一個檔的不同區段
      都保留；重建失敗、tree 不一致、squash 或衝突解決丟失交付時照擋；
    - origin/<base> 上它的 mode 與 oid 不等於 base 的，HEAD 有這個檔時 origin 上也還在：否則就是改回這個 branch 之前的樣子
      或刪掉，當成撤回照擋。"""
    entries = [tree_entries(wt, rev, paths) for rev in (base, merge_oid, head, target)]
    if any(e is None for e in entries):
        return paths, []
    at_base, at_merge, at_head, at_target = entries
    rebuilt_merge = merge_tree_matches(wt, merge_oid, base_parent, head)
    left = [p for p in paths if at_base.get(p) == at_head.get(p) or p in other_files
            or (not rebuilt_merge and at_merge.get(p) != at_head.get(p))]
    reverted = [p for p in paths if p not in left
                and (at_target.get(p) == at_base.get(p) or (p in at_head and p not in at_target))]
    return left, reverted


def check_delivery(repo, wt, fields, branch, head, fetch=True, authorized=False, result_mtime=None, others=(), name="result.md"):
    """第 2、4 條：result.md 的自報欄位（authorized 時不看）、result.md 比 HEAD 最後一次移動新（authorized 時不看），
    以及現在這條 branch 與 others（other_branches 找到的舊 branch）各自的交付都推導得出已在 base。
    PR 有沒有 merge 不讀 result.md：session 在 PR merge 前寫 done，之後沒人改 result.md 也照樣推導（issue #104）。"""
    problems = [] if authorized else self_report_problems(fields, name)
    if not authorized:
        moved = head_moved_at(wt)
        if moved is None or result_mtime is None or result_mtime < moved + 1:  # reflog 只到秒：同一秒判不出先後，擋
            problems.append(f"{name} 比 worktree HEAD 最後一次移動（reflog）舊，或讀不到 reflog")
    ctx = {"heads": set(), "fallback": set(), "branches": {branch, *(name for name, _ in others)}}
    problems += branch_delivery(repo, wt, branch, head, fetch, ctx=ctx)
    for name, tip in others:
        covered = git(wt, "merge-base", "--is-ancestor", tip, head)[0] == 0
        problems += [f"branch {name}（這個 worktree 之前用過）：{p}"
                     for p in branch_delivery(repo, wt, name, tip, fetch, covered, ctx)]
    if ctx["fallback"]:
        problems += fallback_leftovers(wt, ctx, [branch] + [name for name, _ in others])
    return problems


def fallback_leftovers(wt, ctx, branches):
    """有 branch 走 head_in_default_base（沒有 head 等於 tip 的 MERGED PR）時，HEAD 停在 base 上證明不了工作沒被丟下：
    detached HEAD 上做的 commit、reset 掉的 commit、改名或用 rebase／symbolic-ref 換走的 branch 都只剩 worktree 的
    HEAD reflog，stash 也不在任何 branch 上（對抗性探測 P01–P06）。worktree HEAD reflog 上每個 commit 都要在 fetch 過的
    預設 branch 或已 MERGED PR 的 head 上；這個 worktree 的 branch 上做的 stash 也擋。amend／rebase 掉的舊 commit 一樣會擋，
    這條路徑寧可先問。"""
    rc, out = git(wt, "reflog", "--format=%H", "HEAD")
    shas = sorted(set(out.split())) if rc == 0 else []
    if not shas or not all(FULL_SHA_RE.fullmatch(x) for x in shas):
        return ["讀不到 worktree HEAD 的 reflog，判不出有沒有被丟下的 commit"]
    excludes = sorted(ctx["fallback"]) + [h for h in sorted(ctx["heads"]) if git(wt, "cat-file", "-e", f"{h}^{{commit}}")[0] == 0]
    rc, left = git(wt, "rev-list", "--max-count=5", *shas, "--not", *excludes)
    problems = []
    if rc != 0:
        problems.append("比對不了 worktree HEAD reflog 與預設 branch")
    elif left.strip():
        problems.append(f"worktree HEAD reflog 上有不在預設 branch、也不在已 merge 的 PR head 上的 commit（reset、detached、"
                        f"改名或換走的 branch 留下的）：{', '.join(c[:12] for c in left.split())}")
    rc, out = git(wt, "stash", "list", "--format=%gs")
    if rc != 0:
        problems.append("讀不到 git stash list")
    else:
        mine = [ln for ln in out.splitlines()
                if any(ln.startswith((f"WIP on {b}:", f"On {b}:")) for b in branches)]
        if mine:
            problems.append(f"這個 worktree 的 branch 上有 git stash：{mine[:3]}")
    return problems


def fold_path(path):
    """比對 index 與磁碟的寫法：大小寫不敏感的 FS 上，index 可能記成 `.VENV/t`。"""
    return unicodedata.normalize("NFD", unicodedata.normalize("NFD", path).casefold())


def husky_generated_file(wt, parts):
    """`.husky/_` 不像 .venv 整包可重建：只收 husky 產生的扁平一般檔，子目錄、巢狀 repo、其他檔名都維持判不出。"""
    if len(parts) != 3 or parts[2] not in HUSKY_GENERATED:
        return False
    try:
        return stat.S_ISREG(os.lstat(Path(wt, *parts)).st_mode)
    except OSError:
        return False


def self_ignoring_root(wt, parts, tracked, cache):
    """工具把 `*` 寫進自己目錄的 .gitignore 時（pytest、venv、husky），status 逐檔列出、不回報成目錄。
    只認 worktree 根目錄：路徑是固定的 ASCII 名稱，不必重做 FS 與 git 對父目錄名的語意（2026-11-06 三輪驗收都在這裡找到新形狀）。
    只認一般檔（不是 symlink、FIFO）、除了註解只有 `*` 這條規則的 .gitignore，且目錄內沒有 tracked 檔；其他形狀維持判不出。
    照 git 的語意解析：只以 \\n 分行，行尾容許一個 \\r，所以用 bytes 讀，不用 splitlines（`#\\f*` 對 git 是註解）。
    tracked 由呼叫端列出全部路徑後比對，不用 pathspec：pathspec 比對不到時回空，和「沒有 tracked 檔」分不開。
    .gitignore 若 untracked 又沒被忽略，status 已回報工作區不乾淨。"""
    root = next((r for r in SELF_IGNORING if parts[:r.count("/") + 1] == r.split("/")), None)
    if root is None or len(parts) <= root.count("/") + 1:  # 段數沒有多於 root：是 symlink 或檔案本身，不是目錄內容
        return False
    if root == ".husky/_" and not husky_generated_file(wt, parts):
        return False
    if root not in cache:
        marker = Path(wt) / root / ".gitignore"
        try:
            info = os.lstat(marker)
            ok = stat.S_ISREG(info.st_mode) and info.st_size <= MARKER_MAX_BYTES
            if ok:
                lines = [ln.removesuffix(b"\r") for ln in marker.read_bytes().split(b"\n")]
                ok = [ln for ln in lines if ln and not ln.startswith(b"#")] == [b"*"]
        except OSError:
            ok = False
        if ok:
            prefix = fold_path(root) + "/"
            ok = not any(path.startswith(prefix) for path in tracked)
        cache[root] = ok
    return cache[root]


def norm_name(name):
    """大小寫不敏感的 FS 上 `.ENV` 就是 `.env`、`.GIT` 就是 `.git`；零寬字元與全形字也不能繞過。"""
    norm = "".join(c for c in unicodedata.normalize("NFKC", name) if unicodedata.category(c) != "Cf")
    return norm.casefold().rstrip(" \t.")


def credential_name(name, compiled=False):
    """路徑的一段是否像憑證檔。"""
    norm = norm_name(name)
    return any(fnmatch.fnmatchcase(norm, pat) for pat in CREDENTIAL_PATTERNS
               if not (compiled and pat in COMPILED_EXEMPT_PATTERNS))


def compiled_artifact(parts):
    """檔案路徑（已切段）的最後一段是不是 COMPILED_EXEMPT_PATTERNS 那段註解說的編譯產物形狀。"""
    name = parts[-1]
    if COMPILED_NAME_RE.fullmatch(name):
        return True
    return len(parts) >= 3 and parts[-3] == "records" and bool(XCODE_RECORD_DIR_RE.fullmatch(parts[-2])) \
        and bool(XCODE_RECORD_NAME_RE.fullmatch(name)) and name.endswith(parts[-2])


def credential_path(parts):
    """檔案路徑任一段像憑證檔；最後一段是編譯產物形狀時不比對 COMPILED_EXEMPT_PATTERNS。"""
    compiled = compiled_artifact(parts)
    return any(credential_name(p, compiled and i == len(parts) - 1) for i, p in enumerate(parts))


def bare_repo(path):
    """沒有 `.git` 的 bare repo（例如 `mirror.git/`）：有 HEAD 檔、objects 與 refs 目錄。"""
    return os.path.isfile(path / "HEAD") and os.path.isdir(path / "objects") and os.path.isdir(path / "refs")


def nested_rebuildable(wt, parts, tracked, cache):
    """路徑本身或任一層上層目錄是 NESTED_REBUILDABLE 列的產物目錄。底下有 tracked 檔的是原始碼目錄，本身是 git repo 的
    可能有沒推的 commit，兩者都不算。"""
    for tail in NESTED_REBUILDABLE:
        for i in range(len(tail), len(parts) + 1):
            if tuple(parts[i - len(tail):i]) != tail:
                continue
            root = "/".join(parts[:i])
            if root not in cache:
                prefix = fold_path(root) + "/"
                top = Path(wt, root)
                cache[root] = not any(path.startswith(prefix) for path in tracked) \
                    and not os.path.lexists(top / ".git") and not bare_repo(top)
            if cache[root]:
                return True
    return False


def scan_ignored(wt, rel, tracked, cache):
    """回 (路徑, 原因) 清單：檔案的路徑任一段命中憑證形狀就列出那個檔（目錄名像憑證時列出它底下每個檔，
    `Disposable secrets` 只寫目錄蓋不到）；巢狀 `.git`（不分大小寫）與 bare repo 另列。
    不跟 symlink：刪 worktree 只刪連結本身。讀不到的目錄回報出來，由呼叫端擋下。"""
    hits = []
    parts = rel.rstrip("/").split("/")
    if any(norm_name(p) == ".git" for p in parts):
        hits.append((rel.rstrip("/"), "git"))
    elif not rel.endswith("/") and credential_path(parts):
        hits.append((rel, "credential"))
    top = Path(wt, *parts)
    # status 不列 `.git`（含 gitfile），巢狀 repo 的內容會逐項列成 ignored：往上找到 worktree 根目錄為止
    for i in range(1, len(parts)):
        anc = Path(wt, *parts[:i])
        if os.path.lexists(anc / ".git") or bare_repo(anc):
            hits.append(("/".join(parts[:i]), "git"))
            break
    if not rel.endswith("/") or top.is_symlink():
        return hits
    errors = []
    for dirpath, dirnames, filenames in os.walk(top, onerror=errors.append, followlinks=False):
        if bare_repo(Path(dirpath)):
            hits.append((Path(dirpath).relative_to(wt).as_posix(), "git"))
        here = Path(dirpath).relative_to(wt).parts
        dirnames[:] = [d for d in dirnames if not nested_rebuildable(wt, here + (d,), tracked, cache)]
        for name in dirnames + filenames:
            path = Path(dirpath, name).relative_to(wt).as_posix()
            if norm_name(name) == ".git":
                hits.append((path, "git"))
            elif name in filenames and credential_path(path.split("/")):
                hits.append((path, "credential"))
    if errors:
        hits.append((rel.rstrip("/"), "unreadable"))
    return hits


def split_paths(value):
    if not value or value == "無":
        return set()
    return {p.strip() for p in re.split(r"[,，、]", value) if p.strip()}


def check_tree(wt, fields, authorized=False):
    """工作區乾淨，且沒有清掉就回不來的 ignored 檔。不受 status.showUntrackedFiles 等設定影響。"""
    rc, out = git(wt, "status", "--porcelain", "-z", "--untracked-files=all", "--ignored=matching",
                  "--ignore-submodules=none")
    if rc != 0:
        return ["git status 失敗"]
    problems, ignored = [], []
    for entry in out.split("\0"):
        if not entry:
            continue
        if entry.startswith("!! "):
            ignored.append(entry[3:])
        else:
            problems.append(f"工作區不乾淨：{entry[:80]}")
    rc, out = git(wt, "ls-files", "-v", "-z")
    tracked = set()
    if rc != 0:
        problems.append("git ls-files 失敗")
    else:
        entries = [ln for ln in out.split("\0") if ln]
        tracked = {fold_path(ln[2:]) for ln in entries}
        hidden = [ln[2:] for ln in entries if ln[0] == "S" or ln[0].islower()]
        if hidden:
            problems.append(f"有 skip-worktree／assume-unchanged 的檔：{hidden[:3]}")
    if fields is None or authorized:  # --user-authorized 不看 Keep 宣告；憑證形狀與巢狀 repo 照下面擋
        fields = fields or {}
    elif fields.get("Keep ignored") != "無":  # 不給預設值：寫法變形時 fields 沒有這欄，也要擋
        doomed = sorted(r for r in ignored if r.split("/")[0] != ".worktrees")
        problems.append(f"交付檔的 Keep ignored 不是「無」（{fields.get('Keep ignored')!r}），有 issue session 要保留的 ignored 檔；"
                        f"清掉會一起刪的 ignored 項目 {len(doomed)} 個（/ 結尾是整個目錄）：{doomed[:20]}")
    disposable = split_paths(fields.get("Disposable secrets"))
    secrets, repos, unreadable, roots, nested = [], [], [], {}, {}
    for rel in ignored:
        parts = rel.rstrip("/").split("/")
        if parts[0] == ".worktrees":
            continue
        if rel.endswith("/") and parts[-1] in REBUILDABLE:
            continue
        if nested_rebuildable(wt, parts if rel.endswith("/") else parts[:-1], tracked, nested):
            continue
        if not rel.endswith("/") and parts[-1] in REBUILDABLE_NAMES:
            continue
        if self_ignoring_root(wt, parts, tracked, roots):
            continue
        for path, kind in scan_ignored(wt, rel, tracked, nested):
            if kind == "git":
                repos.append(path)
            elif kind == "unreadable":
                unreadable.append(path)
            elif path not in disposable:
                secrets.append(path)
    if secrets:
        problems.append(f"有憑證形狀的 ignored 檔，未列在 Disposable secrets（{len(secrets)} 個）：{sorted(secrets)}")
    if repos:
        problems.append(f"ignored 項目內有巢狀 git repo（可能有沒推的 commit）：{sorted(set(repos))}")
    if unreadable:
        problems.append(f"讀不完的 ignored 目錄，判不出裡面有沒有憑證：{unreadable[:5]}")
    extra = []
    root = Path(wt) / ".worktrees"
    if root.is_dir():
        for p in root.rglob("*"):
            rel = p.relative_to(root).as_posix()
            if rel not in RESULT_NAMES:
                extra.append(rel)
    if extra:
        problems.append(f".worktrees/ 內除了 result.json／result.md 還有別的（可能是巢狀 worktree）：{sorted(extra)[:5]}")
    return problems


def under(path, wt):
    return path == wt or path.startswith(wt + "/")


def helper_name(comm):
    """comm 是 ps 的 `comm` 欄（macOS 是 argv[0] 整串，路徑含空白也完整；改過 title 的 process 是 title）。不從 args 切第一個
    token：`/x/node modules/.bin/bash` 會被切成 `/x/node`（2026-11-30 code-review）。"""
    if NPM_EXEC_RE.fullmatch(comm):
        return True
    name = os.path.basename(comm).casefold()
    return name in HELPER_NAMES or bool(HELPER_NAME_RE.fullmatch(name))


def session_helper(pid, idle, sessions, parent, pgid, tpgid, comms):
    """idle session 自己起、關 session 時會跟著結束的子孫（LSP、MCP server 與它們的子程序）。條件：往上找得到 idle session，
    沿途（含自己）每一個 process 都和該 session 同一個 process group、執行檔名在 HELPER_NAMES、不是任何 claude session
    （sessions：stall-check 列出的全部 pid），且這個 group 是 terminal 的前景 group。
    2026-11-30 實測（Claude Code 2.1.332）：LSP 是 claude 的直接子程序，它與 tsserver 子孫都和 claude 同 pgid、同 tty，
    terminal 關掉時前景 group 整組收到 SIGHUP，關 pty 後 LSP 全部消失；Bash 工具（含 run_in_background）的指令跑在
    `zsh -c` 底下、自成 process group 也沒有 tty，所以被這裡排除，照擋。"""
    chain, q = [], pid
    while q not in idle:
        if q in chain or q in sessions or q not in parent or q <= 1:
            return False
        chain.append(q)
        q = parent[q]
    group = pgid.get(q)
    return bool(chain) and group is not None and tpgid.get(q) == group \
        and all(pgid.get(c) == group and c in comms and helper_name(comms[c]) for c in chain)


UNBOUND_SOCKET_RE = re.compile(r"->0x[0-9a-f]+")
LSOF_ESCAPE_RE = re.compile(r"\\(\\|x[0-9a-fA-F]{2})")


def lsof_name(val):
    """lsof 的 n 欄解回原本的路徑：非 UTF-8 locale 下非 ASCII 位元組印成 `\\xNN`，反斜線本身印成 `\\\\`（issue #148，
    macOS lsof 在 LC_ALL=C 實測）。解出的位元組以 UTF-8 解碼，解不開的保留成 surrogate，和 realpath 的路徑一樣比對。
    ISO8859 這類 8-bit locale 會混著印原始位元組與逸出，run() 解碼後救不回來，所以 check_idle 的 lsof 固定跑在 LC_ALL=C。"""
    if "\\" not in val:
        return val
    def byte(m):
        n = 92 if m[1] == "\\" else int(m[1][1:], 16)
        return chr(n if n < 0x80 else 0xDC00 + n)  # surrogateescape 只收 0x80 以上
    return os.fsdecode(os.fsencode(LSOF_ESCAPE_RE.sub(byte, val)))


def open_files_under(files_out, wt):
    """`lsof -p <pids> -Fpftn` 的輸出 -> (列得到的 pid, 開著 wt 內 cwd 以外的檔的 pid)。絕對路徑直接判；unix socket 的名稱是
    bind 時給的路徑，可以是相對的（`x.sock`）：相對於 bind 當下的 cwd，之後 chdir 就接不回來，一律當成在 worktree 內。
    其他不是路徑的名稱（pipe、`->0x<hex>` 的未綁定 socket、TCP 位址）不判：交給 realpath 會被當成相對檢查者 cwd 的路徑。
    unix socket 只有整個名稱是 `->0x<hex>` 才當成未綁定：`->x.sock` 這種檔名照擋。"""
    listed, hits, pid, fd, kind = set(), set(), None, None, None
    for line in files_out.splitlines():
        tag, val = line[:1], line[1:]
        if tag == "p":
            pid = int(val)
            listed.add(pid)
        elif tag == "f":
            fd, kind = val, None
        elif tag == "t":
            kind = val
        elif tag != "n" or fd == "cwd":
            continue
        elif (val := lsof_name(val)).startswith("/"):
            if under(os.path.realpath(val), wt):
                hits.add(pid)
        elif kind == "unix" and not UNBOUND_SOCKET_RE.fullmatch(val):
            hits.add(pid)
    return listed, hits


def daemon_args_ok(name, tokens):
    """ADB_SERVER／LIMA_DAEMONS 那段註解：adb、limactl 要是 daemon 的那種呼叫法，其他名單上的名稱不看參數。"""
    if name == "adb":
        i = tokens.index(ADB_SERVER[0]) if ADB_SERVER[0] in tokens else 0
        pre = " ".join(tokens[1:i])
        return i > 0 and tuple(tokens[i:i + 2]) == ADB_SERVER and ADB_PRE_RE.fullmatch(pre) is not None
    if name == "limactl":
        return len(tokens) > 1 and tokens[1] in LIMA_DAEMONS
    return True


def tool_daemon(pid, parent, comms, listed, hits, args=None):
    """DAEMON_ROOTS 那段註解說的開發工具 daemon 或它的子孫：往上找到 ppid 1 的根，根的執行檔名在 DAEMON_ROOTS、沿途其他的在
    DAEMON_ROOTS 或 DAEMON_CHILDREN，且鏈上每一個都在 files_out 裡列得到、沒開 worktree 內的檔（claude session 的 comm 是版本號，
    不會在名單裡）。
    nohup 或 Bash 背景執行的指令在 shell 結束後也會變成 ppid 1，所以名稱不在名單就照擋。"""
    chain, q = [], pid
    while True:
        if q in chain or q not in comms or q <= 1:
            return False
        chain.append(q)
        if parent.get(q) == 1:
            break
        q = parent.get(q, 0)
    names = [os.path.basename(comms[c]) for c in chain]
    args = args or {}
    return names[-1] in DAEMON_ROOTS and all(n in DAEMON_ROOTS | DAEMON_CHILDREN for n in names[:-1]) \
        and all(daemon_args_ok(n, args.get(c, "").split()) for n, c in zip(names, chain)) \
        and all(c in listed and c not in hits for c in chain)


def idle_problems(wt, rows, lsof_out, ps_out, self_pid, comm_out="", files_out="", allowed_pids=()):
    """第 3 條。純函式：所有輸入都已取得（ps_out 的欄位是 PS_FORMAT，comm_out 是 `ps -axo pid=,comm=`，files_out 是 cwd 在
    worktree 內的 process 與它們的祖先的 `lsof -p … -Fpftn`）。self_pid 必須出現在 lsof 輸出，證明 lsof 真的列得到 process。
    allowed_pids 只供 codex-exit-check.py 在已完成全部前置證據後傳入精確的 target PID；正常 CLI 入口永遠不傳。"""
    problems, idle = [], set()
    allowed_pids = {int(pid) for pid in allowed_pids}
    sessions = {int(r["pid"]) for r in rows if str(r.get("pid", "")).isdigit()}  # 別處 session 的列缺 pid 不影響這裡
    for r in rows:
        if under(os.path.realpath(lsof_name(r.get("cwd") or "")), wt):  # stall-check 的 cwd 是 lsof 原樣輸出
            if r.get("state") == "idle":
                idle.add(int(r["pid"]))
            else:
                problems.append(f"claude session {r.get('pid')} 狀態是 {r.get('state')}")
    procs, pid, comm = {}, None, None
    seen_self = False
    for line in lsof_out.splitlines():
        tag, val = line[:1], line[1:]
        if tag == "p":
            pid = int(val)
            seen_self = seen_self or pid == self_pid
        elif tag == "c":
            comm = val
        elif tag == "n" and under(os.path.realpath(lsof_name(val)), wt):
            procs[pid] = comm
    if not seen_self:
        return problems + ["lsof 沒有列出自己，process 清單不可信"]
    children, args, parent, pgid, tpgid = {}, {}, {}, {}, {}
    for line in ps_out.splitlines():
        m = PS_RE.match(line)
        if m:
            p = int(m[1])
            args[p], parent[p], pgid[p], tpgid[p] = m[5] or "", int(m[2]), int(m[3]), int(m[4])
            children.setdefault(int(m[2]), []).append(p)
    if self_pid not in args:
        return problems + ["ps 沒有列出自己，process 清單不可信"]
    comms = {int(m[1]): m[2] for m in map(COMM_RE.match, comm_out.splitlines()) if m}
    listed, hits = open_files_under(files_out, wt)
    for pid, comm in sorted(procs.items()):
        if pid in allowed_pids:
            continue
        if pid in idle:
            continue
        name = (comm or "").lstrip("-")
        tokens = args.get(pid, "").split()
        plain = bool(tokens) and all(t.startswith("-") for t in tokens[1:])
        if name in SHELLS and plain and not set(children.get(pid, [])) - idle:
            continue
        # Claude Code 會起 `caffeinate -i -t 300` 當子程序（2026-11-23 實測），session 轉 idle 後它可能還在。
        # 只放行 idle session 自己的、沒帶要執行的指令、也沒有子程序的那一個。
        if name == "caffeinate" and parent.get(pid) in idle and not children.get(pid) \
                and all(t.startswith("-") or t.isdigit() for t in tokens[1:]):
            continue
        if session_helper(pid, idle, sessions, parent, pgid, tpgid, comms):
            continue
        if tool_daemon(pid, parent, comms, listed, hits, args):
            continue
        hint = "（ppid 1，已脫離 session 的背景程序：先查是誰起的，要停先問使用者）" if parent.get(pid) == 1 else ""
        problems.append(f"worktree 內有還在跑的 process：{pid} {comm}{hint}")
    return problems


def daemon_candidates(wt, lsof_out, ps_out):
    """cwd 在 worktree 內的 pid 與它們到 launchd 為止的祖先：tool_daemon 要看整條鏈開著的檔。"""
    parent, pids, pid = {}, set(), None
    for m in map(PS_RE.match, ps_out.splitlines()):
        if m:
            parent[int(m[1])] = int(m[2])
    for line in lsof_out.splitlines():
        if line[:1] == "p":
            pid = int(line[1:])
        elif line[:1] == "n" and under(os.path.realpath(lsof_name(line[1:])), wt):
            q = pid
            while q is not None and q > 1 and q not in pids:
                pids.add(q)
                q = parent.get(q)
    return pids


def check_idle(wt, allowed_pids=()):
    rc, out = run([sys.executable, str(STALL_CHECK), "--json"])
    if rc != 0:
        return ["stall-check.py 失敗，判不出 session 狀態"]
    try:
        rows = json.loads(out)
        assert isinstance(rows, list)
    except (ValueError, AssertionError):
        return ["stall-check.py 輸出讀不懂"]
    lsof_env = {**os.environ, "LC_ALL": "C"}
    _, lsof_out = run(["lsof", "-d", "cwd", "-Fpcn"], env=lsof_env)  # 只有部分 process 讀不到時 rc 也是 1，改由「列得出自己」判定可信
    _, ps_out = run(["ps", "-axo", PS_FORMAT])
    _, comm_out = run(["ps", "-axo", "pid=,comm="])  # comm 可能含空白，只能放最後一欄，所以另跑一次；讀不到就沒有 helper
    try:
        files_out = ""
        pids = daemon_candidates(wt, lsof_out, ps_out)
        if pids:  # 讀不到就沒有 daemon 放行（tool_daemon 要求鏈上每個 pid 都列得到）
            _, files_out = run(["lsof", "-n", "-P", "-p", ",".join(map(str, sorted(pids))), "-Fpftn"], env=lsof_env)
        return idle_problems(wt, rows, lsof_out, ps_out, os.getpid(), comm_out, files_out, allowed_pids)
    except (ValueError, KeyError, TypeError) as e:
        return [f"process 清單讀不懂：{e}"]


def evaluate(repo, wt, fetch=True, authorized=False, allowed_pids=()):
    # allowed_pids 是 Codex 唯讀 /exit 前檢查的內部接點，不是新的 CLI 旗標，也不取代 authorized。
    repo, wt = os.path.realpath(repo), os.path.realpath(wt)
    entries = worktree_entries(repo)
    if entries is None:
        return ["--repo 不是 git repo"], {}
    if entries[0][0] == wt:
        return ["這是 main worktree"], {}
    branch = dict(entries).get(wt)
    if wt not in dict(entries):
        return ["這個路徑不是該 repo 的 worktree"], {}
    if branch is LOCKED:
        return ["worktree 被 lock 了"], {}
    if not branch:
        return ["worktree 沒有 branch（detached HEAD）"], {}
    if any(p != wt and p.startswith(wt + "/") for p, _ in entries):
        return ["這個 worktree 底下還有巢狀 worktree"], {}
    result, fields, problems = read_result(wt)
    well_formed = not problems
    if authorized:
        # 這個模式下 result.md 只能讓判定更嚴。會讓判定變鬆的宣告（Disposable secrets）只在整份檔寫法合格（下面丟掉前
        # 沒有任何寫法問題）、且 Worktree 欄就是這個 worktree 時採用：被丟掉的寫法問題因此影響不到它。
        if fields is not None and (problems or fields.get("Worktree") != wt):
            fields.pop("Disposable secrets", None)
        both = problems if fields is None else []  # 兩份同時存在：這個模式也擋（舊版把第二份當成 .worktrees/ 的多餘檔擋下）
        problems = list(both)
        problems += [f".worktrees/{n} 不是一般檔（目錄或斷掉的 symlink）" for n in RESULT_NAMES
                     if os.path.lexists(Path(wt, ".worktrees", n)) and not Path(wt, ".worktrees", n).is_file()]
    elif problems and fields is None:  # 兩份同時存在
        return problems, {}
    elif fields is None:
        return ["沒有 .worktrees/result.json 或 result.md，來源不明"], {}
    else:
        if fields.get("Worktree") != wt:
            problems.append(f"{result.name} 的 Worktree 欄不等於這個 worktree")
        if well_formed:
            problems += scratch_problems(fields, result.name)
    rc, head = git(wt, "rev-parse", "HEAD")
    if rc != 0:
        return problems + ["讀不到 HEAD"], fields or {}
    head = head.strip()
    try:
        mtime = os.stat(result).st_mtime if result else None
    except OSError:
        mtime = None
    others = other_branches(wt, branch, entries)
    if others is None:
        problems.append("讀不到 worktree HEAD 的 reflog，判不出這個 worktree 用過哪些 branch")
    problems += check_delivery(repo, wt, fields or {}, branch, head, fetch, authorized, mtime, others or (),
                               result.name if result else "result.md")
    problems += check_tree(wt, fields, authorized)
    if allowed_pids:
        problems += check_idle(wt, allowed_pids=allowed_pids)
    else:
        problems += check_idle(wt)
    return problems, {**(fields or {}), "head": head, "branch": branch}


def main():
    ap = argparse.ArgumentParser(description="判定 issue worktree 能不能不問使用者就清（fail-closed，唯讀）。")
    ap.add_argument("--repo", required=True, help="該 worktree 所屬 repo 的路徑")
    ap.add_argument("--worktree", required=True, help="要判定的 worktree 絕對路徑")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--user-authorized", action="store_true",
                    help="使用者當次對這個 worktree 說做完或授權清時才帶：不看 result.md 的自報欄位、Keep ignored、"
                         "字元白名單與 HTML entity，其餘照擋")
    a = ap.parse_args()
    problems, info = evaluate(a.repo, a.worktree, authorized=a.user_authorized)
    if a.json:
        print(json.dumps({"clean": not problems, "problems": problems, "head": info.get("head"),
                          "branch": info.get("branch")}, ensure_ascii=False))
    elif problems:
        print("保留，不要直接清：")
        for p in problems:
            print(f"- {p}")
    else:
        print(f"可以直接清：{info['branch']}@{info['head']}")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
