#!/bin/bash
# PreToolUse hook: a Claude issue session launch (Orca, or the container-neutral `claude -w`)
# must carry --model and --effort.
#
# Rule (worktree-session skill, references/cli.md "盤點 session 與 issue session"):
# an issue session is a controller and must not inherit the main conversation's
# default model, so `orca worktree create ... --agent claude` and
# `orca agent launch ... --agent claude` always pass
# `--model opus --effort medium`. Without flags the new `claude`
# process takes whatever ~/.claude/settings.json "model" is at that moment
# (2026-10-27: four issue sessions came up as Sonnet/high and Fable because the
# controller copied an example without the flags). This hook makes the rule
# mechanical; the VALUES stay policy in cli.md, only presence is checked here.
#
# Decision table (stdin JSON from Claude Code PreToolUse):
#   - tool_name is not Bash                                        -> allow
#   - command split into segments on newline ; && || |
#   - a segment is a "claude launch" when it contains
#       `orca worktree create` or `orca agent launch`
#     AND the token `--agent claude` (or `--agent=claude`, or the value in
#     double/single quotes);
#     OR when `claude` is the command word (segment start, or the quoted
#     value of `--command`, as in `--command "claude ..."`) and it carries
#     `-w` / `--worktree` (the container-neutral `claude -w` fallback in cli.md).
#     `claude -p`, `claude mcp ...`, `rg -w claude` etc. are not launches;
#     OR when it is `orca terminal create --command <text>` and <text> runs `claude`
#     with `-n` / `--name` (the shape scripts/launch-issue-session.py uses; a hand-typed
#     copy is what this catches). This shape is checked by a separate quote-aware pass:
#     flags count only as words of that `claude` command before `--`, never as prompt text,
#     and the same text inside a quoted argument, comment or heredoc is not a launch.
#     `claude -p`, `claude mcp` and a bare `claude -n` outside `orca terminal create` pass.
#     When the name ends in a takeover number (`sub-ag-42(2)`) the launch is a handoff and is
#     denied with or without the flags: scripts/launch-takeover.py also renames the old session,
#     a step hand-typed handoffs skipped 3 times out of 44 (2026-12-24..28).
#   - every claude-launch segment must contain both a `--model <v>` and an
#     `--effort <v>` token (`--model=<v>` / `--effort=<v>` also count)
#   - any claude-launch segment missing one                        -> exit 2
#     (tool call blocked, message on stderr goes to the model)
#   everything else                                                -> exit 0
#   A segment split inside a quoted --prompt text is harmless as long as the
#   flags come before --prompt (the documented order).
#   Other agents (`--agent codex`) are not checked: their model flags are theirs.
#
# Fail-open on purpose: if jq is missing, stdin is unparsable or awk fails we exit 1
# (non-blocking error, visible in the transcript) and the tool call proceeds.
#
# Optional audit log: set ISSUE_SESSION_MODEL_LOG=/path/to/file to append one
# line per decision (leave unset in normal use).
#
# Offline tests: tests/test-require-issue-session-model.sh. Install: docs/install.md.
#
# Needs: bash, jq, cat, tr, sed, awk. No python. Works in macOS bash 3.2 and Git Bash.

export LC_ALL=C

if ! command -v jq >/dev/null 2>&1; then
  echo "require-issue-session-model: jq not found, issue-session model guard is INACTIVE" >&2
  exit 1
fi

input=$(cat)

