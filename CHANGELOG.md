# Changelog

## v1.4.6 - 2026-12-17

A dropped stash was described as a merge.

Fixed:

- A stash commit has two or three parents, and the `look:` line was chosen from the parent count, so a dropped stash got the merge treatment: `git show --stat`, and the explanation "a merge, so plain git show prints no diff". It is not a merge and that sentence is not true of a stash: `git show` on one prints a combined diff of the tree and the index, which is not the change anyone wants to read. A stash now gets `git stash show --patch <sha>`, which shows the change itself. The test runs the printed command and checks the added line is in its output and that no combined diff is.
- `merge` in the `--json` output was true for every stash for the same reason. It is now true only for a commit with more than one parent.

Added:

- 63 tests, up from 62.

## v1.4.5 - 2026-12-16

No change to the tool. Two things the README claimed and nothing checked.

Fixed:

- The tests section counted its own groups: "fifteen of them lose commits each of the six named ways", "five of them run the restore command". The first was already wrong, by one, after the tests were reorganised. A count like that is a claim a reader can check and no test will catch, so the counts are gone and the section says what the tests prove instead. The total is still there, and still checked.
- The first screen promises that a reset which dropped fifty commits shows the newest twenty. That is the default `--limit`, and every truncation test passed a limit of its own, so nothing checked it. A test now drops twenty-five commits with no `--limit` and checks both numbers in the output.

Added:

- 62 tests, up from 61.

## v1.4.4 - 2026-12-16

Two more places where the tool read one state and the reader runs the command in another.

Fixed:

- A bare repository printed `git-lost: . (main)`. A bare repository has no work tree for `--show-toplevel` to name, so the tool printed the argument it was handed, which is `.` when you are standing in the repository. The header exists to say where you are, so it now names the repository itself. The test clones a bare repository, moves its branch back so there is something to report, and runs the tool from inside it.
- A reset's warning said it drops every commit you made after it, and stopped there. `git reset --hard` also takes the uncommitted changes in your working tree, and uncommitted work is the one thing this tool says it cannot bring back. When the tree had uncommitted changes at the time of the scan, the warning now says so. The tests check both directions: with a dirty tree the line is there, with a clean one it is not.
- The branch-qualified reset advice does not carry that warning, because `git branch -f` touches no working tree.

Added:

- 61 tests, up from 58.

## v1.4.3 - 2026-12-16

The advice now names the branch it means, instead of assuming you have not moved.

Fixed:

- A reset's advice was `git reset --hard <sha>`, which resets whichever branch you are standing on. The reflog says which branch was reset, so if you have switched since, that line moves the wrong branch and drops its tip, which is exactly the loss the tool exists to undo. It now prints `git branch -f <the branch that was reset> <sha>` and says why, and keeps the reset form when you are still on that branch. The test resets a branch, switches to another, runs the printed line and checks the right branch came back and the other one did not move.
- An amend's advice was `git diff <sha> HEAD`, which compares against whatever you are on now. It now diffs against the branch the amend happened on, so the answer is the amend's change rather than someone else's. The test amends on one branch, switches to another, runs the printed line and checks the line the amend added is in its output.
- The same operation lands in HEAD's reflog and in the branch's, and the tool took whichever came first. It now prefers the branch, because a branch is what a command can name: the cause reads `work was amended on top of it` rather than `HEAD was amended on top of it`, and the advice has something to point at.

Added:

- 58 tests, up from 56.

## v1.4.2 - 2026-12-16

Two places where a printed command said less than the truth.

Fixed:

- `look:` was `git show <sha>` for every commit. git prints no diff for a merge, so on a merge that command showed the message and none of the work the merge brought in, which reads as an empty commit. A merge now gets `git show --stat <sha>`, with a line saying why. The test runs the printed command and checks the file the merge brought in appears in its output, then checks the plain command does not show it.
- `--since` narrows the list, but the branch command it prints restores the whole chain behind that commit. Counting only the rows on screen said "brings back both commits" for a command that restored five, so someone looking at the last day of damage would have got three older commits back without being told. The count is now over every lost commit, and the note says how many of them are older than the window. The test runs the printed branch and counts what it actually restores.
- A chain is worked out over the rows that are shown, so a branch is still never printed for a commit `--limit` or `--since` has hidden; only the count looks past them.

Added:

- `merge` in the `--json` output.
- 56 tests, up from 53.

## v1.4.1 - 2026-12-15

No change to the tool. `./demo.sh` now shows every cause it can name.

Changed:

- The demo had two scenarios, a reset and an amend, while the README described six causes. Someone running it to see whether the tool does what it says saw a third of the answer. It now builds eight throwaway repositories: one for each of the six causes, one for a dropped stash, and one for a commit made with no branch at all, where the tool must say nothing.
- The narration says why each one came back the way it did, including the two cases where the answer is thinner than you would like: the commit dropped in the middle of a rebase, which has no reflog entry of its own, and the commit made without a branch, which gets a sha and a command and no cause.

Added:

