#!/bin/bash
# 給 agent 用的模擬器入口（macOS）。用法與結束碼見 usage()，何時用見同一個 skill 的 SKILL.md。
#
# 不變量：
# - iOS 只用固定兩台（IOS_MAIN、IOS_SPARE），不建第三台；兩台都不刪。
# - Android 每個 session 用時現建 AVD（名稱 sim_ 開頭），stop 時連 AVD 一起刪；session 已結束而沒 stop 的，下次執行時清掉。
# - 自動刪除只碰本腳本建的 AVD 與本腳本裝的系統映像（STATE 底下有紀錄的），其他東西只由 delete 指名刪除。
# - 擁有者是呼叫端往上找到的 claude／codex process；同一個 session（含它的 subagent）重複呼叫拿到同一台。

set -u
export LC_ALL=C

IOS_MAIN="iPhone 17e"
IOS_SPARE="iPhone 17e (agent)"
IOS_TYPE="com.apple.CoreSimulator.SimDeviceType.iPhone-17e"
IOS_STALE_SECONDS=7200
ANDROID_DEVICE="pixel_8"
ANDROID_LOCALE="zh-Hant-TW"
ANDROID_BOOT_SECONDS=300

STATE="${SIM_STATE_DIR:-$HOME/.cache/mobile-simulator}"
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
AVD_HOME="${ANDROID_AVD_HOME:-$HOME/.android/avd}"
ADB="$SDK/platform-tools/adb"
SDK_BIN="$SDK/cmdline-tools/latest/bin"

usage() {
  cat <<'EOF'
用法：sim.sh <指令>
  ios                         開 iOS 模擬器；最後一行印 udid=<UDID>
  android [--api N] [--headless]
                              建立並開啟 Android 模擬器；最後一行印 serial=emulator-<port>
                              不帶 --api 用最新正式版；--api 只在專案指定要測某版時用
  stop [ios|android]          用完收掉本 session 開的（不帶參數＝兩種都收）
  list                        列出所有裝置、AVD、系統映像與大小，標出不是本腳本管的
  delete <ios:UDID|avd:名稱|image:路徑>...
                              刪掉 list 標「可刪」的項目；開著的、固定的兩台與最新映像會拒絕
結束碼：0 成功；1 失敗；2 用法錯誤；3 兩台 iOS 都有別的 session 在用
EOF
}

say() { printf '%s\n' "$*" >&2; }
die() { say "sim.sh: $*"; exit 1; }

# ---- 擁有者與鎖 ----

find_owner() {
  local pid=$PPID name
  while [ "${pid:-0}" -gt 1 ]; do
    name=$(ps -o comm= -p "$pid" 2>/dev/null); name=${name##*/}
    case "$name" in claude|codex) printf '%s\n' "$pid"; return ;; esac
    pid=$(ps -o ppid= -p "$pid" 2>/dev/null | tr -d ' ')
  done
  printf '%s\n' "$PPID"
}

started_at() { ps -o lstart= -p "$1" 2>/dev/null | tr -s ' ' '_'; }

field() { sed -n "s/^$2=//p" "$1" 2>/dev/null | head -1; }

# pid 會被重用，所以連啟動時間一起比。
owner_alive() {
  local pid; pid=$(field "$1" pid)
  [ -n "$pid" ] && [ "$(started_at "$pid")" = "$(field "$1" started)" ]
}

LOCKED=0
unlock() { if [ $LOCKED = 1 ]; then rm -rf "$STATE/lock"; LOCKED=0; fi; }
lock() {
  local waited=0 holder
  mkdir -p "$STATE/ios" "$STATE/android" "$STATE/images"
  while ! mkdir "$STATE/lock" 2>/dev/null; do
    holder=$(cat "$STATE/lock/pid" 2>/dev/null)
    if [ -n "$holder" ] && ! kill -0 "$holder" 2>/dev/null; then rm -rf "$STATE/lock"; continue; fi
    [ $waited = 0 ] && say "等另一個 sim.sh（pid ${holder:-?}）做完…"
    waited=$((waited + 1))
    [ $waited -gt 900 ] && die "等鎖超過 15 分鐘：$STATE/lock"
    sleep 1
  done
  LOCKED=1
  echo $$ > "$STATE/lock/pid"
}
trap unlock EXIT
trap 'exit 130' INT TERM

