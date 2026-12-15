#!/bin/sh
# Build throwaway repositories, lose work the ways people lose it, and run
# git-lost on them. Nothing outside a temp directory is touched.
set -eu

here=$(cd "$(dirname "$0")" && pwd)
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

new_repo() {
    mkdir -p "$work/$1"
    cd "$work/$1"
    git init -q -b main
    git config user.name Demo
    git config user.email demo@example.com
}

# --- one reset, five commits -------------------------------------------------
new_repo reset

printf 'notes\n' > notes.txt
git add notes.txt
git commit -qm "Start the notes file"

printf 'the paragraph I spent an hour on\n' >> notes.txt
git add notes.txt
git commit -qm "Add the paragraph I spent an hour on"

printf 'section\n' >> notes.txt
git add notes.txt
git commit -qm "Rename the section heading"

printf 'typo\n' >> notes.txt
git add notes.txt
git commit -qm "Fix the typo in the intro"

printf 'example\n' >> notes.txt
git add notes.txt
git commit -qm "Add the example the reviewer asked for"

printf 'more\n' >> notes.txt
git add notes.txt
git commit -qm "Tidy the closing paragraph"

echo "Six commits in. Now a reset that goes five too far:"
echo
echo "    git reset --hard HEAD~5"
echo
git reset --hard -q HEAD~5
echo "What is left:"
git log --oneline
echo
echo "Running git-lost:"
echo
python3 "$here/git_lost.py" || true
echo
echo "One line for the operation, not five, because it was one thing you did."
echo "The line underneath it is the reflog entry the answer came from, so you"
echo "can check it rather than take the tool's word for it."
echo "One branch for the five commits, not five, because a branch at the top of"
echo "a chain makes everything behind it reachable, in the order it was written."

# --- one amend, the commit underneath it -------------------------------------
new_repo amend

printf 'draft\n' > report.txt
git add report.txt
git commit -qm "Draft the report"

printf 'more\n' >> report.txt
git add report.txt
git commit -qm "Draft the conclusion"

echo
echo "=============================================================="
echo
echo "A second way to lose a commit, in a second throwaway repository:"
echo
echo "    git commit --amend -m 'Draft the conclusion, revised'"
echo
git commit -q --amend -m "Draft the conclusion, revised"
echo "Running git-lost:"
echo
python3 "$here/git_lost.py" || true
echo
echo "Exit code 1 means there is something to recover. git-lost changed nothing;"
echo "the branch it suggests is the one command that brings the commit back."
