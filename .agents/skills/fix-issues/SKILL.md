---
name: fix-issues
description: Fix gwf-utilization GitHub issues in order. Select a bounded queue, implement and validate each fix, and deliver through linked PRs and protected squash merges when requested.
---

# Fix gwf-utilization issues

Read the [contribution policy](../../../.github/CONTRIBUTING.md) and
[test workflow](../../../.github/workflows/tests.yml). Use
`--repo micknudsen/gwf-utilization` for GitHub CLI commands. Match the user's
requested delivery scope. A local fix can end with verified changes in the
workspace. An end-to-end request to deliver issues includes branch pushes,
opening linked PRs, CI repairs, and protected squash merges. A question about
the process or a skill edit leaves the queue untouched.

## Select the queue

1. Use the issues the user named, in the requested order where dependencies
   permit. For a request to pick open issues, snapshot the open issues, then
   prioritize actionable bugs and items labeled `easy fix`. Follow any
   maintainer priorities and use issue number to break ties. Treat `question`
   issues as requiring a concrete change request before implementing. Apply
   any requested count to actionable issues.
2. Read each issue's body, comments, dependencies, and linked PRs. Record
   acceptance criteria and blockers. Preserve another contributor's active
   work and reuse a matching PR for an authorized resume. Announce the selected
   queue for a multi-issue run and work through it one issue at a time.

## Deliver each issue

1. Confirm the issue is still open and the acceptance criteria still apply.
   Start a focused branch from current `origin/master` for PR delivery. Use an
   isolated worktree if needed to preserve unrelated edits. Reproduce the
   reported behavior when practical and add regression coverage when existing
   tests would miss the failure.
2. Run the relevant checks from CI, including `ruff check .`,
   `ruff format --check .`, `pytest` and `git diff --check` as applicable.
   Record the commands and results. For a compatibility issue, exercise the
   reported gwf version through the affected entry point where possible.
3. If PR delivery is in scope, push the branch and open a PR against `master`
   with `Fixes #NUMBER`, the behavior change, and validation evidence. Reuse a
   verified matching PR on resume.
4. Watch CI for the current PR head. For a failure, inspect job logs, correct
   the cause within issue scope, rerun focused checks, and push the repair.
   Retry a demonstrably transient infrastructure failure once. Report a
   blocker when a failure repeats without new evidence for a correction.
5. For merge delivery, check the effective GitHub rules and update the PR
   branch with current `master` as needed. Verify all required checks pass
   on that head, then run
   `gh pr merge NUMBER --squash --match-head-commit SHA --repo micknudsen/gwf-utilization`.
   Recheck the checks if the head changes. Verify the PR merged into `master`
   and the issue closed. Check the resulting commit's applicable CI if it
   runs. If closure failed, report it or close the issue with the verified PR
   link when issue closure is authorized.

For a multi-issue run, keep a progress record under the ignored
`build/fix-issues/` directory. Record the original queue, CI and PR links,
verified head and merge commits, and specific blockers. Verify this record
against GitHub before resuming. Continue with independent issues when one is
blocked. For a shared blocker such as GitHub access or broken master CI,
preserve the open PRs and report what prevents further delivery. Report each
issue's outcome and any checks still pending.
