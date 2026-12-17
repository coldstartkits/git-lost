#!/usr/bin/env python3
"""git-lost: what did that reset, rebase or dropped stash throw away, and how do you get it back?

Read-only. It never writes to your repository, never moves a ref, never
touches the index.

    python3 git_lost.py                    # the repo you are standing in
    python3 git_lost.py path/to/repo
    python3 git_lost.py --since 2h         # only things lost in the last two hours
    python3 git_lost.py --json

Exit codes: 0 nothing lost, 1 something lost and recoverable, 2 could not
read the repository or a bad argument.
"""

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone

CLEAN, FOUND, ERROR = 0, 1, 2

FIELD = "\x1f"
STASH_SUBJECT = re.compile(r"^(WIP on |On [^:]+: )")
# git builds two helper commits for a stash; the stash commit itself holds both trees,
# so listing the helpers only adds noise.
STASH_HELPER = re.compile(r"^(index on |untracked files on )")


class GitProblem(Exception):
    """git is missing, or this is not a repository we can read."""


def git(repo, *args):
    try:
        done = subprocess.run(["git", "-C", repo] + list(args),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise GitProblem("git is not installed or not on PATH")
    return (done.returncode,
            done.stdout.decode("utf-8", "replace"),
            done.stderr.decode("utf-8", "replace"))


def parse_since(spec):
    """'90s', '30m', '2h', '3d', '2w', or 'YYYY-MM-DD'. Raises ValueError."""
    if spec is None:
        return None
    text = spec.strip().lower()
    rel = re.fullmatch(r"(\d+)\s*([smhdw])", text)
    if rel:
        scale = {"s": 1, "m": 60, "h": 3600, "d": 86400, "w": 604800}[rel.group(2)]
        return datetime.now(timezone.utc) - timedelta(seconds=int(rel.group(1)) * scale)
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(spec.strip(), fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    raise ValueError("--since wants 30m, 2h, 3d, 2w or YYYY-MM-DD, got %r" % spec)


def repo_state(path):
    code, _, err = git(path, "rev-parse", "--git-dir")
    if code != 0:
        raise GitProblem("%s is not a git repository" % path)
    code, out, _ = git(path, "rev-parse", "--show-toplevel")
    root = out.strip()
    if not root:
        # A bare repository has no work tree for --show-toplevel to name, and
        # the header exists to say where you are, so it names the repository
        # itself rather than printing the "." it was handed.
        code, out, _ = git(path, "rev-parse", "--absolute-git-dir")
        root = out.strip() if code == 0 and out.strip() else os.path.abspath(path)
    code, out, _ = git(root, "rev-parse", "--abbrev-ref", "HEAD")
    branch = out.strip() if code == 0 and out.strip() else "(no commits yet)"
    return root, branch


def tree_is_dirty(root):
    """Uncommitted work in the tree, which a reset --hard would take with it."""
    code, out, _ = git(root, "status", "--porcelain")
    return code == 0 and bool(out.strip())


def reachable(root):
    code, out, _ = git(root, "rev-list", "--all")
    if code != 0:
        return set()
    return set(out.split())


def reflog_entries(root):
    """sha -> list of 'selector (message)' strings, for every reflog in the repo."""
    code, out, _ = git(root, "reflog", "--all",
                       "--format=%H" + FIELD + "%gd" + FIELD + "%gs")
    seen = {}
    if code != 0:
        return seen
    for line in out.splitlines():
        parts = line.split(FIELD)
        if len(parts) != 3:
            continue
        sha, selector, message = parts
        seen.setdefault(sha, []).append("%s (%s)" % (selector, message))
    return seen


CAUSE_RULES = [
    ("reset", re.compile(r"^reset: moving to"),
     "a reset moved %s off it"),
    ("amend", re.compile(r"^commit \(amend\)"),
     "%s was amended on top of it"),
    ("rebase", re.compile(r"^rebase \(finish\)|^rebase \(pick\)|^pull --rebase|^rebase -i"),
     "a rebase of %s left it behind"),
    ("force", re.compile(r"^branch: Reset to"),
     "%s was force-moved off it"),
    ("rewrite", re.compile(r"^filter-branch:|^filter-repo:"),
     "a history rewrite of %s dropped it"),
    # A checkout records the sha it moved off only when HEAD was detached,
    # which is exactly the case where the commit was never on a branch.
    ("checkout", re.compile(r"^checkout: moving from [0-9a-f]{7,40} to "),
     "a checkout left it behind"),
]

# What to do about it, once the reflog has said which operation it was. The
# first line is always the branch command the tool already prints, because
# putting the commit back on a branch is the one move that is always right.
# The second line is only printed for causes where it is certain.
CAUSE_ADVICE = {
    "reset": "put it back where it was: git reset --hard {short}   "
             "(this also drops every commit you made after it)",
    # The branch the amend happened on, not HEAD: by the time you read this you
    # may have moved, and HEAD would then show someone else's changes.
    "amend": "see what changed in the amend: git diff {short} {ref}",
    "rebase": "a rebase usually replays the commit as a new one, so check "
              "git show {short} against your history before you reapply it",
    "force": "put the branch back: git branch -f {ref} {short}   "
             "(this moves {ref} and drops whatever it points at now)",
    "rewrite": "nothing points at it any more, so the next prune takes it; "
               "the branch above is what keeps it",
    "checkout": "it was on a detached HEAD, so no branch ever held it; "
                "the branch above is the only thing that will keep it",
}


def reflog_sequence(root):
    """ref -> [(index, sha, message)] oldest first, for every reflog in the repo."""
    code, out, _ = git(root, "reflog", "--all",
                       "--format=%H" + FIELD + "%gd" + FIELD + "%gs")
    seq = {}
    if code != 0:
        return seq
    for line in out.splitlines():
        parts = line.split(FIELD)
        if len(parts) != 3:
            continue
        sha, selector, message = parts
        match = re.match(r"(.+)@\{(\d+)\}$", selector)
        if not match:
            continue
        seq.setdefault(match.group(1), []).append((int(match.group(2)), sha, message))
    for ref in seq:
        seq[ref].sort()
    return seq


def loss_causes(sequence):
    """sha -> [cause] for the operation that moved a ref off that commit.

    A reflog entry records the value a ref had after an operation, so the
    operation that abandoned a commit is the entry *above* the one that still
    names it. That is a fact in the file, not an inference: either there is an
    entry that moved the ref off this commit, and its message says what it was,
    or there is not, and this says nothing rather than guessing.
    """
    found = {}
    for ref, entries in sequence.items():
        # Index 0 is the newest value, so each entry is the operation that
        # replaced the one after it.
        for newer, older in zip(entries, entries[1:]):
            _, old_sha, _ = older
            new_index, new_sha, message = newer
            if old_sha == new_sha:
                continue
            for code, pattern, _ in CAUSE_RULES:
                if pattern.search(message):
                    found.setdefault(old_sha, []).append({
                        "code": code,
                        "ref": ref,
                        "where": "%s@{%d}" % (ref, new_index),
                        "message": message,
                    })
                    break
    # The same operation lands in HEAD's reflog and the branch's. The branch is
    # the one you can name in a command, so it is the one the advice uses.
    for causes in found.values():
        causes.sort(key=lambda cause: cause["ref"] == "HEAD")
    return found


def describe_cause(causes):
    """One sentence about how the commit was lost, or nothing if git cannot say."""
    if not causes:
        return None
    words = {"reset": "a reset", "amend": "an amend", "rebase": "a rebase",
             "force": "a force-move", "rewrite": "a history rewrite"}
    first = causes[0]
    template = next(text for code, _, text in CAUSE_RULES if code == first["code"])
    sentence = template % first["ref"] if "%s" in template else template
    codes = []
    for cause in causes:
        if cause["code"] not in codes:
            codes.append(cause["code"])
    if len(codes) > 1:
        sentence += " (%s also moved a ref off it, so the reflog cannot say which came last)" % (
            " and ".join(words[code] for code in codes[1:]))
    return sentence


def unreachable_objects(root):
    """Commits and blobs no ref and no reflog points at, plus those a reflog still holds."""
    code, out, err = git(root, "fsck", "--unreachable", "--no-reflogs",
                         "--connectivity-only", "--no-progress")
    commits, blobs = [], []
    for line in out.splitlines():
        parts = line.split()
        if len(parts) == 3 and parts[0] in ("unreachable", "dangling"):
            kind, sha = parts[1], parts[2]
            if kind == "commit":
                commits.append(sha)
            elif kind == "blob":
                blobs.append(sha)
    if code not in (0, 1) and not commits and not blobs and "fatal" in err.lower():
        raise GitProblem("git fsck could not read this repository: %s" % err.strip())
    return commits, blobs


def git_stdin(repo, *args, input_text=""):
    """git() with something on stdin (git log --stdin needs it)."""
    try:
        done = subprocess.run(["git", "-C", repo] + list(args), input=input_text.encode(),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except FileNotFoundError:
        raise GitProblem("git is not installed or not on PATH")
    return (done.returncode,
            done.stdout.decode("utf-8", "replace"),
            done.stderr.decode("utf-8", "replace"))


def describe(root, shas):
    """One git call for every commit we are going to print."""
    meta = {}
    for start in range(0, len(shas), 100):
        chunk = shas[start:start + 100]
        code, out, _ = git_stdin(root, "log", "--no-walk", "--stdin",
                           "--format=%H" + FIELD + "%ct" + FIELD + "%an" + FIELD + "%s"
                           + FIELD + "%p",
                           input_text="\n".join(chunk) + "\n")
        if code != 0:
            continue
        for line in out.splitlines():
            parts = line.split(FIELD)
            if len(parts) == 5:
                sha, when, author, subject, parents = parts
                meta[sha] = {"sha": sha, "when": int(when), "author": author,
                             "subject": subject, "parents": len(parents.split())}
    return meta


def where_you_are(branch):
    """How to describe HEAD when the advice has to warn about it."""
    if branch == "HEAD":
        return "a detached HEAD"
    if branch.startswith("("):
        return branch
    return branch


def own_restore(kind, sha):
    """The command that brings this one commit back, on its own."""
    if kind == "stash":
        return "git stash apply %s" % sha
    return "git branch recover/%s %s" % (sha[:8], sha)


def parents_of(root, shas):
    """sha -> the commits directly behind it, one git call per hundred."""
    parents = {}
    for start in range(0, len(shas), 100):
        chunk = shas[start:start + 100]
        code, out, _ = git(root, "rev-list", "--no-walk", "--parents", *chunk)
        if code != 0:
            continue
        for line in out.splitlines():
            parts = line.split()
            if parts:
                parents[parts[0]] = parts[1:]
    return parents


def lost_graph(root, shas):
    """A function from a commit to the lost commits behind it.

    The graph is built over every commit the scan found, not over the ones that
    are about to be printed, because a branch brings back the whole history
    behind it whether or not --since shows that history. Counting only the
    rows on screen would say "brings back both" for a command that restores
    five.
    """
    parents = parents_of(root, shas)
    known = set(shas)

    def behind(sha):
        seen, stack = set(), [sha]
        while stack:
            for parent in parents.get(stack.pop(), ()):
                if parent in known and parent not in seen:
                    seen.add(parent)
                    stack.append(parent)
        return seen

    return behind


def mark_chains(rows, behind):
    """One branch at the top of a chain brings back everything behind it.

    A branch makes the whole history behind its commit reachable, so a commit
    that sits underneath another lost commit needs no command of its own: the
    branch printed for the commit above it carries it back with the rest, in
    the order it was written. Before this, a reset that dropped five commits
    printed five branch commands and left you to run all five.
    """
    for row in rows:
        row["restore"] = own_restore(row["kind"], row["sha"])
        row["covers"] = 1
        row["covered_by"] = None
        row["hidden"] = 0
    commits = [row for row in rows if row["kind"] == "commit"]
    if not commits:
        return
    by_sha = {row["sha"]: row for row in commits}
    underneath = set()
    for row in commits:
        underneath |= behind(row["sha"])
    for tip in commits:
        if tip["sha"] in underneath:
            continue
        reachable = behind(tip["sha"])
        tip["covers"] = len(reachable) + 1
        tip["hidden"] = len([sha for sha in reachable if sha not in by_sha])
        for sha in reachable:
            covered = by_sha.get(sha)
            if covered is not None and covered["covered_by"] is None:
                covered["covered_by"] = tip["sha"]
                covered["restore"] = tip["restore"]
                # The branch above restores it, so no second command is owed
                # and no second warning either: the one on the branch stands.
                covered["advice"] = None


def find(path=".", since=None, limit=20):
    result = {"repo": None, "branch": None, "lost_commits": [], "dangling_blobs": {"count": 0, "examples": []},
              "reachable_commits": 0, "truncated": False, "counts": {}, "error": None}
    root, branch = repo_state(path)
    result["repo"], result["branch"] = root, branch

    alive = reachable(root)
    result["reachable_commits"] = len(alive)
    logs = reflog_entries(root)
    causes = loss_causes(reflog_sequence(root))
    commits, blobs = unreachable_objects(root)

    commits = [sha for sha in commits if sha not in alive]
    meta = describe(root, commits)
    behind = lost_graph(root, commits)
    dirty = tree_is_dirty(root)

    rows = []
    for sha in commits:
        info = meta.get(sha)
        if info is None:
            continue
        when = datetime.fromtimestamp(info["when"], timezone.utc)
        if since is not None and when < since:
            continue
        if STASH_HELPER.match(info["subject"]):
            continue
        kind = "stash" if STASH_SUBJECT.match(info["subject"]) else "commit"
        found = causes.get(sha, [])
        advice = None
        if found:
            advice = CAUSE_ADVICE.get(found[0]["code"])
            if advice:
                advice = advice.format(short=sha[:8], ref=found[0]["ref"])
            if found[0]["code"] == "reset" and found[0]["ref"] == branch and dirty:
                # The tree state is read now and the command is run later. A
                # reset --hard takes uncommitted work with it, and uncommitted
                # work is the one thing this tool cannot bring back.
                advice = advice.replace(
                    "   (this also drops every commit you made after it)",
                    "   (this also drops every commit you made after it, and the "
                    "uncommitted changes in your tree right now)")
            if found[0]["code"] == "reset" and found[0]["ref"] != branch:
                # A reset puts the branch you are standing on back, so it only
                # restores the right one if you are still there. Run from
                # anywhere else it moves the wrong branch and drops its tip,
                # which is the loss this tool exists to undo.
                advice = ("put %s back where it was: git branch -f %s %s   "
                          "(you are on %s, so a reset here would move the wrong branch; "
                          "this moves %s and drops what it points at now)"
                          % (found[0]["ref"], found[0]["ref"], sha[:8], where_you_are(branch),
                             found[0]["ref"]))
        rows.append({
            "sha": sha,
            "short": sha[:8],
            "date": when.astimezone().strftime("%Y-%m-%d %H:%M"),
            "timestamp": info["when"],
            "author": info["author"],
            "subject": info["subject"],
            "kind": kind,
            # A stash commit has two or three parents too, but it is not a
            # merge: calling it one in the JSON would be wrong as well as
            # confusing in the text.
            "merge": kind == "commit" and info.get("parents", 0) > 1,
            "reflog": logs.get(sha, [])[:2],
            "restore": own_restore(kind, sha),
            "cause": describe_cause(found),
            "evidence": ("%s: %s" % (found[0]["where"], one_line(found[0]["message"], 70)))
                        if found else None,
            "advice": advice,
        })
    # A commit dropped in the middle of a reset or a rebase has no reflog entry
    # of its own: the branch moved once, at the end. Being an ancestor of a
    # commit that operation left behind is a fact, and it is the most the
    # reflog can say, so that is exactly what gets said. Which operation it was
    # comes from the entry that moved the branch, not from a guess.
    nouns = {"reset": "reset", "amend": "amend", "rebase": "rebase",
             "force": "force-move", "rewrite": "rewrite"}
    tips = [(sha, found[0]) for sha, found in causes.items() if found]
    for row in rows:
        if row["cause"] is not None or not tips:
            continue
        for tip_sha, cause in tips[:5]:
            code, _, _ = git(root, "merge-base", "--is-ancestor", row["sha"], tip_sha)
            if code == 0:
                row["cause"] = "it was in the history the %s replaced" % nouns[cause["code"]]
                row["evidence"] = "%s: %s" % (cause["where"], one_line(cause["message"], 70))
                if cause["code"] == "rebase":
                    row["advice"] = ("a rebase usually replays commits as new ones, so check "
                                     "git show %s against your history before you reapply it"
                                     % row["short"])
                break

    rows.sort(key=lambda row: row["timestamp"], reverse=True)
    rows = order_ties(root, rows)
    result["counts"] = {"commits": sum(1 for row in rows if row["kind"] == "commit"),
                        "stashes": sum(1 for row in rows if row["kind"] == "stash"),
                        "total": len(rows)}
    if len(rows) > limit:
        result["truncated"] = True
        rows = rows[:limit]
    # Worked out over the rows that are actually shown, because a branch for a
    # commit nobody can see is worse than no branch, but counted over every
    # lost commit, because the branch restores the ones --since hides too.
    mark_chains(rows, behind)
    if since is None:
        for row in rows:
            row["hidden"] = 0
    result["lost_commits"] = rows

    examples = []
    for sha in blobs[:3]:
        code, out, _ = git(root, "cat-file", "-s", sha)
        examples.append({"sha": sha, "size": int(out.strip()) if code == 0 and out.strip().isdigit() else None})
    result["dangling_blobs"] = {"count": len(blobs), "examples": examples}
    return result


def depth_of(root, sha):
    """How many commits are behind this one, itself included."""
    code, out, _ = git(root, "rev-list", "--count", sha)
    if code != 0 or not out.strip().isdigit():
        return 0
    return int(out.strip())


def order_ties(root, rows):
    """Newest first, and within one second, the newest commit first.

    Commits made in the same second carry the same timestamp, which is common
    in a scripted sequence or a rebase, and then the timestamp cannot order
    them. How deep a commit sits is a fact about it, so it breaks the tie
    rather than leaving the order to whatever the sort happened to do.
    """
    ordered, index = [], 0
    while index < len(rows):
        end = index + 1
        while end < len(rows) and rows[end]["timestamp"] == rows[index]["timestamp"]:
            end += 1
        run = rows[index:end]
        if len(run) > 1:
            run = sorted(run, key=lambda row: depth_of(root, row["sha"]), reverse=True)
        ordered.extend(run)
        index = end
    return ordered


def render(result):
    out = ["git-lost: %s (%s)" % (result["repo"], result["branch"])]
    rows = result["lost_commits"]
    if not rows:
        out.append("")
        out.append("Nothing lost. Every commit in this repository is reachable from a branch,")
        out.append("a tag or a remote, and nothing is sitting in a stash you dropped.")
        out.extend(render_blobs(result["dangling_blobs"]))
        return "\n".join(out)

    counts = result.get("counts") or {"commits": 0, "stashes": 0, "total": len(rows)}
    commits = [row for row in rows if row["kind"] == "commit"]
    stashes = [row for row in rows if row["kind"] == "stash"]
    if counts["commits"]:
        shown = "" if len(commits) == counts["commits"] else " (showing the newest %d)" % len(commits)
        out.append("")
        out.append("%d commit%s no branch, tag or remote can reach, newest first%s:"
                   % (counts["commits"], "" if counts["commits"] == 1 else "s", shown))
        shared = shared_cause(commits)
        for evidence in shared:
            example = next(row for row in commits if row.get("evidence") == evidence)
            out.append("")
            out.append("  one operation dropped all of these:")
            out.append("      %s" % example["cause"])
            out.append("      %s" % evidence)
        out.extend(render_rows(commits, shared))
    if counts["stashes"]:
        shown = "" if len(stashes) == counts["stashes"] else " (showing the newest %d)" % len(stashes)
        out.append("")
        out.append("%d dropped stash%s%s:"
                   % (counts["stashes"], "" if counts["stashes"] == 1 else "es", shown))
        out.extend(render_rows(stashes))
    if result["truncated"]:
        out.append("")
        out.append("(stopped at --limit; raise it to see the rest)")
    return "\n".join(out)


def render_blobs(blobs):
    count = blobs["count"]
    if not count:
        return []
    out = ["", "%d blob%s no commit points at. Leftovers from editing are normal; if you staged"
               " a file and then reset, its content is one of these:" % (count, "" if count == 1 else "s")]
    for item in blobs["examples"]:
        size = "%d bytes" % item["size"] if item["size"] is not None else "size unknown"
        out.append("  %s  %-12s  git cat-file -p %s" % (item["sha"][:8], size, item["sha"][:8]))
    if count > len(blobs["examples"]):
        out.append("  ... and %d more; git fsck --unreachable lists them all" % (count - len(blobs["examples"])))
    return out


def shared_cause(rows):
    """The reflog entries that dropped more than one of these commits.

    One reset over five commits is one thing you did, not five, so it is said
    once above the list rather than five times inside it.
    """
    seen = {}
    for row in rows:
        if row.get("evidence"):
            seen[row["evidence"]] = seen.get(row["evidence"], 0) + 1
    return {evidence for evidence, count in seen.items() if count >= 2}


def render_rows(rows, shared=()):
    out = []
    for row in rows:
        out.append("")
        out.append("  %s  %s  %s" % (row["short"], row["date"], one_line(row["subject"])))
        if row["reflog"]:
            out.append("      still in your reflog: %s" % row["reflog"][0])
        else:
            out.append("      no reflog entry: this survives only as an object, until git prunes it")
        if row.get("cause") and row.get("evidence") not in shared:
            out.append("      lost by: %s" % row["cause"])
        if row.get("evidence") and row["evidence"] not in shared:
            out.append("               %s" % row["evidence"])
        if row["kind"] == "stash":
            # git show on a stash prints a combined diff of the tree and the
            # index, which is not the change anyone wants to read.
            out.append("      look:  git stash show --patch %s" % row["short"])
            out.append("             it is a stash, so git show prints a combined diff; this shows the change")
        elif row.get("merge"):
            # git show prints no diff for a merge, so the plain command would
            # show a message and nothing else.
            out.append("      look:  git show --stat %s" % row["short"])
            out.append("             a merge, so plain git show prints no diff; --stat shows what came in")
        else:
            out.append("      look:  git show %s" % row["short"])
        if row.get("covered_by"):
            out.append("      keep:  nothing to run; recover/%s brings it back too"
                       % row["covered_by"][:8])
        else:
            out.append("      keep:  %s" % row["restore"])
            if row.get("covers", 1) > 1:
                out.append("             %s" % chain_note(row["covers"], row.get("hidden", 0)))
        if row.get("advice"):
            out.append("             %s" % row["advice"])
    return out


def chain_note(count, hidden=0):
    """What the branch at the top of a dropped chain saves you from doing."""
    if count == 2:
        note = "this one branch brings back both commits, in order"
    else:
        note = "this one branch brings back all %d commits, in order" % count
    if hidden == 1:
        note += ", and one of them is older than --since"
    elif hidden:
        note += ", and %d of them are older than --since" % hidden
    return note


def one_line(text, width=72):
    text = " ".join(text.split())
    return text if len(text) <= width else text[:width - 3] + "..."


def main(argv):
    path, as_json, limit, since_spec = None, False, 20, None
    args = argv[1:]
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--json":
            as_json = True
            i += 1
        elif arg in ("-h", "--help"):
            print(__doc__.strip())
            return CLEAN
        elif arg in ("--limit", "--since") and i + 1 < len(args):
            value = args[i + 1]
            if arg == "--limit":
                if not value.isdigit() or int(value) < 1:
                    print("--limit needs a whole number of at least 1, got %r" % value, file=sys.stderr)
                    return ERROR
                limit = int(value)
            else:
                since_spec = value
            i += 2
        elif arg.startswith("-"):
            print("unknown option: %s" % arg, file=sys.stderr)
            return ERROR
        else:
            path = arg
            i += 1

    try:
        since = parse_since(since_spec)
    except ValueError as err:
        print(str(err), file=sys.stderr)
        return ERROR

    try:
        result = find(path or ".", since=since, limit=limit)
    except GitProblem as err:
        print("git-lost: %s" % err, file=sys.stderr)
        return ERROR

    if as_json:
        print(json.dumps(result, indent=2))
    else:
        print(render(result))
    lost = bool(result["lost_commits"])
    return FOUND if lost else CLEAN


if __name__ == "__main__":
    sys.exit(main(sys.argv))