- A test that runs the whole script and checks the exit code, then checks that every cause in `CAUSE_RULES` appears in its output. The stem of each cause is taken from the rule itself, so a seventh cause cannot be added without showing it in the demo. This was worth having: the script broke three times while it grew, on a rebase that conflicted, an option `filter-branch` does not take, and a `sed` expression the shell split in half, and none of those was visible by reading it.
- 53 tests, up from 52.

## v1.4.0 - 2026-12-15

A chain of commits lost in one go now comes back from one branch command.

Changed:

- `keep:` was printed once per commit, so a `reset --hard` that dropped five commits printed five branch commands and left you to run all five, creating five refs. A branch makes the whole history behind its commit reachable, so the branch at the top of a chain restores all of it, in the order it was written. That is now what it prints: one command, with a line saying how many commits it brings back. The commits underneath it say `nothing to run` and name the branch that carries them.
- The same holds for a rebase that dropped more than one commit, and for any other loss where the commits sit one behind another.
- A separate loss still gets its own command. Two chains stay two commands, and the tests check both directions: the one command brings back a chain of five in order, and two unrelated losses still need two.
- `--limit` can cut a row off the end of the list, so the chains are worked out again over the rows that are left. A `keep:` that named a branch nobody could see was worse than the five commands it replaced.

Added:

- `covers` and `covered_by` in the `--json` output, so a script can tell which branch brings back which commit without parsing the text.
- Five tests, 52 in total. One runs the printed branch command for a chain of five and reads the commits behind the branch, so the claim is checked by running it rather than by comparing the line with an expected string. Another fails if a branch is printed for a commit the list does not show.

## v1.0.0 - 2026-12-13

First tagged release. The tool has found lost commits since it was published; this is the point at which it became something you can pin.

Fixed:

- A truncation that lied. With more lost commits than `--limit` (20 by default), the header counted only the ones it was about to print: a `reset --hard` that dropped fifty commits said "20 commits no branch, tag or remote can reach". It now counts all of them, says "50 commits", and marks the listing as "showing the newest 20".

Added:

- `counts` in the `--json` output: commits, stashes and the total lost, alongside the truncated list.
- A test for the truncation message (24 tests, up from 23).
- Continuous integration on Python 3.8 and 3.12.

Changed:

- The README now states a measured number for the scan instead of a vague "some seconds to a minute": about 0.05 seconds on a 2,000-commit repository.

Unchanged:

- What the tool finds, the commands it suggests, and the exit codes.

## v1.0.1 - 2026-12-13

No change to the tool. Three tests now run the thing the README tells you to run.

Added:

- A test class that takes the restore command the tool prints, splits it with `shlex`, runs it in the throwaway repository, and checks the work is back: the commit removed by `reset --hard`, the deleted branch, the dropped stash. Before this, the tests compared the printed command with an expected string, so a command with the right shape and the wrong commit in it would have passed. Checked that they have teeth by truncating the commit hash in the printed command: the suite fails.

- 27 tests, up from 24.

## v1.1.0 - 2026-12-13

It now says what you did to lose the commit, and only when the reflog says so.

Added:

- A cause line for each lost commit: a reset, an amend, a rebase, a branch force-moved off it, or a history rewrite. The reflog records the value a ref had after each operation, so the operation that abandoned a commit is the entry above the one that still names it. That is read from the file rather than inferred from the shape of the commit.

- Where the reflog cannot tell, it says nothing. A commit dropped in the middle of a rebase has no entry of its own, because the branch moved once at the end; for those the tool says it was in the history a rebase replaced, which is true, and does not claim the rebase dropped it.

- Advice that fits the cause, printed only where it is certain. The branch command is still printed every time, because it is always safe. `git reset --hard` appears for a reset with the warning that it drops everything after; a rebase gets a warning to check whether it was replayed rather than a cherry-pick that might duplicate the work.

- Six tests, each losing a commit a different way in a real repository and checking the cause that comes back, including the case that must produce none. Checked that they have teeth by disabling the reset rule: the reset test fails.

- 33 tests, up from 27.

## v1.1.1 - 2026-12-13

No change to what it finds. The advice for two causes was wrong or missing.

Fixed:

- A force-moved branch printed `git branch work <sha>` as the way to put it back, which fails, because `work` still exists. It now prints `git branch -f work <sha>` with the warning that this moves the branch and drops whatever it points at now. A test runs the printed command and checks the branch lands on the commit, so the failure mode is gone rather than reviewed.

- `branch: Created from` was matched as a force-move, which is not a loss at all. Only `branch: Reset to` counts now.

- A history rewrite printed advice instead of a command, which read as if there were something to run. It now says plainly that nothing points at the commit any more and the branch above is what keeps it.

Added:

- Two tests: a force-move, which also runs the printed command, and a `filter-branch` rewrite with `refs/original` removed the way a prune would remove it. Checked that the force-move test has teeth by dropping the `-f`: it fails on the command, which is exactly what a reader would have hit.

- 35 tests, up from 33.

## v1.1.2 - 2026-12-13

The cause now comes with the line that proves it.

Added:

