---
name: release
description: Prepare a release of the project. Use when asked to release, publish or tag a version.
---

# Prepare a release

The release itself is a human decision: you prepare it and report; a human
merges the release pull request or pushes the tag.

1. In the main checkout, on the default branch, run `pixi run release-check`.
   Done when it prints "Ready to release".
2. With release-please (a `release-please-config.json` exists): find the open
   release pull request with `gh pr list --search "release in:title"`. Compare
   its changelog with `git log --oneline <last tag>..HEAD`: every merged
   `feat` and `fix` is listed, under the right version bump (`!` means major).
3. Without release-please: list the changes since the last tag the same way and
   propose the next version number with its reason.
4. Report the version, the list of changes and anything missing from the
   changelog. Done when the report names one version and every change since the
   last tag.
