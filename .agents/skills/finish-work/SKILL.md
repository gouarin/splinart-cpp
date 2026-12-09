---
name: finish-work
description: Finish a change and open its pull request. Use when the work on a branch is done, or when asked to open a pull request.
---

# Finish a change

1. Commit with a Conventional Commits message: `type(scope): summary`,
   imperative, lower case. The message describes the code, never who wrote it;
   when the `commit-msg` hook refuses an agent trailer, remove the line and
   commit again.
2. Choose the pull request title, in the same format, then run
   `pixi run pr-finish --title "<title>"`. On a failure, fix its cause and run
   it again: the git hooks always run. Done when it prints "Ready".
3. Write the description in the repository's template
   (`.github/pull_request_template.md` when it exists): the problem, the change,
   and the evidence that it is right. It speaks about the code only.
4. Push the branch and open the pull request with
   `gh pr create --title "<title>" --body-file <file>`. Done when
   `gh pr checks --watch` ends green; a red check is part of this step.
5. A human reviews and merges. Once `gh pr view` shows it merged, from the main
   checkout: `git worktree remove worktree/<branch>`, `git branch -D <branch>`,
   `git pull`.
