# Contributing

Thanks for looking. This is a small, dependency-free tool; the bar for a change is that it keeps
being small and honest about what it knows.

## Development

```sh
python3 -m venv .venv && ./.venv/bin/python -m pip install -e ".[dev]"   # Python 3.11 or newer
./.venv/bin/ruff check . && ./.venv/bin/ruff format --check . && ./.venv/bin/python -m pytest
node --test tests/web/*.test.js         # web UI pure functions
./.venv/bin/python scripts/mutcheck.py  # proves the tests go red for every mutant in scripts/mutcheck.py (--list)
scripts/smoke_install.sh                # the README setup on a fresh venv (builds the wheel first)
```

The required check is the commit status `rcm/ci`, posted by the build machine's rcm job `rcm-ci`.
A watcher on the build machine submits that job for every same-repository pull request head and
every push to `dev` within a minute (`.rcm/ci.toml`); run `rcm run rcm-ci --source git_ref --ref
<branch>` by hand only when no `rcm/ci` status appears. A pull request that changes only documents
gets a short check, and files that already passed are not tested again ([what `rcm/ci`
runs](#what-rcmci-runs)). GitHub Actions (`ci.yml`: Ubuntu
3.11 and 3.13, macOS 3.13, the install smoke and gitleaks) runs only by hand
(`workflow_dispatch`), when the owner asks because the build machine is down.

If this machine also *runs* a build server, keep the two apart. The service has its own checkout,
which stays on `main` and is never edited; your work happens in a `git worktree` with the `.venv`
above, and a test server gets its own config, `port` and `data_dir`. See [running from a git
checkout](docs/operating.md#from-a-git-checkout).

Agents working in this repository follow the development loop described in `AGENTS.md`
(Development loop) and the skills under `.claude/skills/`; humans are welcome to use the same
tools, from the worktree's `.venv`: `./.venv/bin/python tools/scenario_trace.py docs/<workplan>.md`
checks a plan's scenario IDs against the tests, and
`./.venv/bin/python tools/redgreen.py --fix <sha> --test <node id>` proves a regression test was red
before a fix.

### What `rcm/ci` runs

`rcm-ci` does not test again what is already tested. This applies once the owner has installed the
script and the preset input described at the end of this section; until then every step runs each
time. The job looks for an ancestor of the commit whose own latest `rcm/ci` is green and compares
the files:

| what differs from that green ancestor | what runs | the status says |
|---|---|---|
| nothing — a merge into `dev` with the same files as the tested head | gitleaks | `same files as <sha> · …` |
| only documents: `*.md` in the root, `LICENSE`, `docs/`, `*.md` under `.claude/`, `tests/test_docs_*.py` | ruff, the tests that read documents, the web tests, the wheel, the install smoke, gitleaks; not `scripts/mutcheck.py` | `documents only since <sha> · …` |
| anything else, or anything it could not read | every step; `scripts/mutcheck.py` only for the changed files, the Rust tests only when Rust changed (below) | `rcm job <N> passed`, with `· rust skipped: no rust change` and `· reran N flaky: <names>` when they apply |

Seven days after the last run of every step, every step runs again: a short run never extends that
limit. The decision is made by the copy of `tools/ci_plan.py` that is on `origin/dev`, so a pull
request cannot judge itself. A docs test that `scripts/mutcheck.py` or another test file uses counts
as code.

Before it asks, the script fetches `dev` from the public repository
(`https://github.com/monocsp/remote_ci_monitor.git`) into `refs/remotes/origin/dev`: the worker's
own `origin` is a mirror that holds only the job's ref, so its `dev` is missing or old. The fetch
uses no token, never prompts, and gets 60 seconds, counted by the script (no `timeout` command; old
macOS has none). When it fails or runs out of time, the script stops it and its children and goes on
with the mirror's `dev`; without one, every step runs. A run forced with `plan=full` does not fetch.

**The Rust tests run only when Rust changed** (decided on 2026-12-15). In a full run the job compares
the commit with its merge base with `origin/dev`; when no changed file is in the `RUST_PATHS` list at
the top of `scripts/ci/rcm-ci.sh`, it sets `RCM_SKIP_RUST=1` and the Rust test modules skip with
their own reason. The list is all of `src/` (the Rust end-to-end tests start a real server and attach
`rcmw`, so any server change can break the protocol), `rust/`, the vectors and goldens under
`tests/vectors/` and `tests/golden/`, the tests and helpers that import `tests/rust_tool.py`, and
`tests/conftest.py`. So the Rust tests are skipped only for a change to documents, tests, `tools/`,
`scripts/` or CI settings. `tests/test_rcm_ci_script.py` fails when a file the Rust side reads is
missing from the list. Anything the job cannot prove runs the Rust tests: a full run whose reason is
not "code changed since the nearest ancestor" (an expired or missing green ancestor, a tool that
did not know), no merge base, no readable diff, an empty diff, a commit that is already on `dev`,
`-f plan=full`, `RCM_CI_RUST=on`, or no Rust run on `dev` in the last seven days. A skipped run
cannot restart the seven-day clock: its status ends `· rust skipped: no rust change · rust last <time>`,
where the time is the last full run that included the Rust tests (read from the tip of `dev`), and
`tools/ci_plan.py` counts the seven days from that time. A status that says it skipped Rust without
that time is not green. `RCM_REQUIRE_RUST=1` stays on, so a machine without cargo still fails where
Rust is needed, and the changed-file check of the mutation set (below) still runs its Rust mutants.

**A failed test runs once more.** When pytest ends with exit code 1 and at most 5 tests failed
(`RCM_CI_RERUN_MAX`), only those tests run again (`--lf --lfnf=none`; the cache is in the job's
temporary folder). A green rerun keeps the step green, and the log and the status say which tests
needed it (`· reran 2 flaky: test_a, test_b`), so a flaky test stays visible. A red rerun, more than
5 failures, a collection or session error and a missing cache stay red. So do the session guards of
`tests/conftest.py` (a slow test without `@pytest.mark.slow`, a stale line in `tests/doc_readers.txt`):
the first run records what they flag (and ends with a done line), and a rerun never turns a run green
that they flagged, nor one whose branch has a `tests/conftest.py` that does not write the done line.

To run every step anyway, give the preset its input:

```sh
cd ~ && rcm run rcm-ci --source git_ref --ref <branch> -f plan=full --no-wait
```

**The mutation check runs only what a pull request touches.** `rcm/ci` does not run every mutant of
`scripts/mutcheck.py` any more (decided on 2026-12-10): after the 1.0.0 bundles the whole set took more than an hour by itself and pushed the job
past its 90-minute limit. In a full run the job asks for the mutants whose mutated file, or a test file
that should catch them, changed since the merge base with `origin/dev`
(`scripts/mutcheck.py --changed-since <sha>`). A cargo mutant also counts when the Rust module its
test filter names changed. When `scripts/mutcheck.py` itself changed, its new and edited entries
run too. When the merge base or the diff cannot be read, every mutant runs; when nothing is touched,
the step passes at once and says so. The preset input `mutcheck` picks:

| `mutcheck` | what the job does |
|---|---|
| `changed` (default; any other value too) | the steps above, with the mutants of the changed files in a full run |
| `off` | the steps above, without the mutation check |
| `on` | the steps above, with every mutant in a full run |
| `only` | the virtual environment, the dependencies and every mutant alone; it posts the commit status `rcm/mutcheck`, never `rcm/ci` |

`rcm/mutcheck` is not a required check. Run it on `dev` after a merge that changes code, and on the
release pull request before it merges into `main`:

```sh
cd ~ && rcm run rcm-ci --source git_ref --ref dev -f mutcheck=only --no-wait
```

A red `rcm/mutcheck` on `dev` stops the release just as a red `rcm/ci` does, until a fix is merged.

**A test that reads a document belongs in `tests/test_docs_*.py` or in `tests/doc_readers.txt`**,
because a documents-only pull request runs nothing else. `tests/conftest.py` fails a test that reads
one and is not in the list, and names the line to add; it also fails the run when a listed line reads
no document any more. That second check needs a complete run of the line's tests: a run narrowed with
`-k`, `-m`, `--deselect`, `--lf`, `--sw` or a node that is not a line of the list does not judge it,
nor does a line with a skipped test. Name the whole file (`tests/test_x.py`), or one test
(`tests/test_x.py::test_y`) when the rest of the file is slow and reads no document. The guard sees
this process's own reads and judges a command by its words (a document's path, `pip wheel .`,
`git grep` in the checkout). It does not see a document that a child process opens on its own, nor a
bare `Path.exists()`: list such a test by hand.

The build machine runs an installed copy of `scripts/ci/rcm-ci.sh`, so a change to that file does
nothing until the owner installs it, after the merge, from any checkout of this repository:

```sh
D=~/.config/rcm/scripts && git fetch -q origin && git show origin/dev:scripts/ci/rcm-ci.sh > "$D/rcm-ci.sh.new" && bash -n "$D/rcm-ci.sh.new" && chmod 755 "$D/rcm-ci.sh.new" && cp -p "$D/rcm-ci.sh" "$D/rcm-ci.sh.bak-$(date +%Y%m%d-%H%M%S)" && mv -f "$D/rcm-ci.sh.new" "$D/rcm-ci.sh"
```

The last step is a rename: bash reads a script while it runs, and a job that is running keeps the old
file it has open. Never copy over `rcm-ci.sh` itself. To go back, `mv` the `.bak-` file the same way.
The `rcm-ci` preset in the server's config needs these with it, then `rcm reload --dry-run` and
`rcm reload`: `sample = false`, so that short runs do not pull the estimate down, and the two inputs `plan` and `mutcheck`.

```toml
# in the [[presets]] table named "rcm-ci"
sample = false

[[presets.inputs]]
name = "plan"
type = "choice"
choices = ["auto", "full"]
default = "auto"

[[presets.inputs]]
name = "mutcheck"
type = "choice"
choices = ["changed", "off", "on", "only"]
default = "changed"
```

## The Linux check job

The required check runs on a Mac. `scripts/ci/linux_checks.sh` runs the same checks on Linux as an
extra rcm job: a virtual environment with the dev install, `ruff check` and `ruff format --check`,
`pytest` (the Rust tests included), `node --test`, `mutcheck`, the install smoke with a built wheel
and `gitleaks` over the whole history. It is for a Linux worker, WSL2 included.

- **A failure of this job does not block a merge.** It posts no commit status. The required check
  is `rcm/ci`, the Mac's, and only the Mac's job may post it.
- **No job arrives before the preset is on the coordinator.** Setting up the worker is not enough:
  add [`examples/preset/linux-checks.toml`](examples/preset/linux-checks.toml) to the coordinator's
  configuration and reload it, and put the `[[repos]]` entry shown in that file into the worker's
  `worker.toml`. Nothing submits the job by itself either, because the watcher submits only
  `rcm-ci`. Run it with `rcm run linux-checks --ref <branch>`.
- **What the worker needs** on the `PATH` its service has: Python 3.11.4 or newer with `venv`,
  `git`, `node` 22, `cargo` (the toolchain in `rust/rust-toolchain.toml`), `cc`, `curl`, `jq` and
  gitleaks 8.19 or newer (older ones have no `gitleaks git`). Set `RCM_CHROME` in the preset when
  the worker has Chrome; without it the browser tests may be skipped, and the summary says so.

| exit | meaning |
|---|---|
| 0 | every selected stage passed |
| 1 | a check failed; the job stops there, names the stage, and lists the checks that did not run |
| 75 | the machine could not run the checks: a missing tool, a failed `venv`, `pip` or crate download, a check killed with SIGKILL. It says nothing about the code |

The job runs as the worker's user, so the script gives it a `HOME`, XDG folders and `TMPDIR` of its
own under `/tmp`, removes them at the end, and drops every `RCM_*` variable except `RCM_CI_STEPS`,
`RCM_CI_PYTHON` and `RCM_CHROME`. This prevents accidents; it is not a sandbox: a few tests make and
remove a folder under the account's real home, and the Rust toolchain stays in the account's
`~/.rustup`. A job killed before it can clean up leaves its `/tmp/rcmci.*` folder behind.

By hand, pick stages with `RCM_CI_STEPS` (`lint`, `test`, `web`, `mutcheck`, `smoke`, `secrets`; the
virtual environment is made when one of them needs it):

```sh
RCM_CI_STEPS=lint,web bash scripts/ci/linux_checks.sh
```

## House rules

- **Zero runtime dependencies in the Python package.** Standard library only, server and client.
  The optional worker binary `rcmw` (`rust/`) links only the allow-listed crates pinned in
  `rust/Cargo.lock` (PLAN 「의존성 원칙」). Development and test dependencies are fine.
- **Comments and docstrings in Korean; identifiers, CLI help and documentation in English.**
  The web UI is Korean-first with an English switch; identifiers, preset names, commands, SHAs and
  repository URLs are never translated. `PLAN.md` (Korean) is the source of truth for scope.
- **Tests come first.** A change that fixes a bug carries the test that was red before it.
- **The status document is versioned.** Adding a key is free; removing one or changing what it
  means bumps `schema_version` and is listed in the changelog.
- Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/).

