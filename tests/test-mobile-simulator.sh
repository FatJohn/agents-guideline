#!/bin/bash
# Offline assertions for the mobile-simulator skill's sim.sh, with stub xcrun / Android SDK tools.
# usage: bash tests/test-mobile-simulator.sh [path/to/sim.sh]
# No real simulator, AVD or system image is touched: HOME, SDK, AVD and state dirs are in a temp dir.
SIM=${1:-$(cd "$(dirname "$0")" && pwd)/../global/shared/skills/mobile-simulator/scripts/sim.sh}
[ "$(uname)" = Darwin ] || { echo "SKIP: macOS only"; echo "failures=0"; exit 0; }
# sim.sh takes the nearest claude/codex ancestor as the session; without one (CI) every call would
# count as a new session, so run the assertions under a parent process of that name.
[ -n "${SIM_TEST_PARENT-}" ] || SIM_TEST_PARENT=1 exec -a claude bash -c 'bash "$@"; exit $?' _ "$0" "$@"
fail=0
ok(){ if [ "$2" = "$3" ]; then echo "PASS $1"; else echo "FAIL $1: got [$2] want [$3]"; fail=$((fail+1)); fi; }
has(){ case "$2" in *"$3"*) echo "PASS $1" ;; *) echo "FAIL $1: [$2] lacks [$3]"; fail=$((fail+1)) ;; esac; }

T=$(cd "$(mktemp -d)" && pwd -P); sleep 300 & OTHER=$!
trap 'kill $OTHER; wait $OTHER 2>/dev/null; pkill -f "$T/" 2>/dev/null; rm -rf "$T"' EXIT
export T HOME=$T/home ANDROID_HOME=$T/sdk ANDROID_AVD_HOME=$T/avd SIM_STATE_DIR=$T/state
mkdir -p "$HOME" "$T/bin" "$T/ios" "$T/avd" "$T/sdk/platform-tools" "$T/sdk/emulator" "$T/sdk/cmdline-tools/latest/bin"

# one file per iOS device: $T/ios/<udid> = "<state>\t<name>"
cat > "$T/bin/xcrun" <<'E'
#!/bin/bash
shift; c=$1; shift
echo "$c $*" >> "$T/xcrun.log"
case "$c" in
  list)
    if [ "$1" = runtimes ]; then echo '{"runtimes":[{"platform":"iOS","version":"27.3","identifier":"rt.iOS-27-3"}]}'; exit; fi
    for f in "$T"/ios/*; do [ -f "$f" ] && printf '%s\t%s\n' "${f##*/}" "$(cat "$f")"; done |
      jq -Rn '{devices:{"rt.iOS-27-3":[inputs | split("\t") | {udid:.[0],state:.[1],name:.[2]}]}}' ;;
  create) echo x >> "$T/created"; u=NEW$(wc -l < "$T/created" | tr -d ' '); printf 'Shutdown\t%s' "$1" > "$T/ios/$u"; echo "$u" ;;
  boot|bootstatus)
    [ "$c" = bootstatus ] && [ -e "$T/hang-boot" ] && exec sleep 60
    [ "$(cut -f1 "$T/ios/$1")" = Booted ] && exit
    n=$(cut -f2 "$T/ios/$1"); printf 'Booted\t%s' "$n" > "$T/ios/$1"
    bash -c 'exec -a launchd_sim perl -e "sleep 300" "$0"' "$T/Devices/$1/x" >/dev/null 2>&1 </dev/null &
    until pgrep -f "$T/Devices/$1/" >/dev/null; do sleep 0.1; done ;;
  shutdown)
    [ -e "$T/fail-shutdown" ] && exit 1
    [ "$(cut -f1 "$T/ios/$1")" = Booted ] || exit 1
    n=$(cut -f2 "$T/ios/$1"); printf 'Shutdown\t%s' "$n" > "$T/ios/$1"; pkill -f "$T/Devices/$1/"
    while pgrep -f "$T/Devices/$1/" >/dev/null; do sleep 0.1; done ;;
  spawn) [ ! -e "$T/fail-spawn" ] ;;
  delete) rm "$T/ios/$1" ;;
