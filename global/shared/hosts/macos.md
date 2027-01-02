# 本機事實：主力 Mac（hostname：`xushengzhedeMacBook-Pro.local`，arm64）

探測日：2026-08-06

- `<REPO>` 是 `~/Projects/FatJohn/agents-guideline`，symlink 安裝，改 repo 即時生效；只有 Codex agent TOML 是同步器裝的實體檔（`~/.codex/agents/`）。
- 驗證能力：Flutter、.NET、Node 皆可本地跑。
- **port 5000 被 macOS 的 AirPlay 接收器佔著**：`lsof -ti tcp:5000` 會回系統進程的 PID，不要照著 kill。停自己的服務用 `pkill -f <專案名>`，再 `ps aux | grep <專案名>` 確認消失，否則會拿舊進程的回應當新版驗證。
- Orca（CLI `orca`）已裝；Herdr、tmux 未裝。起 issue session 只照 worktree-session `references/cli.md` 的指令（Claude 的啟動腳本與模型檢查不套用到 Codex），不裝 Orca 自帶的 skill（`orca skills install`）。
- **記憶同步載體**：`~/Projects/FatJohn/agent-memory`（private repo）。根目錄的各專案目錄由 remember plugin 自動 commit 並 push；`claude/`（各專案 auto-memory）由 Claude Code 的 SessionEnd hook 在任一 session 結束時 commit 並 push；`queue/<專案>.md`（票佇列檔）沒有 hook 會帶上，由盤點 session 自己 commit。
- 上面幾條的原因、設定位置與實跑紀錄在 `<REPO>/docs/hosts-detail.md`「主力 Mac」。
