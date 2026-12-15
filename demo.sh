#!/bin/sh
# Build throwaway repositories, lose work the ways people lose it, and run
# git-lost on them. Nothing outside a temp directory is touched.
#
# One scenario per cause the tool names, plus a dropped stash and a commit it
# must stay silent about. Every one of them is a real operation in a real
# repository followed by a real run, so what you see is the tool working
# rather than a transcription of it.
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

next() {
    echo
    echo "=============================================================="
    echo
    echo "$1"
    echo
}

run_tool() {
    echo "Running git-lost:"
    echo
    python3 "$here/git_lost.py" || true
    echo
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
run_tool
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

next "A second way: an amend, which replaces the commit underneath the newest one."
echo "    git commit --amend -m 'Draft the conclusion, revised'"
echo
git commit -q --amend -m "Draft the conclusion, revised"
run_tool

# --- a rebase that leaves a commit out ---------------------------------------
new_repo rebase

printf 'first\n' > outline.txt
git add outline.txt
git commit -qm "Write the outline"

printf 'middle\n' > middle.txt
git add middle.txt
git commit -qm "Write the paragraph in the middle"

printf 'last\n' > last.txt
git add last.txt
git commit -qm "Write the last paragraph"

next "A third way: a rebase told to move the newest commit onto the one before
the middle, which leaves the middle commit out of the new history. Three
separate files, so the replay does not conflict and the drop is the only thing
that happens."
echo "    git rebase --onto HEAD~2 HEAD~1"
echo
git rebase -q --onto HEAD~2 HEAD~1
echo "What is left:"
git log --oneline
echo
run_tool
echo "The commit in the middle has no reflog entry of its own, because the branch"
echo "moved once at the end. Being in the history the rebase replaced is a fact,"
echo "and it is all the reflog can say, so that is all the tool says."

# --- a branch force-moved off the commit -------------------------------------
new_repo force

printf 'base\n' > app.txt
git add app.txt
git commit -qm "Start the app"

git checkout -q -b work
printf 'the commit I want back\n' >> app.txt
git add app.txt
git commit -qm "Add the feature I spent the morning on"

git checkout -q main
next "A fourth way: a branch force-moved back to where it started, with a commit
on it that nothing else points at."
echo "    git branch -f work main"
echo
git branch -f work main
run_tool
echo "The branch command would fail here, because work still exists. The advice"
echo "uses git branch -f instead, and the test suite runs that line before this"
echo "script prints it."

# --- a history rewrite -------------------------------------------------------
new_repo rewrite

printf 'one\n' > doc.txt
git add doc.txt
git commit -qm "first"

printf 'two\n' >> doc.txt
git add doc.txt
git commit -qm "second"

next "A fifth way: a history rewrite, the kind filter-branch does when it rewrites
every commit on the branch."
echo "    git filter-branch -f --msg-filter 'sed s/second/second-revised/'"
echo
FILTER_BRANCH_SQUELCH_WARNING=1 git filter-branch -f --msg-filter 'sed s/second/second-revised/' >/dev/null
echo "filter-branch parks the old history under refs/original, so the commit is"
echo "still reachable until that ref goes. Deleting it is what a prune does:"
echo "    git update-ref -d refs/original/refs/heads/main"
echo
git update-ref -d refs/original/refs/heads/main
run_tool

# --- a commit made on a detached HEAD ----------------------------------------
new_repo detached

printf 'base\n' > site.txt
git add site.txt
git commit -qm "Start the page"

git checkout -q --detach
next "A sixth way: work done on a detached HEAD, which no branch ever held, and
then a checkout back to main."
echo "    git checkout --detach"
echo "    git commit -m 'Rewrite the opening paragraph'"
echo "    git checkout main"
echo
printf 'rewritten\n' >> site.txt
git add site.txt
git commit -qm "Rewrite the opening paragraph"
git checkout -q main
run_tool

# --- a dropped stash ---------------------------------------------------------
new_repo stash

printf 'base\n' > draft.txt
git add draft.txt
git commit -qm "Start the draft"

next "And one that is not a commit on a branch at all: a stash you dropped."
echo "    git stash push -m 'the paragraph I was not sure about'"
echo "    git stash drop"
echo
printf 'the paragraph I was not sure about\n' >> draft.txt
git stash push -q -m "the paragraph I was not sure about"
git stash drop -q
run_tool
echo "A stash is a commit like any other, so a dropped one comes back with"
echo "git stash apply rather than a branch."

# --- a commit with no reflog entry at all ------------------------------------
new_repo silent

printf 'base\n' > silent.txt
git add silent.txt
git commit -qm "Start the file"

next "And one the tool stays silent about: a commit made with no branch at all, so
no reflog anywhere records it."
echo "    tree=\$(git rev-parse HEAD^{tree})"
echo "    sha=\$(git commit-tree \$tree -m 'Made without a branch')"
echo "    git update-ref refs/heads/temp \$sha && git update-ref -d refs/heads/temp"
echo
tree=$(git rev-parse 'HEAD^{tree}')
sha=$(git commit-tree "$tree" -m "Made without a branch")
git update-ref refs/heads/temp "$sha"
git update-ref -d refs/heads/temp
run_tool
echo "It gets a sha, a look command and a branch command, and no cause at all."
echo "A tool that guessed here would be wrong sometimes, and a wrong cause is"
echo "worse than none: it sends you looking in the wrong place."
echo
echo "That is every cause the tool names, plus the dropped stash and the case it"
echo "says nothing about. Exit code 1 means there is something to recover;"
echo "git-lost changed nothing in any of these repositories."