esac
E
cat > "$T/sdk/cmdline-tools/latest/bin/sdkmanager" <<'E'
#!/bin/bash
case "$1" in
  --list) for v in ${VERSIONS:-29 36.1 37.2 38.0-beta2}; do for a in arm64-v8a x86_64; do echo "  system-images/android-$v/google_apis/$a 1 x"; done; done ;;
  --uninstall) rm -r "${ANDROID_HOME:?}/$2" ;;
  *) sleep "${DOWNLOAD_SECONDS:-0}"; mkdir -p "$ANDROID_HOME/$1"; touch "$ANDROID_HOME/$1/system.img" ;;
esac
E
cat > "$T/sdk/cmdline-tools/latest/bin/avdmanager" <<'E'
#!/bin/bash
act=$1; shift 2
while [ $# -gt 0 ]; do case "$1" in -n) n=$2; shift ;; -k) k=$2; shift ;; esac; shift; done
d=$ANDROID_AVD_HOME/$n
if [ "$act" = delete ]; then rm -r "$d.avd" "$d.ini"; exit; fi
mkdir -p "$d.avd"; echo "path=$d.avd" > "$d.ini"
printf 'hw.keyboard=no\nimage.sysdir.1=%s/\n' "$(echo "$k" | tr ';' '/')" > "$d.avd/config.ini"
E
cat > "$T/sdk/emulator/emulator" <<'E'
#!/bin/bash
echo "$*" >> "$T/emulator.log"
while [ ! -e "$T/kill-$4" ]; do sleep 0.2; done; rm "$T/kill-$4"
E
cat > "$T/sdk/platform-tools/adb" <<'E'
#!/bin/bash
case "$*" in
  *"emu kill") touch "$T/kill-${2#emulator-}" ;;
  *getprop*) echo 1 ;;
  *get-config) echo "config: b+zh+Hant+TW-qwerty" ;;
esac
E
chmod +x "$T/bin/xcrun" "$T"/sdk/*/* "$T"/sdk/cmdline-tools/latest/bin/*
export PATH="$T/bin:$PATH"
sim(){ bash "$SIM" "$@" 2>&1; }
imgs(){ (cd "$T/sdk/system-images" && ls */*/*/system.img | cut -d/ -f1 | tr '\n' ' '); } # uninstall leaves empty dirs
state(){ cut -f1 "$T/ios/$1"; }
held(){ # slot: a lease held by another live process
  printf 'pid=%s\nstarted=%s\nat=x\ncwd=/other\nudid=x\nboot=\nready=1\n' "$OTHER" \
    "$(TZ=UTC LC_ALL=C ps -o lstart= -p $OTHER | tr -s ' ' '_')" > "$T/state/ios/$1"
}
orphan(){ sed -i '' 's/^pid=.*/pid=999999/' "$1"; } # its session ended without stop
created(){ wc -l < "$T/created" 2>/dev/null | tr -d ' '; }

