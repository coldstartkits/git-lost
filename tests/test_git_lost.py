import io
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import git_lost  # noqa: E402

# A fixed identity and a clean global config, so the tests do not depend on
# whoever runs them having git set up.
ENV = dict(os.environ)
ENV.update({
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_SYSTEM": os.devnull,
})

OLD = "2026-12-01T10:00:00+0000"
RECENT = "2026-12-10T10:00:00+0000"


class RepoCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.repo = os.path.join(self.tmp, "repo")
        os.makedirs(self.repo)
        self.git("init", "-b", "main")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def git(self, *args, date=None):
        env = dict(ENV)
        if date:
            env["GIT_AUTHOR_DATE"] = date
            env["GIT_COMMITTER_DATE"] = date
        done = subprocess.run(["git", "-C", self.repo] + list(args), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def commit(self, name, message, date=RECENT):
        with open(os.path.join(self.repo, name), "a", encoding="utf-8") as handle:
            handle.write(message + "\n")
        self.git("add", name)
        self.git("commit", "-m", message, date=date)
        return self.git("rev-parse", "HEAD").strip()

    def run_tool(self, *args):
        """Run main() and return (exit code, stdout)."""
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            code = git_lost.main(["git_lost.py"] + list(args))
        return code, buffer.getvalue()


class CleanRepository(RepoCase):
    def test_repository_with_nothing_lost_exits_zero(self):
        self.commit("a.txt", "first")
        code, out = self.run_tool(self.repo)
        self.assertEqual(code, 0)
        self.assertIn("Nothing lost", out)

    def test_empty_repository_is_not_an_error(self):
        code, out = self.run_tool(self.repo)
        self.assertEqual(code, 0)
        self.assertIn("no commits yet", out)

    def test_commit_reachable_from_a_tag_is_not_lost(self):
        self.commit("a.txt", "first")
        self.commit("a.txt", "second")
        self.git("tag", "keep-me")
        self.git("reset", "--hard", "HEAD~1")
        result = git_lost.find(self.repo)
        self.assertEqual(result["lost_commits"], [])

    def test_reading_a_repository_changes_nothing(self):
        self.commit("a.txt", "first")
        self.commit("a.txt", "second")
        self.git("reset", "--hard", "HEAD~1")
        before = (self.git("for-each-ref"), self.git("status", "--porcelain"))
        git_lost.find(self.repo)
        self.run_tool(self.repo, "--json")
        after = (self.git("for-each-ref"), self.git("status", "--porcelain"))
        self.assertEqual(before, after)


class LostCommits(RepoCase):
    def test_reset_hard_reports_the_commit_it_threw_away(self):
        self.commit("a.txt", "first")
        lost = self.commit("a.txt", "the one I reset away")
        self.git("reset", "--hard", "HEAD~1")

        result = git_lost.find(self.repo)
        shas = [row["sha"] for row in result["lost_commits"]]
        self.assertIn(lost, shas)
        row = result["lost_commits"][shas.index(lost)]
        self.assertEqual(row["subject"], "the one I reset away")
        self.assertEqual(row["kind"], "commit")
        self.assertTrue(row["reflog"])
        self.assertIn(lost, row["restore"])
        self.assertTrue(row["restore"].startswith("git branch recover/"))

    def test_lost_commit_exits_one(self):
        self.commit("a.txt", "first")
        self.commit("a.txt", "second")
        self.git("reset", "--hard", "HEAD~1")
        code, out = self.run_tool(self.repo)
        self.assertEqual(code, 1)
        self.assertIn("second", out)

    def test_commit_from_a_deleted_branch_is_found(self):
        self.commit("a.txt", "first")
        self.git("checkout", "-b", "feature")
        lost = self.commit("feature.txt", "work on a branch I deleted")
        self.git("checkout", "main")
        self.git("branch", "-D", "feature")

        result = git_lost.find(self.repo)
        self.assertIn(lost, [row["sha"] for row in result["lost_commits"]])

    def test_newest_lost_commit_comes_first(self):
        self.commit("a.txt", "base")
        older = self.commit("a.txt", "older loss", date=OLD)
        newer = self.commit("a.txt", "newer loss", date=RECENT)
        self.git("reset", "--hard", "HEAD~2")

        result = git_lost.find(self.repo)
        order = [row["sha"] for row in result["lost_commits"]]
        self.assertEqual(order[:2], [newer, older])

    def test_limit_truncates_and_says_so(self):
        self.commit("a.txt", "base")
        for index in range(3):
            self.commit("a.txt", "lost %d" % index)
        self.git("reset", "--hard", "HEAD~3")

        result = git_lost.find(self.repo, limit=2)
        self.assertEqual(len(result["lost_commits"]), 2)
        self.assertTrue(result["truncated"])
        self.assertEqual(result["counts"]["total"], 3)
        self.assertEqual(result["counts"]["commits"], 3)

    def test_truncated_output_says_how_many_were_left_out(self):
        self.commit("a.txt", "base")
        for index in range(4):
            self.commit("a.txt", "lost %d" % index)
        self.git("reset", "--hard", "HEAD~4")
        code, out = self.run_tool(self.repo, "--limit", "2")
        self.assertEqual(code, 1)
        self.assertIn("4 commits", out)
        self.assertIn("showing the newest 2", out)

    def test_the_default_limit_shows_the_newest_twenty(self):
        """The README says a reset that dropped fifty commits shows the newest
        twenty. That is the default --limit, and nothing checked it: the
        truncation tests all pass a limit of their own."""
        self.commit("base.txt", "base")
        for number in range(25):
            self.commit("f%d.txt" % number, "commit %d" % number)
        self.git("reset", "--hard", "HEAD~25")
        code, out = self.run_tool(self.repo)
        self.assertEqual(code, 1)
        self.assertIn("25 commits", out)
        self.assertIn("showing the newest 20", out)

    def test_since_keeps_recent_and_drops_old(self):
        self.commit("a.txt", "base", date=OLD)
        old_loss = self.commit("a.txt", "lost last month", date=OLD)
        recent_loss = self.commit("a.txt", "lost this week", date=RECENT)
        self.git("reset", "--hard", "HEAD~2")

        result = git_lost.find(self.repo, since=datetime(2026, 12, 5, tzinfo=timezone.utc))
        shas = [row["sha"] for row in result["lost_commits"]]
        self.assertIn(recent_loss, shas)
        self.assertNotIn(old_loss, shas)


class Stashes(RepoCase):
    def test_dropped_stash_is_found_with_the_command_to_apply_it(self):
        self.commit("a.txt", "base")
        with open(os.path.join(self.repo, "a.txt"), "a", encoding="utf-8") as handle:
            handle.write("work I stashed\n")
        self.git("stash", "push", "-q")
        self.git("stash", "drop", "-q")

        result = git_lost.find(self.repo)
        stashes = [row for row in result["lost_commits"] if row["kind"] == "stash"]
        self.assertEqual(len(stashes), 1)
        self.assertTrue(stashes[0]["restore"].startswith("git stash apply "))

    def test_stash_helper_commits_are_not_listed(self):
        self.commit("a.txt", "base")
        with open(os.path.join(self.repo, "a.txt"), "a", encoding="utf-8") as handle:
            handle.write("staged change\n")
        self.git("stash", "push", "-q")
        self.git("stash", "drop", "-q")

        result = git_lost.find(self.repo)
        subjects = [row["subject"] for row in result["lost_commits"]]
        self.assertFalse([s for s in subjects if s.startswith("index on ")])
        self.assertFalse([s for s in subjects if s.startswith("untracked files on ")])


class LooseBlobs(RepoCase):
    def test_content_staged_then_reset_is_reported(self):
        self.commit("a.txt", "base")
        with open(os.path.join(self.repo, "draft.txt"), "w", encoding="utf-8") as handle:
            handle.write("a draft I staged and then reset away\n")
        self.git("add", "draft.txt")
        self.git("reset", "--hard")

        result = git_lost.find(self.repo)
        self.assertGreaterEqual(result["dangling_blobs"]["count"], 1)
        example = result["dangling_blobs"]["examples"][0]
        self.assertEqual(example["size"], len("a draft I staged and then reset away\n"))
        body = self.git("cat-file", "-p", example["sha"])
        self.assertIn("a draft I staged", body)

    def test_blobs_do_not_make_a_clean_repository_exit_one(self):
        self.commit("a.txt", "base")
        with open(os.path.join(self.repo, "draft.txt"), "w", encoding="utf-8") as handle:
            handle.write("staged then reset\n")
        self.git("add", "draft.txt")
        self.git("reset", "--hard")

        code, out = self.run_tool(self.repo)
        self.assertEqual(code, 0)
        self.assertIn("git cat-file -p", out)


class TheRestoreCommandWorks(RepoCase):
    """Run the command git-lost prints, and check the commit really comes back.

    The tool's promise is "here is the command that gets it back". A test that
    only checks the string would keep passing if the command stopped working,
    so these run it.
    """

    def run_restore(self, command):
        done = subprocess.run(shlex.split(command), cwd=self.repo, env=ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_branch_command_brings_back_a_reset_commit(self):
        self.commit("a.txt", "first")
        lost = self.commit("a.txt", "the one I reset away")
        self.git("reset", "--hard", "HEAD~1")

        row = git_lost.find(self.repo)["lost_commits"][0]
        self.assertEqual(row["sha"], lost)
        self.run_restore(row["restore"])

        self.assertEqual(self.git("rev-parse", "recover/%s" % row["short"]).strip(), lost)
        self.assertEqual(self.git("show", "--format=%s", "--name-only", lost).splitlines()[0],
                         "the one I reset away")

    def test_the_branch_command_brings_back_a_deleted_branch(self):
        self.commit("a.txt", "first")
        self.git("checkout", "-b", "feature")
        lost = self.commit("feature.txt", "work on a branch I deleted")
        self.git("checkout", "main")
        self.git("branch", "-D", "feature")

        row = [row for row in git_lost.find(self.repo)["lost_commits"] if row["sha"] == lost][0]
        self.run_restore(row["restore"])
        self.assertEqual(self.git("rev-parse", "recover/%s" % row["short"]).strip(), lost)

    def test_one_branch_brings_back_a_whole_dropped_chain(self):
        """A reset that drops five commits is one command, not five.

        A branch makes everything behind its commit reachable, so the branch at
        the top of a dropped chain restores the chain in the order it was
        written. That is a claim about what the printed line does, so this runs
        it and then reads the commits behind the branch.
        """
        self.commit("base.txt", "base")
        lost = [self.commit("f%d.txt" % number, "commit number %d" % number)
                for number in range(1, 6)]
        self.git("reset", "--hard", "HEAD~5")

        rows = git_lost.find(self.repo)["lost_commits"]
        self.assertEqual({row["restore"] for row in rows}, {rows[0]["restore"]},
                         [row["restore"] for row in rows])
        self.assertEqual(rows[0]["covers"], 5)
        self.assertEqual([row["covered_by"] for row in rows[1:]], [rows[0]["sha"]] * 4)

        self.run_restore(rows[0]["restore"])
        back = self.git("rev-list", "recover/%s" % rows[0]["short"]).split()
        self.assertEqual(back[:5], list(reversed(lost)))

    def test_the_stash_apply_command_restores_the_content(self):
        self.commit("a.txt", "base")
        with open(os.path.join(self.repo, "a.txt"), "a", encoding="utf-8") as handle:
            handle.write("work I stashed\n")
        self.git("stash", "push", "-q")
        self.git("stash", "drop", "-q")

        stashes = [row for row in git_lost.find(self.repo)["lost_commits"]
                   if row["kind"] == "stash"]
        self.run_restore(stashes[0]["restore"])
        with open(os.path.join(self.repo, "a.txt"), encoding="utf-8") as handle:
            self.assertIn("work I stashed", handle.read())


class TheCause(RepoCase):
    """What the tool says you did to lose the commit.

    The reflog records the value a ref had after each operation, so the
    operation that abandoned a commit is the entry above the one that still
    names it. That is a fact in the file. Where there is no such entry the tool
    has to say nothing: naming a likely cause is worse than naming none.
    """

    def cause_of(self, sha):
        result = git_lost.find(self.repo)
        for row in result["lost_commits"]:
            if row["sha"] == sha:
                return row["cause"]
        return "not listed"

    def test_a_reset_is_named(self):
        self.commit("a.txt", "first")
        lost = self.commit("b.txt", "the paragraph I spent an hour on")
        self.git("reset", "--hard", "HEAD~1")
        self.assertEqual(self.cause_of(lost), "a reset moved main off it")

    def test_an_amend_is_named(self):
        lost = self.commit("a.txt", "before amend")
        self.git("commit", "--amend", "-m", "after amend", date=RECENT)
        self.assertEqual(self.cause_of(lost), "main was amended on top of it")

    def test_a_rebase_is_named(self):
        self.commit("a.txt", "first")
        dropped = self.commit("b.txt", "the one the rebase drops")
        tip = self.commit("c.txt", "third")
        self.git("rebase", "--onto", "HEAD~2", "HEAD~1")
        self.assertEqual(self.cause_of(tip), "a rebase of main left it behind")
        # The middle commit has no reflog entry of its own: the branch moved
        # once, at the end. Being inside the history that rebase replaced is
        # all the reflog can say, so that is all the tool says.
        self.assertEqual(self.cause_of(dropped), "it was in the history the rebase replaced")

    def test_a_commit_made_on_a_detached_head_is_named(self):
        # The checkout that leaves it is in the HEAD reflog with the sha it
        # moved off, so this is a fact rather than an inference.
        self.commit("a.txt", "on main")
        self.git("checkout", "-q", "--detach")
        orphan = self.commit("b.txt", "made on a detached head")
        self.git("checkout", "-q", "main")
        self.assertEqual(self.cause_of(orphan), "a checkout left it behind")

    def test_a_commit_with_no_reflog_entry_gets_no_cause(self):
        # A ref created and deleted again leaves the commit unreachable and
        # leaves no reflog entry anywhere, which is the case the tool must stay
        # silent about.
        self.commit("a.txt", "on main")
        tree = self.git("rev-parse", "HEAD^{tree}").strip()
        orphan = self.git("commit-tree", tree, "-m", "made without a branch").strip()
        self.git("update-ref", "refs/heads/temp", orphan)
        self.git("update-ref", "-d", "refs/heads/temp")
        self.assertEqual(self.cause_of(orphan), None)

    def test_the_cause_is_printed_above_the_command(self):
        lost = self.commit("a.txt", "the only commit")
        self.git("commit", "--amend", "-m", "renamed", date=RECENT)
        code, out = self.run_tool(self.repo)
        self.assertEqual(code, 1)
        self.assertIn("lost by: main was amended on top of it", out)
        self.assertIn("git diff %s main" % lost[:8], out)

    def test_a_rebase_advice_does_not_tell_you_to_reapply_blindly(self):
        self.commit("a.txt", "first")
        dropped = self.commit("b.txt", "the one the rebase drops")
        self.commit("c.txt", "third")
        self.git("rebase", "--onto", "HEAD~2", "HEAD~1")
        code, out = self.run_tool(self.repo)
        self.assertIn("check", out)
        self.assertIn("one operation dropped all of these", out)
        self.assertNotIn("cherry-pick %s" % dropped[:8], out)

    def test_a_force_move_is_named_and_its_command_runs(self):
        self.commit("a.txt", "first")
        self.git("checkout", "-q", "-b", "work")
        lost = self.commit("b.txt", "the commit I want back")
        self.git("checkout", "-q", "main")
        self.git("branch", "-f", "work", "main")
        self.assertEqual(self.cause_of(lost), "work was force-moved off it")

        code, out = self.run_tool(self.repo)
        advice = [line.strip() for line in out.splitlines()
                  if line.strip().startswith("put the branch back:")]
        self.assertEqual(len(advice), 1, out)
        # The advice has to be a command that works. `git branch work <sha>`
        # would fail here, because work still exists; this is the one that
        # moves it back.
        command = advice[0].split("put the branch back:")[1].split("   (")[0].strip()
        done = subprocess.run(shlex.split(command), cwd=self.repo, env=ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.git("rev-parse", "work").strip(), lost)

    def test_a_history_rewrite_is_named(self):
        self.commit("a.txt", "first")
        lost = self.commit("b.txt", "second")
        env = dict(ENV, FILTER_BRANCH_SQUELCH_WARNING="1")
        done = subprocess.run(["git", "-C", self.repo, "filter-branch", "-f",
                               "--msg-filter", "sed s/second/second2/"],
                              env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        # filter-branch parks the old history under refs/original, which is a
        # ref, so the commit is not lost until that ref goes. That is what the
        # rewrite warning is for, so the test removes it the way a prune would.
        self.git("update-ref", "-d", "refs/original/refs/heads/main")
        self.assertEqual(self.cause_of(lost), "a history rewrite of main dropped it")

    def test_the_reflog_line_that_proves_the_cause_is_shown(self):
        self.commit("a.txt", "first")
        lost = self.commit("b.txt", "the paragraph I spent an hour on")
        self.git("reset", "--hard", "HEAD~1")
        code, out = self.run_tool(self.repo)
        self.assertIn("lost by: a reset moved main off it", out)
        # The evidence is printed under the cause, so a reader can check it
        # against the reflog rather than take the tool's word for it.
        self.assertIn("main@{0}: reset: moving to HEAD~1", out)

    def test_the_json_carries_the_cause_and_the_evidence(self):
        self.commit("a.txt", "first")
        lost = self.commit("b.txt", "the one I lost")
        self.git("reset", "--hard", "HEAD~1")
        result = git_lost.find(self.repo)
        row = [item for item in result["lost_commits"] if item["sha"] == lost][0]
        self.assertEqual(row["cause"], "a reset moved main off it")
        self.assertTrue(row["evidence"].startswith("main@{0}: reset: moving to"))

    def test_commits_from_the_same_second_keep_their_order(self):
        # Scripted commits land in the same second, so the timestamp cannot
        # order them. Five commits lost to one reset have to come back newest
        # first, or the list reads as noise.
        self.commit("base.txt", "base")
        for number in range(1, 6):
            self.commit("f%d.txt" % number, "commit number %d" % number)
        self.git("reset", "--hard", "HEAD~5")
        code, out = self.run_tool(self.repo)
        positions = [out.index("commit number %d" % number) for number in range(1, 6)]
        self.assertEqual(positions, sorted(positions, reverse=True), out)

    def test_one_reset_over_five_commits_is_said_once(self):
        self.commit("base.txt", "base")
        for number in range(1, 6):
            self.commit("f%d.txt" % number, "commit number %d" % number)
        self.git("reset", "--hard", "HEAD~5")
        code, out = self.run_tool(self.repo)
        self.assertEqual(out.count("one operation dropped all of these"), 1, out)
        self.assertIn("main@{0}: reset: moving to HEAD~5", out)
        # Said once above the list, not five times inside it.
        self.assertNotIn("lost by:", out)

    def test_a_commit_inside_the_dropped_history_still_gets_the_cause(self):
        self.commit("base.txt", "base")
        for number in range(1, 6):
            self.commit("f%d.txt" % number, "commit number %d" % number)
        self.git("reset", "--hard", "HEAD~5")
        result = git_lost.find(self.repo)
        causes = {row["subject"]: row["cause"] for row in result["lost_commits"]}
        self.assertEqual(causes["commit number 5"], "a reset moved main off it")
        self.assertEqual(causes["commit number 1"],
                         "it was in the history the reset replaced")

class OneBranchPerChain(RepoCase):
    """A dropped chain is one branch command, and a separate loss is not.

    Printing five branches for one reset asks you to run five commands and
    leaves five refs behind, when one branch at the top of the chain brings
    back all of it. The other half of that claim is that two losses that are
    not one chain stay two commands, so the tests below check both.
    """

    def run_restore(self, command):
        done = subprocess.run(shlex.split(command), cwd=self.repo, env=ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_the_text_prints_one_branch_for_a_dropped_chain(self):
        self.commit("base.txt", "base")
        for number in range(1, 6):
            self.commit("f%d.txt" % number, "commit number %d" % number)
        self.git("reset", "--hard", "HEAD~5")

        code, out = self.run_tool(self.repo)
        self.assertEqual(code, 1)
        self.assertEqual(out.count("git branch recover/"), 1, out)
        self.assertIn("this one branch brings back all 5 commits, in order", out)
        self.assertEqual(out.count("nothing to run;"), 4, out)

    def test_a_separate_loss_still_gets_its_own_branch(self):
        self.commit("base.txt", "base")
        self.commit("f1.txt", "reset away one")
        self.commit("f2.txt", "reset away two")
        self.git("reset", "--hard", "HEAD~2")
        self.git("checkout", "-q", "-b", "feature")
        branch_work = self.commit("feature.txt", "work on a branch I deleted")
        self.git("checkout", "-q", "main")
        self.git("branch", "-D", "feature")

        rows = git_lost.find(self.repo)["lost_commits"]
        commands = {row["restore"] for row in rows}
        self.assertEqual(len(commands), 2, [row["restore"] for row in rows])
        for command in commands:
            self.run_restore(command)
        self.assertIn(branch_work, self.git("rev-list", "--all").split())
        self.assertEqual(len(self.git("branch", "--list", "recover/*").splitlines()), 2)

    def test_a_branch_is_never_printed_for_a_commit_that_was_cut_from_the_list(self):
        # A clock that ran backwards puts the parent above its own child, so
        # --limit can cut away the commit a branch was going to be printed for.
        # A branch for a commit nobody can see is worse than no branch, so the
        # chains are worked out again over the rows that survived.
        self.commit("base.txt", "base", date=OLD)
        self.commit("f1.txt", "the one above", date=RECENT)
        self.commit("f2.txt", "the one below", date=OLD)
        self.git("reset", "--hard", "HEAD~2")

        code, out = self.run_tool(self.repo, "--limit", "1")
        self.assertIn("the one above", out)
        self.assertNotIn("the one below", out)
        self.assertNotIn("nothing to run", out)
        self.assertEqual(out.count("git branch recover/"), 1, out)

    def test_the_json_says_which_branch_covers_which_commit(self):
        self.commit("base.txt", "base")
        self.commit("f1.txt", "one")
        self.commit("f2.txt", "two")
        self.git("reset", "--hard", "HEAD~2")

        rows = git_lost.find(self.repo)["lost_commits"]
        self.assertEqual(rows[0]["covers"], 2)
        self.assertIsNone(rows[0]["covered_by"])
        self.assertEqual(rows[1]["covered_by"], rows[0]["sha"])
        self.assertEqual(rows[1]["restore"], rows[0]["restore"])


LABELS = ("still in your reflog:", "lost by:", "look:", "keep:",
          "put it back where it was:", "one operation dropped all of these:")


class TheReadmeExample(RepoCase):
    """Every example block in the README has to be what the tool prints.

    The first screen kept showing output from before the tool named causes,
    for two releases, because nothing read the README. One block was not
    enough to catch the next drift either: a block that stops changing passes
    a comparison with itself. So each scenario in the README has its own block
    and its own scenario here, and a change to the wording of one cause fails
    on that block rather than sliding by.
    """

    LABELS = ("still in your reflog:", "lost by:", "look:", "keep:",
              "put it back where it was:", "see what changed in the amend:",
              "one operation dropped all of these:")

    def example_for(self, cause):
        readme = open(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                   "..", "README.md"), encoding="utf-8").read()
        blocks = [block for block in re.findall(r"```[a-z]*\n(.*?)```", readme, re.S)
                  if "lost by:" in block]
        matches = [block for block in blocks if cause in block]
        self.assertEqual(len(matches), 1,
                         "the README needs exactly one example showing %r" % cause)
        return matches[0]

    def labels_in(self, text):
        return {label for label in self.LABELS
                for line in text.splitlines() if line.strip().startswith(label)}

    def check(self, cause, advice):
        example = self.example_for(cause)
        code, out = self.run_tool(self.repo)
        self.assertIn(cause, out)
        self.assertIn(advice, out)
        self.assertEqual(self.labels_in(example), self.labels_in(out), out)

    def test_the_reset_example_matches_a_real_run(self):
        self.commit("notes.txt", "Start the notes file")
        self.commit("notes.txt", "Add the paragraph I spent an hour on")
        self.git("reset", "--hard", "HEAD~1")
        self.check("a reset moved main off it", "put it back where it was: git reset --hard")

    def test_the_amend_example_matches_a_real_run(self):
        self.commit("report.txt", "Draft the report")
        self.commit("report.txt", "Draft the conclusion")
        self.git("commit", "--amend", "-m", "Draft the conclusion, revised", date=RECENT)
        self.check("main was amended on top of it", "see what changed in the amend: git diff")



def count_tests(suite):
    total = 0
    for item in suite:
        if isinstance(item, unittest.TestSuite):
            total += count_tests(item)
        else:
            total += 1
    return total


class TheReadmeCount(unittest.TestCase):
    """The number of tests in the README has to be the number this suite runs.

    It is the first number a stranger reads on the tests line, and it drifted
    twice while the suite grew underneath it. Adding a test now fails until the
    README says the new number, which is the whole point of writing it down.
    """

    def test_the_readme_states_the_number_of_tests_this_suite_runs(self):
        here = os.path.dirname(os.path.abspath(__file__))
        readme = open(os.path.join(here, "..", "README.md"), encoding="utf-8").read()
        claimed = int(re.search(r"(\d+) tests\.", readme).group(1))
        self.assertEqual(count_tests(unittest.defaultTestLoader.discover(here)), claimed)

class TheScanAtSize(unittest.TestCase):
    """The README says a 2,000-commit repository finishes well under two seconds.

    The size claim was measured once by hand and then written down, which is
    how a performance line stops being true. This builds the repository the
    sentence describes and checks the sentence.
    """

    def test_two_thousand_commits_finish_well_under_two_seconds(self):
        tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, tmp, True)
        repo = os.path.join(tmp, "big")
        os.makedirs(repo)
        self.assertEqual(subprocess.run(["git", "-C", repo, "init", "-q", "-b", "main"],
                                        env=ENV, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE).returncode, 0)

        script = []
        for index in range(2000):
            script.append("commit refs/heads/main")
            script.append("mark :%d" % (index + 1))
            script.append("committer Test <test@example.com> %d +0000" % (1766000000 + index))
            message = "commit %d" % index
            script.append("data %d" % len(message))
            script.append(message)
            if index:
                script.append("from :%d" % index)
            script.append("")
        done = subprocess.run(["git", "-C", repo, "fast-import", "--quiet"],
                              env=ENV, input="\n".join(script) + "\n",
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(subprocess.run(["git", "-C", repo, "reset", "-q", "--hard", "HEAD~20"],
                                        env=ENV, stdout=subprocess.PIPE,
                                        stderr=subprocess.PIPE).returncode, 0)

        started = time.monotonic()
        result = git_lost.find(repo)
        elapsed = time.monotonic() - started
        self.assertEqual(len(result["lost_commits"]), 20)
        self.assertLess(elapsed, 2.0, "2,000 commits took %.2fs" % elapsed)



class TheDemo(RepoCase):
    """The README says "Run ./demo.sh to watch it happen". This runs it.

    Three separate breakages turned up while the script grew from two
    scenarios to eight: a rebase that conflicted, an option filter-branch does
    not take, and a sed expression the shell split in half. Reading it would
    not have caught any of them, and a demo that stops halfway is worse than no
    demo, because it is the first thing anyone runs.
    """

    def run_demo(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        done = subprocess.run(["sh", "demo.sh"], cwd=root, env=ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr[-2000:])
        return done.stdout

    def test_the_demo_runs_and_shows_every_cause(self):
        out = self.run_demo()
        # Every cause the tool can name is in the demo, taken from the rules
        # themselves so a seventh cause cannot be added without showing it.
        for code, _, template in git_lost.CAUSE_RULES:
            marker = max((piece.strip() for piece in template.split("%s")), key=len)
            self.assertIn(marker, out, "the demo does not show the %s cause" % code)
        self.assertIn("git stash apply", out)
        self.assertIn("no reflog entry", out)
        self.assertIn("Made without a branch", out)


class TheLookCommand(RepoCase):
    """`look:` is supposed to show you the commit. For a merge, git shows nothing.

    git show prints no diff for a merge commit, so the plain command would print
    the message and no changes at all, which reads as an empty commit. The test
    runs the printed command and checks the work the merge brought in is in its
    output, then checks the plain command really does not show it.
    """

    def test_a_merge_gets_a_look_command_that_shows_something(self):
        self.commit("a.txt", "base")
        self.git("checkout", "-q", "-b", "feature")
        self.commit("b.txt", "feature work")
        self.git("checkout", "-q", "main")
        self.commit("c.txt", "main work")
        self.git("merge", "-q", "--no-ff", "feature", "-m", "Merge the feature branch")
        self.git("reset", "--hard", "HEAD~1")

        row = git_lost.find(self.repo)["lost_commits"][0]
        self.assertTrue(row["merge"], row)
        code, out = self.run_tool(self.repo)
        look = [line.split("look:", 1)[1].strip() for line in out.splitlines()
                if line.strip().startswith("look:")][0]
        done = subprocess.run(shlex.split(look), cwd=self.repo, env=ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("b.txt", done.stdout)

        plain = subprocess.run(["git", "-C", self.repo, "show", row["sha"]], env=ENV,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertNotIn("b.txt", plain.stdout)


class TheStashLookCommand(RepoCase):
    """A stash commit has two or three parents, but it is not a merge.

    Reading the parent count alone labelled a dropped stash a merge and told
    the reader that plain git show prints no diff, which is not true of a
    stash: it prints a combined diff of the tree and the index, which is not
    the change anyone wants to read. The test runs the printed command and
    checks it shows the change itself.
    """

    def test_a_stash_gets_a_look_command_that_shows_the_change(self):
        self.commit("a.txt", "base")
        with open(os.path.join(self.repo, "a.txt"), "a", encoding="utf-8") as handle:
            handle.write("the paragraph I was not sure about\n")
        self.git("stash", "push", "-q", "-m", "the paragraph I was not sure about")
        self.git("stash", "drop", "-q")

        row = git_lost.find(self.repo)["lost_commits"][0]
        self.assertEqual(row["kind"], "stash")
        self.assertFalse(row["merge"], row)

        code, out = self.run_tool(self.repo)
        self.assertNotIn("a merge, so plain git show", out)
        look = [line.split("look:", 1)[1].strip() for line in out.splitlines()
                if line.strip().startswith("look:")][0]
        done = subprocess.run(shlex.split(look), cwd=self.repo, env=ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("+the paragraph I was not sure about", done.stdout)
        self.assertNotIn("diff --cc", done.stdout)


class Since(RepoCase):
    """--since narrows what is listed. The branch command still restores the rest.

    Counting only the rows on screen said "brings back both" for a command that
    restored five, so someone looking at recent damage would have got three
    older commits back without being told. The count is over every lost commit,
    and the note says how many of them are outside the window.
    """

    def stamp(self, hours_ago):
        when = datetime.now(timezone.utc) - timedelta(hours=hours_ago)
        return when.strftime("%Y-%m-%dT%H:%M:%S+0000")

    def test_since_counts_the_commits_the_branch_actually_brings_back(self):
        self.commit("base.txt", "base", date=self.stamp(800))
        for number in range(1, 4):
            self.commit("old%d.txt" % number, "old %d" % number, date=self.stamp(700))
        for number in range(4, 6):
            self.commit("new%d.txt" % number, "new %d" % number, date=self.stamp(1))
        self.git("reset", "--hard", "HEAD~5")

        code, out = self.run_tool(self.repo, "--since", "1d")
        self.assertEqual(code, 1)
        self.assertNotIn("old 1", out)
        self.assertIn("this one branch brings back all 5 commits, in order, and 3 of them "
                      "are older than --since", out)

        command = [line.split("keep:", 1)[1].strip() for line in out.splitlines()
                   if line.strip().startswith("keep:  git branch")][0]
        done = subprocess.run(shlex.split(command), cwd=self.repo, env=ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        # base plus the five commits the branch really brings back
        self.assertEqual(self.git("rev-list", "--count", command.split()[2]).strip(), "6")

    def test_without_since_the_note_does_not_mention_the_window(self):
        self.commit("base.txt", "base")
        self.commit("f1.txt", "one")
        self.commit("f2.txt", "two")
        self.git("reset", "--hard", "HEAD~2")
        code, out = self.run_tool(self.repo)
        self.assertIn("this one branch brings back both commits, in order", out)
        self.assertNotIn("--since", out)


class TheAdviceWhenYouHaveMoved(RepoCase):
    """The advice is read later, from wherever you happen to be standing.

    Both lines assumed you had not moved: a reset's `git reset --hard` moves
    whichever branch you are on now, which is the wrong one as soon as you
    switch, and an amend's `git diff <sha> HEAD` compares against whatever you
    are on rather than the branch the amend happened on. The first one is the
    dangerous one, because running it drops the tip of a branch that had
    nothing to do with the loss.
    """

    def command_after(self, out, label):
        line = [line for line in out.splitlines() if label in line][0]
        return line.split(label, 1)[1].split("   (")[0].strip()

    def run_command(self, command):
        done = subprocess.run(shlex.split(command), cwd=self.repo, env=ENV,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_a_reset_is_undone_on_the_branch_that_was_reset(self):
        self.commit("a.txt", "base")
        self.git("checkout", "-q", "-b", "work")
        lost = self.commit("b.txt", "the work I want back")
        self.git("reset", "--hard", "HEAD~1")
        self.git("checkout", "-q", "main")
        main_before = self.git("rev-parse", "main").strip()

        code, out = self.run_tool(self.repo)
        self.assertNotIn("git reset --hard %s" % lost[:8], out)
        self.assertIn("git branch -f work %s" % lost[:8], out)
        self.assertIn("you are on main, so a reset here would move the wrong branch", out)

        self.run_command(self.command_after(out, "put work back where it was:"))
        self.assertEqual(self.git("rev-parse", "work").strip(), lost)
        self.assertEqual(self.git("rev-parse", "main").strip(), main_before)

    def test_an_amend_is_diffed_against_the_branch_it_happened_on(self):
        self.commit("a.txt", "base")
        self.git("checkout", "-q", "-b", "work")
        self.commit("b.txt", "draft the conclusion")
        lost = self.git("rev-parse", "HEAD").strip()
        with open(os.path.join(self.repo, "b.txt"), "a", encoding="utf-8") as handle:
            handle.write("a line the amend added\n")
        self.git("add", "b.txt")
        self.git("commit", "-q", "--amend", "-m", "draft the conclusion, revised", date=RECENT)
        self.git("checkout", "-q", "main")

        code, out = self.run_tool(self.repo)
        self.assertIn("git diff %s work" % lost[:8], out)
        self.assertIn("a line the amend added", self.run_command(self.command_after(out, "see what changed in the amend:")))


class TheHeader(RepoCase):
    """The header exists to say where you are.

    A bare repository has no work tree for --show-toplevel to name, so the tool
    printed the "." it was handed: it declined to answer the one question the
    first line is for.
    """

    def test_a_bare_repository_is_named_by_its_path(self):
        self.commit("a.txt", "first")
        self.commit("a.txt", "second")
        bare = os.path.join(self.tmp, "bare.git")
        subprocess.run(["git", "clone", "-q", "--bare", self.repo, bare], env=ENV,
                       stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        # the bare clone has main at the newest commit; move it back so the
        # header is printed over a repository with something in it
        subprocess.run(["git", "-C", bare, "update-ref", "refs/heads/main", "HEAD~1"],
                       env=ENV, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

        # the case that broke: you are standing in the bare repository
        here = os.getcwd()
        os.chdir(bare)
        try:
            code, out = self.run_tool()
        finally:
            os.chdir(here)
        self.assertEqual(code, 1, out)
        self.assertIn("git-lost: %s (main)" % bare, out)


class TheTreeState(RepoCase):
    """A reset --hard takes uncommitted work with it, and nothing brings it back.

    The tool can see the tree when it scans and the reader runs the command
    later, from a tree the tool cannot see, so the warning has to be printed
    when there is something to warn about.
    """

    def lose_one_with_a_dirty_tree(self):
        self.commit("a.txt", "first")
        self.commit("a.txt", "second")
        self.git("reset", "--hard", "HEAD~1")

    def test_uncommitted_work_is_named_when_the_tree_has_some(self):
        self.lose_one_with_a_dirty_tree()
        with open(os.path.join(self.repo, "notes.txt"), "w", encoding="utf-8") as handle:
            handle.write("half-written\n")
        code, out = self.run_tool(self.repo)
        self.assertIn("and the uncommitted changes in your tree right now", out)

    def test_a_clean_tree_gets_no_such_warning(self):
        self.lose_one_with_a_dirty_tree()
        code, out = self.run_tool(self.repo)
        self.assertIn("put it back where it was: git reset --hard", out)
        self.assertNotIn("uncommitted changes", out)


class Arguments(RepoCase):
    def test_not_a_repository_exits_two(self):
        code, _ = self.run_tool(self.tmp)
        self.assertEqual(code, 2)

    def test_bad_since_exits_two(self):
        self.commit("a.txt", "first")
        code, _ = self.run_tool(self.repo, "--since", "5x")
        self.assertEqual(code, 2)

    def test_bad_limit_exits_two(self):
        self.commit("a.txt", "first")
        code, _ = self.run_tool(self.repo, "--limit", "many")
        self.assertEqual(code, 2)

    def test_unknown_option_exits_two(self):
        code, _ = self.run_tool(self.repo, "--restore-everything")
        self.assertEqual(code, 2)

    def test_help_exits_zero(self):
        code, out = self.run_tool("--help")
        self.assertEqual(code, 0)
        self.assertIn("git-lost", out)

    def test_json_output_has_the_documented_shape(self):
        self.commit("a.txt", "first")
        self.commit("a.txt", "second")
        self.git("reset", "--hard", "HEAD~1")

        code, out = self.run_tool(self.repo, "--json")
        self.assertEqual(code, 1)
        import json
        payload = json.loads(out)
        self.assertEqual(sorted(payload), ["branch", "counts", "dangling_blobs", "error",
                                           "lost_commits", "reachable_commits", "repo", "truncated"])
        row = payload["lost_commits"][0]
        for field in ("sha", "short", "date", "subject", "kind", "reflog", "restore"):
            self.assertIn(field, row)


class SinceParsing(unittest.TestCase):
    def test_relative_units(self):
        now = datetime.now(timezone.utc)
        for spec, seconds in (("90s", 90), ("30m", 1800), ("2h", 7200), ("3d", 259200), ("2w", 1209600)):
            parsed = git_lost.parse_since(spec)
            self.assertAlmostEqual((now - parsed).total_seconds(), seconds, delta=5)

    def test_absolute_date(self):
        parsed = git_lost.parse_since("2026-12-01")
        self.assertEqual(parsed, datetime(2026, 12, 1, tzinfo=timezone.utc))

    def test_junk_raises(self):
        for spec in ("5x", "yesterday", "12/01/2026", ""):
            with self.assertRaises(ValueError):
                git_lost.parse_since(spec)


class TheDependencies(unittest.TestCase):
    """The README says "No dependencies". This checks the sentence.

    A third-party import would only show up when someone ran the tool on a
    machine without that package, which is the worst possible time to find out.
    """

    def test_it_is_one_file(self):
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        modules = sorted(name for name in os.listdir(root) if name.endswith(".py"))
        self.assertEqual(modules, ["git_lost.py"])

    def test_it_imports_only_the_standard_library(self):
        import ast
        import sys
        if not hasattr(sys, "stdlib_module_names"):
            self.skipTest("sys.stdlib_module_names arrived in Python 3.10")
        root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
        tree = ast.parse(open(os.path.join(root, "git_lost.py"), encoding="utf-8").read())
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                names.add(node.module.split(".")[0])
        outside = sorted(name for name in names if name not in sys.stdlib_module_names)
        self.assertEqual(outside, [])


if __name__ == "__main__":
    unittest.main()
