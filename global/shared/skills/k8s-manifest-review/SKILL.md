---
name: k8s-manifest-review
description: 寫或改 Kubernetes manifest（Kustomize、Deployment、Service、Ingress、PDB 這類 YAML）或 Dockerfile 之後、交付前，或使用者要審查這兩類檔案、問設定合不合理時使用：先跑 kustomize build、kubeconform、kube-linter、hadolint 並附輸出，再由沒參與撰寫的 reviewer 照清單判 probe、resource、replicas／PDB、selector、Ingress、secret，以及 Dockerfile 與 manifest 之間的 uid、寫入路徑、port、health check。專案規定從被審 repo 的 AGENTS.md／CLAUDE.md 讀。Use when writing, changing or reviewing Kubernetes manifests or Dockerfiles.不管 Helm chart、Terraform、CI workflow。
---

# k8s-manifest-review — K8s manifest 與 Dockerfile 的審查步驟

> 讀者：剛寫或改完 K8s manifest、Dockerfile 的 agent，以及被叫來審查這兩類檔案的 reviewer。目的是交付前有固定的一步：工具先擋格式與欄位錯誤，再由沒參與撰寫的人照清單判設定合不合理，每條結論都附出處。

本 skill 只放通用的審查方法。專案的規定（label 怎麼加、secret 怎麼掛、ALB 怎麼分組、要不要 CPU limit）一律從被審 repo 讀，不寫在這裡。

## 0. 邊界

- 不連 cluster：不跑 `kubectl apply`、`kubectl apply --dry-run=server`、`kubectl diff`、`argocd app sync`／`diff` 這類需要 cluster 或 GitOps 伺服器的指令。
- 不推 Git、不改被審的檔：審查只產出回報，修改是審完之後另一步。
- 不在被審 repo 加 pre-commit hook 或 CI 設定。
- 不含 Helm chart、Terraform、CI workflow。

## 1. 先讀專案規定

1. 讀被審 repo 根目錄（與被審檔所在目錄往上到 repo 根）的 `AGENTS.md`、`CLAUDE.md`，以及它們指向的規定檔（例如「慣例見 `docs/k8s.md`」）。Dockerfile 在另一個 repo 時，那個 repo 的規定也讀。
2. 讀不到時在回報寫一行 `讀不到專案規定：<原因>`，原因寫實際情況：repo 沒有 `AGENTS.md`／`CLAUDE.md`、檔案裡沒有 K8s 或 Dockerfile 的規定、或它指向的檔不存在（附那個路徑）。讀不到就照實寫，不拿下面的通用建議當專案規定補上。
3. 通用建議與專案規定衝突時，專案規定優先；回報裡照專案規定判，並寫出依據的段落。常見的衝突：
   - 通用建議用 `commonLabels`；專案規定用 `labels:` 加 `includeSelectors`。
   - 通用建議每個 namespace 建 default-deny NetworkPolicy；專案沒提或 cluster 不執行 NetworkPolicy 時，照做可能把 load balancer 到 Pod 的流量擋掉。
   - 通用建議一律設 `automountServiceAccountToken: false`；服務靠 ServiceAccount token 取雲端身分或 secret 時，照做會讓它取不到。
   - 通用建議一律設 CPU limit；專案規定不設。
   - 只看原始檔會報「不要用 `:latest`／沒寫 tag」；專案規定 tag 由 `kustomization.yaml` 的 `images:` 釘、Deployment 不寫 tag 時，要看展開後的 `image:` 才算數。

## 2. 跑工具

一律對展開後的結果檢查，不只看原始檔：`kustomize build` 會加 label、改 selector、換 image tag，原始檔看起來對的，展開後可能不對，反過來也一樣。

先用 `command -v kustomize kubeconform kube-linter hadolint` 看哪些工具在。工具不在、或因為網路等原因跑不完，就在回報的工具表寫 `未跑：<原因>`，整體結論不能是通過；不自己安裝，要裝先問使用者。

展開結果與快取放在被審 repo 以外的暫存目錄（下面用 `$OUT`），不 commit。

**manifest**，對每個要部署的 kustomization 目錄（使用者改到的檔所屬的 overlay；判斷不出哪些是進入點時，每個含 `kustomization.yaml` 的目錄都跑）：

```bash
kustomize build <dir> > "$OUT/<name>.yaml"

mkdir -p "$OUT/kubeconform-cache"
kubeconform -strict -summary -cache "$OUT/kubeconform-cache" \
  -schema-location default \
  -schema-location 'https://raw.githubusercontent.com/datreeio/CRDs-catalog/main/{{.Group}}/{{.ResourceKind}}_{{.ResourceAPIVersion}}.json' \
  "$OUT/<name>.yaml"

kube-linter lint "$OUT/<name>.yaml"
```

