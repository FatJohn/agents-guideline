#!/bin/bash
# 給 agent 用的模擬器入口（macOS）。用法與結束碼見 usage()，何時用見同一個 skill 的 SKILL.md。
#
# 不變量：
# - iOS 平常只留 IOS_MAIN；它被別的 session 占用時才建一台 IOS_SPARE，stop 時刪掉，不建第三台。
# - Android 每個 session 用時現建 AVD（名稱 sim_ 開頭），stop 時連 AVD 一起刪；session 已結束而沒 stop 的備用機與 AVD，下次執行時清掉。
# - 自動關機與刪除只碰本腳本開的那一次開機、本腳本建的備用機與 AVD、本腳本裝的系統映像（STATE 底下有紀錄的），其他東西只由 delete 指名刪除。
# - 擁有者是呼叫端往上找到的 claude／codex process；同一個 session（含它的 subagent）重複呼叫拿到同一台。

set -u
export LC_ALL=C

IOS_MAIN="iPhone 17e"
IOS_SPARE="iPhone 17e (agent)"
IOS_TYPE="com.apple.CoreSimulator.SimDeviceType.iPhone-17e"
IOS_BOOT_SECONDS=240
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
                              刪掉 list 標「可刪」的項目；開著的、iPhone 17e 與最新映像會拒絕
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

# 固定時區：lstart 是本地時間字串，換時區或呼叫端帶 TZ 時會把活著的 session 判成已結束。
started_at() { TZ=UTC ps -o lstart= -p "$1" 2>/dev/null | tr -s ' ' '_'; }

field() { sed -n "s/^$2[[:space:]]*=[[:space:]]*//p" "$1" 2>/dev/null | head -1; }

# pid 會被重用，所以連啟動時間一起比。
owner_alive() {
  local pid; pid=$(field "$1" pid)
  [ -n "$pid" ] && [ "$(started_at "$pid")" = "$(field "$1" started)" ]
}