# @tsv keeps the command on one line (newline -> \n, tab -> \t) so a multi-line
# command survives the read below; segments are split on the literal "\n" too.
verdict=$(printf '%s' "$input" | jq -r '
  [(.tool_name // "" | tostring), (.tool_input.command // "" | tostring)] | @tsv
' 2>/dev/null | tr -d '\r')

if [ -z "$verdict" ]; then
  echo "require-issue-session-model: could not parse hook input, guard did not run" >&2
  exit 1
fi

tool=${verdict%%$'\t'*}
cmd=${verdict#*$'\t'}
[ "$verdict" = "$tool" ] && cmd=""

decision="allow"
reason="not-bash"
missing=""

if [ "$tool" = "Bash" ] && [ -n "$cmd" ]; then
  reason="no-claude-launch"
  # segment separators -> newline; the \n escape from @tsv is a separator too
  segs=$(printf '%s' "$cmd" | sed -e 's/\\n/\n/g' -e 's/&&/\n/g' -e 's/||/\n/g' -e 's/[;|]/\n/g')
  while IFS= read -r seg; do
    launch=0
    case "$seg" in
      *"orca worktree create"*|*"orca agent launch"*)
        # "--agent claude" as whole tokens (also --agent=claude)
        case " $seg " in
          *" --agent claude "*|*" --agent=claude "*|*" --agent \"claude\" "*|*" --agent 'claude' "*|*" --agent=\"claude\" "*|*" --agent='claude' "*) launch=1 ;;
        esac ;;
    esac
    # container-neutral fallback: `claude` as the command word (first word of the segment
    # after env assignments / env / command / nohup / exec / "(", bare or as a path), or the
    # quoted value of --command (`orca terminal create --command "claude ..."`), carrying
    # -w/--worktree. Quoted strings are replaced by a placeholder before matching, so a
    # quoted value (`-w "$ISSUE"`, `--model "m"`) still counts while flag-like text inside
    # the prompt does not.
    chk="$seg"
    if [ $launch = 0 ]; then
      w=${seg//\\t/ }   # @tsv turns a tab into the two characters \t
      while :; do
        case "$w" in
          [[:space:]]*|'('*) w=${w#?} ;;
          'env '*|'command '*|'nohup '*|'exec '*) w=${w#* } ;;
          *)
            first=${w%% *}
            case "$first" in
              [A-Za-z_]*=*) case "${first%%=*}" in *[!A-Za-z0-9_]*) break ;; esac; w=${w#"$first"} ;;
              *) break ;;
            esac ;;
        esac
      done
      cw=""
      first=${w%% *}
      case "$first" in
        claude|*/claude) [ "$w" != "$first" ] && cw=${w#* } ;;
      esac
      if [ -z "$cw" ]; then
        case "$seg" in
          *'--command "claude '*|*'--command="claude '*) cw=${seg#*--command*\"claude }; cw=${cw%%\"*} ;;
          *"--command 'claude "*|*"--command='claude "*) cw=${seg#*--command*\'claude }; cw=${cw%%\'*} ;;
        esac
      fi
      cw=" $(printf '%s' "$cw" | sed -e 's/"[^"]*"/Q/g' -e "s/'[^']*'/Q/g") "
      cw=${cw//\\t/ }
      case "$cw" in
        *" -w "*|*" --worktree "*|*" --worktree="*) launch=1; chk="$cw" ;;
      esac
    fi
    [ $launch = 1 ] || continue
    reason="claude-launch"
    has_model=0; has_effort=0
    case " $chk " in *" --model "[!-]*|*" --model="[!-]*) has_model=1 ;; esac
    case " $chk " in *" --effort "[!-]*|*" --effort="[!-]*) has_effort=1 ;; esac
    if [ $has_model = 0 ] || [ $has_effort = 0 ]; then
      decision="deny"
      [ $has_model = 0 ] && missing="$missing --model"
      [ $has_effort = 0 ] && missing="$missing --effort"
      reason="missing:${missing# }"
      break
    fi
  done <<EOF
$segs
EOF
fi

# `orca terminal create --command "claude -n ..."`: parse(0) splits the Bash command into
# simple commands the way a shell would, parse(1) does the same to the --command value.
# Prints "takeover" when any launch name ends in "(<n>)", else "ok" for a launch with both
# flags, else the missing flag names.
named_launch() {
  awk '
    function at(i) { return substr(S, i, 1) }
    function parse(lvl, nested,    n, w, has, c, d, i, depth, W, nh, H, T, line) {
      n = 0; w = ""; has = 0; depth = 0; nh = 0
      while (P <= length(S)) {
        c = at(P)
        if (c == "\\") {
          d = at(P + 1); P += 2
          if (d != "\n") { w = w d; has = 1 }
        } else if (c == SQ) {
          i = index(substr(S, P + 1), SQ)
          if (!i) i = length(S) - P + 1
          w = w substr(S, P + 1, i - 1); has = 1; P += i + 1
        } else if (c == "\"") {
          P++; has = 1
          while (P <= length(S) && (c = at(P)) != "\"") {
            if (c == "\\") {
              d = at(P + 1); P += 2
              if (d != "\n") w = w (index("\"\\$`", d) ? "" : c) d
            } else if (c == "$" && at(P + 1) == "(") {
              P += 2; parse(lvl, 1); w = w "Q"
            } else { w = w c; P++ }
          }
          P++
        } else if (c == "$" && at(P + 1) == "(") {
          P += 2; parse(lvl, 1); w = w "Q"; has = 1
        } else if (c == "#" && !has) {
          while (P <= length(S) && at(P) != "\n") P++
        } else if (substr(S, P, 3) == "<<<") {
          P += 3
        } else if (c == "<" && at(P + 1) == "<") {
          P += 2; T[++nh] = (at(P) == "-"); if (T[nh]) P++
          while (at(P) == " ") P++
          H[nh] = ""
          while (P <= length(S) && (c = at(P)) !~ /[ \t\n;&|<>()]/) {
            if (c != SQ && c != "\"" && c != "\\") H[nh] = H[nh] c
            P++
          }
        } else if (c == "&" && (at(P - 1) == ">" || at(P + 1) == ">")) {
          w = w c; has = 1; P++
        } else if (index(" \t\n;|&()`", c)) {
          if (has) { W[++n] = w; w = ""; has = 0 }
          if (c != " " && c != "\t") { check(lvl, W, n); n = 0 }
          if (c == "\n") {
            for (i = 1; i <= nh; i++)
              while (P <= length(S)) {
                line = substr(S, P + 1); d = index(line, "\n")
                if (d) line = substr(line, 1, d - 1)
                P += length(line) + 1
                if (T[i]) sub(/^\t+/, "", line)
                if (line == H[i]) break
              }
            nh = 0
          }
          P++
          if (c == "(") depth++
          if (c == ")" && depth-- == 0) { if (nested) return; depth = 0 }
        } else { w = w c; has = 1; P++ }
      }
      if (has) W[++n] = w
      check(lvl, W, n)
    }
    function check(lvl, W, n,    i, v, s0, p0, name, model, effort, take) {
      i = 1
      while (i <= n && (W[i] ~ /^[A-Za-z_][A-Za-z0-9_]*=/ || W[i] ~ /^(env|command|nohup|exec|time|if|then|elif|else|while|until|do|!|[{])$/)) i++
      if (i > n) return
      if (lvl == 0) {
        if (W[i] !~ /(^|\/)orca$/ || i + 2 > n || W[i + 1] != "terminal" || W[i + 2] != "create") return
        v = ""
        for (i += 3; i <= n; i++) {
          if (W[i] == "--command" && i < n) v = W[++i]
          else if (index(W[i], "--command=") == 1) v = substr(W[i], 11)
        }
        s0 = S; p0 = P; S = v; P = 1; parse(1, 0); S = s0; P = p0
        return
      }
      if (W[i] !~ /(^|\/)claude$/ || (i < n && W[i + 1] == "mcp")) return
      name = model = effort = take = 0
      for (i++; i <= n && W[i] != "--"; i++) {
        if (W[i] == "-p" || W[i] == "--print") return
        if (W[i] ~ /^(-n|--name$|--name=)/) {
          name = 1
          if ((W[i] ~ /^(-n|--name)$/ ? W[i + 1] : W[i]) ~ /[(][0-9]+[)]$/) take = 1
        }
        if (W[i] ~ /^--model=[^-]/ || (W[i] == "--model" && i < n && W[i + 1] ~ /^[^-]/)) model = 1
        if (W[i] ~ /^--effort=[^-]/ || (W[i] == "--effort" && i < n && W[i + 1] ~ /^[^-]/)) effort = 1
      }
      if (!name) return
      if (take) found = "takeover"
      if (!found) found = "ok"
      if (found == "ok" && !(model && effort)) found = (model ? "" : " --model") (effort ? "" : " --effort")
    }
    BEGIN { SQ = sprintf("%c", 39) }
    { S = S $0 "\n" }
    END { P = 1; parse(0, 0); printf "%s", found }
  '
}
if [ "$decision" = "allow" ] && [ "$tool" = "Bash" ]; then
  case "$cmd" in
    *orca*terminal*create*claude*)
      named=$(printf '%s' "$input" | jq -r '.tool_input.command' | tr -d '\r' | named_launch) || {
        echo "require-issue-session-model: awk failed, claude -n launch guard did not run" >&2
        exit 1
      }
      case "$named" in
        '') ;;
        ok) reason="claude-launch" ;;
        takeover) decision="deny"; reason="takeover" ;;
        *) decision="deny"; missing="$named"; reason="missing:${named# }" ;;
      esac ;;
  esac
