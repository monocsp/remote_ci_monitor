# Agent guide

`PLAN.md` (Korean) is the plan of record: read it before changing anything. `CONTRIBUTING.md` has
the same rules for humans.

## Rules that are not negotiable

- **Zero runtime dependencies in the Python package.** Standard library only, server and client.
  The optional worker binary `rcmw` (`rust/`) links only the allow-listed crates pinned in
  `rust/Cargo.lock` (PLAN 「의존성 원칙」). Dev and docs extras are fine.
- **Comments and docstrings in Korean. Identifiers, CLI help and documentation in English.**
- **The web UI ships Korean first**, with an English switch in the page. Identifiers, preset names,
  commands, SHAs and repository URLs stay untranslated in both languages, and text the *server*
  sends is the server's own — the page does not translate it.
- **Tests first.** A fix ships with the test that was red before it. Never weaken a test to make a
  change pass.
- **Never invent a number.** Unknown prints as `—`; `rcm wait` exit 3 means unknown and is never
  reported as a failure.
- **No secrets in logs, errors or screenshots.** Tokens are stored as SHA-256 and printed once.

## Branches

`main` and `dev` are protected by a ruleset; direct pushes are rejected, admins included.

**One branch, one worktree.** This repository is worked on through sibling worktrees
(`remote_ci_monitor-<topic>`), several checked out at once. Never `git switch` an existing worktree
onto another branch: another session may be working in that folder, and the switch pulls the floor
out from under it. `remote_ci_monitor-dev` is where `dev` lives. New work means a new worktree.
What is forbidden is *changing* which branch a worktree is on; bringing one up to date with
`git fetch` or `git pull` on the branch it already has is always fine.

```sh
git fetch origin
git worktree add -b <type>/<topic> ../remote_ci_monitor-<topic> origin/dev
cd ../remote_ci_monitor-<topic>
python3.11 -m venv .venv && ./.venv/bin/python -m pip install -e '.[dev]'
# work
gh pr create --base dev
git worktree remove ../remote_ci_monitor-<topic>   # once it is merged
```

**Names are part of the work.** Before creating a branch invoke the `branch` skill, before
committing the `commit` skill, before opening or merging a PR the `pr` skill — they hold the
shape (`<type>/<scope>-<what-it-does>`, `<type>(<scope>): <summary>`) and the steps.
`tools/guard_naming.py` (a `PreToolUse` hook) refuses a branch name, commit subject or PR
title that does not fit; the rule is in `CONTRIBUTING.md` (Names). The Korean in a commit's
summary and body and in a PR's title and body is written with the `korean-writing` skill
(`.claude/skills/korean-writing/SKILL.md`), which the `commit` and `pr` skills load before
writing; long Korean documents can go to the `korean-writer` agent (`.claude/agents/`).

**Merging goes through `tools/merge_pr.py <N>` only.** It pins the head sha and refuses until every
check the base branch's ruleset requires (`rcm/ci` on `dev`, `main-from-dev-only` and `rcm/ci` on
`main`, read from the ruleset; a check run or a commit status) has passed on it (`--wait` waits);
checks the ruleset does not require, GitHub Actions included, are ignored. It needs a
`verified: <head sha>` PR comment from the isolated verification (`--no-verify "<reason>"` for a docs- or
tests-only PR), refuses a conflict, and merges that sha. `tools/guard_merge.py` (a `PreToolUse`
hook) refuses `gh pr merge`, a REST `PUT …/pulls/<N>/merge` and a script that runs one — a
watcher merged twice with checks still pending. The steps are in the `pr` skill.

`main` only takes a pull request from `dev`. The required check on `dev` and `main` is the commit
status `rcm/ci`, which the build machine posts: the `rcm-ci` job itself, or the build machine's
watcher for a job that ran on a Linux worker (`CONTRIBUTING.md`, rcm-ci on a Linux worker). That
watcher (`rcm-ci-connect`, `.rcm/ci.toml`) submits the job within a minute of every push to a
same-repository pull request or to `dev` and posts `queued`; merge (with `tools/merge_pr.py`) only
when `rcm/ci` is green. If no `rcm/ci` status shows up on the head after two minutes, submit it by
hand — `rcm run rcm-ci --source git_ref --ref <branch> --no-wait` (a second submission of the same
commit joins the first) — and say so in the PR. Once the owner has installed the script and the
preset input (`CONTRIBUTING.md`, What `rcm/ci` runs; until then every step runs each time and
`-f plan=full` is refused), the job compares the commit with its latest green ancestor: the same
files run gitleaks only, a change to documents only runs a short check, and anything else or any
doubt runs every step (so does `-f plan=full` on that command). Even then the Rust tests are skipped
when the change touches no `src/`, `rust/` or Rust test file (never under `-f plan=full`, and never
in a full run that was not caused by changed code), and a failed test runs once more; the status
says both. A skipped Rust run carries the time of the last real Rust run, so seven days after the
last run of every step, every step runs again; and the tool that decides, `tools/ci_plan.py`, is taken from
`origin/dev`, so a pull request cannot judge itself. **A test that reads a document goes in
`tests/test_docs_*.py` or gets a line in `tests/doc_readers.txt`**, or the short check would miss
it; `tests/conftest.py` fails one that has neither. The table, what the guard cannot see and the
owner's install command are in `CONTRIBUTING.md` (What `rcm/ci` runs). `main` also requires `main-from-dev-only` (`pr-policy.yml`); renaming
that job means changing the ruleset too. GitHub Actions' `ci.yml` no longer runs on pull requests
or pushes: it is `workflow_dispatch` only, run by hand when the owner asks because the build
machine is down.