# ---- iOS ----

# 印出「UDID<TAB>狀態<TAB>runtime」；同名多台取 runtime 最新的一台。
ios_find() {
  xcrun simctl list devices available -j | jq -r --arg n "$1" '
    [.devices | to_entries[] | .key as $r | .value[] | select(.name == $n)
     | {udid, state, r: $r, v: [$r | scan("[0-9]+") | tonumber]}]
    | sort_by(.v) | last // empty | [.udid, .state, .r] | @tsv'
}

ios_create() {
  local runtime udid
  runtime=$(xcrun simctl list runtimes available -j | jq -r '
    [.runtimes[] | select(.platform == "iOS")] | sort_by(.version | split(".") | map(tonumber)) | last | .identifier // empty')
  [ -n "$runtime" ] || die "沒有可用的 iOS runtime，先在 Xcode 安裝"
  say "建立 $1（固定保留，之後重複使用）"
  udid=$(xcrun simctl create "$1" "$IOS_TYPE" "$runtime") || die "simctl create 失敗"
  xcrun simctl bootstatus "$udid" -b >&2 || die "$1 開機失敗"
  xcrun simctl spawn "$udid" defaults write -g AppleLanguages -array zh-Hant-TW en-TW &&
    xcrun simctl spawn "$udid" defaults write -g AppleLocale -string zh_TW || die "設定繁體中文失敗"
  xcrun simctl shutdown "$udid" || die "$1 重開失敗"
}

cmd_ios() {
  local name slot lease info udid state pick="" stale="" booted age now
  command -v jq >/dev/null || die "需要 jq"
  lock
  now=$(date +%s)
  for slot in main spare; do
    lease="$STATE/ios/$slot"
    if [ -f "$lease" ] && owner_alive "$lease" && [ "$(field "$lease" pid)" = "$OWNER" ]; then pick=$slot; break; fi
  done
  if [ -z "$pick" ]; then
    for slot in main spare; do
      lease="$STATE/ios/$slot"
      if [ ! -f "$lease" ] || ! owner_alive "$lease"; then pick=$slot; break; fi
      age=$((now - $(field "$lease" at)))
      [ -z "$stale" ] && [ $age -gt $IOS_STALE_SECONDS ] && stale=$slot
    done
  fi
  if [ -z "$pick" ] && [ -n "$stale" ]; then
    pick=$stale
    say "注意：接手閒置超過 2 小時的 ${pick}，原本是 $(field "$STATE/ios/$pick" cwd) 的 session 在用"
  fi
  if [ -z "$pick" ]; then
    say "兩台 iOS 模擬器都有別的 session 在用："
    for slot in main spare; do
      say "  $slot：pid $(field "$STATE/ios/$slot" pid)，$(field "$STATE/ios/$slot" cwd)"
    done
    say "等對方跑 sim.sh stop ios 之後再試，不要另外建立裝置。"
    exit 3
  fi

  name=$IOS_MAIN; [ $pick = spare ] && name=$IOS_SPARE
  info=$(ios_find "$name")
  if [ -z "$info" ]; then ios_create "$name"; info=$(ios_find "$name"); fi
  IFS=$'\t' read -r udid state _ <<< "$info"
  [ -n "$udid" ] || die "找不到 $name"
  lease="$STATE/ios/$pick"
  # booted=1 表示是本腳本開的，stop 時才關；使用者本來就開著的不關。
  booted=$(field "$lease" booted)
  if [ "$state" != "Booted" ]; then booted=1; fi
  printf 'pid=%s\nstarted=%s\nat=%s\ncwd=%s\nbooted=%s\nudid=%s\n' \
    "$OWNER" "$(started_at "$OWNER")" "$now" "$PWD" "${booted:-0}" "$udid" > "$lease"
  unlock
  xcrun simctl bootstatus "$udid" -b >&2 || die "$name 開機失敗"
  say "$name 已開機"
  printf 'udid=%s\n' "$udid"
}

stop_ios() {
  local slot lease udid
  for slot in main spare; do
    lease="$STATE/ios/$slot"
    [ -f "$lease" ] || continue
    if owner_alive "$lease" && [ "$(field "$lease" pid)" != "$OWNER" ]; then continue; fi
    udid=$(field "$lease" udid)
    if [ "$(field "$lease" booted)" = 1 ]; then
      xcrun simctl shutdown "$udid" 2>/dev/null
      say "已關閉 iOS 模擬器 $udid"
    else
      say "iOS 模擬器 $udid 原本就開著，保持開啟"
    fi
    rm -f "$lease"
  done
}

# ---- Android ----

need_android() {
  [ -x "$ADB" ] && [ -x "$SDK/emulator/emulator" ] && [ -x "$SDK_BIN/avdmanager" ] ||
    die "$SDK 缺 platform-tools、emulator 或 cmdline-tools/latest"
}

abi() { [ "$(uname -m)" = arm64 ] && echo arm64-v8a || echo x86_64; }

# 新版 sdkmanager 用 / 分隔套件路徑，舊版用 ;，統一成 /。
images_available() {
  "$SDK_BIN/sdkmanager" --list 2>/dev/null | awk '{print $1}' | tr ';' '/' |
    grep -E "^system-images/android-[0-9.]+/google_apis/$(abi)\$" | sort -uV
}
images_installed() {
  local d
  for d in "$SDK"/system-images/*/*/*/; do
    [ -f "$d/system.img" ] || continue
    d=${d#"$SDK"/}; printf '%s\n' "${d%/}"
  done | sort -V
}
latest_image() {
  local img; img=$(images_available | tail -1)
  [ -n "$img" ] || img=$(images_installed | grep -E "/android-[0-9.]+/google_apis/$(abi)\$" | tail -1)
  printf '%s\n' "$img"
}

avd_dir() {
  local p; p=$(field "$AVD_HOME/$1.ini" path)
  printf '%s\n' "${p:-$AVD_HOME/$1.avd}"
}
avd_image() { field "$(avd_dir "$1")/config.ini" image.sysdir.1 | sed 's:/*$::'; }
avd_names() { local f; for f in "$AVD_HOME"/*.ini; do [ -f "$f" ] && basename "$f" .ini; done; }
# 用這個 SDK 開著該 AVD 的 process；要關閉的只認這些，不碰別的 SDK 開的同名 AVD。
avd_pids() { ps -axo pid=,command= | awk -v n="$1" -v s="$SDK/emulator/" 'index($0, s) { for (i = 2; i < NF; i++) if ($i == "-avd" && $(i + 1) == n) print $1 }'; }
# 判斷能不能刪時從寬：不管哪個 SDK、-avd 或 @ 寫法，有開著就算。
avd_open() { ps -axo command= | awk -v n="$1" '/emulator|qemu-system/ { for (i = 1; i <= NF; i++) if ($i == "@" n || ($i == "-avd" && $(i + 1) == n)) f = 1 } END { exit !f }'; }

# 只刪本腳本建的 AVD（sim_ 開頭且有 STATE 紀錄）。
remove_avd() {
  local name=$1 port i pids
  port=$(field "$STATE/android/$name" port)
  if [ -n "$(avd_pids "$name")" ]; then
    "$ADB" -s "emulator-$port" emu kill >/dev/null 2>&1
    for i in $(seq 1 20); do [ -z "$(avd_pids "$name")" ] && break; sleep 1; done
    pids=$(avd_pids "$name")
    # shellcheck disable=SC2086 # 一行一個 pid，要拆開
    [ -n "$pids" ] && kill -9 $pids 2>/dev/null
  fi
  if [ -f "$AVD_HOME/$name.ini" ]; then
    "$SDK_BIN/avdmanager" delete avd -n "$name" >/dev/null 2>&1
  fi
  if [ -e "$AVD_HOME/$name.ini" ] || [ -e "$AVD_HOME/$name.avd" ]; then
    say "刪除 AVD $name 失敗，還留在 $AVD_HOME"; return 1
  fi
  rm -f "$STATE/android/$name" "$STATE/android/$name.log"
  say "已關閉並刪除 Android 模擬器 $name"
}

image_in_use() {
  local n
  for n in $(avd_names); do [ "$(avd_image "$n")" = "$1" ] && return 0; done
  # 別的工具可能把 AVD 建在 AVD_HOME 以外，所以再看有沒有 process 開著映像。
  [ -n "$(lsof -t +D "$SDK/$1" 2>/dev/null)" ]
}

# 本腳本裝的映像只留最新的一個。
prune_images() {
  local latest f img
  [ -n "$(ls "$STATE/images" 2>/dev/null)" ] || return 0
  latest=$(latest_image)
  for f in "$STATE/images"/*; do
    img=$(field "$f" image)
    [ "$img" = "$latest" ] && continue
    image_in_use "$img" && continue
    "$SDK_BIN/sdkmanager" --uninstall "$img" >/dev/null 2>&1
    if [ -f "$SDK/$img/system.img" ]; then say "移除映像 $img 失敗"; else rm -f "$f"; say "已移除映像 $img"; fi
  done
}

sweep_android() {
  local f
  for f in "$STATE/android"/sim_*; do
    [ -f "$f" ] || continue
    case "$f" in *.log) continue ;; esac
    owner_alive "$f" || { say "清掉已結束 session 留下的 ${f##*/}"; remove_avd "${f##*/}"; }
  done
}

free_port() {
  local p
  for p in $(seq 5554 2 5584); do
    grep -qs "^port=$p\$" "$STATE/android"/* && continue
    lsof -nP -iTCP:"$p" -iTCP:$((p + 1)) -sTCP:LISTEN >/dev/null 2>&1 && continue
    echo "$p"; return
  done
}

wait_boot() {
  local serial=$1 name=$2 i
  for i in $(seq 1 $((ANDROID_BOOT_SECONDS / 2))); do
    if [ "$("$ADB" -s "$serial" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = 1 ] &&
      "$ADB" -s "$serial" shell am get-config 2>/dev/null | grep -q 'zh-rTW\|b+zh+Hant+TW'; then return 0; fi
    [ "$i" -gt 5 ] && [ -z "$(avd_pids "$name")" ] && return 1
    sleep 2
  done
  return 1
}

cmd_android() {
  local api="" headless=0 image name file port serial cfg
  while [ $# -gt 0 ]; do
    case "$1" in
      --api) [ $# -ge 2 ] || { usage >&2; exit 2; }; api=$2; shift 2 ;;
      --headless) headless=1; shift ;;
      *) usage >&2; exit 2 ;;
    esac
  done
  case "$api" in *[!0-9.]*) say "--api 只收版本號，例如 29 或 36.1"; exit 2 ;; esac
  need_android
  lock
  sweep_android
  if [ -n "$api" ]; then image="system-images/android-$api/google_apis/$(abi)"; else image=$(latest_image); fi
  [ -n "$image" ] || die "查不到可用的系統映像（離線且本機沒有映像）"
  name="sim_${OWNER}_$(printf '%s' "$image" | cut -d/ -f2 | sed 's/^android-//; s/\./_/g')"
  file="$STATE/android/$name"
  port=$(field "$file" port)
  if [ -n "$port" ] && [ -z "$(avd_pids "$name")" ]; then remove_avd "$name" || exit 1; port=""; fi

  if [ -z "$port" ]; then
    if [ ! -f "$SDK/$image/system.img" ]; then
      say "下載系統映像 $image（裝好約 8 GB，視版本而定）…"
      yes 2>/dev/null | "$SDK_BIN/sdkmanager" "$image" >"$STATE/sdkmanager.log" 2>&1
      [ -f "$SDK/$image/system.img" ] || { tail -5 "$STATE/sdkmanager.log" >&2; die "安裝 $image 失敗"; }
      printf 'image=%s\n' "$image" > "$STATE/images/$(printf '%s' "$image" | tr '/' '_')"
    fi
    port=$(free_port); [ -n "$port" ] || die "5554–5584 沒有空的 port"
    printf 'pid=%s\nstarted=%s\nport=%s\ncwd=%s\n' "$OWNER" "$(started_at "$OWNER")" "$port" "$PWD" > "$file"
    echo no | "$SDK_BIN/avdmanager" create avd -n "$name" -k "$(printf '%s' "$image" | tr '/' ';')" -d "$ANDROID_DEVICE" >"$file.log" 2>&1
    cfg="$(avd_dir "$name")/config.ini"
    [ -f "$cfg" ] || { tail -5 "$file.log" >&2; rm -f "$file" "$file.log"; die "建立 AVD 失敗"; }
    # avdmanager 建出來的 AVD 預設 hw.keyboard=no，電腦鍵盤打不進去。
    sed -i '' '/^hw\.keyboard=/d' "$cfg" && echo 'hw.keyboard=yes' >> "$cfg"
    set -- -avd "$name" -port "$port" -no-snapshot -no-boot-anim -change-locale "$ANDROID_LOCALE"
    [ $headless = 1 ] && set -- "$@" -no-window -no-audio -gpu host
    # cwd 換到 HOME：模擬器活得比呼叫端久，不能佔著 worktree。
    # 重導向要包住整個 subshell，否則 $(sim.sh android) 會等到模擬器關掉才返回。
    (cd "$HOME" && exec nohup "$SDK/emulator/emulator" "$@") >>"$file.log" 2>&1 </dev/null &
  fi
  unlock

  serial="emulator-$port"
  say "等 $name 開機…"
  if ! wait_boot "$serial" "$name"; then
    tail -15 "$file.log" >&2
    die "$name 在 ${ANDROID_BOOT_SECONDS} 秒內沒有以繁體中文開機完成；log：$file.log；收掉用 sim.sh stop android"
  fi
  # hw.keyboard=yes 時系統預設收起螢幕鍵盤，會測不到鍵盤擋住畫面的情況。
  "$ADB" -s "$serial" shell settings put secure show_ime_with_hard_keyboard 1
  say "$name 已開機（$image）"
  printf 'serial=%s\n' "$serial"
}

stop_android() {
  local f rc=0
  for f in "$STATE/android"/sim_*; do
    [ -f "$f" ] || continue
    case "$f" in *.log) continue ;; esac
    if ! owner_alive "$f" || [ "$(field "$f" pid)" = "$OWNER" ]; then remove_avd "${f##*/}" || rc=1; fi
  done
  prune_images
  return $rc
}

# ---- 盤點與指名刪除 ----

size_of() { du -sh "$1" 2>/dev/null | cut -f1 | tr -d ' '; }

cmd_list() {
  local udid name state note n img latest
  echo "iOS（使用中 lease：$(cd "$STATE/ios" 2>/dev/null && ls | tr '\n' ' ')）"
  xcrun simctl list devices -j | jq -r '.devices[][] | [.udid, .state, .name] | @tsv' |
    while IFS=$'\t' read -r udid state name; do
      note="可刪 ios:$udid"
      case "$name" in "$IOS_MAIN"|"$IOS_SPARE") note="固定" ;; esac
      [ "$state" = Shutdown ] || note="$note（開著，不能刪）"
      printf '  %-6s %-9s %s  %s\n' "$(size_of "$HOME/Library/Developer/CoreSimulator/Devices/$udid")" "$state" "$name" "$note"
    done
  echo "Android AVD"
  for n in $(avd_names); do
    note="可刪 avd:$n"
    [ -f "$STATE/android/$n" ] && note="本腳本建的，stop 時刪"
    avd_open "$n" && note="$note（開著，不能刪）"
    printf '  %-6s %s  %s\n' "$(size_of "$(avd_dir "$n")")" "$n" "$note"
  done
  echo "Android 系統映像"
  [ -x "$SDK_BIN/sdkmanager" ] || return 0
  latest=$(latest_image)
  images_installed | while read -r img; do
    note="可刪 image:$img"; [ "$img" = "$latest" ] && note="最新，保留"
    printf '  %-6s %s  %s\n' "$(size_of "$SDK/$img")" "$img" "$note"
  done
}