# 鎖由 helper process 拿著：sim.sh 不管怎麼結束，它發現後就放掉；模擬器這類子程序不會繼承到鎖。
LOCK_PID=""
unlock() { if [ -n "$LOCK_PID" ]; then kill "$LOCK_PID" 2>/dev/null; LOCK_PID=""; fi; }
lock() {
  local reply
  mkdir -p "$STATE/ios" "$STATE/android" "$STATE/images"
  exec 8< <(exec perl -e '
    use Fcntl ":flock"; $| = 1; my ($file, $owner) = @ARGV;
    open(my $f, ">>", $file) or exit 1;
    for (my $i = 0; !flock($f, LOCK_EX | LOCK_NB); $i++) {
      exit 1 if $i > 3000 || !kill(0, $owner);
      print STDERR "等另一個 sim.sh 做完…\n" if $i == 5;
      select(undef, undef, undef, 0.2);
    }
    print "$$\n"; close(STDOUT);
    select(undef, undef, undef, 0.2) while kill(0, $owner);
  ' "$STATE/$1.lock" $$)
  read -r reply <&8
  [ -n "$reply" ] || die "10 分鐘內拿不到鎖：$STATE/$1.lock"
  LOCK_PID=$reply
}
trap unlock EXIT
trap 'exit 130' INT TERM

with_timeout() { perl -e 'alarm shift; exec @ARGV or exit 127' "$@"; }

# ---- iOS ----

# 印出「UDID<TAB>狀態<TAB>runtime」；同名多台取 runtime 最新的一台。
ios_find() {
  xcrun simctl list devices available -j | jq -r --arg n "$1" '
    [.devices | to_entries[] | .key as $r | .value[] | select(.name == $n)
     | {udid, state, r: $r, v: [$r | scan("[0-9]+") | tonumber]}]
    | sort_by(.v) | last // empty | [.udid, .state, .r] | @tsv'
}

ios_state() {
  xcrun simctl list devices -j | jq -r --arg u "$1" '.devices[][] | select(.udid == $u) | .state'
}

# 這一次開機的識別；關機再開會變，用來分辨是本腳本開的還是使用者後來自己開的。
ios_boot_id() {
  local pid
  pid=$(ps -axo pid=,command= | awk -v u="/Devices/$1/" '/launchd_sim / && index($0, u) { print $1; exit }')
  [ -n "$pid" ] && printf '%s_%s\n' "$pid" "$(started_at "$pid")"
}

# 開機並印出識別；simctl boot 返回時 launchd_sim 可能還沒出現，最多等 5 秒。
ios_boot() {
  local id="" i
  xcrun simctl boot "$1" >&2 || return 1
  for i in $(seq 1 25); do id=$(ios_boot_id "$1"); [ -n "$id" ] && break; sleep 0.2; done
  printf '%s\n' "$id"
}

ios_wait() { with_timeout "$IOS_BOOT_SECONDS" xcrun simctl bootstatus "$1" -b >&2; }

write_lease() { # slot udid boot ready
  printf 'pid=%s\nstarted=%s\nat=%s\ncwd=%s\nudid=%s\nboot=%s\nready=%s\n' \
    "$OWNER" "$(started_at "$OWNER")" "$(date '+%m-%d %H:%M')" "$PWD" "$2" "$3" "$4" > "$STATE/ios/$1"
}

mine() { owner_alive "$1" && [ "$(field "$1" pid)" = "$OWNER" ]; }

# 名稱是 IOS_SPARE 的一定是本腳本建的。
remove_spare() {
  local udid rc=0
  for udid in $(xcrun simctl list devices -j | jq -r --arg n "$IOS_SPARE" '.devices[][] | select(.name == $n) | .udid'); do
    xcrun simctl shutdown "$udid" 2>/dev/null
    if xcrun simctl delete "$udid" >&2; then say "已刪除 iOS 備用機 $udid"; else say "刪除 iOS 備用機 $udid 失敗"; rc=1; fi
  done
  [ $rc = 0 ] && rm -f "$STATE/ios/spare"
  return $rc
}

create_spare() {
  local runtime udid
  runtime=$(xcrun simctl list runtimes available -j | jq -r '
    [.runtimes[] | select(.platform == "iOS")] | sort_by(.version | split(".") | map(tonumber)) | last | .identifier // empty')
  [ -n "$runtime" ] || die "沒有可用的 iOS runtime，先在 Xcode 安裝"
  say "$IOS_MAIN 有別的 session 在用，建立臨時備用機…"
  # ready 在語言設好後才寫 1；中途失敗或被中斷的下次整台重建。
  write_lease spare "" "" 0
  udid=$(xcrun simctl create "$IOS_SPARE" "$IOS_TYPE" "$runtime") || die "simctl create 失敗"
  if ios_wait "$udid" &&
    xcrun simctl spawn "$udid" defaults write -g AppleLanguages -array zh-Hant-TW en-TW &&
    xcrun simctl spawn "$udid" defaults write -g AppleLocale -string zh_TW &&
    xcrun simctl shutdown "$udid" && xcrun simctl boot "$udid"; then
    write_lease spare "$udid" "" 1
  else
    remove_spare; die "備用機開機或設定繁體中文失敗"
  fi
}

cmd_ios() {
  local slot="" lease info udid state boot
  command -v jq >/dev/null || die "需要 jq"
  lock ios
  owner_alive "$STATE/ios/spare" || remove_spare
  if mine "$STATE/ios/main"; then slot=main
  elif mine "$STATE/ios/spare"; then slot=spare
  elif ! owner_alive "$STATE/ios/main"; then slot=main
  elif [ ! -f "$STATE/ios/spare" ]; then slot=spare
  else
    say "$IOS_MAIN 和備用機都有別的 session 在用："
    for slot in main spare; do
      lease="$STATE/ios/$slot"
      say "  $slot：pid $(field "$lease" pid)，$(field "$lease" cwd)，$(field "$lease" at) 拿到"
    done
    say "等對方跑 sim.sh stop ios 或結束 session 之後再試，不要另外建立裝置。"
    exit 3
  fi

  if [ $slot = spare ]; then
    lease="$STATE/ios/spare"
    udid=$(field "$lease" udid)
    if [ "$(field "$lease" ready)" != 1 ] || [ -z "$(ios_state "$udid")" ]; then
      remove_spare || exit 1
      create_spare
      udid=$(field "$lease" udid)
    elif [ "$(ios_state "$udid")" != Booted ]; then
      xcrun simctl boot "$udid" || die "$IOS_SPARE 開機失敗"
    fi
  else
    info=$(ios_find "$IOS_MAIN")
    [ -n "$info" ] || die "找不到 ${IOS_MAIN}，請使用者在 Xcode 建一台"
    IFS=$'\t' read -r udid state _ <<< "$info"
    boot=$(field "$STATE/ios/main" boot)
    write_lease main "$udid" "$boot" 1
    if [ "$state" != Booted ]; then
      boot=$(ios_boot "$udid") || die "$IOS_MAIN 開機失敗"
      write_lease main "$udid" "$boot" 1
    fi
  fi
  unlock
  ios_wait "$udid" || die "iOS 模擬器 $udid 在 ${IOS_BOOT_SECONDS} 秒內沒有開機完成"
  say "iOS 模擬器（$slot）已開機"
  printf 'udid=%s\n' "$udid"
}

stop_ios() {
  local lease="$STATE/ios/main" udid boot rc=0
  if [ -f "$lease" ] && { mine "$lease" || ! owner_alive "$lease"; }; then
    udid=$(field "$lease" udid); boot=$(field "$lease" boot)
    if [ "$(ios_state "$udid")" != Booted ]; then rm -f "$lease"
    elif [ -z "$boot" ] || [ "$boot" != "$(ios_boot_id "$udid")" ]; then
      say "$IOS_MAIN 不是 sim.sh 開的，保持開啟"; rm -f "$lease"
    elif xcrun simctl shutdown "$udid" >&2 && [ "$(ios_state "$udid")" != Booted ]; then
      say "已關閉 $IOS_MAIN"; rm -f "$lease"
    else say "關閉 $IOS_MAIN 失敗，還開著"; rc=1; fi
  fi
  if mine "$STATE/ios/spare" || ! owner_alive "$STATE/ios/spare"; then remove_spare || rc=1; fi
  return $rc
}

# ---- Android ----

need_android() {
  [ -x "$ADB" ] && [ -x "$SDK/emulator/emulator" ] && [ -x "$SDK_BIN/avdmanager" ] ||
    die "$SDK 缺 platform-tools、emulator 或 cmdline-tools/latest"
}

abi() { [ "$(uname -m)" = arm64 ] && echo arm64-v8a || echo x86_64; }

# 新版 sdkmanager 用 / 分隔套件路徑，舊版用 ;，統一成 /。
latest_available() {
  "$SDK_BIN/sdkmanager" --list 2>/dev/null | awk '{print $1}' | tr ';' '/' | newest
}
images_installed() {
  local d
  for d in "$SDK"/system-images/*/*/*/; do
    [ -f "$d/system.img" ] || continue
    d=${d#"$SDK"/}; printf '%s\n' "${d%/}"
  done
}
# 只比版本號：整條路徑一起排時 android-36 會排在 android-36.1 後面。
newest() {
  grep -E "^system-images/android-[0-9.]+/google_apis/$(abi)\$" |
    awk -F'[-/]' '{ print $4 "\t" $0 }' | sort -t "$(printf '\t')" -k1,1V | tail -1 | cut -f2
}
latest_installed() { images_installed | newest; }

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
  local n img
  # 讀不出用哪個映像的 AVD 當成在用。
  for n in $(avd_names); do img=$(avd_image "$n"); [ -z "$img" ] || [ "$img" = "$1" ] && return 0; done
  # 別的工具可能把 AVD 建在 AVD_HOME 以外，所以再看有沒有 process 開著映像。
  [ -n "$(lsof -t +D "$SDK/$1" 2>/dev/null)" ]
}

image_record() { printf '%s/images/%s\n' "$STATE" "$(printf '%s' "$1" | tr '/' '_')"; }

# 本腳本裝的映像只留已安裝裡最新的一個。
prune_images() {
  local latest f img
  latest=$(latest_installed)
  for f in "$STATE/images"/*; do
    [ -f "$f" ] || continue
    img=$(field "$f" image)
    [ "$img" = "$latest" ] && continue
    if [ ! -f "$SDK/$img/system.img" ]; then
      # 可能是被中斷的下載還在背景跑，過一小時還沒落地才放棄紀錄。
      [ -n "$(find "$f" -mmin +60)" ] && rm -f "$f"
      continue
    fi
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
    # 看輸出不看結束碼：兩個 port 只有一個被占時 lsof 也回 1。
    [ -n "$(lsof -t -nP -iTCP:"$p" -iTCP:$((p + 1)) -sTCP:LISTEN 2>/dev/null)" ] && continue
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
  local api="" headless=0 image name file port serial cfg record
  while [ $# -gt 0 ]; do
    case "$1" in
      --api) [ $# -ge 2 ] || { usage >&2; exit 2; }; api=$2; shift 2 ;;
      --headless) headless=1; shift ;;
      *) usage >&2; exit 2 ;;
    esac
  done
  case "$api" in *[!0-9.]*) say "--api 只收版本號，例如 29 或 36.1"; exit 2 ;; esac
  need_android
  lock android
  sweep_android
  if [ -n "$api" ]; then image="system-images/android-$api/google_apis/$(abi)"; else image=$(latest_available); [ -n "$image" ] || image=$(latest_installed); fi
  [ -n "$image" ] || die "查不到可用的系統映像（離線且本機沒有映像）"
  name="sim_${OWNER}_$(printf '%s' "$image" | cut -d/ -f2 | sed 's/^android-//; s/\./_/g')"
  file="$STATE/android/$name"
  port=$(field "$file" port)
  if [ -n "$port" ] && [ -z "$(avd_pids "$name")" ]; then remove_avd "$name" || exit 1; port=""; fi

  if [ -z "$port" ]; then
    if [ ! -f "$SDK/$image/system.img" ]; then
      say "下載系統映像 $image（裝好約 8 GB，視版本而定）…"
      # 先記再下載：中途被中斷而映像後來仍落地時，stop 才清得到。
      record=$(image_record "$image"); printf 'image=%s\n' "$image" > "$record"
      yes 2>/dev/null | "$SDK_BIN/sdkmanager" "$image" >"$STATE/sdkmanager.log" 2>&1
      [ -f "$SDK/$image/system.img" ] || { rm -f "$record"; tail -5 "$STATE/sdkmanager.log" >&2; die "安裝 $image 失敗"; }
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
  # 沒有任何 AVD 紀錄就不必等別的 session 下載映像。
  ls "$STATE/android"/sim_* >/dev/null 2>&1 || return 0
  lock android
  for f in "$STATE/android"/sim_*; do
    [ -f "$f" ] || continue
    case "$f" in *.log) continue ;; esac
    if ! owner_alive "$f" || [ "$(field "$f" pid)" = "$OWNER" ]; then remove_avd "${f##*/}" || rc=1; fi
  done
  prune_images
  unlock
  return $rc
}

# ---- 盤點與指名刪除 ----

size_of() { du -sh "$1" 2>/dev/null | cut -f1 | tr -d ' '; }

cmd_list() {
  local udid name state note n img latest
  echo "iOS"
  xcrun simctl list devices -j | jq -r '.devices[][] | [.udid, .state, .name] | @tsv' |
    while IFS=$'\t' read -r udid state name; do
      note="可刪 ios:$udid"
      case "$name" in "$IOS_MAIN") note="固定保留" ;; "$IOS_SPARE") note="備用機，stop 時刪" ;; esac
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
  latest=$(latest_installed)
  images_installed | while read -r img; do
    note="可刪 image:$img"; [ "$img" = "$latest" ] && note="最新，保留"
    printf '  %-6s %s  %s\n' "$(size_of "$SDK/$img")" "$img" "$note"
  done
}

