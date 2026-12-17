# git-lost

![tests](https://github.com/coldstartkits/git-lost/actions/workflows/tests.yml/badge.svg)

Did that reset, rebase or deleted branch just eat a commit? Find it, see what dropped it, and get the exact command that brings it back. Read-only, one file, nothing to install.

For anyone who has typed `git reset --hard` and then realised they meant `--soft`, deleted the branch with the good work on it, or dropped a stash a minute too early. You want the commit back, not a lecture about reflog syntax. You also want to know what you did, and the reflog already knows: the tool names the operation when the file proves it and says nothing when it does not.

```
python3 git_lost.py
```

```
git-lost: /home/you/project (main)

1 commit no branch, tag or remote can reach, newest first:

  43d6fcd6  2026-12-12 22:22  Add the paragraph I spent an hour on
      still in your reflog: main@{1} (commit: Add the paragraph I spent an hour on)
      lost by: a reset moved main off it
               main@{0}: reset: moving to HEAD~1
      look:  git show 43d6fcd6
      keep:  git branch recover/43d6fcd6 43d6fcd64be37131b951063a26b883e77a19f3d6
             put it back where it was: git reset --hard 43d6fcd6   (this also drops every commit you made after it)
```

Nothing is restored for you. It prints `git show`, the operation that dropped the commit where the reflog proves one, and the branch command that brings it back. When a whole chain went at once, one branch at the top of it restores all of it in order, so a reset that dropped five commits prints one command rather than five, and you run the one you want.

Exit codes: `0` nothing lost, `1` something lost and recoverable, `2` not a repository or a bad argument. Options: `--json` for machines, `--since 2h` to look only at recent damage (the branch command still restores the whole chain, and says how many of them are older than the window), `--limit N`, and a path if you are not standing in the repository. A bare repository works the same way: the header names the repository itself, because there is no work tree to name.

Run `./demo.sh` to watch it happen. The script builds eight throwaway repositories in a temp directory, one for each way the tool names a cause: a reset five commits too far, an amend, a rebase, a force-moved branch, a history rewrite, and a commit made on a detached HEAD. Then a dropped stash, and a commit made with no branch at all, where the tool has nothing to say. It runs the tool on each, so what you see is a real run rather than a transcription, and the five-commit reset comes first because that is the case people actually hit: a reset that goes further back than you meant. The test suite runs the whole script, because it broke three times while it grew and none of the three would have been caught by reading it.

## Why the commit is usually still there

git almost never deletes anything the moment you ask it to. `reset --hard`, `branch -D`, a rebase that went sideways and `stash drop` all move a ref. The commit object stays where it was, and two things still point at it:

- **the reflog**, a private note in `.git` of where each branch has been, kept for 90 days by default;
- **the object itself**, until `git gc` prunes what nothing reaches (by default, unreachable objects older than two weeks).

So the useful answer is "yes, it is there, here is the sha, and here is the one command". The tool says which of those two is holding your commit, because that decides how much time you have: a reflog entry survives for months, a bare object can go at the next prune.

## What it finds

- **Commits no branch, tag, remote or note can reach**, newest first, with the reflog entry that still holds it and the command to put it on a branch again. A reset that dropped fifty commits says "50 commits" and shows the newest twenty, rather than printing twenty and letting you assume that was all of them. The commits that went in one chain come back from a single branch at the top of it, in the order they were written, so those fifty share one command instead of asking you to run fifty. A merge gets `git show --stat` rather than `git show`, because git prints no diff for a merge: the plain command shows the message and none of the work the merge brought in.
- **Stashes you dropped.** A stash is a commit like any other, so a dropped one is recoverable; it prints `git stash apply <sha>` rather than a branch command, and its `look:` line is `git stash show --patch <sha>`, because a stash is a merge of the tree and the index and plain `git show` prints a combined diff rather than the change you want to read.
- **Content you staged and then threw away.** If you `git add`ed a file and then `reset --hard`, no commit holds it, but the content is still an object. It prints `git cat-file -p <sha>` for the first few, which is the difference between "my draft is gone" and "here is my draft".

It also skips the two helper commits git builds for every stash, because `git stash apply` on the stash itself restores both trees and listing the helpers only adds noise.

## What you did to lose it

A reflog records the value a branch had after each operation, so the operation that abandoned a commit is the entry directly above the one that still names it. That is a fact in the file, not a guess, and the line it came from is printed underneath it, as the example on the first screen shows, so you can check it against your own reflog instead of taking the tool's word for it.

An amend is the same shape with different advice, because what you want is different: not the branch back where it was, but the change the amend swallowed.

```
  99ef0d45  2026-12-12 22:09  Draft the conclusion
      still in your reflog: main@{1} (commit: Draft the conclusion)
      lost by: main was amended on top of it
               main@{0}: commit (amend): Draft the conclusion, revised
      look:  git show 99ef0d45
      keep:  git branch recover/99ef0d45 99ef0d454990e0e561f71c1e6474fa975dd94f39
             see what changed in the amend: git diff 99ef0d45 main
```

It names six things, and only when the reflog says so: a reset, an amend, a rebase, a branch force-moved off the commit, a history rewrite (`filter-branch`, `filter-repo`), and a checkout that left a detached HEAD behind. Everything else gets no cause at all, because a tool that names the wrong cause is worse than one that names none. A commit dropped in the middle of a rebase has no reflog entry of its own, since the branch only moved once at the end; for those it says the one true thing, that the commit was in the history a rebase replaced, and stops there.

One reset that drops five commits is one thing you did, not five, so the cause and the line behind it are printed once above the list, and the branch is printed once, for the newest of them, because that branch brings back all five. Commits made in the same second carry the same timestamp, and when that happens the order comes from how deep each commit sits rather than from whichever way the sort happened to fall.

The advice follows the same rule. The branch command is printed once per chain, because putting the top commit on a branch is always right and always safe, and it carries the commits behind it with it; a commit underneath another one says `nothing to run` and names the branch that brings it back. The second line is printed only where it is certain, and it names the branch it means rather than assuming you are still standing on it: `git diff` against the branch the amend happened on; `git reset --hard` for a reset, with the warning that it drops what came after, or `git branch -f` on that branch when you are no longer on it, because a reset there would move the branch you are on instead, which is the loss this tool exists to undo, and a warning that it takes the uncommitted changes in your tree with it when you have some, because that is the one loss nothing can bring back; `git branch -f` for a branch that was force-moved, with the warning that it moves the branch and drops what it points at now; a note that a commit made on a detached HEAD was never on a branch, so the recover branch is the only thing that will keep it; nothing but a warning for a rebase, because the commit may already have been replayed as a new one; and no command at all for a history rewrite, because there is nothing to run that would be right.

Every one of those commands is run by the test suite in a real repository before it is printed here, including the ones that would fail if they were written the obvious way: `git branch work <sha>` does not work when `work` still exists, which is why the force-move line uses `-f`.

## What it does not do

- **It changes nothing.** No refs move, the index is untouched, no file is restored. Every action it suggests is a command you run yourself, after reading the sha.
- **It cannot recover changes that were never staged or committed.** Those never became objects, so there is nothing to find, on this machine or any other. If you edited a file and then `reset --hard` without staging it, that edit is gone.
- **It reads your local repository only.** A commit lost by a force-push exists on the server until GitHub or whoever runs it prunes it, and this tool cannot see it. Nor can it see a reflog on another machine: if the commit was only ever in someone else's clone, this is the wrong tool.
- **It cannot find a commit git has already pruned.** If it says nothing is there, the honest reading is that nothing on this disk still points at it.
- **The cause comes from the reflog, so when there is no reflog entry there is no cause.** A commit git has already pruned, or one whose reflog entries have expired (90 days by default), gets a sha and a restore command and no explanation. It says nothing rather than guessing.
- **It reports the operation that moved a ref off the commit, not everything that happened afterwards.** If two branches both pointed at the commit, it uses the most recent entry. If the commit was dropped by something that never moved a ref, such as a prune or an edit in another clone, there is no cause to report.
- **It does not tell you whether a rebase already replayed the commit as a new one.** The advice tells you to check; the check is `git show` against your history, and this tool does not do it for you.
- **The scan reads the whole object database.** On a 2,000-commit repository with 20 lost commits it finishes well under two seconds, and the test suite builds a repository that size and checks it; a repository with millions of objects will take longer, and `--since` and `--limit` trim what is printed, not the scan.
- **It is not a backup.** It finds what git has not yet thrown away. If you need the commit to survive a prune, make the branch it suggests.

## If it finds nothing

Then the commit is not on this disk, and the next place to look is wherever else the repository lives: a clone on another machine, a colleague's copy, the CI system that ran last night, or the server's own copy if the loss came from a force-push. `git reflog` on that machine, run by someone who was there, is the same tool this one automates.

## Free, and no product behind it

This is the whole tool, not a sample of one. There is nothing to buy, no account and no email. It is the thing we reach for when a reset goes one commit too far, published under the MIT licence because losing an afternoon to this is common and unnecessary.

## Tests

```
python3 -m unittest discover -s tests
```

63 tests. They build real throwaway repositories in a temp directory, lose commits the ordinary ways (a `reset --hard`, a deleted branch, a dropped stash, a staged file that was reset away), and check that the tool finds them and leaves the repository exactly as it was.

A group of them lose commits each of the six named ways, or the cases that must produce no cause, and check the cause that comes back, including the commit that has no reflog entry of its own. The ones that matter most run the command the tool prints, in a shell, and check it actually brings the work back: a `reset --hard` commit, a deleted branch, a dropped stash through `stash apply`, a chain of five commits through the single branch the tool prints for it, in the order it was written, and two separate losses through the two commands they get. Others check the text and the JSON: that a chain gets one command and says how many commits it brings back, that a commit underneath another names the branch that carries it, that a branch is never printed for a commit `--limit` or `--since` has hidden, and that the default limit really is the twenty the first screen promises.

A few cover the places where a printed command once said less than the truth: a merge's `look:` command has to show what came in, a dropped stash's has to show the change rather than a combined diff, `--since` has to count the commits its branch really restores, and each is checked by running the line rather than reading it. Some move the ground under the advice, because it is read later and from somewhere else: they reset a branch and switch away, amend a branch and switch away, then run the printed line and check it did the right thing to the right branch, and they check that a reset's warning mentions the uncommitted work in the tree when there is some. One checks that a bare repository is named by its own path. One runs `./demo.sh` and checks that every cause the tool can name is in its output, taken from the rules themselves, so a seventh cause cannot be added without showing it.

The tool's whole claim is that the line it prints is the line that gets the work back, so a test that only compares that line with an expected string would pass on a line that does not work. Needs `git` on PATH; the tests set their own git identity, so they do not depend on your configuration. If you are changing the tool, `CONTRIBUTING.md` says what a change has to come with.

Requires Python 3.8 or newer and `git`. No dependencies, no build step.

## Licence

MIT, see `LICENSE`.
