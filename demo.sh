#!/bin/sh
# Build a throwaway repository, lose a commit the way people lose them, and
# run git-lost on it. Nothing outside a temp directory is touched.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cd "$work"

git init -q -b main
git config user.name Demo
git config user.email demo@example.com

printf 'one\n' > notes.txt
git add notes.txt
git commit -qm "Start the notes file"

printf 'two, the paragraph I spent an hour on\n' >> notes.txt
git add notes.txt
git commit -qm "Add the paragraph I spent an hour on"

echo "Two commits in. Now reset one too far, which throws the newest one away:"
echo
git reset --hard -q HEAD~1
git log --oneline
echo
echo "Running git-lost:"
echo
python3 "$here/git_lost.py" || true
echo
echo "Exit code 1 means there is something to recover. git-lost changed nothing;"
echo "the branch it suggests is the one command that brings the commit back."