## Branches

`main` and `dev` are protected: no direct pushes, no exceptions.

1. Branch from `dev` **into its own worktree** — do not switch an existing one, someone may be
   working in it: `git fetch origin && git worktree add -b <type>/<topic>
   ../remote_ci_monitor-<topic> origin/dev`, then give it its own `.venv`.
2. Open the pull request against `dev` and let `rcm/ci` go green — the build machine's watcher
   submits `rcm-ci` for each push within a minute.
   Merge it with `python3 tools/merge_pr.py <N>`: it refuses while a check the base branch's
   ruleset requires is pending or failed on the head and until the head carries a
   `verified: <sha>` comment. In a Claude Code session `tools/guard_merge.py` refuses
   `gh pr merge` and a REST merge, so this is the only way in.
3. `main` only ever takes a pull request from `dev`, which additionally runs `main-from-dev-only`.

## Names

A branch, a commit and a pull request are read by people who were not there. Each name says
**what changes**, not only where or which milestone. `tools/guard_naming.py` refuses names that do
not fit (it is a `PreToolUse` hook for Claude Code sessions, and a CLI for everyone:
`python3 tools/guard_naming.py branch|commit|pr <text>`). The working checklists are the
`.claude/skills/branch`, `commit` and `pr` skills; the research behind the rules is in
[`docs/reviews/2026-09-10-naming-conventions-research.md`](docs/reviews/2026-09-10-naming-conventions-research.md).

