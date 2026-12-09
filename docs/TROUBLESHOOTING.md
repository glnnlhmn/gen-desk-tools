<!-- Path: docs/TROUBLESHOOTING.md -->
# Troubleshooting Guide (`v1.1.0`)

Quick reference for diagnosing and resolving common environment, CLI, Git, and Windows/Google Drive issues in **GenDesk Tools** (`gen-desk-tools`).

---

## 1. `gd-*` Command Not Found After Updating `pyproject.toml`

**Symptom:** Running a newly added or renamed console script (such as `gd-readme` or `gd-import`) fails with `bash: gd-<tool>: command not found`, or `pip install --no-build-isolation --no-deps -e .` reports `ModuleNotFoundError: No module named 'setuptools'`.

**Cause:** Editable console script entrypoints inside your virtual environment (`C:\venvs\gen-desk-tools\Scripts\`) are generated when the package is installed in editable mode, and `--no-build-isolation` requires `setuptools` and `wheel` in that environment.

**Fix:**
1. Pause Google Drive sync.
2. Install the build backend if missing and refresh the editable entrypoints:
   ```bash
   pip install setuptools wheel
   pip install --no-build-isolation --no-deps -e .
   which gd-readme
   ```
3. *(Offline fallback)* Invoke any tool directly via its module entrypoint:
   ```bash
   python -m gen_desk_tools.readme_gen --project gen-desk-tools --scope gdt -v
   ```
4. Resume Google Drive sync once finished.

---

## 2. File Locks & `.git/index.lock` Errors on Windows / Google Drive

**Symptom:** `git checkout`, `git pull`, `git merge`, `gd-import`, or `pytest` fails with `PermissionError: [WinError 32] The process cannot access the file because it is being used by another process` or `fatal: Unable to create '.../.git/index.lock': File exists`.

**Cause:** Background Google Drive desktop indexing on `G:\My Drive\gen-desk-tools`—or an unclosed logging `FileHandler` inside a test—is holding a transient lock on the file or `.git/` metadata.

**Fix:**
* **During Git or CLI mutations:** Always **pause Google Drive sync** before running `git`, `pip`, `gd-import`, `gd-backup`, or `gd-readme`, and resume it afterward.
* **Stale `.git/index.lock`:** Confirm no `git` process is still running, remove the stale lock (`rm -f .git/index.lock`), and retry.
* **In unit tests (`tmp_path` cleanup):** Ensure any test that initializes a tool logger detaches and closes `FileHandler` instances (`handler.close()` and `logger.removeHandler(handler)`) in fixture teardown so Windows can delete temporary directories cleanly.

---

## 3. `gd-import` (`gsi`) Skips Staged Files

**Symptom:** `gd-import --project gen-desk-tools -v` reports `Skipping <filename>: Missing valid metadata headers` and leaves the file in your shared downloads directory.

**Cause:** `gd-import` requires a valid destination routing header on **Line 1** of the staged file and refuses to relocate files without an explicit target path.

**Fix:**
1. Verify that Line 1 of the staged file uses one of the supported routing header formats with no blank lines above it:
   * Python / TOML / Shell / YAML: `# Path: src/gen_desk_tools/example.py`
   * Markdown / HTML: `<!-- Path: docs/TROUBLESHOOTING.md -->`
2. Confirm the destination path is relative to the target project root and does not escape the workspace (`..` traversal is blocked).
3. Re-run `gd-import --project gen-desk-tools -v`.

---

## 4. `git pull` or `git merge` Aborts Due to Uncommitted Local Edits

**Symptom:** Git prints `error: Your local changes to the following files would be overwritten by merge` and aborts switching or updating `main`.

**Cause:** Local edits remain uncommitted in your working tree when pulling remote changes or merging a PR branch.

**Fix:**
1. Inspect the local diff to see whether the edits are still needed:
   ```bash
   git diff
   ```
2. **If the changes are already merged on `origin/main` or should be discarded:**
   ```bash
   git checkout -- <file1> <file2>
   git pull origin main
   ```
3. **If the changes belong on a feature branch:** move them to a branch before updating `main`:
   ```bash
   git checkout -b <type>/<branch-name>
   git add <file1> <file2>
   git commit -m "chore(<scope>): preserve local edits"
   git checkout main
   git pull origin main
   ```

---

## 5. Configuration Precedence & Conflicting `--root` / `--project` Flags

**Symptom:** A command fails at startup with a project resolution error, or writes reports/archives to an unexpected directory.

**Cause:** Passing both `--project` and `--root` pointing to different directories is rejected by `core.cli`, or an environment variable (`GDT_CONFIG`) is overriding your default `gen_desk_tools.toml`.

**Fix:**
1. Pass either `--project <kebab-case-name>` (resolved via `gen_desk_tools.toml`) **or** `--root <path>`, not conflicting values for both.
2. Check active configuration overrides in order of precedence:
   1. Explicit CLI flags (`--config`, `--project`, `--root`)
   2. `GDT_CONFIG` environment variable
   3. Project-local `gen_desk_tools.toml` / `pyproject.toml`
   4. Built-in package defaults
3. Run `gd-backup --project <name> -s` to verify the resolved workspace root, archive directory, and protected domains before running mutating commands.

---

## 6. CI Passes Locally but Fails on Linux (`ubuntu-latest`)

**Symptom:** All checks pass on Windows (`windows-latest`), but GitHub Actions fails on `ubuntu-latest`.

**Cause:** Case-sensitive filesystem paths on Linux (e.g., `README.md` vs. `readme.md`), hardcoded backslash separators (`\`), or CRLF line-ending assumptions.

**Fix:**
* Always build paths with `pathlib.Path` rather than string concatenation with `\`.
* Match exact filename casing in imports, `gen_desk_tools.toml` protected-domain rules, and test assertions.
* Re-run the full local verification suite before pushing:
  ```bash
  ruff format --check src/ tests/ && ruff check src/ tests/ && mypy src/ tests/ && pytest --cov=gen_desk_tools --cov-branch --cov-fail-under=100 && radon cc src/gen_desk_tools -s -a -n C
  ```