# Working on git-lost

The tool is one file and the tests are one file. There is nothing to install.

```
python3 -m unittest discover -s tests
./demo.sh
```

The suite runs `demo.sh` itself, so a demo that stops halfway fails the tests.

## What a change has to come with

- **A test that runs the thing.** If a change alters a line the tool prints, or a claim the README makes about what it prints, the test runs that line. The tool's whole claim is that the line it prints is the line that gets the work back, so a test that compares the line with an expected string passes on a line that does not work.
- **A scenario in the demo, if it adds a cause.** The demo test checks that every cause in `CAUSE_RULES` appears in `demo.sh`'s output, so a seventh cause without a scenario fails.
- **A bumped count.** Adding a test means changing the number in the README's Tests section in the same commit. There is a test that fails until you do.
- **The branch, not the reader.** Advice is written for a state the tool can see and read by someone standing in a state it cannot, so name the branch in any command that acts on one.

## When a test fails in the suite and passes on its own

Delete `__pycache__` before you debug the code. Python decides whether a cached bytecode file is still good from the source file's size and modification time, so an edit that keeps the file the same size inside the same second leaves stale bytecode that still matches, and the tests then run the previous version of the tool. It presents as a real bug and it is not one.

## What the tests need

`git` on PATH and Python 3.8 or newer. They set their own git identity and ignore your global git config, so they behave the same on a machine that has never been set up.
