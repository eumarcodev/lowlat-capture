# Contributing

Thanks for helping. Everything here is MIT unless a folder has its own `LICENSE`.

## Branches (gitflow)

- `main`: released code only. Every merge is tagged `vX.Y.Z` (SemVer).
- `develop`: integration branch. **Open pull requests against `develop`.**
- `feature/<short-name>`: new work, branched from `develop`.
- `release/X.Y.Z`: release preparation, branched from `develop`, merged into `main` and `develop`.
- `hotfix/X.Y.Z`: urgent fix, branched from `main`, merged into `main` and `develop`.

The [git-flow AVH](https://github.com/petervanderdoes/gitflow-avh) commands work with this layout
(`git flow init -d`, then set `gitflow.branch.master` to `main`).

## Commits

- [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `docs:`,
  `perf:`, `test:`, `build:`, `ci:`, `chore:`.
- Sign off every commit (`git commit -s`). By signing off you certify the
  [Developer Certificate of Origin](https://developercertificate.org/): you wrote the change or
  have the right to submit it under the project's licence.

## Pull requests

- CI must be green (build + tests on Windows).
- A change that claims a latency improvement must include `lowlat-probe` results before and after,
  on the same PC, port and settings (see [docs/measurement.md](docs/measurement.md)).
- Keep pull requests small and focused.

## Code style

C++20, MSVC `/W4 /permissive-`, no warnings in new code. 4-space indent, see `.editorconfig`.
Code, comments and commit messages in English.

## Reporting a capture card

Use the "Capture card report" issue template and attach the output of
`tools/usb-probe/uvcdump.ps1` and `uvcparse.py`.
