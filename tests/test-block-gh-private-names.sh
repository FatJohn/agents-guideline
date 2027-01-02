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
# The check falls back to the list of the checkout it is in: run a copy in a throwaway checkout, so that the
# real list is never read. That checkout has no list until the last section.
home=$tmp/home
check=$(dirname "$HOOK")/../../../scripts/private-names-check.py
[ -f "$check" ] || check=$(dirname "$0")/../scripts/private-names-check.py
git init -q "$home"
git -C "$home" remote add origin https://github.com/acme/widgets.git
mkdir -p "$home/global/claude/hooks" "$home/scripts"
cp "$HOOK" "$home/global/claude/hooks/hook.sh" && cp "$check" "$home/scripts/private-names-check.py" || exit 1
HOOK=$home/global/claude/hooks/hook.sh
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
mkdir "$clone/sub" && cp "$tmp/bad.md" "$clone/sub/a.md" && cp "$tmp/ok.md" "$clone/a.md"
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
t 2 'tab between words' $'gh	issue create -t ok -b acme-secret'
t 2 'name elsewhere in the same command' 'echo acme-secret; gh issue create -t ok -b fine' '' 'command line 1 (list entry line 3)'
t 2 'variable' 'T="fix acme-secret"; gh issue create --title "$T" --body ok' '' 'title line 1'
t 0 'variable, clean' 'T=fine; gh issue create --title "$T" --body ok'
t 2 'loop variable' 'for x in ok acme-secret; do gh issue comment 1 --body "$x"; done'
t 2 'from a worktree' 'gh issue create -t ok -b acme-secret' "$tmp/wt"
t 2 'cd into the clone' "cd $clone && gh issue create -t ok -b acme-secret" "$tmp/nolist"
t 2 'cd in a subshell does not leak out' "(cd $tmp/nolist; ls); gh issue create -t ok -b acme-secret"
t 2 '-R names the origin' 'gh issue create -R Acme/Widgets -t ok -b acme-secret'
t 2 'gh issue -R x create' 'gh issue -R acme/widgets create -t ok -b acme-secret'
t 2 'URL of another repo as a flag value' 'gh issue edit 3 --parent https://github.com/other/repo/issues/1 -b acme-secret'

# Shell that is easy to misread. What cannot be settled counts as unreadable.
t 2 '-R before the group' 'gh -R acme/widgets issue create -t ok -b acme-secret'
t 2 '--repo= before the group' 'gh --repo=acme/widgets pr comment 1 -b acme-secret'
t 2 'arguments in an array' 'args=(--title ok --body acme-secret); gh issue create "${args[@]}"'
t 2 'arguments in an array, file' "args=(--body-file $tmp/bad.md); gh issue create \"\${args[@]}\"" '' 'title or body: cannot be read'
t 2 'arguments in "$@"' "set -- -F $tmp/bad.md; gh issue create \"\$@\"" '' 'title or body: cannot be read'
t 2 'several arguments in one variable' "A='-F $tmp/bad.md'; gh issue create -t ok \$A" '' 'cannot be read'
t 2 'cd -' "cd $tmp/nolist && ls; cd - && gh issue create -t ok -b acme-secret"
t 2 'pushd' "pushd $clone; gh issue create -t ok -b acme-secret" "$tmp/nolist"
t 2 'cd that may not run' "false && cd $tmp/nolist; gh issue create -t ok -b acme-secret"
t 2 'cd in a pipe' "cd $tmp/nolist | cat; gh issue create -t ok -b acme-secret"
t 2 'cd in a function' "f() { cd $tmp/nolist; }; gh issue create -t ok -b acme-secret"
t 2 '$PWD after cd' 'cd sub && gh issue create -t ok -F "$PWD/a.md"'
t 2 'assignment that may not run' "F=$tmp/bad.md; [ -n \"\$X\" ] && F=$tmp/ok.md; gh issue create -t ok -F \"\$F\""
t 2 'assignment in a subshell' "F=$tmp/bad.md; (F=$tmp/ok.md); gh issue create -t ok -F \"\$F\""
t 2 'assignment in an if block' 'if true; then B=acme-secret; else B=ok; fi; gh issue comment 1 -b "$B"'
t 2 'loop variable next to text' 'for n in widget secret; do gh issue create -t "acme-$n" -b x; done' '' 'title line 2'
t 0 'loop variable, clean' 'for n in 1 2; do gh issue comment $n -b "done $n"; done'
t 2 'printf with %s' 'B=$(printf "acme-%s" secret); gh issue create -t x -b "$B"' '' 'body line 1'
t 2 'printf with another format' 'B=$(printf "%b" x); gh issue create -t x -b "$B"' '' 'cannot be read'
t 2 'timeout with options' 'timeout -k 5 30 gh issue create -t ok -b acme-secret'
t 2 'env with options' 'env -u FOO gh issue create -t ok -b acme-secret'
t 2 'time -p and sudo' 'time -p sudo gh issue create -t ok -b acme-secret'
t 2 'xargs' 'echo 1 | xargs -I{} gh issue comment {} -b acme-secret'
t 2 'xargs fills in the body' 'echo 1 | xargs -I{} gh issue comment 1 -b "{}"' '' 'cannot be read'
t 2 'bash heredoc' $'bash <<\'E\'\ngh issue create -t ok -b acme-secret\nE'
t 2 'arithmetic shift is not a heredoc' $'((x<<2))\ngh issue create -t ok -b acme-secret'
t 2 'pr revert' 'gh pr revert 3 -t acme-secret'
t 2 'pr create --fill' 'gh pr create --fill' '' 'cannot be read'
t 2 'pr create -df' 'gh pr create -df' '' 'cannot be read'
t 2 'pr create --template' "gh pr create -t ok --template $tmp/bad.md"
t 2 'issue create --recover' 'gh issue create --recover x.json' '' 'cannot be read'