- Under `lost by:` the tool prints the reflog entry the cause was read from, as the selector and the message it found there: `main@{0}: reset: moving to HEAD~1`. The claim that the cause is certain rather than likely is only worth something if you can check it, and now you can, without opening the reflog yourself.

- The JSON carries the same thing in `cause` and `evidence` on each row.

- Two tests: one that the evidence line is printed for a reset, one that the JSON row carries both fields. The existing cause tests still compare the sentence alone, so a change to the evidence format cannot quietly loosen what the cause has to say.

- 37 tests, up from 35.

## v1.2.0 - 2026-12-13

A list of lost commits now reads like one event, and stays in order.

Changed:

- One operation that dropped several commits is named once, above the list, with the reflog line that proves it. A `reset --hard` over five commits used to print the same cause five times; now it prints it once and each commit keeps only its own `git show` and `git branch`.

- A commit inside the history that operation replaced now gets the cause too, worded as what the reflog actually supports: "it was in the history the reset replaced" rather than a claim that the reset dropped that particular commit.

- Commits made in the same second used to come back in whatever order the sort produced, which for a scripted sequence was 5, 1, 4, 2, 3. Ties are now broken by how deep each commit sits, so the newest is first.

Added:

- Three tests: the order of five commits from the same second, one reset named once rather than five times, and the commit inside the dropped history getting the cause it can have. Teeth checked by removing the tie-break, which fails the order test, and by emptying the shared-cause set, which fails the grouping test.

- 40 tests, up from 37.

## v1.2.1 - 2026-12-13

The demo shows the case people hit, and the limits section is true again.

Changed:

- `demo.sh` now builds two throwaway repositories. The first resets five commits too far, which is the case a person actually hits and the case that was broken until v1.2.0; the second amends the commit underneath the newest one, so a second cause is shown. Both print the reflog line under the cause, because the evidence is the part that distinguishes the tool.

- The limits section was written before the tool named causes and had not been revisited. Three limits it was missing are now stated: a commit with no reflog entry gets no cause, the cause is the operation that moved a ref off the commit rather than everything that happened after, and the tool does not check whether a rebase already replayed the commit as a new one.

- The performance line is measured again rather than remembered: 1,980 commits with 20 lost takes about 0.08 seconds.

40 tests, unchanged.

## v1.2.2 - 2026-12-13

The first screen shows what the tool prints, and a test now keeps it that way.

Fixed:

- The example block at the top of the README was the output from before the tool named causes, so for two releases the first thing a stranger read was a format the tool no longer produced. It is a real run again, with the cause and the reflog line under it.

Added:

- A test that pulls the first example out of the README and compares the lines it shows with a real run of the same scenario, so the block cannot drift from the tool again. Checked that it has teeth by removing the cause line from the example: it fails.

- 41 tests, up from 40.

## v1.2.3 - 2026-12-13

The README test now has a second scenario, so it cannot pass by matching a block that never changes.

Changed:

- The README shows one example per cause: the reset on the first screen, the amend in the section that explains where the cause comes from. The old reset fragment in that section was a second copy of the first screen and is gone.

- The test reads every example block in the README, pairs each with the scenario that produces it, and compares the lines it shows, the cause sentence and the advice line with a real run. One block was not enough: a block that stops changing passes a comparison with itself, which is how the first screen stayed wrong for two releases.

- Teeth checked on both blocks separately, by deleting the advice line from each: the reset test fails on the reset block and the amend test fails on the amend block.

- 42 tests, up from 41.

## v1.2.4 - 2026-12-14

The performance line is measured by a test instead of remembered.

Changed:

- The README said "about 0.08 seconds" on a 1,980-commit repository. That figure came from one laptop and nothing kept it true. It now says well under two seconds on a 2,000-commit repository, which is a claim a test can hold, and a new test builds exactly that repository with fast-import and checks it.

Added:

- The test also checks that all twenty lost commits are still found at that size, so a speed-up that quietly stops looking at older objects fails.

- 44 tests, up from 43.

## v1.2.5 - 2026-12-14

"No dependencies" is now checked rather than stated.

Added:

- Two tests: the repository holds exactly one Python file, and every import in it is in the standard library. A third-party import would only have shown up when someone ran the tool on a machine without that package. The import check skips itself on Python before 3.10, where `sys.stdlib_module_names` does not exist, and CI runs 3.12 as well.

- 46 tests, up from 44.

## v1.3.0 - 2026-12-14

The commit made on a detached HEAD now gets a cause too.

Added:

- A sixth cause: a checkout that left a commit behind. When HEAD is detached, the HEAD reflog records the sha it moved off, so "checkout: moving from <sha> to main" names the commit exactly. This is the most common way work is lost that had no explanation before: you check out a branch to look at something, commit on the detached HEAD, then check out again.

- Advice that fits it: no branch ever held the commit, so the recover branch the tool prints is the only thing that will keep it.

Changed:

- The test that asserted a detached-HEAD commit gets no cause now asserts the cause. The case that still gets no cause is a commit that was never in any reflog at all, which the suite now builds by creating a ref, deleting it again, and checking the tool stays silent.

- Teeth checked by breaking the checkout pattern: the new test fails.

- 47 tests, up from 46.
