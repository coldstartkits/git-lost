# Changelog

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