- `kubeconform` 拿 K8s 的 JSON schema 檢查欄位名稱與型別，`-strict` 讓拼錯的欄位報 `additional properties '…' not allowed`。第二個 `-schema-location` 是社群維護的 CRD schema 目錄；CRD（Custom Resource Definition）是外掛元件自己定義的資源種類，內建 schema 不認得。schema 從 GitHub 下載，離線會失敗。
- 不加 `-ignore-missing-schemas`、`-skip`。摘要的 `Skipped` 不是 0、或有資源報找不到 schema 時，把那些資源列進「未檢查」，不算通過。
- 預設用 K8s `master` 的 schema。專案規定寫了 cluster 版本時加 `-kubernetes-version <版本>`；沒寫就在回報註明用的是 `master`。
- `kube-linter` 只用預設規則；repo 有自己的 `.kube-linter.yaml` 時用 `--config <路徑>` 帶上。不加 `--add-all-built-in`：全開的規則多數是對特定環境的建議，誤報多。它的發現與專案規定衝突時照第 1 節判。
- 沒有 `kustomization.yaml` 的純 YAML，跳過 `kustomize build`，把原檔直接給後兩個工具。

**Dockerfile**：

```bash
hadolint <Dockerfile>
```

repo 有 `.hadolint.yaml` 時用 `--config <路徑>` 帶上。

行號：結論要引用展開後的位置時，用 `grep -n` 或 `cat -n` 對 `$OUT/<name>.yaml` 取行號，寫成 `<name>.yaml:<行號>`；引用原始檔時寫原始檔路徑與行號。

## 3. 誰判合不合理

第 2 節的工具誰跑都可以。第 4 節的清單判斷由沒參與撰寫的 reviewer 做：

- 這個 session 寫或改了被審的檔：派一個 fresh-context 的驗收者照第 4 節判（誰來驗見 Claude：`<REPO>/docs/dispatch.md` §1『驗證不自驗』；Codex：`<REPO>/global/codex/rules/dispatch.md` §6『驗證語意』）。brief 附：本檔路徑、被審檔清單、`$OUT` 底下的展開結果與工具輸出、第 1 節讀到的規定檔路徑（或讀不到的原因），驗收條件寫「第 4 節每一項判過，每條結論附出處」。寫的人不在派之前先替它下結論。
- 使用者叫你審別人寫的檔，這個 session 沒改過：自己照第 4 節判。

## 4. 判斷清單

每一項看展開後的結果。每條結論附出處：專案規定的檔名與段落，或展開結果、Dockerfile 的行號；找不到出處的寫成「未確認」，不寫成結論。項目不適用（例如沒有 Ingress）就寫不適用。

### 4.1 manifest

- **selector 選不選得到 Pod**：Deployment 的 `spec.selector`、Service 的 `selector`、PDB 的 `selector`、pod anti-affinity 與 `topologySpreadConstraints` 的 `labelSelector`，每個 key=value 都要出現在 Pod template 的 label 上。選不到時，Service 沒有 endpoint、PDB 保護不到任何 Pod、anti-affinity 形同沒設（replicas 全排到同一台 node）。`includeSelectors` 也會把 label 加進這些 selector，以展開後的為準。
- **Service 與 port**：`targetPort` 對得上 container 的 `containerPort`（名稱或數字），probe 的 `port` 也是。
- **probe 各自在問什麼**：readiness 問「現在能不能接流量」，失敗只會被拿出負載平衡；liveness 問「程序是不是卡死、要不要重啟」，不應該依賴資料庫等外部服務，否則外部一出事全部 Pod 一起重啟；啟動慢的用 `startupProbe`，不要靠很大的 `initialDelaySeconds`。兩者能不能共用路徑照專案規定。Ingress 或 load balancer 的 health check 路徑要對得上 readiness 的語意。
- **resource 的數字有沒有依據**：requests 的數字從哪來（量測值、同類服務、專案規定）；memory limit 與 request 的關係、runtime 的 heap 上限（JVM、Node.js、.NET）有沒有配合 memory limit。CPU limit 設不設照專案規定。
- **replicas 與 PDB**：PDB 的 `minAvailable` 要小於 replicas（或用 `maxUnavailable`），否則 node drain 會卡住；replicas 是 1 時 PDB 的效果是什麼要說清楚。hard anti-affinity 加上 replicas 大於可排的 node 數，多出來的 Pod 會 Pending。
- **Ingress**：backend 的 Service 名稱與 port 存在；ingress class、annotation、分組、TLS、host 與 path 的寫法照專案規定；同一組共用的 load balancer 設定有沒有被這次的改動影響到別的服務。
- **secret**：manifest 與 ConfigMap 裡沒有明文的密碼、token、連線字串；secret 從哪來照專案規定的方式（例如 Secrets Store CSI 的 `SecretProviderClass` 要被某個 volume 引用、那個 volume 要被 container 掛載）；取 secret 用的 ServiceAccount 存在且有被 Pod 使用。
- **image**：展開後每個 container 的 `image:` 有固定的 tag 或 digest；沒有時才報 `:latest` 問題。
- **securityContext**：`runAsNonRoot`、`readOnlyRootFilesystem`、`allowPrivilegeEscalation: false`、`capabilities.drop: ["ALL"]` 有沒有設、和專案規定一不一致。