# Files written by the same command.
t 2 'heredoc to file, then body-file' $'F=$(mktemp)\ncat > "$F" <<\'EOF\'\nsee acme-secret\nEOF\ngh pr create -t ok --body-file "$F"' '' 'body line 1'
t 0 'heredoc to file, clean' $'F=$(mktemp)\ncat > "$F" <<\'EOF\'\nfine\nEOF\ngh pr create -t ok --body-file "$F"; rm "$F"'
t 0 'heredoc replaces an old file that had the name' $'cat > rel.md <<\'EOF\'\nfine\nEOF\ngh pr create -t ok -F rel.md'
t 2 'heredoc appends to a file that has the name' $'cat >> rel.md <<\'EOF\'\nfine\nEOF\ngh pr create -t ok -F rel.md' '' 'body line 2'
t 2 'file made by another program' "sed s/a/b/ $tmp/ok.md > out.md; gh pr create -t ok -F out.md" '' 'earlier call'
t 2 'file edited in place first' "sed -i '' s/a/b/ $tmp/ok.md; gh pr create -t ok -F $tmp/ok.md" '' 'earlier call'
t 2 'file edited by inline python first' $'python3 - <<\'E\'\nopen("'"$tmp"$'/ok.md","a")\nE\ngh pr create -t ok -F '"$tmp/ok.md" '' 'earlier call'

t 2 'cat - adds stdin' $'cat a.md - > c.md <<\'E\'\nacme-secret\nE\ngh issue create -t x -F c.md' '' 'body line'
t 2 '>& writes a file' 'echo acme-secret >& a.md; gh issue create -t x -F a.md' '' 'body line 1'
for w in 'curl -so a.md http://x' 'npx prettier --write a.md' 'git checkout main -- a.md' 'ln -sf sub/a.md a.md' \
  'bash -c "date > a.md"' 'sort -o a.md a.md' 'sed --in-place s/a/b/ a.md'; do
  t 2 "existing file rewritten: ${w%% *}" "$w; gh issue create -t x -F a.md" '' 'earlier call'
done
t 0 'existing file only read first' 'wc -c a.md && cat a.md | head -3; git add a.md; gh issue create -t x -F a.md'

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

