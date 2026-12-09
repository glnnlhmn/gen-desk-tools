# Release & Milestone Checklist

## 1. Milestone Planning
- [ ] Create GitHub Milestone (`vX.Y.Z`) and attach it to **Issues only** (never PRs).
- [ ] Frame every issue around Problem, Impact, Target Area, and Acceptance Criteria.
- [ ] Group issues into sequenced PRs in the planning workbook.

## 2. Pre-Release Verification
- [ ] All milestone issues closed via merged PRs.
- [ ] Bump `pyproject.toml` version to `X.Y.Z` and versioned modules/tests to `X.Y.Z+build.1`.
- [ ] Run `gd-readme --sync-manifest -f` (preserving hand-authored package root `README.md`).
- [ ] Update root `README.md` and `docs/CODE_QUALITY.md` with fresh telemetry.
- [ ] Local and GitHub Actions CI gates green (Ruff, Mypy, 100% branch coverage, 0 Radon C+).

## 3. Tag & Archive
- [ ] Sync local `main` (`git checkout main && git pull origin main`).
- [ ] Create and push annotated tag: `git tag -a vX.Y.Z -m "Release vX.Y.Z" && git push origin vX.Y.Z`.
- [ ] Close the GitHub Milestone and archive completed planning workbooks.
