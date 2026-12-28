---
name: mobile-simulator
description: 要用 iOS 模擬器或 Android 模擬器時先用本 skill 開機：跑 app、截圖、實機流程驗證、integration test、flutter run、xcodebuild test、adb、simctl、mobile-mcp 需要一台裝置時都算；也用在清掉留下的模擬器、AVD、系統映像。iOS 固定用 iPhone 17e，Android 現建一台繁體中文、可用鍵盤的，用完刪掉。Use before booting or creating any iOS simulator or Android emulator, and to clean up leftover ones.不管實體手機、雲端裝置、專案 CI 自己的模擬器腳本。
---

# mobile-simulator — 開模擬器與收掉

> 讀者：在 macOS 上需要一台模擬器的 agent。目的是每次開到同樣的裝置，用完不留東西占硬碟。

腳本：`~/.claude/skills/mobile-simulator/scripts/sim.sh`（Codex：`~/.agents/skills/mobile-simulator/scripts/sim.sh`）。以下寫成 `sim.sh`，一律用 `bash <完整路徑>` 執行。

## 開

- **iOS**：`sim.sh ios`，最後一行印 `udid=<UDID>`。平常是使用者的 iPhone 17e；別的 session 正在用時會臨時建一台備用機，要多等一兩分鐘，指令的 timeout 設 10 分鐘。
- **Android**：`sim.sh android`，最後一行印 `serial=emulator-<port>`。預設會開視窗；不需要讓使用者看到畫面時加 `--headless`。第一次用某個版本要下載映像，指令的 timeout 設 10 分鐘。
- **Android 舊版**：專案規格或票寫明要測某一版才加 `--api <版本>`（例 `--api 29`），不自己挑版本。

之後每個指令都指定拿到的那一台，不靠「目前開著的」：`flutter run -d <udid|serial>`、`xcodebuild -destination "id=<udid>"`、`xcrun simctl <子指令> <udid>`、`adb -s <serial>`，mobile-mcp 的 device 也填它。

- 同一個 session 與它的 subagent 重跑會拿到同一台，不必記著，忘了就再跑一次。
- 不自己跑 `simctl create`、`simctl clone`、`avdmanager create avd`；Claude 端裝了 hook 時會擋下。
- exit 3 表示兩台 iOS 都有別的 session 在用，訊息會列出是誰：先做不需要模擬器的部分，稍後再試；還是等不到就把占用的 session 回報使用者。
- iPhone 17e 是使用者自己的裝置：可以裝、移除、重裝正在測的 app，不 `erase`，不改系統設定、不刪別的 app。

## 收

驗證做完、回報完成之前，由主對話跑 `sim.sh stop`。subagent 不跑：裝置是整個 session 共用的，先做完的 subagent 一收，別人正在用的也沒了；主對話等用到模擬器的 subagent 都回報了再收。

它只收本 session 的：iPhone 17e 關機（不是 `sim.sh` 開的就不關），iOS 備用機與 Android 的 AVD 刪掉，為舊版下載的映像也移除。最後硬碟上只留 iPhone 17e 與一份最新的 Android 映像。

截圖、log 要留的先存到別處，備用機與 AVD 刪了就沒有了。

## 清掉舊的

使用者要清模擬器或硬碟時：`sim.sh list` 列出每台裝置、AVD、映像的大小，標「可刪」的才能刪。把清單給使用者看，點名同意後才跑 `sim.sh delete <ios:UDID|avd:名稱|image:路徑>…`；自己這個 session 建的可以直接刪。