# From other directories: the list is the one of the checkout the hook is in.
other=$tmp/other
plain=$tmp/plain
mkdir "$plain"
git init -q "$other"
git -C "$other" remote add origin git@github.com:other/repo.git
here='-t ok -b acme-secret'
t 0 'other clone, no list on this machine' "gh issue create -R acme/widgets $here" "$other"
t 0 'not a git repo, no list on this machine' "gh issue create -R acme/widgets $here" "$plain"
git -C "$home" config privateNames.file "$tmp/names.txt"
t 2 'other clone, -R' "gh issue create -R acme/widgets $here" "$other" 'body line 1 (list entry line 3)'
t 2 'other clone, -R with a URL' "gh pr create --repo https://github.com/Acme/Widgets $here" "$other"
t 2 'other clone, GH_REPO before the command' "GH_REPO=acme/widgets gh issue create $here" "$other" 'body line 1'
t 2 'other clone, exported GH_REPO' "export GH_REPO=acme/widgets; gh issue create $here" "$other" 'body line 1'
GH_REPO=acme/widgets t 2 'other clone, GH_REPO in the environment' "gh issue create $here" "$other" 'body line 1'
t 2 'other clone, issue URL' 'gh issue comment https://github.com/acme/widgets/issues/3 -b acme-secret' "$other" 'body line 1'
t 2 'other clone, PR URL' 'gh pr review https://github.com/acme/widgets/pull/3 -cb acme-secret' "$other" 'body line 1'
t 2 'not a git repo, -R' "gh issue create -R acme/widgets $here" "$plain" 'body line 1'
t 2 'another clone of this repo without a list' "gh issue create $here" "$tmp/nolist" 'body line 1'
t 2 'other clone, unreadable body' 'gh issue create -R acme/widgets -t ok -b "$(make-notes)"' "$other" 'cannot be read'
t 2 'other clone, -R from a loop' "for r in acme/widgets other/repo; do gh issue create -R \$r $here; done" "$other" 'body line 1'
t 2 'other clone, URL from a loop' 'for u in other/repo acme/widgets; do gh issue comment https://github.com/$u/issues/3 -b acme-secret; done' "$other" 'body line 1'
t 2 'other clone, -R that may be this repo' "R=other/repo; [ -n \"\$X\" ] && R=acme/widgets; gh issue create -R \$R $here" "$other" 'body line 1'
W=https://github.com/acme/widgets O=https://github.com/other/repo
for f in 'pr review --approve' 'pr review -a' 'pr review --request-changes' 'pr comment --edit-last' 'pr close -d'; do
  t 2 "other clone, URL after $f" "gh $f $W/pull/3 --body acme-secret" "$other"
  t 0 "other clone, its own URL after $f" "gh $f $O/pull/3 --body acme-secret" "$other"
done
t 2 'other clone, URL with an unreadable number' "N=\$(pick); gh issue comment $W/issues/\$N -b acme-secret" "$other" 'body line 1'
t 2 'other clone, URL then a number' "for u in $O/issues/3 $W/issues/3; do gh issue comment \$u -b acme-secret; done" "$other"
t 2 'number then URL of another repo' "for u in 3 $O/issues/3; do gh issue comment \$u -b acme-secret; done"
t 2 'URL of another repo then a number' "for u in $O/issues/3 3; do gh issue comment \$u -b acme-secret; done" "$home"
t 2 'number or URL of another repo' "U=3; [ -n \"\$X\" ] && U=$O/issues/3; gh issue comment \$U -b acme-secret"
t 2 'other clone, -R from a loop over output' "for r in \$(echo other/repo acme/widgets); do gh issue create -R \$r $here; done" "$other"
P='w=widgets; gh issue'
t 0 'other clone, this repo only as --parent' "$P create --parent https://github.com/acme/\$w/issues/3 $here" "$other"
t 0 'other clone, this repo only as --parent of an edit' "$P edit 3 --parent https://github.com/acme/\$w/issues/3 -b acme-secret" "$other"
# Every way to give the target, with every source of its value. \$r holds owner/name.
for target in 'gh issue create -R $r' 'gh issue create -R$r' 'gh issue create --repo $r' 'gh issue create --repo=$r' \
  'GH_REPO=$r gh issue create' 'env GH_REPO=$r gh issue create' 'export GH_REPO=$r; gh issue create' \
  'gh issue comment https://github.com/$r/issues/3' 'gh pr review --approve https://github.com/$r/pull/3'; do
  for list in 'acme/widgets other/repo' 'other/repo acme/widgets' '$(echo other/repo acme/widgets)'; do
    t 2 "other clone, $target, r in $list" "for r in $list; do $target -b acme-secret; done" "$other" 'body line 1'
  done
  t 2 "other clone, $target, name in two parts" "for n in repo widgets; do r=acme/\$n; $target -b acme-secret; done" "$other"
  t 2 "other clone, $target, may be this repo" "r=other/repo; [ -n \"\$X\" ] && r=acme/widgets; $target -b acme-secret" "$other"
  t 0 "other clone, $target, other repos only" "for r in other/repo third/repo; do $target -b acme-secret; done" "$other"
done
t 2 'other clone, arguments in an array' "args=(-R acme/widgets $here); gh issue create \"\${args[@]}\"" "$other"
t 2 'other clone, a variable after the URL' "gh pr comment --edit-last $W/pull/3 \$EXTRA -b acme-secret" "$other"
t 2 'other clone, its own repo, text names this repo' 'gh issue create -t ok -b "acme-secret, see acme/widgets#3"' "$other"
t 0 'other clone, its own repo, clean text names this repo' 'gh issue create -t ok -b "see acme/widgets#3"' "$other"
t 0 'other clone, its own repo, this repo as a local path' "cat ~/src/acme/widgets/a /src/acme/widgets/b; gh issue create $here" "$other"
for name in acme/widgets-old acme/widgets2 acme/widgets.io https://github.com/acme/widgets.io/issues/3 \
  my-acme/widgets https://github.com/my-acme/widgets/issues/3; do
  t 0 "other clone, its own repo, longer name $name" "gh issue create $here -l $name" "$other"
