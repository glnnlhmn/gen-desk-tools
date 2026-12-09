<!-- Path: docs/WORKFLOW_AND_GIT_PRACTICES.md -->
# Workflow & Git Practices (`v1.1.0`)

Operational playbook for day-to-day development, pull request discipline, versioning, and Windows/Google Drive workspace hygiene in **GenDesk Tools** (`gen-desk-tools`).

## 1. Issue-to-PR Lifecycle

All codebase updates flow through scoped GitHub issues, focused feature branches, and verified pull requests rather than direct pushes to `main`:

1. **Scope a small slice:** Open or select a focused GitHub issue (`feat`, `fix`, `refactor`, `docs`, or `test`) with clear acceptance criteria. Attach the target **Milestone** (such as `v1.1.0`) to the **issue only**—never to the pull request—so GitHub's milestone progress bar tracks issue completion accurately.

2. **Cut a dedicated branch from `main`:**

   ```bash
   git checkout main && git pull origin main
   git checkout -b <type>/<short-kebab-summary>
   ```

   Keep branches narrow so commits stay frequent, diffs stay easy to review, and rollbacks stay painless.

3. **Ingest changes safely (`gd-import` / `gsi`):** Stage generated files with Line-1 routing headers (`# Path: ...` or `<!-- Path: ... -->`) in the shared downloads directory and relocate them into the repository via `gd-import --project gen-desk-tools -v` so protected domains receive automatic Safe Backups.

4. **Run the full local verification gate before pushing:**

   ```bash
   ruff format --check src/ tests/
   ruff check src/ tests/
   mypy src/ tests/
   pytest -v --cov=gen_desk_tools --cov-branch --cov-fail-under=100
   radon cc src/gen_desk_tools -s -a -n C
   ```

5. **Sync package READMEs if code exports or versions changed:**

   ```bash
   gd-readme --project gen-desk-tools --scope gdt -v
   ```

6. **Open the PR & verify CI:** Push the branch, open a PR targeting `main` with `Closes #<issue>` in the body, apply matching labels (without a Milestone), self-review the diff, and wait for both `ubuntu-latest` and `windows-latest` CI jobs to turn green.

7. **Merge & clean up branches immediately:** Merge into `main`, delete the remote branch on GitHub, prune stale refs locally, and delete the local feature branch:

   ```bash
   git checkout main && git pull origin main
   git fetch --prune
   git branch -d <type>/<short-kebab-summary>
   ```

## 2. Commit & Versioning Conventions

### Conventional Commits

Use concise, scoped Conventional Commit messages that describe *why* and *what* changed:

* `feat(<scope>): ...` — New user-facing CLI flags, tools, or capabilities
* `fix(<scope>): ...` — Bug fixes, cross-platform edge handling, or contract repairs
* `refactor(<scope>): ...` — Structural decomposition or complexity reduction with unchanged behavior
* `test(<scope>): ...` — New test suites, Hypothesis properties, or rare-edge coverage
* `docs(<scope>): ...` — Guides, architecture notes, and regenerated package `README.md` files
* `chore(<scope>): ...` — Dependency, CI, or workspace maintenance

### PEP 440 Build Numbering

* Package and module `__version__` strings follow `X.Y.Z` for tagged releases and `X.Y.Z+build.<N>` during active milestone iteration (for example, `1.0.2+build.4` leading into `1.1.0`).
* Bump `__version__` whenever a module's behavior, CLI contract, or public interface changes so `gd-readme` and telemetry reports reflect the updated build.

## 3. Windows & Google Drive Workspace Hygiene

Because the local workspace lives inside a Google Drive-synced path on Windows (`G:\My Drive\gen-desk-tools`) and runs under Git Bash:

* **Pause Google Drive sync before file/Git mutations:** Always pause Google Drive desktop sync before running `gd-import` (`gsi`), `gd-backup`, `gd-readme`, `pip install -e .`, `git checkout`, `git pull`, or `git merge`. Background sync indexing can hold transient file locks on `.git/index.lock` or newly written files.
* **Resume Google Drive sync after completion:** Once Git operations and verification commands finish cleanly, resume Google Drive sync so cloud backup stays current.
* **Keep `.git/index.lock` free of external editors:** Avoid running automated background linters or IDE indexers against `.git/` while staging or switching branches, and never stage temporary scratch files (`__pycache__/`, `.pytest_cache/`, `.coverage`, `htmlcov/`) into commits.