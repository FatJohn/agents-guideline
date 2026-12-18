# shop manifests

`web/` 是 shop 的 web 服務，用 Kustomize 部署；服務的 Dockerfile 在 `app/Dockerfile`。

## Manifest 規定

- image tag 由 `kustomization.yaml` 的 `images:` 釘成 git SHA，`deployment.yaml` 的 `image:` 不寫 tag。
- 不設 CPU limit，只設 CPU request 與 memory limit。
- 共用 label 用 `labels:` 加 `includeSelectors: true`，不用 `commonLabels`。
- liveness 與 readiness 打不同路徑。
- replicas 大於 1 時，用 hard pod anti-affinity 把 Pod 分到不同 node。
