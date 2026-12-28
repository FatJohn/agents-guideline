#!/bin/bash
# PreToolUse hook: agents do not create their own iOS simulators or Android AVDs; they go through
# the mobile-simulator skill's scripts/sim.sh, which reuses two fixed iOS devices and deletes its
# Android AVD on stop. Hand-made devices were left behind by most sessions and ate disk space.
#
# Decision (stdin JSON from Claude Code PreToolUse, tool Bash): exit 2 when one of these is run as a
# command (after ; && || | ( $( ` newline, optional env assignments / wrappers, bare or as a path):
#   [xcrun] simctl create|clone      avdmanager ... create avd (also $VAR create avd)
#   flutter emulators --create       android emulator create
# Heredoc bodies and quoted text are not commands, so searching for or writing about these passes;
# a double-quoted "$(...)" is still checked. Everything else exits 0.
# Not seen: scripts that create devices internally (a project's CI script), `bash -c '...'`.
# SIM_ALLOW_CREATE=1 in front of the command lets it through (see the message below).
#
# Fail-open: without jq or perl, or with unparsable stdin, exit 1 (non-blocking error).
# Offline tests: tests/test-block-adhoc-simulator.sh. Install: docs/install.md.

if ! command -v jq >/dev/null 2>&1 || ! command -v perl >/dev/null 2>&1; then
  echo "block-adhoc-simulator: jq or perl not found, guard is INACTIVE" >&2
  exit 1
fi

cmd=$(jq -r 'if (.tool_name // "") == "Bash" then (.tool_input.command // "") else "" end' 2>/dev/null) || {
  echo "block-adhoc-simulator: could not parse hook input, guard did not run" >&2
  exit 1
}

case "$cmd" in
  *simctl*|*avdmanager*|*"create avd"*|*emulator*) ;;
  *) exit 0 ;;
esac

printf '%s\n' "$cmd" | perl -0777 -ne '
  s/\\\n/ /g;
  s/(<<-?\s*(["\x27]?)([\w-]+)\2[^\n]*\n).*?^\s*\3[ \t]*$/$1/msg;
  # One left-to-right pass, so an apostrophe in a comment or in "..." does not open a quoted string.
  s{(?:^|(?<=[\s;&|(]))\#[^\n]*|\x27([^\x27]*)\x27|"((?:[^"\\]|\\.)*)"|(\\.)}{
    my ($sq, $dq, $esc) = ($1, $2, $3);
    defined $esc ? $esc : defined $sq ? ($sq =~ /\s/ ? "Q" : $sq)
    : defined $dq ? ($dq !~ /\s/ || index($dq, "\$(") >= 0 ? $dq : "Q") : ""
  }gmsex;
  my $wrap = qr/(?:(?:[A-Za-z_]\w*=\S*|env|command|nohup|exec|time|timeout\s+\S+|if|then|else|do|while|until|!)\s+)*/;
  my $tool = qr/(?:(?:\S*\/)?xcrun\s+(?:-\S+\s+(?:[^-\s]\S*\s+)?)*)?(?:\S*\/)?simctl\s+(?:--set\s+\S+\s+)?(?:create|clone)\b
    |(?:(?:\S*\/)?avdmanager|\$\{?\w+\}?)\s+(?:-\S+\s+)*create\s+avd\b
    |(?:\S*\/)?flutter\s+emulators\s+(?:\S+\s+)*?--create\b
    |(?:\S*\/)?android\s+(?:-\S+\s+)*emulator\s+create\b/x;
  while (/(?:^|[;&|({`]|\$\()[ \t]*($wrap)$tool/mg) { exit 3 if $1 !~ /\bSIM_ALLOW_CREATE=1\b/ }
'
rc=$?
[ $rc = 3 ] || exit $((rc != 0))

cat >&2 <<'MSG'
BLOCKED by hook block-adhoc-simulator: 不要自己建模擬器，建了沒人刪會吃掉硬碟。
改用 mobile-simulator skill 的腳本：
  bash ~/.claude/skills/mobile-simulator/scripts/sim.sh ios       # 固定的 iPhone 17e，印 udid=
  bash ~/.claude/skills/mobile-simulator/scripts/sim.sh android   # 繁中、可用鍵盤，印 serial=；要測舊版加 --api N
  bash ~/.claude/skills/mobile-simulator/scripts/sim.sh stop      # 用完一定要跑
只有使用者明說要另外建一台時，才在原指令前面加 SIM_ALLOW_CREATE=1 重送，用完自己刪掉那一台。
MSG
exit 2