cmd_delete() {
  local t id info rc=0
  [ $# -gt 0 ] || { usage >&2; exit 2; }
  case " $*" in *" ios:"*) lock ios ;; *) lock android ;; esac
  for t in "$@"; do
    id=${t#*:}
    case "$t" in
      ios:?*)
        info=$(xcrun simctl list devices -j | jq -r --arg u "$id" '.devices[][] | select(.udid == $u) | [.state, .name] | @tsv')
        case "$info" in
          "") say "找不到 $t"; rc=1 ;;
          *$'\t'"$IOS_MAIN") say "拒絕：$t 是固定保留的裝置"; rc=1 ;;
          *$'\t'"$IOS_SPARE") say "拒絕：$t 由 sim.sh stop ios 刪"; rc=1 ;;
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
        elif [ "$id" = "$(latest_installed)" ]; then say "拒絕：$t 是最新映像"; rc=1
        elif image_in_use "$id"; then say "拒絕：$t 還有 AVD 或 process 在用"; rc=1
        else
          "$SDK_BIN/sdkmanager" --uninstall "$id" >/dev/null 2>&1
          if [ -f "$SDK/$id/system.img" ]; then say "刪除 $t 失敗"; rc=1; else rm -f "$(image_record "$id")"; say "已刪 $t"; fi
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
    rc=0
    [ "${1:-}" = android ] || { command -v jq >/dev/null || die "需要 jq"; lock ios; stop_ios || rc=1; unlock; }
    [ "${1:-}" = ios ] || { [ ! -x "$SDK_BIN/avdmanager" ] || stop_android || rc=1; }
    exit $rc ;;
  list) cmd_list ;;
  delete) cmd_delete "$@" ;;
  -h|--help|help) usage ;;
  *) usage >&2; exit 2 ;;
esac