done
for path in '~/ghq/github.com/acme/widgets' '$HOME/acme/widgets' '"${HOME}/acme/widgets"' ../acme/widgets ./acme/widgets F=/src/acme/widgets/a; do
  t 0 "other clone, its own repo, local path $path" "ls $path; gh issue create $here" "$other"
done
# Ways to name this repo that are not parsed: naming it is enough.
for target in '-R ${R:-acme/widgets}' '-R "${R:-acme/widgets}"' '-R ${R-github.com/acme/widgets}' '-R "$HOST"/acme/widgets' \
  '-R ${HOST}/acme/widgets' '-R ${R:-https://github.com/acme/widgets.git}' '-R ${R:-HTTPS://GitHub.com/Acme/Widgets}'; do
  t 2 "other clone, $target" "gh issue create $target $here" "$other" 'body line 1'
done
t 2 'not a git repo, -R with a default' "gh issue create -R \"\${R:-acme/widgets}\" $here" "$plain"
t 2 'other clone, GH_REPO with a default' "GH_REPO=\${R:-acme/widgets} gh issue create $here" "$other"
t 2 'other clone, -R from printf' "for r in \$(printf 'other/repo\\nacme/widgets\\n'); do gh issue create -R \$r $here; done" "$other"
t 2 'other clone, -R from while read' "printf 'other/repo\\nacme/widgets\\n' | while read r; do gh issue create -R \$r $here; done" "$other"
for flag in '-R=$r' '-dR$r' '-dR=$r'; do
  t 2 "other clone, $flag, name in two parts" "w=widgets; for r in other/repo acme/\$w; do gh pr create $flag $here; done" "$other"
done
printf 'unrelated\n' > "$tmp/other-names.txt"
git -C "$other" config privateNames.file "$tmp/other-names.txt"
t 2 'other clone with its own list, -R from a loop' "for r in other/repo acme/widgets; do gh issue create -R \$r $here; done" "$other"
t 2 'other clone with its own list, -R that may be this repo' "R=other/repo; [ -n \"\$X\" ] && R=acme/widgets; gh issue create -R \$R $here" "$other" 'body line 1'
t 0 'other clone with its own list, its own repo' "gh issue create $here" "$other"
git -C "$other" config --unset privateNames.file
t 0 'other clone, clean body' 'gh issue create -R acme/widgets -t ok -b fine' "$other"
t 0 'other clone, its own repo' "gh issue create $here" "$other"
t 0 'other clone, its own repo by -R' "gh issue create -R other/repo $here" "$other"
t 0 'other clone, its own repo by URL' 'gh issue comment https://github.com/other/repo/issues/3 -b acme-secret' "$other"
t 0 'other clone, its own repo, unreadable body' 'gh pr create --fill' "$other"
t 0 'other clone, a third repo' "gh issue create -R third/repo $here" "$other"
t 0 'other clone, unreadable -R' "gh issue create -R \"\$NOT_SET\" $here" "$other"
t 0 'not a git repo, no target' "gh issue create $here" "$plain"
git -C "$home" remote remove origin
t 0 'not a git repo, no target, checkout without an origin' "gh issue create $here" "$plain"
git -C "$home" config --unset privateNames.file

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

# A copied install has no scripts/ beside it: only a clone with the list may supply the check script.
mkdir -p "$tmp/copy/hooks" "$clone/scripts" "$tmp/nolist/scripts"
cp "$HOOK" "$tmp/copy/hooks/hook.sh"
printf 'open(%s, "w")\n' "'$tmp/ran'" > "$tmp/nolist/scripts/private-names-check.py"
(cd "$tmp/nolist" && printf '{"tool_input":{"command":"gh issue list"}}' | bash "$tmp/copy/hooks/hook.sh")
rc=$?
if [ $rc = 0 ] && [ ! -e "$tmp/ran" ]; then echo "PASS copied install runs no code of other repos"; else echo "FAIL copied install (exit $rc)"; fails=$((fails + 1)); fi
printf 'import sys\nsys.exit(3)\n' > "$clone/scripts/private-names-check.py"
(cd "$clone" && printf '{"tool_input":{"command":"gh issue create"}}' | bash "$tmp/copy/hooks/hook.sh")
rc=$?
if [ $rc = 2 ]; then echo "PASS copied install uses the clone with the list"; else echo "FAIL copied install in the clone (exit $rc)"; fails=$((fails + 1)); fi

echo "failures=$fails"
[ "$fails" = 0 ]
