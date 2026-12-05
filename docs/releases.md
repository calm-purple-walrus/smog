# Releases

Each squash merge to `main` starts CI. When CI succeeds, the Release workflow
creates a shared Git tag and GitHub release for the tested commit. The workflow
uses GitHub's generated release notes. It does not publish to PyPI or change files
on `main`.

## Version numbers

The commit that introduces the Release workflow is `0.1.0`. Each subsequent
squash merge increments that version:

- Compatible features, fixes, documentation, and other changes increment the patch:
  `0.2.3` becomes `0.2.4`.
- A declared breaking change increments the minor and resets the patch:
  `0.2.3` becomes `0.3.0`.

Versions remain `0.x.y`. The Git tag identifies the released source for the
Smog core and all its plugins. The Python package metadata remains at its existing version; use the
Git tag or full commit hash to select a release when installing from GitHub.

## Pull requests

Use a conventional PR title, such as `feat: add a measurement`,
`fix(rs): handle an empty function`, or `docs: explain scores`. Configure squash
merges to use the PR title as the commit title.

Mark a breaking change with `!`, for example `feat(api)!: rename Score.factor`.
A `BREAKING CHANGE: description` footer in the squash commit also declares a
breaking change. Use the title form when possible so the declaration is visible
before merge.

CI validates the PR title. In the repository settings, the administrator must:

- Require pull requests for `main` and disable direct and force pushes.
- Require the `Conventional PR title` and `Tests and packages` status checks.
- Enable only squash merges and use the PR title as the default squash commit
  title.

No release pull request or separate release bot is needed.

## Retries and overlapping runs

Each commit's version is calculated from Git history, starting at the commit
that added `.github/workflows/release.yml`. CI completion order does not affect
the number. If an older CI run finishes late, it still creates the tag for its
own tested commit. A commit whose CI fails has no release until a rerun succeeds;
its number is not reused for another commit.

A retry reuses an existing tag and creates only a missing GitHub release.
Existing releases are left unchanged. GitHub selects the latest release using
its date-and-version rule, so the workflow does not force a delayed release to
become latest. Release tags must not be moved or reused.

To inspect the version calculation locally without publishing anything:

```sh
python scripts/release.py plan "$(git rev-parse HEAD)"
```

This uses the release tags in the local clone. Fetch tags before comparing the
result with GitHub. `publish` is reserved for the release workflow.
