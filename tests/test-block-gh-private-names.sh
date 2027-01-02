#!/bin/bash
# Offline assertions for block-gh-private-names.sh (synthetic PreToolUse stdin, a throwaway clone and
# a made-up name list; no gh, network or claude needed).
# usage: bash tests/test-block-gh-private-names.sh [path/to/block-gh-private-names.sh]
HOOK=${1:-$(dirname "$0")/../global/claude/hooks/block-gh-private-names.sh}
HOOK=$(cd "$(dirname "$HOOK")" && pwd)/$(basename "$HOOK")
command -v jq >/dev/null 2>&1 || { echo "jq is required for this test" >&2; exit 2; }
for v in $(env | sed -n 's/^\(GIT_[A-Z_]*\)=.*/\1/p'); do unset "$v"; done
unset GH_REPO BODY
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1

tmp=$(mktemp -d "${TMPDIR:-/tmp}/block-gh.XXXXXX") || exit 1
trap 'rm -rf "$tmp"' EXIT
clone=$tmp/clone
printf '# comment\n\nacme-secret\nZebra Widget\n' > "$tmp/names.txt"
git init -q "$clone"
git -C "$clone" remote add origin git@github.com:acme/widgets.git
git -C "$clone" config privateNames.file "$tmp/names.txt"
git init -q "$tmp/nolist"
git -C "$tmp/nolist" remote add origin git@github.com:acme/widgets.git
git -C "$clone" -c user.name=t -c user.email=t@example.com commit -q --allow-empty -m init
git -C "$clone" worktree add -q "$tmp/wt" 2>/dev/null
printf 'first line\nabout Acme-Secret\n' > "$tmp/bad.md"
printf 'nothing here\n' > "$tmp/ok.md"
cp "$tmp/bad.md" "$clone/rel.md"
mkdir "$tmp/acme-secret" && cp "$tmp/ok.md" "$tmp/acme-secret/"

fails=0
# t <expected exit> <label> <command> [cwd] [text the message must contain]
t() {
  out=$(jq -n --arg c "$3" --arg d "${4:-$clone}" '{tool_name:"Bash",cwd:$d,tool_input:{command:$c}}' | bash "$HOOK" 2>&1)
  rc=$?
  why=
  [ $rc = "$1" ] || why="exit $rc, want $1"
  printf '%s' "$out" | grep -qiE 'acme-secret|zebra widget' && why="$why; message shows the name"
  [ -z "${5-}" ] || printf '%s' "$out" | grep -qF -- "$5" || why="$why; message lacks: $5"
  if [ -z "$why" ]; then echo "PASS $2"; else echo "FAIL $2 ($why)"; fails=$((fails + 1)); fi
}

# The three ways to give a body, and the title.
t 2 'issue create, body on the command line' 'gh issue create --title ok --body "see acme-secret"' '' 'body line 1 (list entry line 3)'
t 2 'issue create, heredoc' $'gh issue create -t ok -F - <<\'EOF\'\nhi\nsee acme-secret\nEOF' '' 'body line 2 (list entry line 3)'
t 2 'issue create, heredoc in $(cat)' $'gh issue create -t ok --body "$(cat <<\'EOF\'\nit\'s zebra widget\nEOF\n)"' '' 'body line 1 (list entry line 4)'
t 2 'issue create, file' "gh issue create -t ok --body-file $tmp/bad.md" '' 'body line 2 (list entry line 3)'
t 2 'issue create, relative file' 'gh issue create -t ok -F rel.md'
t 2 'only the title has the name' 'gh issue create --title "fix acme-secret" --body ok' '' 'title line 1 (list entry line 3)'
t 2 'codename message' 'gh issue create --title "fix acme-secret" --body ok' '' 'codename'

# Every subcommand.
t 2 'issue edit' 'gh issue edit 3 --body acme-secret'
t 2 'issue comment' 'gh issue comment 3 --body acme-secret'
t 2 'issue close comment' 'gh issue close 3 -c acme-secret'
t 2 'pr create' 'gh pr create --title ok --body acme-secret'
t 2 'pr edit' 'gh pr edit 3 --title acme-secret'
t 2 'pr comment' 'gh pr comment 3 -b acme-secret'
t 2 'pr review' 'gh pr review 3 --approve --body acme-secret'
t 2 'pr review, flag cluster' 'gh pr review 3 -cb acme-secret'
t 2 'pr close comment' 'gh pr close 3 --comment=acme-secret'

# Where the command sits and how it is spelled.
t 2 'clean text passes, later call is checked' 'gh issue comment 1 -b ok && gh issue comment 2 -b acme-secret'
t 2 'inside $()' 'U=$(gh issue create -t ok -b acme-secret); echo $U'
t 2 'after env and timeout' 'FOO=1 timeout 30 gh issue create -t ok -bacme-secret'
t 2 'bash -c' "bash -c 'gh issue create -t ok -b acme-secret'"
t 2 'split quotes' "gh issue create -t ok -b acme-'sec'ret"
t 2 'line continuation' $'gh \\\n issue create -t ok \\\n -b acme-secret'
t 2 'variable' 'T="fix acme-secret"; gh issue create --title "$T" --body ok' '' 'title line 1'
t 0 'variable, clean' 'T=fine; gh issue create --title "$T" --body ok'
t 2 'loop variable' 'for x in ok acme-secret; do gh issue comment 1 --body "$x"; done'
t 2 'from a worktree' 'gh issue create -t ok -b acme-secret' "$tmp/wt"
t 2 'cd into the clone' "cd $clone && gh issue create -t ok -b acme-secret" "$tmp/nolist"
t 2 'cd in a subshell does not leak out' "(cd $tmp/nolist; ls); gh issue create -t ok -b acme-secret"
t 2 '-R names the origin' 'gh issue create -R Acme/Widgets -t ok -b acme-secret'
t 2 'gh issue -R x create' 'gh issue -R acme/widgets create -t ok -b acme-secret'
t 2 'URL of another repo as a flag value' 'gh issue edit 3 --parent https://github.com/other/repo/issues/1 -b acme-secret'

