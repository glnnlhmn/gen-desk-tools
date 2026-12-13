<!-- Path: .github/pull_request_template.md -->
Closes #

## Summary
<!-- Concise overview of what this PR changes and why. -->

## Changes
- 

## Related Issues & Cross-Repo Notes
<!-- Optional: link related issues/PRs across gen-desk, gen-desk-admin, gen-desk-tools, or crisp-ci. -->

## Verification Checklist
- [ ] `ruff format --check src/ tests/` passes (0 diffs)
- [ ] `ruff check src/ tests/` passes (0 errors)
- [ ] `mypy src/ tests/` passes (0 errors)
- [ ] `pytest --cov=gen_desk_tools --cov-branch --cov-fail-under=100` passes
- [ ] `radon cc src/gen_desk_tools -n C` passes (0 Grade C+ functions)
- [ ] Package READMEs and docs updated (if applicable)