| what | shape | rule |
|---|---|---|
| branch | `<type>/<scope>-<what-it-does>` | type in `feat fix docs test refactor perf ci build chore`; lowercase, digits, hyphens; 2–7 words; ≤ 48 chars; no hash or session id; not a scope or milestone code alone (`fix/cli-ux` ✗ → `fix/cli-run-no-wait-eta` ✓). `release/vX.Y.Z` is the other shape. The worktree is `../remote_ci_monitor-<what-it-does>` |
| commit subject | `<type>(<scope>)!: <summary>` | [Conventional Commits](https://www.conventionalcommits.org/) header; type adds `release` and `revert`; scope optional and lowercase; summary in Korean, present tense, no trailing period, first line ≤ 72 chars. `Merge …`, `Revert …`, `fixup!` are git's own and exempt |
| commit body | blank line, 72 columns | **what** and **why** — the problem, the decision, the trade-off, the plan section or decision number, what the tests lock. Trailers at the end: `Refs: #N`, `Closes #N`, `BREAKING CHANGE:`, and the attribution lines a session is given |
| pull request | title = commit subject; body = 한 줄 · 왜 · 무엇 · 검사 · 문서 | one concern per PR; a draft (`--draft`, no title prefix) until ready; a body file is named after the branch (`pr-body-<branch>.md`), never `pr.md`; merge only through `tools/merge_pr.py <N>` — `rcm/ci` (and `main-from-dev-only` on `main`), the checks the base branch's ruleset requires, passed on the pinned head sha (as a check run or a commit status; other checks are ignored), and a `verified: <head sha>` comment (or `--no-verify "<reason>"`) — as a merge commit titled `<title> (#N)`; delete the branch and remove the worktree after |

## Documentation

Every user-visible change updates the docs in the same pull request. The rules — which file
gets what, how the changelog entry is written, how the annotated screenshots are regenerated —
are in [`docs/documentation.md`](docs/documentation.md).

## Releasing

Releases come from `main`, and `main` only takes pull requests from `dev`:

1. Bump `__version__` in `src/remote_ci_monitor/__init__.py`, `version` in `rust/rcmw/Cargo.toml`
   and the `rcmw` entry's `version` in `rust/Cargo.lock` — all three, or
   `tests/test_rcmw_version_lock_m5u.py` fails and every `--locked` cargo command refuses to run.
   Raise the version in the two files of the Windows installer in the same commit: `$Version` in
   `examples/windows/rcm-install-windows.ps1` and the tag in the `url` line of
   `examples/windows/rcm-install-windows.cmd`. `tests/test_win_install.py` fails when one of them is
   not `__version__`, and the installer would fetch the wrong release. Then turn the
   changelog's `[Unreleased]` section into `## [x.y.z] - YYYY-MM-DD` with a compare link at the bottom
   (feature branch → pull request to `dev`).
2. `gh pr create --base main --head dev`, run `rcm-ci` on `dev`, then
   `python3 tools/merge_pr.py <N> --wait`: it waits for `rcm/ci` and `main-from-dev-only` on the
   head and merges that sha.
3. Merging into `main` creates the tag and the release: the `Tag release` workflow
   (`tag-release.yml`) reads `__version__`, creates `v<X>` on the merge commit if that tag does not
   exist yet, and calls the `Release` workflow in the same run (a tag created with `GITHUB_TOKEN`
   does not start `on: push: tags` workflows on its own). A merge that does not bump `__version__`
   is a no-op (the tag already points at an ancestor of the merge commit); a version whose tag
   points somewhere else — a commit that is not an ancestor — fails the run instead of being reused.
   To re-run a release once the tag exists (say `build` or `smoke` failed after `tag` had pushed
   it), either open that `Tag release` run under Actions and press **Re-run** (the called `Release`
   jobs run again), or delete the tag and push it again by hand:
   `git push origin :refs/tags/v0.1.0 && git tag -f v0.1.0 <main-sha> && git push origin v0.1.0`
   (a hand-pushed tag starts `Release` through `on: push: tags`). `git push origin v0.1.0` alone
   is a no-op once the tag exists — it prints `Everything up-to-date` and starts nothing.

   The one-line installer `examples/install/rcm-install.sh` is pinned to one release: the release
   commit replaces `@RCM_VERSION@` in it with `x.y.z`, so the line in the README downloads that
   release's wheel and no other. `tests/test_docs_m8_install_version.py` fails when the stamp and
   `__version__` differ, and accepts the unstamped placeholder on `dev`.

The `Release` workflow checks that the tag is on `main` and equals `__version__`, builds the
sdist and wheel, runs the install smoke on Ubuntu and macOS, and creates the GitHub Release with
the files and the changelog section as its body. PyPI publishing (trusted publishing, no API
token) runs only when the repository variable `PYPI_PUBLISH` is `true`: register the publisher on
PyPI first (owner `monocsp`, repository `remote_ci_monitor`, workflow `release.yml`, environment
`pypi` — the environment name must match exactly), create that environment in the repository
settings, then set the variable.
