# Command reference

Every `rcm` command with its options, and the exact exit codes.
For a first look, read the [README](../README.md); for a walkthrough with screenshots, the
[usage guide](usage.md). `rcm <command> --help` prints the same options for the version you have.

The same page in Korean: [명령 안내](commands.ko.md).

**Contents** — [Commands](#commands) ·
[Setting up and running machines](#setting-up-and-running-machines) ·
[Exit codes](#exit-codes) · [Keeping the client current](#keeping-the-client-current)

## Commands

| command | what it shows |
|---|---|
| `rcm run PRESET [-f k=v] [--source tree\|git_ref] [--ref REF] [--priority P] [--pool NAME] [--machine ID] [--no-cache] [--by LABEL] [--link URL [--link-label TEXT]] [--no-join] [--no-reuse] [--no-supersede] [--keep] [--at TIME \| --in DURATION] [--no-wait] [--exclude PATTERN] [--dir DIR] [--fetch-artifacts [--output DIR] [--force] [--dry-run]] [--timeout S] [--poll]` | snapshot → submit (joins an identical active job) → upload (only changed files when the server caches) → wait. `--ref` for `git_ref` presets: no snapshot, the server fetches the ref. `--priority low\|normal\|high`; `--no-cache` uploads a full tarball; `--link` shows an http(s) page — its pull request, say — next to the job's name in the web UI ([job links](configuration.md#linking-a-job-to-a-page)); `--no-join` never joins an identical job; `--no-reuse` runs the job even when an identical one passed within 7 days — otherwise a tree upload that already passed is answered from that pass and prints one `reused job #N` line ([reuse](configuration.md#answering-from-a-job-that-already-passed)); `--no-supersede` keeps your older job of the same branch when the preset would clear it ([superseding](configuration.md#superseding-older-jobs-of-the-same-branch)); `--keep` puts the job's artifacts on the [shelf](configuration.md#keeping-a-jobs-files-the-shelf) and prints a link any browser on the network opens; `--at 15:00` or `--in 90m` hands the server a time instead and the job waits as `scheduled` ([running a job later](configuration.md#running-a-job-later---at-and---in)); `--no-wait` returns as soon as the job is queued and prints its position and ETA; `--exclude` adds an `.rcmignore` pattern; `--dir` snapshots another directory; `--fetch-artifacts` writes the files the job made back into the folder you sent, or into `--output DIR`, where `--force` overwrites files you edited and `--dry-run` only shows what would happen; a `git_ref` job needs `--output`, and `--no-wait` does not go with it ([getting the files back](usage.md#8-getting-the-files-back)); `--source` chooses when a preset takes both an upload and a ref (`--ref` alone means `git_ref`); `--machine ID` pins the job to one machine (a check preset with any token, anything else admin) |
| `rcm wait --job N [--timeout S] [--poll] [--return-on-action] [--notify]` | follows the job over the event stream, polls every 2 s if the stream is refused. `--return-on-action` returns with exit 4 when the job needs a person, and `--notify` shows a desktop notification when the wait ends |
| `rcm eta PRESET [-f k=v] [--priority P] [--pool NAME] [--json]` / `rcm eta --job N` | queue position, jobs ahead, wait, expected duration, finish time and the confidence of that estimate; a job that is already running shows its state and elapsed time instead of a wait |
| `rcm top [--watch N] [--json]` | one screen: queue with reasons and ETAs, recent results, medians, host load (CPU · memory · disk · GPU · top processes) |
| `rcm jobs [--mine] [--state S] [--pool NAME] [--ref REF] [--json]` | queued, running and recent jobs; `--mine` needs your token and includes jobs you joined. With `RCM_LABEL` set, `--mine` shows only this session's jobs: those whose requester or joiner label is that name, or that this machine's state file says the session submitted or joined. The branch or ref is printed in full (`rcm top` still cuts it at 32 characters) |
| `rcm logs N [--follow]` | the job log (your jobs, jobs you joined, or any job with an admin token). stdout carries only the job's log bytes and, for a job that has ended, the whole log, read to the end even past 4 MiB; anything else, such as the `server: found … on this network` line of `server = "auto"`, goes to stderr |
| `rcm artifacts N [--fetch --output DIR] [--force] [--dry-run] [--resume]` | what the job produced, and fetching it. `rcm run --fetch-artifacts` does it in one step, into the tree you submitted |
| `rcm keep N [--json]` | put a job on the [shelf](configuration.md#keeping-a-jobs-files-the-shelf) while its bundle still exists (a running job goes on it when it finishes) and print the link |
| `rcm shelf [--state active\|stale\|all] [--preset P] [--json]` · `rcm shelf get N\|URL --output DIR` · `rcm shelf rm N` | what is on the shelf, with the day each item moves to cleanup pending; `get` downloads a kept job's files again, from any computer and without a token (`--latest PRESET [--branch B]`, `--file PATH`); `rm` removes one now (admin) |
| `rcm check [--config PATH] [--preset NAME]… [--json]` | is everything in place: the server, this computer's token, the presets, the disk; the `token` row also names the repositories this token can go live for. Each row is `ok`, `warn` or `FAIL`, and any `FAIL` exits 1. `--config server.toml` also checks that server's data folder. `--preset NAME` (repeatable) checks only what that preset needs: a `FAIL` that belongs only to other presets or repositories is shown as `warn` and the exit code rules stay the same. `--json` prints the rows as one document ([keys](usage.md#checking-for-one-preset-as-json)) |
| `rcm version [--json]` | the installed version, and which server version it follows |
| `rcm presets [--json \| --keys]` | presets the server offers and their inputs. `--keys` prints the config keys this rcm accepts as one JSON document (`keys_version`, `rcm_version`, `preset_keys`, `input_keys`, `input_types`, `needs_keys`, `retry_keys`) instead; it cannot go with `--json` ([details](#the-keys-this-rcm-accepts-rcm-presets---keys)) |
| `rcm discover [--json] [--timeout S]` | rcm servers on this network (mDNS); `rcm check` says `(found on this network)` when it used one |
| `rcm machines [--json] [--machine ID] [--decisions [--days N]] [--repo-share NAME=on\|off]` | every machine that runs jobs: host, pool, lanes, its environment fingerprint (`xcode 27.2 · flutter 3.47.8`) and how many presets it can run, with the reasons for the rest. `--machine` shows one machine's verdict per preset and its checks ([machines](configuration.md#which-machine-runs-a-job)). `--decisions` prints, per preset, where its `any-capable` jobs would have gone if the fastest machine had been chosen: it is only a record, nothing is moved (`--days` 1 to 45, default 14; [where a job would go](configuration.md#where-a-job-would-go-recorded-not-applied)). `--repo-share app=on` (or `off`) is the one option that changes the server: it switches sending that repository's code to other machines (admin token; [presets with no placement written](configuration.md#presets-with-no-placement-written)) |
| `rcm recheck MACHINE [CHECK…]` | run a machine's check presets again after you fixed it (admin) |
| `rcm cancel N [--any-requester]` · `rcm pause` · `rcm resume` | cancel (joiners only leave the join list) · pause/resume the queue (admin). `rcm cancel` uses the cancel token `rcm run` saved; `--cancel-token T` or `--submission-id ID` names another one. With `RCM_LABEL` set (the session's name, taken as given; the server refuses a submission whose label is longer than 120 characters), `rcm cancel N` first reads the job and, for a job that is not this session's, sends nothing and exits 2 — unless this machine's state file says the session submitted or joined it. `--any-requester` skips that check, and `--cancel-token` or `--submission-id` never goes through it. When the check itself fails nothing is sent: it exits 2 if the server refuses (401, 403 or any 4xx but 404) and exits 3 if the server cannot be reached or answers 5xx. A job cancelled once is no longer on record, so sending it again takes `--any-requester`. The saved cancel token is picked from this session's entries first; without `RCM_LABEL` nothing changes |
| `rcm reload [--dry-run] [--json]` | re-read the config file and its `include` files — presets and repos only, no restart (admin); `--dry-run` names what would change and applies nothing |
| `rcm gc [--dry-run] [--json] [--timeout S] [--config PATH]` | free disk space on the server now (admin). `--dry-run` only lists what would go; with `--config server.toml` it needs no running server |
| `rcm bump N [--priority high]` | change a waiting job's priority (admin) |
| `rcm release-hold N [--reason TEXT] [--json]` | after you checked the machine, release the hold an `irreversible` job left on its concurrency group (admin). `--reason` goes into the audit trail; exit 1 when the job has no open hold ([when a group is held](operating.md#when-a-group-is-held-rcm-release-hold)) |
| `rcm release new [--repo R] [--ios X] [--android Y] [--yes\|-y] [--json]` · `list [--json]` · `delete N [--json]` · `open N [--json]` | store version drafts (admin). With no version arguments `new` asks only for the names, offering the server's hints: enter takes the hint, `-` skips that store, `--yes` takes both. `open` prints the address of the version page |
| `rcm release status [REPO\|--repo REPO] [--build-name X] [--json]` | both stores' review state: runs the repository's `status` role, waits, and prints each store's version, build, state and the store's own word (any client token) |
| `rcm release golive [REPO\|--repo REPO] --build-name X --platform ios\|android\|both --plan [--json]` · `… --confirm-build-number N [--at TIME \| --in DURATION]` | going live with an approved build ([going live](configuration.md#going-live-golive)). `--plan` reads approval and the approved build and waits; without it you ask for the release now or at a time, with the approved build number you typed (an admin token, or a client token granted release for that repository). `--plan` also says whether this token can go live (`can_release` and `can_release_why` in `--json`). Both are `null` from an older server, or when the server could not read the right; the plan then adds no line about it. Nothing goes live on approval by itself |

Every estimate carries a `confidence`: `high` (median of ≥ 5 real runs), `med` (fewer), `low`
(a preset or default guess), `group wait` (blocked by a concurrency group) or `overdue`. Unknown
values print as `—`, never as `0`.

Every command above except `rcm discover` and `rcm version` also takes `--server URL`,
`--token TOKEN` and `--client-config PATH`, which replace `RCM_SERVER`, `RCM_TOKEN` and
`~/.config/rcm/client.toml` for one command, and `--no-follow`, which runs the installed rcm instead
of [the server's version](#keeping-the-client-current). So does `rcm pair` below.

## Setting up and running machines

| command | what it does |
|---|---|
| `rcm setup --role ROLE [--yes\|-y]` | writes the config, and a service file for every role but `client`, then prints the lines to run. [Set a machine up](operating.md#set-a-machine-up-rcm-setup) has every option: `--bind` `--port` `--data-dir` `--reuse-data-dir` `--advertise` `--no-advertise` (coordinator roles), `--server` `--pair` `--knock` (worker and client), `--pool` `--lanes` (worker), `--by` (client), `--label` `--service-file` (every role but `client`), `--config` `--force` (every role) |
| `rcm doctor [--role ROLE] [--json] [--offline] [--server URL] [--config PATH] [--service-file PATH] [--shell-path]` | what this machine can build and test, and what to install first ([rcm doctor](operating.md#check-a-machine-before-you-use-it-rcm-doctor)) |
| `rcm pair --worker\|--client [--pool P] [--name N] [--replace] [--ttl MINUTES] [--cancel]` | on the coordinator, with an admin token: open a pairing window and print a one-time code. `--replace` deletes that name's release grants and cancels its go-live jobs that have not started |
| `rcm web [--config PATH]` | print a link that opens the coordinator's web page signed in as this computer: a one-time ticket good for 10 minutes, never a token. Run it on the computer whose browser you want signed in |
| `rcm become-coordinator [--server URL] [--config PATH] [--yes] [--cancel] [--old-main-gone]` | on a paired worker's own machine: ask the coordinator to move here (admin token from `RCM_TOKEN` or a prompt), show the check, ask `[y/N]` and follow the progress. The coordinator's web page is the main way; this calls the same API. `--yes` skips the question and is required without a terminal (exit 2 otherwise), `--cancel` cancels the move, `--old-main-gone` starts this machine as the coordinator when the old one is gone for good. Exits 0 when done, 1 when refused, cancelled or rolled back, 2 for usage, 3 when unknown, 130 after Ctrl-C (it cancels once first) ([moving the coordinator](operating.md#moving-the-coordinator-to-another-machine)) |
| `rcm token add NAME [--admin\|--worker] [--release REPO]` · `rcm token list` · `rcm token revoke NAME` · `rcm token grant NAME release --repo REPO` · `rcm token revoke-grant NAME release --repo REPO` | on the server: make, list and end tokens. `grant` lets a client token go live for one repository (`--release` does the same when the token is made) and `revoke-grant` takes that back; `list` shows it in the `grants` column. `revoke` cancels every go-live job that has not started and that the token, or a browser signed in with it, booked. `revoke-grant` cancels the go-live jobs booked with that grant in that repository that have not started. Both print on stderr the jobs they cancelled (`cancelled go-live job(s) #N (not started)`) and one line for each running job they left (`still running: #N — rcm cancel N stops it`), and exit **0**. A running job they left gets no next attempt: when it exits 75, it ends `cancelled`. After you change a repository's `url` in the config, have the server re-read it (`rcm reload`) before you `grant`: the server checks a grant against the url it has loaded. When the token already had the grant, or had it for an older `url` of the repository (`granted … again`), `grant` adds a line: if you changed the config and the server still refuses the release, the server has not re-read it, so run `rcm reload`. In the `grants` column, `(not configured)` means that repository is no longer in the config. `(url changed)` means the config's `url` for it is not the one the grant was given for, so the grant no longer opens a release once the server has re-read the config: have the server re-read it (`rcm reload`), then `grant` again. Without a config file `list` shows neither mark. Without one, `grant` and `add --release` cannot check the repository: they exit **2** and ask for `--config`. `--config PATH` or `--data-dir DIR` goes before `add`, `list`, `revoke`, `grant` or `revoke-grant`. It opens the database directly, so it exits **2** while a handover is draining, sealed or pending, and on a machine that already handed the coordinator over |
| `rcm serve [--config PATH] [--data-dir DIR] [--bind ADDRESS] [--port N] [--debug]` | run the server in this terminal. On a machine whose coordinator moved away (it has `handed-over.json`) it serves only the moved page, and it exits 1 when it cannot become a worker of the new coordinator, so the service manager starts it again ([moving the coordinator](operating.md#moving-the-coordinator-to-another-machine)) |
| `rcm worker [--server URL] [--pool P] [--lanes N] [--name NAME] [--config PATH] [--data DIR] [--check] [--once] [--no-follow]` | run a worker in this terminal. `--check` only verifies the server, the token, the pool and the repositories; `--once` stops after one job |
| `rcm leave [--config PATH] [--yes] [--json]` | on a worker computer: leave the coordinator this worker is connected to and remove this computer's worker settings and service. It asks first and names the jobs it cancels (`--yes` skips the question; without a terminal and without `--yes` it asks nothing and exits 2). Exit **0** once the coordinator confirmed, **1** when the coordinator refused and nothing here changed, **2** for a usage error or "no", **3** when the coordinator could not be reached: this computer has already stopped and a notifier tells the coordinator when it answers. `--json` prints one line of ten keys. Details: [a worker leaves](operating.md#a-worker-leaves-rcm-leave) |
| `rcm init server\|client\|worker [--path PATH] [--force]` | write a config file from the template and nothing else. `client` needs `--server URL`; `worker` takes `--server` `--pool` `--lanes` `--name`, and `--service-file` to write a service file instead |
| `rcm skills list` · `rcm skills install --into DIR [--force]` | the Claude Code skills rcm ships for [connecting a project](usage.md#the-store-tab-connecting-a-project). `install` also refreshes the project's own `scripts/rcm/rcm_candidate.py` when it is there ([details](#refreshing-the-candidate-helper-rcm-skills-install)) |

### The keys this rcm accepts: `rcm presets --keys`

`rcm presets --keys` prints one line of JSON, the keys this rcm's config loader accepts, so a tool that writes a `server.toml` or a presets file can check its keys against the build that will read them (`preset_keys` is cut short here):

```json
{"input_keys":["choices","default","description","max_length","name","pattern","type"],"input_types":["string","choice","bool","int"],"keys_version":1,"needs_keys":["disk_gb","gpu_max_percent","memory_gb","os"],"preset_keys":["argv","artifacts","artifacts_on","check_ref","checks","…"],"rcm_version":"1.0.0","retry_keys":["interval_seconds","max_attempts","on_exit"]}
```

`preset_keys` are the keys of a `[[presets]]` table, `input_keys` those of a `[[presets.inputs]]` table (`input_types` are the values its `type` takes), `needs_keys` those of `[presets.needs]` and `retry_keys` those of `[presets.retry]`. The key lists are sorted, and `keys_version` is 1.

The list is only worth anything when it is the list the server reads, so the command asks the server's `/api/health` for its version (nothing else) and refuses, with exit code 2 and nothing on stdout, when:

- this rcm's version differs from the server's: run it without `--no-follow`, so the installed `rcm` follows the server to its version;
- this rcm is an `editable` or `source` install of the same version number: a development tree can carry keys the server's release does not, so use a release install.

Exit code 3 means the server could not be reached. The check cannot tell a development tree that runs under a release's version number, or one that was installed with `pip install .`, from a release: both look like a `wheel` install.

### Refreshing the candidate helper: `rcm skills install`

Besides the files under `.claude/skills/`, `rcm skills install --into DIR` looks at one file outside it: the project's own copy of the candidate helper, `scripts/rcm/rcm_candidate.py`. It never creates the file; it only refreshes it when it is there. Each run prints one line for it:

- `kept     scripts/rcm/rcm_candidate.py`: the copy is the packaged template; nothing is written
- `updated  scripts/rcm/rcm_candidate.py (generated copy; old bytes in scripts/rcm/rcm_candidate.py.bak)`: the copy carries the marker `# generated by rcm-store-connect` in its first five lines; it was rewritten and the old bytes saved
- `skipped  scripts/rcm/rcm_candidate.py (differs; use --force to overwrite)`: the marker is gone, so the project owns the file now; the command exits 1
- `updated  scripts/rcm/rcm_candidate.py (forced; old bytes in …)`: the same file with `--force`
- `skipped  scripts/rcm/rcm_candidate.py (not a regular file; left as is)`: see below; the command exits 1

- The old bytes go to `scripts/rcm/rcm_candidate.py.bak`. An existing `.bak` is never overwritten: the next free name `.bak.1`, `.bak.2` … is used, and the line names it.
- The new file keeps the old file's permission bits (the `0o777` part; setuid, setgid and sticky are not carried). It is written to a temporary file next to it and moved into place, so a failure leaves the old file as it was and exit code 2.
- Paths are not followed. A `symlink` at `scripts/rcm/rcm_candidate.py`, a `symlink` or a regular file for `scripts` or `scripts/rcm`, or a folder where the file should be is left as is, even with `--force`; the last line on stderr is `rcm: skills: N path(s) are not regular files — left as is; --force does not write through them`.
- Deleting the marker line protects a copy you changed on purpose: it is `skipped` until you pass `--force`.
- The copies under `.claude/skills/` work as before: `written`, `kept`, or `skipped` without `--force`.

Run it with an rcm that follows the server. A pinned or `--no-follow` rcm of an older version uses its own older template, so the file goes back to an older helper (the newer bytes are kept in the `.bak`). The skill `rcm-connect` points at the template, `rcm-store-connect/templates/rcm_candidate.py`.

## Exit codes

| `rcm run` · `rcm wait` exit | meaning |
|---|---|
| 0 | job succeeded |
| 1 | job failed (see `summary`, plus `failed_step` when the script declared one and `last_step` otherwise), or a preset that [retries](configuration.md#trying-again-later-presetsretry) still said "not yet" on its last attempt (`exhausted`) |
| 2 | cancelled, timed out, or a schedule that never started (`expired`) |
| 3 | **unknown**: lost after a server restart, server unreachable, or `--timeout` elapsed. Never treated as a failure. |
| 4 | only with `--return-on-action`: the job asked a person to act (`::rcm::action::`) and **keeps running**. Resume with `rcm wait --job N`. |
| 5 | only when you asked for the files (`rcm run --fetch-artifacts`, `rcm artifacts N --fetch`): they are not all here. `rcm run` says 5 only when the job itself passed; `rcm artifacts` says it whatever the job's result ([getting the files back](usage.md#8-getting-the-files-back)) |

A `retried` attempt is not an end: `rcm wait` follows its `retried_as` to the next attempt and
exits with the last one's code ([trying again later](configuration.md#trying-again-later-presetsretry)).

Usage errors and validation failures that never reach the server also exit 2, including `rcm run`
when the server cannot be reached before submit. So does a submission the server refuses for
certain without making a job — 400, 401, 403, 413, a 409 whose code is `schedule_exists`
or `release_route_required`, and a 409 `no_capable_machine` or `tool_missing` for a
[`local_only`](configuration.md#keeping-a-preset-on-the-server-local_only) preset the
server's lanes cannot take; any other 409 is 3, since rcm cannot tell whether a job was made.
Two options add to that list: with `--machine`, every 404 and 409 is 2, and with `--ref`, so is a
ref the server cannot resolve.
`rcm wait` gives an unreachable server 60 s to come back (printing `reconnecting…`) before
exiting 3; `rcm eta`, `rcm jobs` and `rcm top` fail fast with `cannot reach <url>` and exit 3.

When the coordinator moves to another machine, the commands follow it
([the rules](configuration.md#second-build-machine-remote-worker)). A command that gets
`503 handed_over` from the old coordinator, or a paired client with a fixed non-loopback address
that finds exactly one server proving its identity, prints `server moved: <old> → <new>` on stderr,
sends the request again to the new address and writes `server-moved.json` next to `client.toml`.
`rcm run` waits while the coordinator is handing over (`409 handing_over`): it asks again every
5 seconds and prints `the coordinator is moving to another machine — waiting (Ctrl-C to stop)`
once, then once a minute, instead of exiting 2; Ctrl-C exits 130. After a move `rcm wait`
continues only when the same job number on the new coordinator has the preset and creation time
it last saw; otherwise it exits 3 with `job N on <url> is not the job this command was waiting for`.
`rcm worker --check` shows `using <new> (moved from <old> at <time>)` on its `server` row while
the worker follows a move.

## Keeping the client current

From 0.8.0 the installed `rcm` follows the server: when the
server runs another version, the next command downloads the server's own client, checks its
sha256 and runs it (`RCM_CLIENT_VERSION=installed` turns that off). Use
`examples/session/update-client.sh` for the first install and to upgrade the installed `rcm`
itself ([keeping clients on the server's version](operating.md#keeping-clients-on-the-servers-version)).

`rcm check` fails its `client` row only when the client is below the server's `min_client_version`.
The base floor rises only when the wire contract breaks. The number the server sends is the
highest of that base floor and the floors of the features the server has turned on: cancelling
with the submission token needs 0.2.7, and any preset with `[presets.retry]` needs 0.10.0. A
client that is many versions behind but above the number is a `warn`, not a failure, and the
floor stays where it is. A failing row says `older` when the server is newer than the client,
and `below min client v<F>` otherwise (`<F>` is the floor). An `rcm` that follows the server
(`RCM_CLIENT_VERSION` unset) says so in the tail of the row: `following`, `not following (...)`
when it was told not to (`--no-follow` or `RCM_CLIENT_VERSION=installed`) or could not, and
`pinned by ...` when a version is pinned.
