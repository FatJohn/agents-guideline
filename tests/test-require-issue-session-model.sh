#!/bin/bash
# Offline assertions for require-issue-session-model.sh (synthetic PreToolUse stdin, no claude needed).
# usage: bash tests/test-require-issue-session-model.sh [path/to/require-issue-session-model.sh]
# default: ../global/claude/hooks/require-issue-session-model.sh relative to this file. Needs bash + jq.
HOOK=${1:-$(dirname "$0")/../global/claude/hooks/require-issue-session-model.sh}
fail=0
t(){ # name expected_exit json
  printf '%s' "$3" | bash "$HOOK" >/dev/null 2>&1; got=$?
  if [ "$got" = "$2" ]; then echo "PASS exit=$got  $1"; else echo "FAIL exit=$got (want $2)  $1"; fail=$((fail+1)); fi
}
j(){ jq -nc --arg c "$1" '{tool_name:"Bash",tool_input:{command:$c}}'; }
FULL='orca worktree create --repo path:/r --name member-1 --no-parent --base-branch origin/main --agent claude --model opus --effort medium --prompt "$(cat /r/b.md)" --json'
t "worktree create, no flags -> deny"        2 "$(j 'orca worktree create --repo path:/r --name m --no-parent --agent claude --prompt "x" --json')"
t "worktree create, only --model -> deny"    2 "$(j 'orca worktree create --name m --agent claude --model opus --prompt "x"')"
t "worktree create, only --effort -> deny"   2 "$(j 'orca worktree create --name m --agent claude --effort medium --prompt "x"')"
t "agent launch, no flags -> deny"           2 "$(j 'orca agent launch --worktree m --agent claude --prompt "x"')"
t "--model with empty next flag -> deny"     2 "$(j 'orca worktree create --name m --agent claude --model --effort medium --prompt "x"')"
t "multi-line, launch line lacks flags -> deny" 2 "$(j $'W=/r\norca worktree create --repo path:$W --name m --agent claude --prompt "x"')"
t "chained &&, launch lacks flags -> deny"   2 "$(j 'git -C /r fetch -q origin && orca worktree create --repo path:/r --name m --agent claude --prompt "x"')"
t "quoted --agent \"claude\" no flags -> deny"  2 "$(j 'orca worktree create --name m --agent "claude" --prompt "x"')"
t "quoted --agent='"'"'claude'"'"' no flags -> deny" 2 "$(j "orca worktree create --name m --agent='claude' --prompt x")"
t "full documented command -> allow"         0 "$(j "$FULL")"
t "equals form -> allow"                     0 "$(j 'orca worktree create --name m --agent=claude --model=opus --effort=medium --prompt "x"')"
t "agent launch with flags -> allow"         0 "$(j 'orca agent launch --worktree m --agent claude --model opus --effort medium --prompt "x"')"
t "chained &&, launch has flags -> allow"    0 "$(j "git -C /r fetch -q origin && $FULL")"
t "prompt text containing && -> allow"       0 "$(j 'orca worktree create --name m --agent claude --model opus --effort medium --prompt "run a && b; then c" --json')"
t "codex agent without flags -> allow"       0 "$(j 'orca worktree create --name m --agent codex --prompt "x"')"
t "no --agent (plain worktree) -> allow"     0 "$(j 'orca worktree create --name m --no-parent --json')"
t "orca terminal create -> allow"            0 "$(j 'orca terminal create --worktree m --command "claude"')"
t "unrelated command -> allow"               0 "$(j 'git status')"
t "non-Bash tool -> allow"                   0 '{"tool_name":"Edit","tool_input":{"file_path":"/r/a.md"}}'
t "claude -w no flags -> deny"               2 "$(j 'claude -w 12 -n 12 "x"')"
t "cd && claude -w no flags -> deny"         2 "$(j 'cd /r && claude -w x "y"')"
t "claude --worktree only --model -> deny"   2 "$(j 'claude --worktree x --model m "y"')"
t "claude --worktree= only --effort -> deny" 2 "$(j 'claude --worktree=x --effort e "y"')"
t "indented claude -w -> deny"               2 "$(j '   claude -w x "y"')"
t "terminal create --command claude -w -> deny" 2 "$(j 'orca terminal create --worktree m --command "claude -w x"')"
t "terminal create --command single-quoted -> deny" 2 "$(j "orca terminal create --worktree m --command 'claude --worktree x'")"
t "documented claude -w fallback -> allow"   0 "$(j 'cd /r && claude -w 12 -n issue-12 --model opus --effort medium --permission-mode auto "$(cat /r/b.md)"')"
t "claude -w equals flags -> allow"          0 "$(j 'claude -w x --model=m --effort=e "y"')"
t "terminal create claude -w with flags -> allow" 0 "$(j 'orca terminal create --worktree m --command "claude -w x --model m --effort e"')"
t "claude -p -> allow"                       0 "$(j 'claude -p --model sonnet "hi" </dev/null')"
t "claude mcp list -> allow"                 0 "$(j 'claude mcp list')"
t "rg -w claude -> allow"                    0 "$(j 'rg -w claude file.txt')"
t "echo claude -w -> allow"                  0 "$(j 'echo claude -w')"
t "commit message mentioning claude -w -> allow" 0 "$(j 'git commit -m "claude -w support"')"
t "grep pattern \"claude -w\" -> allow"      0 "$(j 'grep -rn "claude -w" docs')"
t "env assignment before claude -w -> deny"  2 "$(j 'FOO=1 claude -w x "y"')"
t "env/command/nohup wrapper claude -w -> deny" 2 "$(j 'env FOO=1 nohup claude -w x "y"')"
t "absolute path claude -w -> deny"          2 "$(j '/usr/local/bin/claude -w x "y"')"
t "subshell (claude -w) -> deny"             2 "$(j '(claude -w y)')"
t "tab-indented claude -w -> deny"           2 "$(j $'\tclaude -w x')"
t "tab-separated claude<TAB>-w -> deny"      2 "$(j $'claude\t-w x')"
t "flags only inside prompt text -> deny"    2 "$(j 'claude -w x "do --model m --effort e"')"
t "claude -p prompt mentioning -w -> allow"  0 "$(j 'claude -p "explain the -w flag"')"
t "orca --worktree after --command -> allow" 0 "$(j 'orca terminal create --command "claude --permission-mode auto" --worktree path:/x')"
t "env assignment claude -w with flags -> allow" 0 "$(j 'FOO=1 claude -w x --model=m --effort=e "y"')"
t "env assignment before rg -w claude -> allow" 0 "$(j 'FOO=bar rg -w claude')"
t "quoted -w value with flags -> allow"     0 "$(j 'claude -w "$ISSUE" -n "$ISSUE" --model m --effort e "brief"')"
t "quoted flag values -> allow"              0 "$(j "claude -w x --model 'm' --effort \"e\" 'brief'")"
t "quoted -w value without flags -> deny"    2 "$(j 'claude -w "$ISSUE" -n "$ISSUE" "brief"')"
# orca terminal create --command "claude -n ...": quote-aware pass
m(){ # name command wanted-first-line-fragment ; the fragment is the whole list of missing flags
  got=$(j "$2" | bash "$HOOK" 2>&1 >/dev/null)
  case "$got" in *"指令缺 $3。"*launch-issue-session.py*) echo "PASS message  $1" ;; *) echo "FAIL message (want 缺 $3)  $1"; fail=$((fail+1)) ;; esac
}
TC='orca terminal create --worktree path:/r/wt --command'
MF='--model opus --effort medium'
t "terminal create claude -n, no flags -> deny" 2 "$(j "$TC \"claude -n sub-ag-42 -- 'hi'\" --json")"
t "terminal create claude -n, only --model -> deny" 2 "$(j "$TC \"claude -n x --model m -- 'hi'\"")"
t "terminal create claude -n, only --effort -> deny" 2 "$(j "$TC \"claude -n x --effort e -- 'hi'\"")"
m "claude -n lists both missing flags" "$TC \"claude -n x -- 'hi'\"" "--model --effort"
m "claude -n lists only --effort" "$TC \"claude -n x --model m -- 'hi'\"" "--effort"
m "claude -n lists only --model" "$TC \"claude -n x --effort e -- 'hi'\"" "--model"
t "terminal create claude --name -> deny"    2 "$(j "$TC \"claude --name x 'hi'\"")"
t "terminal create claude --name= -> deny"   2 "$(j "$TC \"claude --name=x 'hi'\"")"
t "--command='claude -n' -> deny"            2 "$(j "orca terminal create --command='claude -n x -- \"hi\"'")"
t "claude -n, flags only in quoted prompt -> deny" 2 "$(j "$TC \"claude -n x 'use $MF'\"")"
t "claude -n, flags in prompt after ; -> deny" 2 "$(j "$TC \"claude -n x -- 'a; use $MF; b'\"")"
t "claude -n, flags after -- -> deny"        2 "$(j "$TC \"claude -n x -- $MF\"")"
t "claude -n, flags on orca itself -> deny"  2 "$(j "$TC \"claude -n x 'hi'\" $MF")"
t "claude -n, --model without value -> deny" 2 "$(j "$TC \"claude -n x --model --effort e 'hi'\"")"
t "cd && claude -n inside --command -> deny" 2 "$(j "$TC \"cd /r && claude -n x 'hi'\"")"
t "escaped quotes around name, no flags -> deny" 2 "$(j "$TC \"claude -n \\\"x\\\" 'hi'\"")"
t "line continuations, no flags -> deny"     2 "$(j $'orca terminal create \\\n  --worktree path:/r \\\n  --command "claude -n x \'hi\'"')"
t "inside \$( ) in double quotes -> deny"    2 "$(j "H=\"\$($TC \"claude -n x 'hi'\" --json | jq -r .a)\"")"
t "worktree from \$( ) -> deny"              2 "$(j "orca terminal create --worktree path:\$(git rev-parse --show-toplevel) --command \"claude -n x 'hi'\"")"
t "in a for loop -> deny"                    2 "$(j "for i in 1 2; do $TC \"claude -n x-\$i 'hi'\"; done")"
t "after a heredoc with an apostrophe -> deny" 2 "$(j $'cat > b.md <<\'EOF\'\nit\'s a brief\nEOF\n'"$TC \"claude -n x 'hi'\"")"
t "after a comment with an apostrophe -> deny" 2 "$(j $'# it\'s a note\n'"$TC \"claude -n x 'hi'\"")"
t "second of two launches lacks flags -> deny" 2 "$(j "$TC \"claude -n x $MF 'hi'\" && $TC \"claude -n y 'hi'\"")"
t "documented claude -n launch -> allow"     0 "$(j "$TC \"claude -n sub-ag-42 $MF -- 'hi'\" --json")"
t "claude -n equals flags -> allow"          0 "$(j "$TC \"claude -n x --model=m --effort=e 'hi'\"")"
t "claude -n escaped quotes with flags -> allow" 0 "$(j "$TC \"claude -n \\\"x\\\" --model \\\"\$M\\\" --effort \\\"\$E\\\" -- \\\"hi\\\"\"")"
t "claude -n \$( ) before flags -> allow"    0 "$(j "$TC \"claude -n \$(basename \"/r/x\") $MF -- 'hi'\"")"
t "claude -n prompt with separators -> allow" 0 "$(j "$TC \"claude -n x $MF -- 'a; b && c | d'\"")"
t "terminal create claude -p -> allow"       0 "$(j "$TC \"claude -p 'explain -n'\"")"
t "terminal create claude -p -n -> allow"    0 "$(j "$TC \"claude -p -n x 'hi'\"")"
t "terminal create claude mcp -> allow"      0 "$(j "$TC \"claude mcp add -n x\"")"
t "terminal create prompt mentioning -n -> allow" 0 "$(j "$TC \"claude 'explain the -n flag'\"")"
t "terminal create -n after -- -> allow"     0 "$(j "$TC \"claude -- -n\"")"
t "terminal create other command -> allow"   0 "$(j "$TC \"head -n 5 claude\"")"
t "terminal create --title claude -n -> allow" 0 "$(j 'orca terminal create --title "claude -n x" --command "pnpm dev"')"
t "terminal send text claude -n -> allow"    0 "$(j 'orca terminal send --terminal h --text "claude -n x" --enter')"
t "bare claude -n -> allow"                  0 "$(j "cd /r && claude -n x 'hi'")"
t "commit message quoting the launch -> allow" 0 "$(j "git commit -m \"orca terminal create --command 'claude -n x'\"")"
t "comment quoting the launch -> allow"      0 "$(j "# $TC \"claude -n x\"")"
t "heredoc quoting the launch -> allow"      0 "$(j $'cat > b.md <<\'EOF\'\n'"$TC \"claude -n x 'hi'\""$'\nEOF')"
# takeover names "<name>(<n>)": denied even with both flags, pointed at launch-takeover.py
k(){ # name command
  got=$(j "$2" | bash "$HOOK" 2>&1 >/dev/null); code=$?
  case "$code:$got" in 2:*launch-takeover.py*) echo "PASS takeover $1" ;; *) echo "FAIL takeover (exit $code)  $1"; fail=$((fail+1)) ;; esac
}
k "single-quoted name, both flags" "$TC \"claude -n 'sub-ag-42(2)' $MF -- 'hi'\" --json"
k "no flags" "$TC \"claude -n 'sub-ag-42(2)' -- 'hi'\""
k "escaped double quotes" "$TC \"claude -n \\\"main-ag-1204-1(13)\\\" $MF -- 'hi'\""
k "--name" "$TC \"claude --name 'x(2)' $MF 'hi'\""
k "--name=" "$TC \"claude --name='x(2)' $MF 'hi'\""
k "name after the flags" "$TC \"claude $MF -n 'x(2)' -- 'hi'\""
k "after writing the card in a heredoc" $'cat > c.md <<\'EOF\'\nit\'s a card\nEOF\n'"$TC \"claude -n 'x(2)' $MF -- 'hi'\" --json | jq .ok"
k "second of two launches" "$TC \"claude -n x $MF 'hi'\" && $TC \"claude -n 'x(2)' $MF 'hi'\""
k "first of two launches, second lacks flags" "$TC \"claude -n 'x(2)' $MF 'hi'\" && $TC \"claude -n y 'hi'\""
t "side session prompt mentioning x(2) -> allow" 0 "$(j "$TC \"claude -n sub-ag-side $MF -- 'Report to: main-ag-1204-1(2)'\"")"
t "headless claude -n x(2) -p -> allow"      0 "$(j "$TC \"claude -n 'x(2)' -p hi\"")"
t "number not at the end of the name -> allow" 0 "$(j "$TC \"claude -n 'x(2)-side' $MF -- 'hi'\"")"
t "launch-takeover.py itself -> allow"       0 "$(j "python3 /r/scripts/launch-takeover.py --worktree /r --card /c.md --step 'x' --base-name 'sub-ag-42'")"
t "rename to a numbered name -> allow"       0 "$(j "orca terminal send --terminal h --text '/rename 【已交接】x(2)' --enter --json")"
t "commit message quoting a takeover -> allow" 0 "$(j "git commit -m \"orca terminal create --command 'claude -n x(2)'\"")"
stub=$(mktemp -d); printf '#!/bin/sh\nexit 127\n' > "$stub/awk"; chmod +x "$stub/awk"
PATH="$stub:$PATH" t "awk fails on a claude -n launch -> fail-open exit 1" 1 "$(j "$TC \"claude -n x 'hi'\"")"
rm -r "$stub"
t "garbage stdin -> fail-open exit 1"        1 'not json'
echo "failures=$fail"; [ "$fail" = 0 ]