# ---- iOS ----
MAIN=MAIN$$   # unique: sim.sh finds the boot by UDID among all processes
printf 'Shutdown\tiPhone 17e' > "$T/ios/$MAIN"; printf 'Booted\tiPhone 18 Pro' > "$T/ios/PRO"
ok "ios uses the iPhone 17e, not the booted one" "$(sim ios | tail -1)" "udid=$MAIN"
ok "same session gets the same device"       "$(sim ios | tail -1)" "udid=$MAIN"
sim stop ios >/dev/null
ok "stop shuts down what the script booted"  "$(state $MAIN)" Shutdown
xcrun simctl boot $MAIN
sim ios >/dev/null; sim stop ios >/dev/null
ok "stop keeps a device the user had open"   "$(state $MAIN)" Booted
xcrun simctl shutdown $MAIN; sim ios >/dev/null; orphan "$T/state/ios/main"; sim stop ios >/dev/null
ok "stop shuts down a dead session's boot"   "$(state $MAIN)" Shutdown
sim ios >/dev/null; orphan "$T/state/ios/main"; xcrun simctl shutdown $MAIN; xcrun simctl boot $MAIN
sim stop ios >/dev/null
ok "user reopened it after a dead session: stop keeps it" "$(state $MAIN)" Booted
xcrun simctl shutdown $MAIN; sim ios >/dev/null; orphan "$T/state/ios/main"; xcrun simctl shutdown $MAIN; xcrun simctl boot $MAIN
sim ios >/dev/null; sim stop ios >/dev/null
ok "same, after ios + stop"                  "$(state $MAIN)" Booted
xcrun simctl shutdown $MAIN; sim ios >/dev/null; touch "$T/fail-shutdown"
has "failed shutdown is reported"            "$(sim stop ios; echo "rc=$?")" "rc=1"
rm "$T/fail-shutdown"; sim stop ios >/dev/null
ok "and the next stop still shuts it down"   "$(state $MAIN)" Shutdown
sim ios >/dev/null
has "caller's TZ does not make a live session look dead" "$(TZ=Asia/Tokyo bash "$SIM" ios 2>&1; TZ=Asia/Tokyo bash "$SIM" stop ios 2>&1)" "已關閉"
held main
ok "main busy -> creates the spare"          "$(sim ios | tail -1)" "udid=NEW1"
ok "spare gets zh-Hant-TW"                   "$(grep -c 'AppleLanguages -array zh-Hant-TW' "$T/xcrun.log")" 1
ok "same session reuses the spare"           "$(sim ios | tail -1) $(created)" "udid=NEW1 1"
sim stop ios >/dev/null
ok "stop deletes the spare, leaves the other lease" "$(ls "$T/ios" | tr '\n' ' ')$(ls "$T/state/ios")" "$MAIN PRO main"
touch "$T/fail-spawn"; sim ios >/dev/null; rm "$T/fail-spawn"
ok "spare whose setup failed is removed"     "$(ls "$T/ios" | tr '\n' ' ')" "$MAIN PRO "
sim ios >/dev/null; sed -i '' 's/^ready=1/ready=0/' "$T/state/ios/spare"
ok "interrupted spare is rebuilt"            "$(sim ios | tail -1)" "udid=NEW4"
orphan "$T/state/ios/spare"; rm "$T/state/ios/main"
ok "dead session's spare is swept"           "$(sim ios | tail -1) $(ls "$T/ios" | tr '\n' ' ')" "udid=$MAIN $MAIN PRO "
sim stop ios >/dev/null; held main; held spare; printf 'Booted\tiPhone 17e (agent)' > "$T/ios/OTHERS"; n=$(created)
sim ios >/dev/null; ok "both busy -> exit 3" $? 3
sed -i '' 's/^at=.*/at=1/' "$T"/state/ios/*
sim ios >/dev/null; ok "a live session keeps its device however old" $? 3
ok "both busy -> nothing created"            "$(created)" "$n"
sim stop ios >/dev/null
ok "stop leaves another session's spare"     "$([ -e "$T/ios/OTHERS" ] && echo kept)" kept
has "delete refuses another session's spare" "$(sim delete ios:OTHERS)" "拒絕"
rm -f "$T"/state/ios/* "$T/ios/OTHERS"
sed 's/^IOS_BOOT_SECONDS=.*/IOS_BOOT_SECONDS=1/' "$SIM" > "$T/short.sh"; touch "$T/hang-boot"
bash "$T/short.sh" ios >/dev/null 2>&1; ok "hanging boot times out" $? 1
rm "$T/hang-boot"; sim stop ios >/dev/null
has "delete refuses the fixed device"        "$(sim delete ios:$MAIN)" "拒絕"
has "delete refuses a booted device"         "$(sim delete ios:PRO)" "拒絕"
printf 'Shutdown\tiPhone 18 Pro' > "$T/ios/PRO"; sim delete ios:PRO >/dev/null
ok "delete removes a named stray device"     "$(ls "$T/ios" | tr '\n' ' ')" "$MAIN "