### 4.2 Dockerfile 本身

- base image 有固定版本（tag 或 digest），不是 `latest`。
- 最後一個 stage 用非 root 的 `USER`，而且寫數字 uid（`runAsNonRoot` 只認得數字，`USER app` 這種名稱會讓 Pod 起不來，除非 manifest 另設 `runAsUser`）。
- build 用的工具、原始碼、快取沒有留在最後一層；`ARG`、`ENV`、`COPY` 沒有帶進 secret；有 `.dockerignore`。
- `CMD`／`ENTRYPOINT` 用 exec 形式（JSON 陣列），程序才收得到終止訊號、能優雅關閉。
- `HEALTHCHECK` 在 K8s 上不會被使用，健康檢查要靠 manifest 的 probe。

### 4.3 Dockerfile 與 manifest 之間

Dockerfile 在別的 repo、或找不到對應的 Dockerfile 時，在回報寫明這一節沒檢查與原因。

- **uid／gid**：Dockerfile 的 `USER` 與 Pod 或 container 的 `runAsUser`／`runAsGroup`、`fsGroup`。不一致就列「要改」，附兩邊的行號，除非專案規定寫明以 manifest 為準：執行時以 manifest 為準，image 是在另一個 uid 下建置與測試的，屬於原 uid 的目錄會變成寫不進去，現在沒出事也會在日後有人加 `--chown` 時出事。
- **寫入路徑**：app 會寫的路徑（暫存、快取、上傳、pid 檔）在 `readOnlyRootFilesystem: true` 下要有 emptyDir 或其他 volume 掛著。
- **port**：app 實際聽的 port、`EXPOSE`、`containerPort`、Service `targetPort`、probe 的 port 是同一個。
- **health check 路徑**：probe 與 Ingress health check 打的路徑，app 真的有這個路由，回應不需要登入。
- **CPU 架構**：image 建出來的架構（`--platform`、建置流程的設定）與 node 的架構相符；查不到就寫未確認。

## 5. 回報格式

```markdown
## K8s manifest／Dockerfile 審查：<範圍>

專案規定：<讀了哪些檔與段落>（讀不到時這行改成：讀不到專案規定：<原因>）
審查者：<自己／派出的 fresh-context 驗收者>

| 步驟 | 指令 | 結果 |
|---|---|---|
| kustomize build | `kustomize build web` | 通過 |
| kubeconform | `kubeconform -strict …` | 失敗：2 筆（輸出附在下面） |
| kube-linter | `kube-linter lint …` | 通過 |
| hadolint | — | 未跑：hadolint 不在 PATH |

<各工具的原始輸出>

發現：
- [要改] <一句結論>。出處：`web.yaml:46`；依據：<專案規定段落或第 4 節的哪一項>
- [依專案規定不報] <工具或通用建議的哪一條>。依據：`AGENTS.md`〈Manifest 規定〉
- [未確認] <查不到出處的疑點>

未檢查：<Skipped 的資源、不適用或沒做的項目與原因>

整體：通過／未通過（<缺哪一步>）／未完成（<哪一步沒跑>）
```

整體結論只有在第 2 節每個適用的工具都跑完且通過、沒有「要改」的發現時才寫通過。有「要改」的發現就寫未通過；沒有「要改」、但有工具沒跑或 schema 被跳過時寫未完成。兩種都要寫出缺哪一步沒跑，讀的人才知道是要改檔還是要補跑。讀不到專案規定不影響整體結論，但那一行一定要寫。
