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
