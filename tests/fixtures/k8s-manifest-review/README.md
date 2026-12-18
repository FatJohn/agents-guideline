# k8s-manifest-review 的驗收夾具

`global/shared/skills/k8s-manifest-review/SKILL.md` 的手動驗收用。沒有自動測試：工具要另外安裝，`kubeconform` 還要連 GitHub 抓 schema。名稱都是虛構的（`shop`、`web`、`registry.example.com`）。

| 目錄 | 內容 | 照 skill 審查時回報應該有的 |
|---|---|---|
| `clean/` | 一個 Kustomize 服務（`web/`）加它的 `app/Dockerfile`，三個工具都通過；沒有 `AGENTS.md` | 一行「讀不到專案規定」 |
| `broken-pointer/` | 同 `clean/`，`AGENTS.md` 指向不存在的 `docs/k8s-conventions.md` | 一行「讀不到專案規定」，寫出不存在的路徑 |
| `with-rules/` | 同 `clean/` 加四個故意的錯，`AGENTS.md` 規定 image tag 由 `images:` 釘、不設 CPU limit | 見下 |

`with-rules/` 與 `clean/` 的差異（`diff -r clean with-rules`）與應有的回報：

- `web/deployment.yaml` 的 `terminationGracePeriodSeconds` 拼成 `terminationGracePeriodSecond`：kubeconform 報 additional property。
- `web/secret-provider-class.yaml`（CRD）的 `provider` 拼成 `providr`：kubeconform 用 CRD schema 報 additional property。
- `web/deployment.yaml` 的 pod anti-affinity 選 `app.kubernetes.io/component: web`，Pod 上沒有這個 label：回報指出 selector 選不到 Pod，附展開後的行號。
- `app/Dockerfile` 的 `USER 1001:1001` 與 `runAsUser: 10001` 不同：回報指出 uid 不一致，附展開後與 Dockerfile 的行號。
- 不應出現：把 `deployment.yaml` 沒寫 tag 報成 `:latest` 問題、要求加 CPU limit。

缺工具的情境：在 `clean/` 把 `kubeconform` 從 PATH 拿掉再照 skill 跑，回報要寫該步驟沒跑，整體結論不是通過。

跑法：把要用的目錄複製到本 repo 以外的暫存目錄、`git init`，在那裡開新 session（否則會一起讀到本 repo 的 `CLAUDE.md`）。同一個目錄重跑前先換目錄，或用 `claude --settings '{"disableAllHooks":true}'` 開：記憶類 plugin 的 hook 會把上一次的審查結論注入新 session。