# Files written by the same command.
t 2 'heredoc to file, then body-file' $'F=$(mktemp)\ncat > "$F" <<\'EOF\'\nsee acme-secret\nEOF\ngh pr create -t ok --body-file "$F"' '' 'body line 1'
t 0 'heredoc to file, clean' $'F=$(mktemp)\ncat > "$F" <<\'EOF\'\nfine\nEOF\ngh pr create -t ok --body-file "$F"; rm "$F"'
t 0 'heredoc replaces an old file that had the name' $'cat > rel.md <<\'EOF\'\nfine\nEOF\ngh pr create -t ok -F rel.md'
t 2 'heredoc appends to a file that has the name' $'cat >> rel.md <<\'EOF\'\nfine\nEOF\ngh pr create -t ok -F rel.md' '' 'body line 2'
t 2 'file made by another program' "sed s/a/b/ $tmp/ok.md > out.md; gh pr create -t ok -F out.md" '' 'earlier call'
t 2 'file edited in place first' "sed -i '' s/a/b/ $tmp/ok.md; gh pr create -t ok -F $tmp/ok.md" '' 'earlier call'
t 2 'file edited by inline python first' $'python3 - <<\'E\'\nopen("'"$tmp"$'/ok.md","a")\nE\ngh pr create -t ok -F '"$tmp/ok.md" '' 'earlier call'

# Text the hook cannot see.
t 2 'pipe' "cat $tmp/ok.md | gh issue create -t ok -F -" '' "--body-file - <<'EOF'"
t 2 'redirect' "gh issue create -t ok --body-file - < $tmp/ok.md" '' 'pass --body-file <path>'
t 2 '/dev/stdin' "cat $tmp/ok.md | gh issue create -t ok -F /dev/stdin" '' 'earlier call'
t 2 'process substitution' "gh issue create -t ok -F <(cat $tmp/ok.md)" '' 'earlier call'
t 2 'output of a command' 'gh issue create -t ok --body "$(make-notes)"' '' 'earlier call'
t 2 'unset variable' 'gh issue create -t ok --body "$BODY"' '' 'earlier call'
t 2 'missing file' 'gh issue create -t ok -F nope.md' '' 'earlier call'

# Allowed.
t 0 'clean body' 'gh issue create --title ok --body "nothing here"'
t 0 'clean file' "gh issue create --title ok -F $tmp/ok.md"
t 0 'clean heredoc' $'gh issue create -t ok -F - <<\'EOF\'\n`code` and $HOME (fine)\nEOF'
t 0 '$(cat file) of a clean file' "gh issue create -t ok -b \"\$(cat $tmp/ok.md)\""
t 0 'name only in the path of the file' "gh issue create -t ok -F $tmp/acme-secret/ok.md"
t 0 'no text at all' 'gh issue edit 3 --add-label bug'
t 0 'pr view of a listed repo' 'gh pr view 3 -R other/acme-secret --json body'
t 0 'pr view, -t is a template there' 'gh pr view 3 -R acme/widgets --json title -t "acme-secret {{.title}}"'
t 0 'issue list of a listed repo' 'gh issue list -R other/acme-secret --search "acme-secret"'
t 0 'read piped into another tool' 'gh pr view 3 | rg acme-secret'
t 0 'another repo by -R' 'gh issue create -R other/repo -t ok -b acme-secret'
t 0 'another repo by GH_REPO' 'GH_REPO=other/repo gh issue create -t ok -b acme-secret'
t 0 'another repo by URL' 'gh issue comment https://github.com/other/repo/issues/3 -b acme-secret'
t 0 'another repo by -R, piped' 'cat x | gh issue create -R other/repo -t ok -F -'
t 0 'clone without a list' 'gh issue create -t ok -b acme-secret' "$tmp/nolist"
t 0 'command quoted in a search' "rg 'gh issue create --body acme-secret' docs"
t 0 'command quoted in a heredoc' $'cat > x.md <<\'EOF\'\ngh issue create --body acme-secret\nEOF'
t 0 'not a gh command' 'echo acme-secret'

mv "$tmp/names.txt" "$tmp/gone.txt"
t 0 'list file missing' 'gh issue create -t ok -b acme-secret'
printf '\377\376\n' > "$tmp/names.txt"
t 2 'list file not UTF-8' 'gh issue create -t ok -b fine' '' 'not UTF-8'
mv "$tmp/gone.txt" "$tmp/names.txt"

printf 'gh issue create, not JSON' | bash "$HOOK" >/dev/null 2>&1
rc=$?
if [ $rc = 1 ]; then echo "PASS unparsable stdin is a non-blocking error"; else echo "FAIL unparsable stdin (exit $rc)"; fails=$((fails + 1)); fi
jq -n --arg d "$clone" '{tool_name:"Write",cwd:$d,tool_input:{content:"gh issue create -b acme-secret"}}' | bash "$HOOK" >/dev/null 2>&1
rc=$?
if [ $rc = 0 ]; then echo "PASS other tools pass"; else echo "FAIL other tools (exit $rc)"; fails=$((fails + 1)); fi

echo "failures=$fails"
[ "$fails" = 0 ]