fi

if [ -n "${ISSUE_SESSION_MODEL_LOG-}" ]; then
  printf '%s decision=%s reason=%s\n' "$(date +%T)" "$decision" "$reason" >> "$ISSUE_SESSION_MODEL_LOG"
fi

if [ "$reason" = "takeover" ]; then
  cat >&2 <<'MSG'
BLOCKED by hook require-issue-session-model: 接手 session 不手打 `orca terminal create`，改跑腳本。
先寫好交接卡，再跑 `python3 <REPO>/scripts/launch-takeover.py --worktree <目前 checkout 絕對路徑> --card <交接卡絕對路徑> --step '<下一步，一句話>'`（<REPO> 是 agents-guideline 的本機路徑）；接手 sub session 時加 `--report-to '<原 brief 的 report_to>'`。
它會取編號、開新分頁、確認提示送達，再把目前的 session 改名為【已交接】；照它印的 `next:` 收尾，不要換一種寫法繞過。
規則見 ~/.claude/skills/worktree-session/references/cli.md「接手 session」。
MSG
  exit 2
fi

if [ "$decision" = "deny" ]; then
  cat >&2 <<MSG
BLOCKED by hook require-issue-session-model: 起 Claude issue session 的指令缺${missing}。
issue session 是 controller，不隨主對話的預設 model；沒帶旗標的 \`claude\` 會吃啟動當下 ~/.claude/settings.json 的 model。
起 issue session 用啟動腳本，它固定帶這兩個旗標：\`python3 <REPO>/scripts/launch-issue-session.py --repo <repo 主 checkout> --brief <brief 絕對路徑> --issue <issue>\`（<REPO> 是 agents-guideline 的本機路徑）。
起旁支 session、或腳本不能用時，在原指令補上 \`--model opus --effort medium\` 後重送，旗標寫在 prompt 之前；不要換一種寫法繞過。
規則見 ~/.claude/skills/worktree-session/references/cli.md「盤點 session 與 issue session」。
MSG
  exit 2
fi

exit 0