cmd_delete() {
  local t id info rc=0
  [ $# -gt 0 ] || { usage >&2; exit 2; }
  lock
  for t in "$@"; do
    id=${t#*:}
    case "$t" in
      ios:?*)
        info=$(xcrun simctl list devices -j | jq -r --arg u "$id" '.devices[][] | select(.udid == $u) | [.state, .name] | @tsv')
        case "$info" in
          "") say "找不到 $t"; rc=1 ;;
          *$'\t'"$IOS_MAIN"|*$'\t'"$IOS_SPARE") say "拒絕：$t 是固定保留的裝置"; rc=1 ;;
          Shutdown$'\t'*) if xcrun simctl delete "$id"; then say "已刪 $t"; else rc=1; fi ;;
          *) say "拒絕：$t 還開著"; rc=1 ;;
        esac ;;
      avd:?*)
        if ! avd_names | grep -qxF -- "$id"; then say "找不到 $t"; rc=1
        elif [ -f "$STATE/android/$id" ]; then say "拒絕：$t 由 sim.sh stop android 刪"; rc=1
        elif avd_open "$id"; then say "拒絕：$t 還開著"; rc=1
        elif "$SDK_BIN/avdmanager" delete avd -n "$id" >/dev/null 2>&1; then say "已刪 $t"
        else say "刪除 $t 失敗"; rc=1; fi ;;
      image:?*)
        if ! images_installed | grep -qxF -- "$id"; then say "找不到 $t"; rc=1
        elif [ "$id" = "$(latest_image)" ]; then say "拒絕：$t 是最新映像"; rc=1
        elif image_in_use "$id"; then say "拒絕：$t 還有 AVD 或 process 在用"; rc=1
        else
          "$SDK_BIN/sdkmanager" --uninstall "$id" >/dev/null 2>&1
          if [ -f "$SDK/$id/system.img" ]; then say "刪除 $t 失敗"; rc=1; else say "已刪 $t"; fi
        fi ;;
      *) say "看不懂 ${t}，格式是 ios:、avd: 或 image: 開頭"; rc=2 ;;
    esac
  done
  return $rc
}

[ "$(uname)" = Darwin ] || die "只支援 macOS"
OWNER=$(find_owner)
cmd=${1:-}; [ $# -gt 0 ] && shift
case "$cmd" in
  ios) [ $# = 0 ] || { usage >&2; exit 2; }; cmd_ios ;;
  android) cmd_android "$@" ;;
  stop)
    case "${1:-}" in ''|ios|android) ;; *) usage >&2; exit 2 ;; esac
    lock; rc=0
    [ "${1:-}" = android ] || stop_ios
    [ "${1:-}" = ios ] || { [ ! -x "$SDK_BIN/avdmanager" ] || stop_android || rc=1; }
    exit $rc ;;
  list) cmd_list ;;
  delete) cmd_delete "$@" ;;
  -h|--help|help) usage ;;
  *) usage >&2; exit 2 ;;
esac
