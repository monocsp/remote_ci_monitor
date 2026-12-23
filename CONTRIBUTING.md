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

The required check is the commit status `rcm/ci`. The build machine posts it: the `rcm-ci` job itself
when it ran there, the build machine's watcher when the job ran on a Linux worker, which holds no
GitHub token ([rcm-ci on a Linux worker](#rcm-ci-on-a-linux-worker)).
A watcher on the build machine submits that job for every same-repository pull request head and
every push to `dev` within a minute (`.rcm/ci.toml`); run `rcm run rcm-ci --source git_ref --ref
<branch>` by hand only when no `rcm/ci` status appears, and name the pool when a Linux worker is
set up (`--pool mac2`, see the same section). A pull request that changes only documents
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

**The job log lists the slowest tests.** The first pytest run of a full or documents-only plan ends with pytest's own table of the 40 slowest phases that took 2 seconds or more (`--durations=40 --durations-min=2.0`; setup and teardown count too). The rerun below does not print it, and no status text or summary changes.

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
| `only` | the virtual environment, the dependencies and every mutant alone; it posts the commit status `rcm/mutcheck`, never `rcm/ci`. When that last status cannot be posted the job ends with exit code 75, not 0 |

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

The build machine runs an installed copy of `scripts/ci/rcm-ci.sh` (a Linux worker runs its own
copy, [see below](#rcm-ci-on-a-linux-worker)), so a change to that file does nothing until the owner
installs it, after the merge, from any checkout of this repository:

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

The required check runs on the build machine, a Mac, and on a Linux worker too once the owner has
turned that on ([rcm-ci on a Linux worker](#rcm-ci-on-a-linux-worker)). `scripts/ci/linux_checks.sh`
runs the same checks on Linux as an extra rcm job: a virtual environment with the dev install, `ruff check` and `ruff format --check`,
`pytest` (the Rust tests included), `node --test`, `mutcheck`, the install smoke with a built wheel
and `gitleaks` over the whole history. It is for a Linux worker, WSL2 included.

- **A failure of this job does not block a merge.** It posts no commit status. The required check
  is `rcm/ci`, and only the build machine posts it: its own `rcm-ci` job, or its watcher for an
  `rcm-ci` job that ran on a Linux worker. `linux-checks` never does.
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

## rcm-ci on a Linux worker

`rcm-ci` can also run on a Linux worker that sits in a pool of its own, `linux`. That worker holds no
GitHub token and posts nothing. The build machine's watcher relays the result about two to three
minutes after the job ends. A relayed green opens a merge like any other `rcm/ci` success, but it is
not an ancestor for «files that already passed»: the next push on that branch plans from an older
green of the build machine, or runs every step.

The owner turns this on in two stages with
[`examples/preset/rcm-ci-linux.toml`](examples/preset/rcm-ci-linux.toml). The file is not a whole
preset. It lists the keys to add to the `rcm-ci` preset the coordinator already has, and it has no
`[presets.retry]`, because exit code 75 means «this machine could not run it» and must stay visible.

- **Stage 1** is one new line and one replaced line in the `rcm-ci` preset you already have. Before you
  change anything, copy the whole `[[presets]]` block of `rcm-ci` from your server config to a file of
  your own: gate G2 and the rollback need the old `argv`. Then add the line `pools = ["linux"]` under
  the `pool` line, and replace the whole `argv` with the launcher's. Keep your `pool` line as it is
  (the build machine's pool; with no `pool` line the preset runs in `default`, and that stays too):
  `pool` is where a job with no `--pool` runs, `pools` lists the other pools a person may name, and a
  preset may have both. The new `argv` replaces the old one entirely; the launcher carries its own
  `/usr/bin/nice -n 10`, so read the old `argv` first, because anything else it started with is gone.
  Only a run that a person sends with `--pool linux` goes to the Linux worker. The jobs the watcher
  submits carry no pool and stay on the build machine, so pull requests are unchanged.
- **Stage 2** is `placement = "any-capable"`, `concurrency_group = "rcm-ci"` and
  `concurrency_scope = "host"`. rcm then gives the job to the first capable lane that asks, and on one
  computer only one `rcm-ci` runs at a time. It does not promise two things: the build machine's own
  lanes may take `rcm-ci` too, and the build machine may run more full plans, because a relayed green
  is no ancestor. Keep `pools` in stage 2: `--pool linux` is refused without it.

The launcher is the same command on every machine. It looks for
`~/.config/rcm/scripts/rcm-ci.sh` in that machine's home. When the file is not there it prints
`::rcm::summary::rcm-ci.sh is not installed on this machine` and ends with exit code 75. When `uname -s`
prints exactly `Linux`, it unsets `RCM_CI_PYTHON`, `RCM_CI_SMOKE_PYTHON` and `RCM_CHROME` and touches
nothing else. Those are the three variables the build machine may hand to a job: from the preset's
`[presets.env]` table when it has one, or from the worker service's own environment when the preset
lists their names in `env_passthrough`. The example adds no `[presets.env]` table and your preset does
not need one. Then the launcher replaces itself with the script and passes on every argument after
`rcm-ci`: none in a job, `--preflight` by hand. The script's exit code is the job's.

### What the Linux path checks

On the Linux path the script checks, stage by stage and only as far as the plan needs, for Python 3.11.x
and 3.14.x, node 22.x, gitleaks 8.19 or newer, `git`, the system `env` (the same file as `/usr/bin/env`
or `/bin/env`, not a copy that shadows it), `cargo` and `cc` where Rust tests or mutation tests run, and
Chrome on a full run. A `mutcheck=only` run needs node 22, Chrome, `cargo` and `cc` as well. A Linux
run with no `HOME` ends with 75 and `cannot run rcm-ci here: HOME`; `--preflight` prints
`rcm-ci preflight: HOME missing`. `--preflight` asks for the Python 3.14 the job would use:
`RCM_CI_SMOKE_PYTHON` when it is set (through the launcher it is unset on Linux), otherwise
`python3.14` from `PATH`.

A missing tool or a wrong version ends the job with 75, `::rcm::fail::tools` and
`cannot run rcm-ci here: <names>`. With a token the status is `error` · `rcm job N unavailable at tools`,
never `failure`. The worker has no token, so nothing is posted there and the watcher posts the status.

The worker checks one more thing, and not the script: the `requires` of the preset. For
`rcm-ci` they are `git`, `node`, `gitleaks` and `gh`. The worker looks each name up just before it starts the job, on
the `PATH` the job gets, and the `~/.local/bin` that the script adds to its own `PATH` does not count there, because
the script has not started yet. The job gets the `PATH` of the worker's service when the preset's `env_passthrough`
lists `PATH` (it does by default) and its `env` table sets none; a `PATH` in that table replaces it, and a preset
whose `env_passthrough` leaves `PATH` out and whose `env` sets none gives the job no `PATH`. A name it does not find ends the job at once with
`required tool <name> is missing`, before the launcher runs, so the script never starts and posts nothing: a run sent by hand leaves no status on the commit. The
preset keeps one list for every machine, so the Linux worker needs a `gh` on that `PATH` too, although the Linux path
never calls it and no login is needed (step 5). Step 8 of the install checks all four names.

### Install order on the Linux worker, eight steps

Do this once, without root, as the user the worker service runs as. Save the block below as a file,
`m16-install.sh`, and run it with `bash m16-install.sh` (bash 3.2 or newer). Do not paste it line by
line: it starts with `set -e`, and in a shell you are typing into that would close the shell at the
first error.

When a command fails, the block stops at once and prints one line that starts with
`m16 install stopped:` and names the line and the command; a check the block makes itself says what is
wrong instead. Each step skips what is already there, so after you fix the cause you run the whole file
again. A run that is cut off without a chance to print anything (Ctrl-C, a kill, a power cut) leaves the
flag file `~/.local/share/rcm-m16-running`. While it is there the file refuses to start and tells you to
run the rollback block below first; the rollback copes with a run that stopped at any point. Run the
rollback before you install uv, rustup, node, gitleaks, gh or Chrome by hand: a marker that a cut-off run
left still says this order made that folder, and the rollback removes what the marker names. Step 8
catches what is wrong.

Every download goes into a temporary folder first. Before a step replaces anything of yours in
`~/.local/bin`, the block writes down what you had there in a marker file,
`~/.local/share/rcm-m16-made-<name>`, and puts a copy of your entry next to it as `<name>.pre-m16`. The
node folder is unpacked next to its place under `~/.local/share` and then renamed, so it is never half
there. The rollback below acts on those markers and on nothing else.

```sh
# 0. Prepare: stop at the first failure and say where, the PATH the worker's service has (step 8 uses it), the helper functions
set -e
set -E            # the ERR trap below also fires for a failure inside a function
set -o pipefail   # a failure on the left of a pipe counts too; this block has no pipe left, the downloads go to files first
SVC_PATH=REPLACE-ME                        # replace with the PATH the worker's service has: absolute entries, a colon between them
case ":$SVC_PATH:" in
  *::* | *:[!/]*)
    echo "m16 install stopped: set SVC_PATH at the top of this file to the PATH of the worker's service first (every entry an absolute path)" >&2
    exit 1 ;;
esac
MK=~/.local/share                          # the markers of this order live here: one file rcm-m16-made-<name> for each thing it made or saved
BIN=~/.local/bin
RUN="$MK/rcm-m16-running"                  # exists while a run is going; a run that is cut off leaves it behind
T=; SAID=; MINE=
die() { echo "m16 install stopped: $*" >&2; SAID=1; exit 1; }
trap 'SAID=1; echo "m16 install stopped: line $LINENO: $BASH_COMMAND" >&2' ERR
finish() {
  rc=$?
  if [ -n "$T" ] && [ -d "$T" ]; then rm -r "$T" || true; fi
  if [ -n "$MINE" ] && { [ "$rc" = 0 ] || [ -n "$SAID" ]; }; then rm -f "$RUN"; fi   # only an orderly end takes the flag away
}
trap finish EXIT
mkdir -p "$BIN" "$MK" ~/.config/rcm/scripts
if [ -e "$RUN" ]; then die "an earlier run was cut off: run the rollback block first, then this file again"; fi
: > "$RUN"; MINE=1
T=$(mktemp -d)                             # every download lands in this folder first; it is removed when the block ends
get() { curl --proto '=https' --tlsv1.2 -fsSL "$1" -o "$2" || die "download failed: $1"; }
mark() { [ -e "$MK/rcm-m16-made-$1" ] || : > "$MK/rcm-m16-made-$1"; }   # a folder marker: this order may have made that folder
has() { [ -e "$BIN/$1" ] || [ -L "$BIN/$1" ]; }                         # is there an entry by this name in ~/.local/bin (a dangling link counts)
claim() {   # $@ = names in ~/.local/bin. Looks at all of them first (a stop leaves nothing written), then writes down for each: had = yours, new = nothing there
  for n in "$@"; do
    if [ ! -s "$MK/rcm-m16-made-$n" ] && has "$n" && has "$n.pre-m16"; then
      die "$BIN/$n.pre-m16 exists already: look at it, move it away, run again"
    fi
  done
  for n in "$@"; do
    if [ -s "$MK/rcm-m16-made-$n" ]; then continue; fi    # an earlier run wrote it down; it is not decided again
    if has "$n"; then echo had > "$MK/rcm-m16-made-$n"; else echo new > "$MK/rcm-m16-made-$n"; fi
  done
}
save() {   # $1 = a name in ~/.local/bin. Puts a copy of what is yours next to it as <name>.pre-m16, once, and only when its marker says it was yours (had)
  if [ "$(cat "$MK/rcm-m16-made-$1" 2>/dev/null || true)" != had ]; then return 0; fi
  if has "$1" && ! has "$1.pre-m16"; then
    rm -f "$BIN/$1.pre-m16.part"
    cp -pP "$BIN/$1" "$BIN/$1.pre-m16.part"   # the copy is written under another name and renamed, so a copy that exists is a whole one
    mv "$BIN/$1.pre-m16.part" "$BIN/$1.pre-m16"
  fi
}

# 1. The script: no checkout needed, the repository is public. Same shape as the build machine's install (your old copy is kept as .bak- until the rollback)
D=~/.config/rcm/scripts
get https://raw.githubusercontent.com/monocsp/remote_ci_monitor/dev/scripts/ci/rcm-ci.sh "$T/rcm-ci.sh"
bash -n "$T/rcm-ci.sh" || die "the downloaded script is not valid bash"
chmod 755 "$T/rcm-ci.sh"
if [ ! -s "$MK/rcm-m16-made-script" ]; then   # the first run only: write down what the rollback must do ("fresh", or the copy of your script), before anything changes
  if [ -f "$D/rcm-ci.sh" ]; then
    B="$D/rcm-ci.sh.bak-$(date +%Y%m%d-%H%M%S)"
    echo "$B" > "$MK/rcm-m16-made-script"
    cp -p "$D/rcm-ci.sh" "$B.part"
    mv "$B.part" "$B"
  else
    echo fresh > "$MK/rcm-m16-made-script"
  fi
fi
cp -p "$T/rcm-ci.sh" "$D/rcm-ci.sh.new"
mv -f "$D/rcm-ci.sh.new" "$D/rcm-ci.sh"

# 2. Python 3.11 and 3.14: uv puts its builds in ~/.local/share/uv and leaves the shell profile alone.
#    uv itself goes outside ~/.local/bin, into ~/.local/share/uv/bin, and is called by its full path, so its env stays out of ~/.local/bin.
#    If uv is already there it is not installed again. The marker below is written only when ~/.local/share/uv did not exist
#    before this step; the rollback removes that folder only when the marker is there.
UV="$HOME/.local/share/uv/bin/uv"
if [ ! -x "$UV" ]; then
  get https://astral.sh/uv/install.sh "$T/uv-install.sh"
  [ -e ~/.local/share/uv ] || : > ~/.local/share/rcm-m16-made-uv
  UV_INSTALL_DIR="$HOME/.local/share/uv/bin" UV_NO_MODIFY_PATH=1 sh "$T/uv-install.sh" || die "the uv installer failed"
fi
export PATH="$BIN:$PATH"
#    What is in ~/.local/bin under the two names is written down, and copied, before uv runs. A newer uv may put its own python3.11
#    and python3.14 links there, or replace a link of yours; it is asked not to, and the block is right if it does anyway
claim python3.11 python3.14
save python3.11; save python3.14
pyi() { UV_PYTHON_INSTALL_BIN=0 UV_PYTHON_BIN_DIR="$T/uv-bin" "$UV" python install 3.11 3.14 2> "$T/uv.err"; }
rc=0; pyi || rc=$?
cat "$T/uv.err" >&2
if [ "$rc" != 0 ] && grep -q 'already exists' "$T/uv.err"; then   # uv met a python3.1x of yours where its own link goes: yours is saved, so it is taken out of the way, then once more
  for n in python3.11 python3.14; do
    if [ "$(cat "$MK/rcm-m16-made-$n")" = had ]; then rm -f "$BIN/$n"; fi
  done
  rc=0; pyi || rc=$?
  cat "$T/uv.err" >&2
fi
[ "$rc" = 0 ] || die "uv could not install Python 3.11 and 3.14 (its message is above); a python3.1x of yours is saved as <name>.pre-m16, the rollback puts it back"
P311=$(trap - ERR; "$UV" python find 3.11) || die "uv found no Python 3.11 (its message is above)"
P314=$(trap - ERR; "$UV" python find 3.14) || die "uv found no Python 3.14 (its message is above)"
ln -sf "$P311" "$BIN/python3.11"
ln -sf "$P314" "$BIN/python3.14"

# 3. node: one pinned version, skipped when it is already that one. Step 2 put ~/.local/bin first, so an older system node does not win
NV=22.22.3
ND=~/.local/share/node
if [ "$(node --version 2>/dev/null || true)" != "v$NV" ]; then   # a probe: no node yet is fine, so it ends in || true
  if [ ! -x "$ND/bin/node" ]; then
    if [ -e "$ND" ] || [ -L "$ND" ]; then die "$ND exists and is not node v$NV: move it away, run again"; fi
    get "https://nodejs.org/dist/v$NV/node-v$NV-linux-x64.tar.gz" "$T/node.tar.gz"
    claim node npm npx                    # all three names are looked at first: one of yours with an old .pre-m16 stops the block here, before anything is copied or replaced
    mark node-dir                         # written before the folder exists; the rollback copes with a marker and no folder
    if [ -e "$ND.m16-new" ]; then rm -r "$ND.m16-new"; fi
    mkdir "$ND.m16-new"
    tar -xzf "$T/node.tar.gz" -C "$ND.m16-new" --strip-components=1 || die "the node archive did not unpack"
    mv "$ND.m16-new" "$ND"                # same disk as its place, so this is one rename
  else
    if [ ! -e "$MK/rcm-m16-made-node-dir" ]; then die "$ND exists and is not node v$NV: move it away, run again"; fi
    claim node npm npx                    # this order's own folder from a run that stopped before the links were made
  fi
  for b in node npm npx; do save $b; ln -sf "$ND/bin/$b" "$BIN/$b"; done
fi
node --version                      # must print v$NV; if an older system node still wins, this line shows it

# 4. cargo: rustup in the user area, shell files untouched (the script puts ~/.cargo/bin first).
#    The marker is written only when neither ~/.cargo nor ~/.rustup existed before this step
if [ ! -x ~/.cargo/bin/cargo ]; then
  get https://sh.rustup.rs "$T/rustup-init.sh"
  [ -e ~/.cargo ] || [ -e ~/.rustup ] || : > ~/.local/share/rcm-m16-made-rust
  sh "$T/rustup-init.sh" -y --profile minimal --no-modify-path || die "rustup failed"
fi
~/.cargo/bin/cargo --version
command -v cc > /dev/null || die "there is no C compiler (cc): cargo cannot link, and installing one needs root"

# 5. gitleaks and gh. gitleaks: one pinned version, 8.19 or newer (older ones have no `gitleaks git`), skipped when it is already that one
GV=8.30.1
case "$(gitleaks version 2>/dev/null || true)" in
  *"$GV"*) ;;
  *)
    get "https://github.com/gitleaks/gitleaks/releases/download/v$GV/gitleaks_${GV}_linux_x64.tar.gz" "$T/gitleaks.tar.gz"
    tar -xzf "$T/gitleaks.tar.gz" -C "$T" gitleaks || die "the gitleaks archive did not unpack"
    claim gitleaks; save gitleaks; install -m 755 "$T/gitleaks" "$BIN/gitleaks" ;;
esac
gitleaks version
#    gh: the preset `requires` it by name, and only the name has to exist. The Linux path never calls gh and the worker has no
#    token, so there is no `gh auth login`. One pinned release, skipped when a gh already runs (any version). The probe sits in an `if`,
#    because a machine with no gh yet is fine
GHV=2.108.0
if ! gh --version > /dev/null 2>&1; then
  get "https://github.com/cli/cli/releases/download/v$GHV/gh_${GHV}_linux_amd64.tar.gz" "$T/gh.tar.gz"
  tar -xzf "$T/gh.tar.gz" -C "$T" "gh_${GHV}_linux_amd64/bin/gh" || die "the gh archive did not unpack"
  claim gh; save gh; install -m 755 "$T/gh_${GHV}_linux_amd64/bin/gh" "$BIN/gh"
fi
gh --version

# 6. Chrome: the exact version of Chrome for Testing named below, never a moving name. ~/.local/bin is touched last
CFT=159.0.8154.112
CD=~/.local/share/chrome-for-testing
[ -e "$CD" ] || mark chrome-dir
npx --yes @puppeteer/browsers install chrome@$CFT --path "$CD" || die "the Chrome download failed"
C=$CD/chrome/linux-$CFT/chrome-linux64/chrome
[ -x "$C" ] || die "chrome is not at $C"
deps=$(trap - ERR; ldd "$C") || die "ldd could not read $C"
case "$deps" in *"not found"*) die "chrome needs libraries this machine lacks (see below): $deps" ;; esac
"$C" --headless=new --no-sandbox --disable-gpu --dump-dom about:blank > /dev/null || die "chrome does not start"
printf '#!/bin/sh\nexec "%s" "$@"\n' "$C" > "$T/google-chrome"
claim google-chrome; save google-chrome; install -m 755 "$T/google-chrome" "$BIN/google-chrome"
google-chrome --headless=new --no-sandbox --disable-gpu --dump-dom about:blank > /dev/null || die "the google-chrome wrapper does not start chrome"
echo chrome ok

# 7. worker.toml: its pool and a [[repos]] entry for this repository (its name is the `repo` of the rcm-ci preset)
W="${XDG_CONFIG_HOME:-$HOME/.config}/rcm/worker.toml"
grep -n '^pool' "$W" || echo "worker.toml has no pool line"
grep -n -B1 -A3 '^\[\[repos\]\]' "$W" || echo "worker.toml has no [[repos]] entry"
#   the worker must be in pool linux: pool = "linux" at the top of worker.toml (or `rcm pair --worker --pool linux`).
#   `rcm machines` on the coordinator lists every worker with its pool: this one must show linux
#   if [[repos]] is missing, first copy the file: cp -p "$W" "$W.bak-$(date +%Y%m%d-%H%M%S)"
#   then add the three [[repos]] lines from the head of examples/preset/linux-checks.toml to the end of the file
#   and restart the worker service

# 8. Check, with the PATH the worker's service has. First the names the preset `requires`: the worker looks each one up just before it starts a job,
#    on the PATH the job gets (the service's PATH, unless the preset's `env` sets another). The block puts its tools in ~/.local/bin and adds
#    that folder to its own PATH, so a name that only ~/.local/bin has passes everywhere but there, and a job then ends at once with
#    `required tool <name> is missing`. SVC_PATH is the PATH you typed at the top: it is the job's only if it is the service's.
#    Then the launcher text of the example with --preflight. Every line must say ok (path and version) and the last line must be `exit 0`
GAP=
for n in git node gitleaks gh; do
  if ! ( PATH="$SVC_PATH"; hash -r; command -v "$n" > /dev/null ); then
    if [ -x "$BIN/$n" ]; then
      echo "step 8: $n is only in $BIN, not on the service PATH: add $BIN to the PATH of the worker's service, restart the worker service, set SVC_PATH at the top of this file to that PATH, and run this file again" >&2
    else
      echo "step 8: $n is not on the service PATH: install it where the service finds it, or add its folder to the PATH of the worker's service" >&2
    fi
    GAP="$GAP $n"
  fi
done
if [ -n "$GAP" ]; then die "step 8: the preset requires names that are not on the service PATH:$GAP"; fi
L=$(cat <<'EOF'
f="$HOME/.config/rcm/scripts/rcm-ci.sh"
[ -f "$f" ] || { echo "::rcm::summary::rcm-ci.sh is not installed on this machine"; exit 75; }
[ "$(uname -s 2>/dev/null)" = Linux ] && unset RCM_CI_PYTHON RCM_CI_SMOKE_PYTHON RCM_CHROME
exec /bin/bash "$f" "$@"
EOF
)
rc=0
env -i HOME="$HOME" PATH="$SVC_PATH" /usr/bin/nice -n 10 /bin/bash -c "$L" rcm-ci --preflight || rc=$?
echo "exit $rc"
[ "$rc" = 0 ] || die "step 8: --preflight exited $rc (its lines are above)"
```

- The text in step 8 is the launcher of `examples/preset/rcm-ci-linux.toml`, character for character.
  The build machine check below holds the same text a second time.
- `set -e` stops the block at the first failed command, and the `ERR` trap (`set -E` makes it work inside
  the helper functions too) prints the `m16 install stopped:` line with the line number and the command.
  The checks the block makes itself, such as a missing file or a name you own, go through `die` and say
  what is wrong. A failing step prints one such line, and a run that ends well prints none. Two things
  keep it so: a probe that may fail on a clean machine (`node --version` when there is no node yet) ends
  in `|| true` inside its `$( )`, because a failing command substitution in a condition would run the
  trap too; and a substitution whose failure stops the block starts with `trap - ERR;` and is followed
  by `|| die`, so the stop line is printed once, by `die`. No line that carries a step is an `a && b`
  list, because under `set -e` a failing first command of such a list does not stop the block. With `set -o pipefail`, a failed command on the left
  of a pipe would count too; the block has no pipe left, each download goes to a file first. The Chrome
  library check is a test on the `ldd` output, not a pipe into `grep`: it stops with one line when `ldd`
  prints `not found`, and passes when nothing is missing. A failed download stops the block before any
  link is made or replaced, so the entries in `~/.local/bin` stay as they were. At most a
  `<name>.pre-m16` copy of one of yours has been added next to it (step 2 makes its copies before uv
  runs), and the rollback takes that away.
- No step edits the service `PATH`. The script puts `~/.local/bin` first and `~/.cargo/bin` before that.
  Step 8 runs under `env -i` with the service's `PATH`, so a tool that only your login shell has shows up
  there.
- The worker looks the `requires` names up just before it starts a job, on the `PATH` the job gets (the
  service's, unless the preset's `env` sets another). If `node`, `gitleaks` or `gh` is only in
  `~/.local/bin`, `rcm machines` shows `tool_missing`. Step 8 therefore looks up every name the
  `rcm-ci` preset requires (`git`, `node`, `gitleaks` and `gh`) on the `PATH` you gave it, before it runs
  the launcher. `SVC_PATH` is the `PATH` the job gets only when you copied the service's `PATH` into it
  and the preset's `env` sets none of its own. A name it finds only in `~/.local/bin` stops the block (the tools stay installed) and
  tells you what to do: add `~/.local/bin` to the PATH of the worker's service, restart the worker
  service, put that PATH into `SVC_PATH` at the top of the file, and run the file again. Write the
  folder out as an absolute path; a `~` is not expanded in a service's `PATH`. A name found nowhere
  stops it too, with its own line. The versions are proven by the launcher run in step 8 and by
  nothing else.
- `gh` is installed because the preset requires its name, and for nothing else. The Linux path of the
  script never calls `gh` and the worker holds no token, so there is no `gh auth login` and nobody
  needs to log in; the name only has to be found. Step 5 downloads one pinned release of the official
  `cli/cli` archive for Linux amd64 over https (the node and gitleaks steps are amd64 only too) and
  skips the step when a `gh` already runs, whatever its version. Like the other steps it makes no
  checksum check; the pinned address is the only protection.
- `claim` and `save` guard what is yours in `~/.local/bin`. `claim` first looks at all the names a step
  is about to make (three for node) and stops the block when one of yours has an older `<name>.pre-m16`
  next to it; nothing has been written or copied by then. Then it writes the marker
  `~/.local/share/rcm-m16-made-<name>` with one word: `had` when you had an entry by that name, `new`
  when you had none, before anything else happens to that name. `save` puts the copy
  `<name>.pre-m16` next to your entry, once, and only for `had`; the copy is written under another name
  and renamed, so a `.pre-m16` that exists is a whole one. The block's own link or file then replaces
  your entry. A link that an earlier run, or uv, made is never taken for yours, because the word was
  written before any of them existed. A marker from an earlier run is not decided again.
- uv may put its own `python3.11` and `python3.14` links in `~/.local/bin` during `uv python install`
  (newer versions do), and it may replace a link of yours that points into its own folder. Step 2 asks
  it not to: `UV_PYTHON_INSTALL_BIN=0`, and a folder of its own in the temporary folder for the links.
  The block does not rely on that. Your entries are written down and copied before uv runs. Where you
  had nothing, a link uv made is overwritten by the block's own link, and the rollback removes whatever
  stands there. Where you had a `python3.11` or `python3.14` that uv replaced, the copy is what the
  rollback puts back. Where uv refuses because of one of yours (`already exists`), the block takes yours
  out of the way and runs uv once more. Either way the rollback leaves no dangling link in
  `~/.local/bin`.
- One marker per name in `~/.local/bin`: `rcm-m16-made-python3.11`, `rcm-m16-made-python3.14`,
  `rcm-m16-made-node`, `rcm-m16-made-npm`, `rcm-m16-made-npx`, `rcm-m16-made-gitleaks`,
  `rcm-m16-made-gh` and `rcm-m16-made-google-chrome`, each written before the link or file is made. A
  node that is already the pinned version, a gitleaks that is already that version, or a `gh` that
  already runs is not touched and gets no marker, so the rollback leaves it alone. Folder markers are `rcm-m16-made-node-dir`, `rcm-m16-made-chrome-dir`,
  `rcm-m16-made-uv` and `rcm-m16-made-rust`; `rcm-m16-made-script` holds `fresh`, or the name of the
  `.bak-` copy of the script you had.
- The marker `~/.local/share/rcm-m16-made-uv` is written only when `~/.local/share/uv` did not exist
  before step 2. When that folder already existed, step 2 leaves no marker and the rollback does not
  touch the folder. What this order added inside it stays: `bin/uv`, `bin/uvx` and `bin/env` (when step 2
  installed uv there) and the Python 3.11 and 3.14 builds. Remove them by hand only if they were not
  yours.
- The marker `~/.local/share/rcm-m16-made-rust` is written only when neither `~/.cargo` nor `~/.rustup`
  existed before step 4, and before the installer runs. When one of them already existed, step 4 leaves
  no marker and the rollback touches neither folder. What rustup added there stays: `~/.cargo/bin/cargo`
  and the other tools in `~/.cargo/bin`, and the toolchain in `~/.rustup`. Remove them by hand only if
  they were not yours. `rcm-m16-made-chrome-dir` follows the same rule for
  `~/.local/share/chrome-for-testing`.
- Run again after a stop that printed its line: the markers of the steps that already ran are kept, so
  your entries are not decided twice, and a node folder this order made is used as it is. A run that was
  cut off (the flag file) is different: run the rollback block, then this file.
- The worker must be in pool `linux`. The key is `pool` in `worker.toml` (the default is `default`), or
  `rcm pair --worker --pool linux` when you pair it. On the coordinator `rcm machines` lists every worker
  with its pool; the Linux worker has to show `linux`, or a `--pool linux` job waits for a worker that
  does not exist. A worker token bound to another pool is refused at start with `pool_mismatch`.
- **When it does not work.** If `ldd` in step 6 shows missing libraries, there is no Chrome that starts
  without root. If `cc` is missing in step 4, `cargo` cannot link. If the download addresses of steps 2
  to 6 are blocked, nothing installs, and the block stops on the first one with `download failed`. In
  each case the worker cannot run a full plan. Do not start the proof or stage 2, and tell the owner.

### Check the build machine too

The launcher runs on the build machine as well, so run the same text there with `--preflight`. Save the
block below as a file, `m16-build-check.sh`, replace the two `REPLACE-ME` values at its top, and run it
with `bash m16-build-check.sh` as the user the build machine's worker service runs as. The block refuses
to run while either value is missing or is not an absolute path. Read the values from the service's own
definition, not from your shell: the `EnvironmentVariables` of its launchd plist, or the `Environment=`
lines of its systemd unit, and the home folder of the account it runs as. A check under your own `HOME`
and `PATH` proves the wrong thing when the service has other ones. The block is complete on its own: it
defines `L` itself, with the same launcher text as step 8, and runs it under `env -i` with those two
values. On the build machine the answer is one line and exit 0.

```sh
SVC_HOME=REPLACE-ME                        # the HOME the build machine's worker service has: an absolute path
SVC_PATH=REPLACE-ME                        # the PATH that service has
case "$SVC_HOME:$SVC_PATH" in
  /*:/*) ;;
  *) echo "set SVC_HOME and SVC_PATH at the top of this file to the service's values first (absolute paths)" >&2; exit 1 ;;
esac
L=$(cat <<'EOF'
f="$HOME/.config/rcm/scripts/rcm-ci.sh"
[ -f "$f" ] || { echo "::rcm::summary::rcm-ci.sh is not installed on this machine"; exit 75; }
[ "$(uname -s 2>/dev/null)" = Linux ] && unset RCM_CI_PYTHON RCM_CI_SMOKE_PYTHON RCM_CHROME
exec /bin/bash "$f" "$@"
EOF
)
rc=0
env -i HOME="$SVC_HOME" PATH="$SVC_PATH" /usr/bin/nice -n 10 /bin/bash -c "$L" rcm-ci --preflight || rc=$?
echo "exit $rc"
# expected, these two lines and nothing else:
# rcm-ci preflight: build machine path: nothing to check here
# exit 0
```

Both lines must be there. With no first line, or with any other exit code, it is not a pass: the
launcher found no script (it prints `::rcm::summary::rcm-ci.sh is not installed on this machine` and
exits 75), or `HOME` or `PATH` is not the service's.

### What `ok` in `rcm machines` does not tell

The verdict of `rcm machines` checks `argv[0]` and the `requires` names on the service `PATH`. It does
not check the installed script, because the launcher hides the script's path, and it does not check any
version. So `ok` is not proof that the worker can run `rcm-ci`. Run `rcm-ci.sh --preflight` through the
launcher, as step 8 does.

### Proof before stage 2

Run ten different commits that were green on the build machine, one at a time, on the Linux worker:

```sh
rcm run rcm-ci --pool linux --source git_ref --ref <sha> -f plan=full --no-wait
```

All ten must end `succeeded` with exit code 0. Any other result restarts the count. Exit code 75 is the
exception: fix the cause and run it again without counting it. Record how long each run took; they
decide `timeout_seconds` for the slower machine.

### Gates

A gate is a stop before the next step: look at one real job of the build machine, or at the output of
`rcm reload --dry-run` and `--preflight`, before the change reaches every pull request.

| Gate | When | What to look at | If it is off |
|---|---|---|---|
| G1 | right after the new `rcm-ci.sh` is installed on the build machine, preset unchanged | the first job the watcher submits afterwards: its status texts have the same shape as before (`rcm job N running`, then `rcm job N passed…`, `same files as …` or `documents only since …`) and its log has no `tools`, `from PATH` or `preflight` line | put the `.bak-` copy back with `mv` (rollback, item 3) |
| G2 | right after stage 1 (the build machine uses the launcher too) | the next job runs in pool `mac2` on the build machine's worker in pool `mac2`, and its log has `== venv`, which means the launcher found the script. A job that ends with 75 a few seconds after it starts is wrong | put the old `argv` back and `rcm reload`; push again the pull requests submitted meanwhile |
| S6b | just before stage 2, after the proof | (1) `rcm reload --dry-run` names only the stage 2 keys (and `pools` if you had removed it); (2) `--preflight` on the Linux worker exited 0 within the last 24 hours; (3) `rcm machines --json` shows the worker's `rcm-ci` as `ok`, not `other_pool`; (4) the owner has decided whether the build machine's own lanes may take `rcm-ci`, and has read the stop rule below; (5) the build machine's job durations of the four weeks before are written down as the baseline | any one is missing: do not turn stage 2 on |
| S7w | right after stage 2, then once each business day for a week | right after: `rcm machines --json`, the `rcm-ci` verdict of every lane, and no two `rcm-ci` jobs `running` on one computer in the first hour. Each day: every `rcm-ci` job of the last 24 hours that ran on the Linux worker (`rcm jobs --json`, `ran_on`), looking for exit code 75 and for `failed`; in the first week run a failed sha again with `--pool mac2` and compare. After the week: jobs per worker, how many the build machine's own lanes took, and the overlaps | the stop rule below, the same day. A week is a small sample; say so in the report |

### Submitting by hand, and when the worker fails

A job submitted by hand is not relayed. Nothing posts its result when the worker has no token. So name
the pool, and `rcm-ci` runs on the build machine, which posts it:

```sh
rcm run rcm-ci --pool mac2 --source git_ref --ref <branch>
```

Do the same with `-f mutcheck=only` (on a machine without a token it ends 75).

When a pull request shows `infra at tools` or `lost`, the job ran on a machine that could not finish it.
Resubmit with `--pool mac2`, then run `--preflight` on the worker and fix what it names. The status text
is `error · unavailable · #N · infra at tools` for a 75 the watcher relays, and `error · unavailable ·
#N · lost` when the worker disappeared in the middle of a job.

**Stop rule.** If a job on the Linux worker ended with 75, or ended `failed` and the same commit is
green when it runs with `--pool mac2`, do this the same day:

1. The server-side revert. Remove the three stage 2 keys from the preset, then `rcm reload --dry-run`
   and `rcm reload`. This needs no access to the worker and no restart, and it takes the setup back to
   stage 1.
2. Resubmit the pull requests that were hit with the `--pool mac2` command above.
3. Run `--preflight` on the worker and fix the cause.
4. Turn the stage 2 keys back on only after `--preflight` exits 0 and one run with `--pool linux`
   matches the build machine's green.

When the worker is reachable you can use `accept_any = false` in its `worker.toml` and a worker restart
instead of step 1. Twice in a row means the rollback below.

### Rollback

Go back in reverse. Nothing is lost: the statuses live on GitHub, and a new push posts a new one.

1. The preset: put back the `argv` the preset had before (from the copy of the `[[presets]]` block you
   made before stage 1), remove the `pools` line and the stage 2 keys you added, then
   `rcm reload --dry-run` and `rcm reload`. The dry run names `argv`, `pools` and, if stage 2 was on, the
   stage 2 keys. Do not only delete the `argv`: a preset without an `argv` does not load.
2. On the Linux worker, save the block below as a file, `m16-rollback.sh`, and run it with
   `bash m16-rollback.sh` as the user the worker service runs as. It is safe to run twice, and it is the
   way back from a run of the install file that was cut off at any point. It acts only on the markers
   that are still there and removes each marker as it goes, so a second run finds nothing to do. If one
   thing cannot be taken back (a folder it cannot remove, a copy it cannot move), the block says so,
   keeps that thing's marker and the running flag, and ends with a non-zero exit code; the install file
   keeps refusing to start. Fix the cause and run the block again.

```sh
MK=~/.local/share
BIN=~/.local/bin
BAD=                                            # set when something could not be taken back; the block then ends non-zero and keeps the running flag
left() { echo "rollback: could not take back $*" >&2; BAD=1; }
for n in python3.11 python3.14 node npm npx gitleaks gh google-chrome; do
  m="$MK/rcm-m16-made-$n"
  [ -e "$m" ] || continue                       # this order did not touch it: leave it alone
  s=$(cat "$m") || { left "$m (it cannot be read)"; continue; }
  ok=1
  if [ "$s" = new ]; then
    rm -f "$BIN/$n" || ok=                      # nothing of yours was there: what stands there now is ours (or a link uv made)
  elif [ "$s" = had ]; then
    if [ -e "$BIN/$n.pre-m16" ] || [ -L "$BIN/$n.pre-m16" ]; then
      mv -f "$BIN/$n.pre-m16" "$BIN/$n" || ok=  # the copy of what was yours goes back over the link; with no .pre-m16 yours was never replaced and stays
    fi
  fi
  rm -f "$BIN/$n.pre-m16.part" || ok=           # a copy that was cut off
  if [ -z "$ok" ]; then
    left "$BIN/$n (its marker stays, so a second run tries again)"
  else
    rm -f "$m" || left "$m"                     # an empty marker (a write that was cut off) changes nothing and goes too
  fi
done
drop() {   # $1 = a marker name, then folders: removes the folders and then the marker, only when the marker is there and every folder went
  m="$MK/rcm-m16-made-$1"; shift
  [ -e "$m" ] || return 0
  ok=1
  for d in "$@"; do
    if [ -e "$d" ] || [ -L "$d" ]; then
      rm -r "$d" || { left "$d (its marker stays, so a second run tries again)"; ok=; }
    fi
  done
  if [ -n "$ok" ]; then rm -f "$m" || left "$m"; fi
}
drop node-dir ~/.local/share/node ~/.local/share/node.m16-new
drop chrome-dir ~/.local/share/chrome-for-testing
drop uv ~/.local/share/uv
drop rust ~/.cargo ~/.rustup
S=~/.config/rcm/scripts/rcm-ci.sh
if [ -e "$MK/rcm-m16-made-script" ]; then
  ok=1
  B=$(cat "$MK/rcm-m16-made-script") || ok=       # an empty marker (a write that was cut off) leaves B empty and changes nothing
  rm -f "$S.new" || ok=
  if [ "$B" = fresh ]; then
    rm -f "$S" || ok=
  elif [ -n "$B" ] && [ -f "$B" ]; then
    mv -f "$B" "$S" || ok=
  fi
  if [ -n "$B" ] && [ "$B" != fresh ]; then rm -f "$B.part" || ok=; fi
  if [ -n "$ok" ]; then rm -f "$MK/rcm-m16-made-script" || left "$MK/rcm-m16-made-script"; else left "$S (its marker stays, so a second run tries again)"; fi
fi
if [ -n "$BAD" ]; then
  echo "rollback is NOT complete: what is named above is still there. The running flag stays, so the install file still refuses to start. Fix the cause, then run this block again." >&2
  exit 1
fi
rm -f "$MK/rcm-m16-running" || { echo "rollback: could not remove $MK/rcm-m16-running; remove it by hand" >&2; exit 1; }
```

   - A name in `~/.local/bin` goes by its marker (`rcm-m16-made-node`, `rcm-m16-made-gitleaks`,
     `rcm-m16-made-gh`, `rcm-m16-made-google-chrome`, and the same for the other four names), which
     says `had` or `new`.
     For `new`, nothing of yours was there, so whatever stands there now is removed: our link or file,
     or a link uv made. For `had`, the `<name>.pre-m16` copy the install made is moved back over it. That
     restores what was yours, content and link target. When there is no `.pre-m16`, the install was cut
     off before it replaced yours, and yours is still in place. A node or a gitleaks that was already the pinned version, or a `gh` that
     already ran, has no marker and stays.
   - `~/.local/share/node` (and `~/.local/share/node.m16-new`, the folder the unpack uses) and
     `~/.local/share/chrome-for-testing` go with their folder markers, `rcm-m16-made-node-dir` and
     `rcm-m16-made-chrome-dir`. If
     `~/.local/share/chrome-for-testing` already existed before step 6, there is no marker and the
     folder stays; the Chrome this order added is `chrome/linux-<CFT>` inside it, and you remove that
     by hand if it was not yours.
   - `~/.local/share/uv` only when `~/.local/share/rcm-m16-made-uv` exists, and `~/.cargo` and
     `~/.rustup` only when `~/.local/share/rcm-m16-made-rust` exists. Step 2 put uv in `bin` inside its
     folder, so `uv`, `uvx` and `env` go with it. Without a marker the tool was there before this order,
     so the block leaves it; what stays behind is listed below.
   - The script `~/.config/rcm/scripts/rcm-ci.sh`: the marker `rcm-m16-made-script` holds `fresh` when
     step 1 found no script, and the block removes the one it installed. Otherwise it holds the name of
     the `.bak-` copy of the script the worker had, and the block puts that copy back with `mv`. Older
     `.bak-` copies are not touched.
   - The caches `~/.cache/uv` and `~/.npm` may go or stay.
   - The shell profile lines the uv installer may have added to `~/.profile`, `~/.bashrc` or `~/.zshrc`
     (`UV_NO_MODIFY_PATH=1` prevents them): look at them before you run the block, and remove them
     only when `~/.local/share/rcm-m16-made-uv` exists, because the block removes that marker.
   - Restore `worker.toml` from the `.bak-` copy that step 7 made, restart the worker service, and
     remove `accept_any = false` if the stop rule put it there. If step 7 added nothing, there is no
     copy and nothing to restore.
3. On the build machine, put the `.bak-` copy of `rcm-ci.sh` back with the same `mv` as the install
   (see «Never copy over» above).

What stays behind by design:

- The empty folders the install made: `~/.local`, `~/.local/bin`, `~/.local/share`, `~/.config`,
  `~/.config/rcm`, `~/.config/rcm/scripts` and `~/.cache`.
- The caches `~/.cache/uv/` and `~/.npm/`.
- What this order added inside a folder that was yours before it, because the folder has no marker:
  `~/.local/share/uv/bin/` and `~/.local/share/uv/python/` (uv and its Python builds),
  `~/.cargo/bin/` and `~/.rustup/` (rustup and the toolchain), and
  `~/.local/share/chrome-for-testing/chrome/` (the Chrome that was downloaded).

Everything else the install made is gone, and everything you had is where it was, with the same content
and the same link targets. A test runs the install and this block in a throw-away home to prove it, and
fails when a path stays that this list does not name.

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
   `tests/test_rcmw_version_lock_m5u.py` fails and every `--locked` cargo command refuses to run —
   and turn the changelog's `[Unreleased]` section into `## [x.y.z] - YYYY-MM-DD` with a compare
   link at the bottom (feature branch → pull request to `dev`).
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
