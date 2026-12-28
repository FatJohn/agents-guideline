#!/bin/bash
# Offline assertions for block-adhoc-simulator.sh (synthetic PreToolUse stdin, no claude needed).
# usage: bash tests/test-block-adhoc-simulator.sh [path/to/block-adhoc-simulator.sh]
HOOK=${1:-$(dirname "$0")/../global/claude/hooks/block-adhoc-simulator.sh}
fail=0
t(){ # name expected_exit json
  printf '%s' "$3" | bash "$HOOK" >/dev/null 2>&1; got=$?
  if [ "$got" = "$2" ]; then echo "PASS exit=$got  $1"; else echo "FAIL exit=$got (want $2)  $1"; fail=$((fail+1)); fi
}
j(){ jq -nc --arg c "$1" '{tool_name:"Bash",tool_input:{command:$c}}'; }
# shapes taken from real session transcripts
t "simctl create -> deny"                    2 "$(j 'xcrun simctl create demo-iphone com.apple.CoreSimulator.SimDeviceType.iPhone-17 com.apple.CoreSimulator.SimRuntime.iOS-27-3')"
t "U=\$(simctl create) -> deny"              2 "$(j 'cd /r && U=$(xcrun simctl create demo "iPhone 17e" com.apple.CoreSimulator.SimRuntime.iOS-27-3); echo $U')"
t "U=\"\$(simctl create)\" -> deny"          2 "$(j 'U="$(xcrun simctl create m "iPhone 17e")"')"
t "simctl clone -> deny"                     2 "$(j 'xcrun simctl clone F98C "x y"')"
t "simctl --set create -> deny"              2 "$(j 'xcrun simctl --set /tmp/s create a b')"
t "second line -> deny"                      2 "$(j $'set -e\nxcrun simctl create a b')"
t "line continuation -> deny"                2 "$(j $'xcrun simctl \\\n  create a b')"
t "echo no | avdmanager -> deny"             2 "$(j "echo no | avdmanager create avd -n demo -k 'system-images;android-36.1;google_apis;arm64-v8a'")"
t "path avdmanager -> deny"                  2 "$(j '$ANDROID_HOME/cmdline-tools/latest/bin/avdmanager create avd -n x -k y')"
t "quoted path avdmanager -> deny"           2 "$(j '"$S/cmdline-tools/latest/bin/avdmanager" --silent create avd -n x -k y')"
t "\$AM create avd -> deny"                   2 "$(j 'echo no | $AM create avd -n demo -k y')"
t "env prefix -> deny"                       2 "$(j 'ANDROID_AVD_HOME=/tmp/a avdmanager create avd -n x')"
t "if ! simctl create -> deny"               2 "$(j 'if ! xcrun simctl create a b; then exit 1; fi')"
t "flutter emulators --create -> deny"       2 "$(j 'flutter emulators --create --name x')"
t "android emulator create -> deny"          2 "$(j 'android emulator create pixel_8')"
t "after a heredoc -> deny"                  2 "$(j $'cat > a <<EOF2\nhi\nEOF2\nxcrun simctl create a b')"
t "allowed one does not cover the next -> deny" 2 "$(j 'SIM_ALLOW_CREATE=1 xcrun simctl create a b; xcrun simctl create c d')"
t "apostrophe in a comment before -> deny"   2 "$(j $'# Don\'t reuse the booted one\nxcrun simctl create \'my phone\' x')"
t "apostrophe in \"...\" before -> deny"     2 "$(j "echo \"didn't exist\"; xcrun simctl create 'a b' x")"
t "xcrun --sdk -> deny"                      2 "$(j 'xcrun --sdk iphonesimulator simctl create a b')"
t "trailing comment -> allow"                0 "$(j 'ls # then ; xcrun simctl create a b')"
t "heredoc delimiter with a hyphen -> allow" 0 "$(j $'cat > a <<\'END-X\'\nxcrun simctl create a b\nEND-X\nls')"
t "SIM_ALLOW_CREATE=1 -> allow"              0 "$(j 'SIM_ALLOW_CREATE=1 xcrun simctl create a b')"
t "sim.sh -> allow"                          0 "$(j 'bash ~/.claude/skills/mobile-simulator/scripts/sim.sh android --api 29')"
t "simctl boot/list/install -> allow"        0 "$(j 'xcrun simctl list devices && xcrun simctl boot 8DCD && xcrun simctl install booted a.app')"
t "avdmanager list/delete -> allow"          0 "$(j 'avdmanager list avd; avdmanager delete avd -n x')"
t "flutter emulators -> allow"               0 "$(j 'flutter emulators')"
t "emulator -avd -> allow"                   0 "$(j 'emulator -avd x -no-snapshot')"
t "rg quoted text -> allow"                  0 "$(j "rg -n 'simctl create|avdmanager create avd' docs")"
t "echo mention -> allow"                    0 "$(j 'echo xcrun simctl create a b')"
t "comment -> allow"                         0 "$(j $'# xcrun simctl create a b\nls')"
t "commit message, multi-line -> allow"      0 "$(j $'git commit -m "docs: x\n\nxcrun simctl create is gone"')"
t "heredoc body -> allow"                    0 "$(j $'cat > a.md <<\'EOF2\'\nxcrun simctl create a b\navdmanager create avd -n x\nEOF2\nls')"
t "commit via \$(cat heredoc) -> allow"      0 "$(j $'git commit -m "$(cat <<\'EOF2\'\nfeat: x\n\nxcrun simctl create a b\nEOF2\n)"')"
t "unrelated -> allow"                       0 "$(j 'git status')"
t "non-Bash tool -> allow"                   0 '{"tool_name":"Write","tool_input":{"content":"xcrun simctl create a b"}}'
t "bad json -> non-blocking error"           1 'not json'
echo "failures=$fail"
[ "$fail" = 0 ]