## The build machine's own install

A machine that runs `rcm serve` may have its service virtual environment pointing at a checkout of
this repository (`pip install -e`). That checkout is production: it stays on `main`, nothing is
edited in it, and it moves only by `git pull --ff-only` plus a service restart with the queue
empty. Develop in a `git worktree` with its own `.venv`, and give a test server its own config,
`port` and `data_dir` — never the production ones.

`tools/guard_production.py` enforces this as a `PreToolUse` hook (`.claude/settings.json`). It
finds the production checkout from the machine's own editable install — the service venv is the
one whose `direct_url.json` points at the primary checkout, never the `rcm` that happens to be on
`PATH` — refuses edits to it and to the server's config and data, refuses opening the production
database with a build other than the service's own (`rcm token …`, `rcm serve`, `rcm worker`
whose effective `data_dir` is production: the production config, a **copy** of it, or
`RCM_SERVER_DATA_DIR` — a different build migrates the database on open; `rcm gc --dry-run
--config` is allowed, it plans on a copy), refuses `rcm serve` on 8787 (`--port 8787`,
`RCM_SERVER_PORT=8787`, or a test config that names no `port` or `port = 8787`), and asks before
a deploy. It reads options the way rcm's parser does: an abbreviation (`--conf`, `--data-d`)
counts as the full option, a repeated option counts by its last value, and words after a `--`
that follows the subcommand are arguments. On any machine, with or
without such an install, it also refuses `rcm serve`, `rcm worker` and `rcm token` when the
effective `data_dir` holds an `rcm.sqlite3` older than the build that would open it (it reads the
header's `user_version` and the build's `DB_VERSION` from files, without connecting): that open
migrates the database in place, and the build that made it refuses it afterwards — a worktree's
`rcm.toml` sent a verifier's `rcm token add` to a v7 dev database that came back v24. Use a new
`data_dir`, or prefix `RCM_ALLOW_MIGRATE=1` when the migration is the point. The procedure is in
[operating a build machine](docs/operating.md#from-a-git-checkout).

## Checks before a pull request

```sh
./.venv/bin/ruff check . && ./.venv/bin/ruff format --check . && ./.venv/bin/python -m pytest
node --test tests/web/*.test.js           # web UI pure functions
./.venv/bin/python scripts/mutcheck.py    # the tests must go red for every mutant in scripts/mutcheck.py (--list)
(cd rust && cargo test --locked)          # the worker binary rcmw; pytest runs it too when cargo is on PATH
scripts/smoke_install.sh                  # the README's own commands on a fresh venv
```

## Documentation

Every user-visible change updates the docs in the same pull request. The rules are in
[`docs/documentation.md`](docs/documentation.md); the working checklist is the `docs` skill
(`.claude/skills/docs/SKILL.md`), which also covers regenerating the annotated screenshots.

## Development loop

Work that `dev-lite` does not admit (one of the five lane conditions applies, or more than about
five files under `src/` change) goes through the loop in `.claude/skills/dev-loop/SKILL.md`:
a workplan with traced scenario IDs (`workplan`), test-first PRs by a fresh lead per stage
(`build-pr`), two isolated verifiers per round (`.claude/agents/isolated-verifier.md` holds the
severity, round and triage rules), a live run on a test server when the change is visible or crosses
processes (`live-verify`, rules in `.claude/skills/_shared/test-server.md`), an edge audit
(`edge-audit`) whose live lane runs a few common, high-risk edges on test servers, then the `pr`
skill. Small changes use `dev-lite`; several PRs of one milestone at
once use `dev-batch`; defects found after the fact use `qa-batch` / `qa-defect-loop`. The tools
behind them run from the worktree's `.venv`, never a bare `python3`, which has no pytest:
`./.venv/bin/python tools/scenario_trace.py` (scenario IDs against tests),
`./.venv/bin/python tools/dev_batch.py` (bundle paths must not overlap) and
`./.venv/bin/python tools/redgreen.py` (a test red before the fix, green after; the main session
runs it, since it adds worktrees outside a lead's).

## Traps that have already cost a session

- `git switch` inside an existing worktree took a folder another session was working in. A clean
  `git status` does not mean the folder is free — read `git worktree list` and add your own.
- Korean text is double width: a line under 100 characters can still fail `ruff` E501.
- A test that takes more than 20 seconds fails the run unless it carries `@pytest.mark.slow`
  (`tests/conftest.py`), and reverse DNS (`socket.getfqdn`, `gethostbyaddr`) is stubbed in every
  test unless it carries `@pytest.mark.allow_reverse_dns`: on macOS one lookup took 36 seconds per
  mutant and M5q's waits on real 3-, 5- and 60-second timeouts slowed CI by 25 minutes.
- The doc-lock tests (`tests/test_docs_m5*.py`, `tests/test_examples.py`) fail when a feature has
  no documentation. Read the failure — it names the missing wording.
- `rcm token` takes `--config` **before** the subcommand: `rcm token --config X list`.
- A high-entropy string literal fails the `secrets` job (gitleaks) even when it is a placeholder,
  and rewriting it later does not help: the job scans the branch's commits. Split it or drop
  it before pushing.
- macOS blocks local-network traffic for processes without Local Network permission, launchd
  services included. Discovery silently sends nothing; the server log says
  `mdns: send failed: EHOSTUNREACH`.