# ---- Android ----
MINE=mine_$$   # unique: the running check looks at every process on the machine
A=$(uname -m); [ "$A" = arm64 ] && A=arm64-v8a
"$T/sdk/cmdline-tools/latest/bin/avdmanager" create avd -n "$MINE" -k "system-images;android-29;google_apis;$A"
has "android prints a serial"                "$(sim android)" "serial=emulator-55"
ok "newest stable image, no beta"            "$(imgs)" "android-37.2 "
N=$(cd "$T/avd" && ls -d sim_*.avd)
ok "hardware keyboard on"                    "$(grep hw.keyboard "$T/avd/$N/config.ini")" hw.keyboard=yes
has "boots in zh-Hant-TW"                    "$(cat "$T/emulator.log")" "-change-locale zh-Hant-TW"
sim android >/dev/null
ok "same session reuses the emulator"        "$(wc -l < "$T/emulator.log" | tr -d ' ')" 1
sim stop android >/dev/null
ok "stop deletes its AVD, keeps the user's"  "$(ls "$T/avd" | tr '\n' ' ')" "$MINE.avd $MINE.ini "
ok "newest image is kept"                    "$(imgs)" "android-37.2 "
sim android --api 36.1 >/dev/null; sim stop android >/dev/null
ok "image fetched for --api is removed"      "$(imgs)" "android-37.2 "
mkdir -p "$T/sdk/system-images/android-29/google_apis/$A"; touch "$T/sdk/system-images/android-29/google_apis/$A/system.img"
sim stop android >/dev/null
ok "image the script did not install stays"  "$(imgs)" "android-29 android-37.2 "
has "delete refuses an image an AVD uses"    "$(sim delete "image:system-images/android-29/google_apis/$A")" "拒絕"
"$T/sdk/emulator/emulator" "@$MINE" -port 5570 </dev/null >/dev/null 2>&1 & sleep 0.3
has "delete refuses a running AVD"           "$(sim delete "avd:$MINE")" "拒絕"
kill $!; wait $! 2>/dev/null
sim delete "avd:$MINE" >/dev/null; sim delete "image:system-images/android-29/google_apis/$A" >/dev/null
ok "delete removes named AVD and image"      "$(ls "$T/avd")|$(imgs)" "|android-37.2 "
sim android >/dev/null; sed -i '' 's/^pid=.*/pid=999999/' "$T"/state/android/sim_*_2
has "AVD of a dead session is swept"         "$(sim android)" "清掉已結束 session"
ok "only one AVD left after the sweep"       "$(ls -d "$T"/avd/*.avd | wc -l | tr -d ' ')" 1
sim stop >/dev/null
n=$(wc -l < "$T/emulator.log")
for _ in 1 2 3 4; do sim android >/dev/null & Q="${Q:-} $!"; done
# shellcheck disable=SC2086 # list of pids
wait $Q
ok "4 calls at once start one emulator"      "$(($(wc -l < "$T/emulator.log") - n))" 1
sim stop >/dev/null
# interrupted download: sim.sh is killed, sdkmanager still finishes
DOWNLOAD_SECONDS=2 bash "$SIM" android --api 29 >/dev/null 2>&1 & P=$!
sleep 1; ok "ios does not wait for a download" "$(perl -e 'alarm 1; exec @ARGV' bash "$SIM" stop ios >/dev/null 2>&1; echo $?)" 0
kill -9 $P; wait $P 2>/dev/null; sleep 2
sim android --api 29 >/dev/null; sim stop >/dev/null
ok "image of an interrupted download is removed" "$(imgs)" "android-37.2 "
perl -MIO::Socket::INET -e 'until ($s = IO::Socket::INET->new(LocalAddr => "127.0.0.1", LocalPort => 5554, Listen => 1)) { sleep 1 } open(F, ">", shift); sleep 60' "$T/listening" & P=$!
for _ in $(seq 100); do [ -e "$T/listening" ] && break; sleep 0.2; done
ok "port pair with one port taken is skipped" "$(sim android | tail -1 | grep -c 'emulator-5554')" 0
kill $P; wait $P 2>/dev/null; sim stop >/dev/null
rm -r "$T/sdk/system-images"; rm -f "$T"/state/images/*
VERSIONS="36 36.1" bash "$SIM" android >/dev/null 2>&1; sim stop >/dev/null
ok "36.1 is newer than 36"                   "$(imgs)" "android-36.1 "
sim android >/dev/null; sim stop >/dev/null
ok "a newer image replaces the older one"    "$(imgs)" "android-37.2 "
touch "$T/avd/odd.ini"; mkdir -p "$T/sdk/system-images/android-29/google_apis/$A"; touch "$T/sdk/system-images/android-29/google_apis/$A/system.img"
has "AVD with an unreadable image blocks image deletes" "$(sim delete "image:system-images/android-29/google_apis/$A")" "拒絕"
sim android --api 'x;y' >/dev/null; ok "bad --api -> exit 2" $? 2
sim nope >/dev/null; ok "unknown command -> exit 2" $? 2

echo "failures=$fail"
[ "$fail" = 0 ]
