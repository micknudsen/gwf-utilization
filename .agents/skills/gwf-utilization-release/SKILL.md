---
name: gwf-utilization-release
description: Prepare and publish a requested gwf-utilization release. Propose release notes for approval, then deliver through a protected version PR, tag-triggered Conda publication, and a GitHub Release.
---

# Release gwf-utilization

Read the [contribution policy](../../../.github/CONTRIBUTING.md) and
[publish workflow](../../../.github/workflows/publish.yml). Use
`--repo micknudsen/gwf-utilization` for GitHub CLI commands.

## Propose release notes

1. Confirm the requested version and release type. Fetch `origin/master` and
   tags and inspect existing GitHub releases and the Conda channel. If the
   requested version already exists, verify its source and publication state
   before deciding whether delivery is complete or needs to resume.
2. Compare the latest published release with the candidate on `origin/master`.
   Propose notes covering user-visible changes, compatibility, and relevant
   fixes. State the candidate commit and distinguish checks already run from
   checks planned for the release.
3. Present the notes for agreement. Explain that approval covers the version
   PR, protected squash merge, tag push, Conda upload by Actions, and GitHub
   Release. Wait for that approval before starting delivery. For a planning or
   documentation request, stop at the requested deliverable.

## Deliver the approved release

1. Recheck the candidate and remote release state. If the shipped changes or
   substantive notes have changed, present the revised notes for approval.
   Prepare a focused branch from current `origin/master`. Use a separate
   worktree when the current one contains unrelated edits.
2. Run `python tools/set_version.py VERSION` with the approved version without
   the leading `v`. It updates the Python metadata, Conda recipe, and
   `gwf_utilization.__version__` together. Review the diff and run
   `ruff check .`, `ruff format --check .`, and `pytest` in the repository's
   development environment. Reuse an existing preparation PR that matches the
   release, or reuse the verified master commit if the metadata is already
   correct.
3. If a PR is needed, target `master`. Wait for every required check on the
   current PR head with the branch up to date. Squash-merge with
   `gh pr merge NUMBER --squash --match-head-commit SHA --repo micknudsen/gwf-utilization`
   and verify the resulting merge commit on `master`.
4. Check for the remote `vVERSION` tag again before pushing. If absent, create
   an annotated tag at the verified release commit and push only that tag to
   `origin` using authenticated Git. Reuse an existing tag only when its peeled
   commit matches the verified release source. Report a tag conflict and
   preserve the existing tag.
5. Find the tag-triggered `publish.yml` run by tag and commit and watch it
   through the pytest gate, Conda build and smoke test, and upload. Verify that
   the exact version is available from `micknudsen`, for example with
   `conda search --override-channels -c micknudsen "gwf-utilization=VERSION"`.
   On failure, inspect logs and channel state before retrying. Retry a transient
   failed job once when the upload has not already happened. If tagged source
   needs a fix or publication state conflicts with the run, preserve the tag
   and report what needs resolution.
6. Publish the GitHub Release for the existing tag with the agreed notes using
   `gh release create TAG --verify-tag --notes-file FILE`, or finish a matching
   draft. Set prerelease status when the user requested it. Verify the release
   URL and tag, and report them with the source commit, Actions run, and Conda
   version. Recheck remote state before resuming any interrupted step.
