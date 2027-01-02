#!/bin/bash
# PreToolUse hook (matcher Bash): `gh issue|pr create|edit|comment|review|close|reopen|revert` must not send
# a private project name to this public repo. GitHub keeps the edit history, so it is caught before sending.
#
# The list, the matching and the decision live in scripts/private-names-check.py (mode `gh`), shared
# with the commit gate. Writes to this repo are checked from any directory, with the list in this
# checkout's `git config privateNames.file`; without a list nothing is checked. Not seen: `gh api`,
# gh calls inside scripts, and, outside this repo, a target whose owner/repo only exists once the command runs.
# A command that names this repo's owner/repo anywhere but in a path from /, ~, . or $HOME counts as a possible write to it.
#
# Exit 2 blocks. Fail-open: no python, no check script or unparsable stdin -> exit 1 (non-blocking error).
# Offline tests: tests/test-block-gh-private-names.sh. Install: docs/install.md.

input=$(cat)
# "gh", then a blank or a JSON escape (newline, line continuation), then issue or pr anywhere.
re='gh([[:space:]]|\\.).*(issue|pr)'
[[ $input =~ $re ]] || exit 0

# This file's own checkout (symlink install). A copied install has no scripts/ next to it: use the
# current clone's, but only where the user set the list, so that a stranger's repo never gets to run code.
# A copied install therefore checks nothing in other directories.
check="$(cd "$(dirname "$0")" && pwd -P)/../../../scripts/private-names-check.py"
if [ ! -f "$check" ]; then
  git config --local privateNames.file >/dev/null 2>&1 || exit 0
  check="$(git rev-parse --show-toplevel)/scripts/private-names-check.py"
fi

for py in python3 python; do
  if "$py" -c '' >/dev/null 2>&1; then
    printf '%s' "$input" | "$py" "$check" gh
    case $? in
      0) exit 0 ;;
      3) exit 2 ;;
    esac
    echo "block-gh-private-names: the check failed, guard did not run" >&2
    exit 1
  fi
done
echo "block-gh-private-names: no working python3 or python, guard is INACTIVE" >&2
exit 1
