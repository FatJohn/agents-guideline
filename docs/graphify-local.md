# 在個別 repo 試用本機 Graphify 查詢

讀者：已有可信本機圖譜，想讓 Codex 或 Claude Code 協助定位程式碼的人。

型別：接入指南

不使用 Graphify 的 repo 直接略過整份指南。這個原型沒有全域路由、安裝程序或背景服務。沒有圖也能照常開發。

## 確認環境

請使用 POSIX 環境、Git 與裝有 graphifyy 0.9.105 的 Python 3.10 以上版本。macOS 已實測（2026-12-21，合成案例），Linux 和 Windows 未實測。Windows 停用查詢。只使用受信任的執行環境與圖，私有程式碼另須確認 Agent 及記錄目的地已獲授權。

在本工具 repo 根目錄執行以下指令。若版本不同或缺少套件，略過接入，無須降版或重建圖。

```sh
python3 -I -c 'import importlib.metadata as m; print(m.version("graphifyy"))'
python3 -m unittest discover -s tests -p test_graph_explore.py -v
```

確認 test_real_graphify 有跑且通過。記下 scripts/graph-explore.py 的可信絕對路徑和 Python 路徑。不要從待分析的分支執行來路不明的同名腳本。

## 建立私有登錄

在使用者目錄建立 ~/.config/agent-graphs/projects.json，權限限本人。檔案已存在就合併 projects 陣列，避免覆蓋。只登錄已同意查詢的專案。單一 Git repo 的節點路徑相對於該 repo 時，可以用下例。

```json
{
  "projects": [{
    "root": "/dev/example",
    "graph": "graphify-out/graph.json",
    "repos": ["."],
    "read": {}
  }]
}
```

多 repo 共用圖則用以下物件替換上例的陣列元素。root 是建圖時的集合根，graph 與 repos 都相對於它。例中的集合根不屬於 Git。

```json
{
  "root": "/dev/group",
  "graph": "workspace/graphify-out/graph.json",
  "repos": ["orders", "stock", "workspace"],
  "read": {
    "orders": "/dev/group/orders",
    "stock": "/dev/group/stock"
  },
  "exclude": ["orders/exports", "stock/private"]
}
```

read 只列允許跨 repo 讀取的 checkout 絕對路徑。同 repo 一律選啟動位置所屬的工作樹，優先於 read。若某 repo 只准從自己的分支讀，就從 read 移除它。不同 clone 不會靠同名自動加入。

exclude 使用相對於集合根的字面路徑前綴，按目錄邊界比對，不接受 glob。它只過濾輸出。保留既有 .graphifyignore，先確認圖中沒有不應收錄的資料。工具不提供檔案存取控制，也不負責建圖或更新。

## 先手動檢查

在要分析的 checkout 執行，替換工具路徑和已知符號。

```sh
python3 -I /opt/agents-guideline/scripts/graph-explore.py cancel_order
```

核對 graph_sha256 和每個候選檔案路徑。用 git rev-parse --show-toplevel 比對本 repo 的工作樹。head 代表讀取當下的提交，不代表建圖版本，也不包含未提交內容。

| status | 下一步 |
|---|---|
| verify_source | 在候選工作樹核對程式碼、契約與測試 |
| ambiguous | 只拿同名位置消歧，不推定呼叫關係 |
| unregistered | 停用本題查圖，直接搜尋 |
| unsupported_version、no_match、fallback 或命令失敗 | 直接搜尋，不安裝、不重試、不重建 |

freshness 為 unknown 時，先看分支差異。若有 needs_update 旗標，工具跳過查圖。無旗標也不能認定圖已同步。

## 加入選定專案的指令

只在採用的 repo 加入以下一段。Codex 用 AGENTS.md，Claude Code 用 CLAUDE.md 或個人 CLAUDE.local.md。若 Claude 已匯入相同內容就不必重複。將路徑換成已核對的本機值，勿將個人絕對路徑提交到共用 repo。

> 未知流程、呼叫鏈或跨服務影響，廣搜前執行一次 `python3 -I /opt/agents-guideline/scripts/graph-explore.py SYMBOL`，用入口符號替換 SYMBOL。只把結果當候選，回到當前工作樹及明列的跨 repo 位置核對。跨 repo 只逐檔讀候選列出的路徑，不對集合根或其他 checkout 搜尋或列目錄。未登錄、失敗或無命中直接一般搜尋，禁止更新圖譜。已知位置的文案、格式、測試與交付略過。

使用 Claude Code 時，在該專案的 .claude/settings.local.json 放行查詢指令與 read 列出的每個 checkout，路徑換成本機值。Read 規則的絕對路徑以兩個斜線開頭。

```json
{
  "permissions": {
    "allow": [
      "Bash(python3 -I /opt/agents-guideline/scripts/graph-explore.py *)",
      "Read(//dev/group/orders/**)",
      "Read(//dev/group/stock/**)"
    ]
  }
}
```

| 平台 | 驗證 |
|---|---|
| Claude Code 2.1.353 的 -p 模式 | 已實測（2026-12-21，macOS 合成案例）：查詢指令與 Read 規則都在時查詢與跨 repo 讀檔獲准，拿掉 Read 規則時跨 repo 讀檔被拒 |
| Claude Code 互動模式 | 未實測 |
| Codex | 未實測 |

若要讓指令隨 worktree 分支移動，使用團隊約定的可信工具路徑，並依專案流程納入版控。個人檔案不保證自動複製。獨立 issue 的 brief 可帶同樣路由。集合根與各子 repo 分別確認載入，不假設兄弟目錄會互相繼承。

## 驗證與停用

分別開兩個新 session，一題問「取消訂單如何影響庫存？」，另一題問「只讀 ui.txt 告訴我按鈕文字」。依實際專案替換名詞。查工具事件，第一題應先查詢再讀原始碼，第二題不查。未登錄的 repo 兩題都不應查圖。

移除該專案的路由和登錄項目，重開 session 即可停用。不要刪除圖譜或忽略檔。
