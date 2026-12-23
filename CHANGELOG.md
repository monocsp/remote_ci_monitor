# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow SemVer.
The `/api/status` document carries its own `schema_version` — removing or changing the meaning
of a key bumps that number and is listed here.

## [Unreleased]

### Added

- **A Windows 11 computer can be the main, and decisions 448 and 585 are reversed (M17).** Decision 448
  of M5y refused the coordinator commands on Windows, and decision 585 of M9 kept Windows from becoming
  the main. Both are reversed, and so is the Rust half of decision 448: `rcmw.exe` is built for
  Windows. A paired Windows worker can take the main over, and a Windows main can hand it to a Mac or
  Linux worker. Install, upgrade, retire (leaving the role), SSH, the firewall and the paths per
  system are in the entries below and in [Windows main: install, upgrade and
  firewall](docs/usage.md#windows-main-install-upgrade-and-firewall).
- **A Windows computer installed as a worker is also prepared to become the main, in one administrator
  prompt (M17).** The preparation is a standby server task that never starts on its own and a firewall
  rule for the server port on Private and Domain networks. A handover then needs no administrator
  prompt. Known limits: the task runs without network credentials (S4U), so a preset that needs an
  SMB share or the credential store fails, as on an M5y worker; and the firewall rule has no remote
  address range, because the Mac must reach it over Tailscale, so the token authentication is what
  guards the port.
  A third known limit: if two confirms of one handover overlap and the proof cannot be read, the
  target can act on an unauthenticated `409 no_handover` and roll back after the old main has retired;
  then no computer is the main until a person runs the handover again. No job is lost and two mains
  cannot happen. Closing it needs an authenticated refusal, which changes the wire format with 1.0.x.
- **A Windows main that hands the main over retires, and keeps its server task in the retired mode
  (M17).** The retirement prints `rcm setup --revert-network` and leaves the revert-wanted mark, and
  the computer reads as a worker afterwards. `rcm leave` works on a Windows worker.
- **A Windows main upgrades by running the installer of the new version again (M17).** One
  administrator prompt; the installer pauses the queue, waits for running jobs, switches the task to
  the new version's own venv, checks `/health` and resumes the queue. Run it again to finish an
  upgrade that stopped half-way.

- **rcm runs on Windows 11 itself, as a client and as a worker, without WSL (M5y).** Setting the
  coordinator up as a service (`rcm setup --role coordinator`) works on Windows too, see the entries
  "The coordinator runs on Windows 11" and "`rcm setup --role coordinator` and `coordinator-worker`
  work on Windows 11" below. `rcm setup --role worker` writes a Task Scheduler file meant
  to start the worker with Windows, and prints the line that registers it in an administrator window. Starting
- **SSH works on Windows, on both sides (M17).** A Windows worker prepares SSH like any other: the
  line goes into the account's `.ssh\authorized_keys`, written as a private file, and the word
  for a missing sshd is `sshd_off` (the old `windows` is still read). An account in the
  Administrators group gets no line from the worker, because sshd reads its key only from
  `administrators_authorized_keys`, which needs elevation: the worker says
  `admin_keys_need_elevation`, `rcm doctor` and the Devices page say what to run, and a key file
  that other accounts can write is left alone (`keys_file_shared`). A Windows coordinator writes
  the key pair and its `Include` block in the form Windows' `ssh` reads, with a space in the path
  too. Installing sshd and the administrator key line belong to the Windows installer, not yet in
  this release. A worker on an administrator account that already holds the installer's key line
  (named in `installed.json` for this pairing, not expired) sends the coordinator nothing, so the
  coordinator keeps its key.
- **A Windows computer installs the build tools it lacks, from the installer window (M17).**
  `[[tools]]` has a fourth key, `windows`, for `install`, `install_argv`, `install_admin` and
  `bin_dirs` ([Install hints](docs/configuration.md#install-hints-tools)). A Windows worker never
  runs what the coordinator wrote. It reads only `--id` and `--version` from a step and runs the
  command of its own list of eight winget ids (Rustup, Visual Studio Build Tools, Git, Python 3.12,
  Node.js LTS, GitHub CLI, jq, Gitleaks). Any other step, id or argument is shown as a command to
  type by hand, and `install_admin` is ignored for `windows`. winget is found only under
  `%LOCALAPPDATA%\Microsoft\WindowsApps` and never runs as administrator. After pairing has
  checked the coordinator, one screen lists the tools with the coordinator's versions, says which
  installers may open their own UAC prompt, and asks once. A tool that is there with another version
  is left alone unless you say yes. A refusal, a missing winget or a failed install does not stop
  the install: the summary and `rcm doctor` list what is missing and what to type. The Windows
  installer that calls this is not in this release yet. (M17)
- **rcm runs on Windows 11 itself, as a client and as a worker, without WSL (M5y).** The coordinator
  commands such as `rcm serve` run there too (M17 reverses that decision, see the first entry of this
  list). `rcm setup --role worker` writes a Task Scheduler file meant to start the
  worker with Windows, and prints the line that registers it in an administrator window. Starting
  without a sign-in has not been verified over a real restart yet. A job ends with everything it
  started, also when the worker stops or dies. A snapshot or commit with a name Windows cannot hold is
  refused, and the job's log names the file. Jobs for `sh` or `bash` still belong on macOS, Linux or a
  worker inside WSL. See [Windows](docs/usage.md#windows).
- **One run turns a Windows 11 computer into a worker without WSL.** A double-click on
  `examples/windows/rcm-install-windows.cmd` installs Python, rcm and Git for your account when they are
  missing, finds the coordinator and asks whether it is yours, shows a pairing code for the Nearby page,
  registers the task that starts the worker with Windows and waits until it sees the worker registered.
  Windows asks for administrator rights once, for that task only. The worker joins the pool `windows`
  unless you give another one. It can be run again at any time and never ends a running worker. Run it
  in an ordinary window: as administrator, and with an account that always has administrator rights, it
  stops with exit 2. The administrator prompt, the registered task, starting with Windows and a real
  winget have never been run yet, only stand-ins for them. The coordinator must run this release or a
  newer one first. See [Windows](docs/usage.md#make-it-a-worker-in-one-run).
- **The Windows installer makes a coordinator, upgrades it and moves the files (M17).**
  The file `rcm-install-windows.cmd` (the former `rcm-native-worker.cmd`, which stays as a
  one-line forwarder) takes `-Role worker`, `coordinator-worker` or `coordinator` and `-Uninstall`.
  Each version of rcm gets its own folder under `%LOCALAPPDATA%\Programs\rcm\versions`. Run on a
  coordinator with a newer release it waits for the running jobs, stops the server task, switches the
  version and asks the coordinator for it; a version that does not answer is put back after asking
  you. A 1.0.x computer has its files moved to `%LOCALAPPDATA%\rcm`, after the worker ended only when
  the coordinator and the process tree both say that no job is left that cannot be run again, and a
  move that stopped half way says `run the Windows installer again to finish` until it is run again.
  Everything needs one administrator prompt. The administrator prompt, a real OpenSSH server and an
  upgrade of a real coordinator have never been run yet, only stand-ins for them. (M17)
- **A Windows upgrade that stops half way can be resumed, and an older installer leaves a newer
  install alone (M17).** The upgrade writes the names of the database copies it has made and the
  step it is at into its journal, so an installer that died after any visible step carries on from
  that step; a restore never overwrites the copy it keeps. The database, the web calls and the token
  subprocess use one resolved configuration with a clean environment (no proxy, no `RCM_SERVER_*`
  from the window). An installer older than the installed version stops without changing the task
  or the database. A Windows worker installer checks at the end that the worker is registered, and
  an upgrade of a computer that already has the server task asks about a Public network, which a
  first install leaves to `rcm setup`. (M17)
- **A Windows worker install also gets the computer ready to become the coordinator (M17).** The same administrator prompt registers the stand-by server task, which has no trigger, and opens the server port for private and domain networks only, so a worker installed today can be promoted without a second prompt. (M17)
- **The Windows installer can install the OpenSSH server and the administrator key (M17).** If you
  agree, it installs and starts the server, adds `rcm.conf` with one `Include` line and checks the
  effective settings with `sshd -T`; a server that you started yourself is left alone. On an
  administrator account the same administrator prompt puts the coordinator's key, expiring in 30
  days, into the administrators' key file. `-Uninstall` takes the key line out and removes an OpenSSH
  server that rcm installed only if you say yes. None of this has been run against a real OpenSSH
  server yet. (M17)
- **`rcm setup --apply-ssh-key` changes the administrator key (M17).** On an administrator account
  the SSH key can be changed only from an elevated window. The command asks for one administrator
  prompt, fetches the coordinator's current key, shows its fingerprint and replaces only the rcm
  line, then deletes the mark `ssh-admin-wanted`. From another account than the worker's it changes
  nothing. (M17)
- **rcm on Windows itself follows the server's version**, as a worker and as a client, like on macOS and
  Linux. A worker finishes its jobs first. It is two processes there: the installed rcm stays and waits
  for the version it started. A server of v0.15.1 or older is not followed on Windows, and a cache
  folder that other accounts can change, or that is a link, is not used. See
  [Following on Windows](docs/operating.md#following-on-windows).
- **Secret files on Windows.** `client.toml` and `worker.toml` with a token, saved cancel tokens and a
  paired worker's state can be opened by you, SYSTEM and administrators only. A file that other accounts
  can open, or whose access list cannot be read, is refused with the `icacls` line that fixes it. macOS
  and Linux keep the mode 600 rule.
- **The host sample of a Windows machine.** `os` is `windows`, `load` is always `null` because Windows
  has no load average, and `cpu` is `null` in the first sample after a start. Memory, disk and an
  NVIDIA GPU are measured; the list of top processes is empty.
- **Each tagged release builds, tests and publishes `rcmw.exe` for Windows.** The release workflow builds it
  on a Windows x64 runner with the same pinned toolchain and `--locked`, strips the build machine's paths
  from the file, and runs a smoke test on that exact file (its version, a registration, one job, no
  paths left). The file is attached as `rcmw-x86_64-pc-windows-msvc.exe` next to the macOS one, and
  `SHA256SUMS` has a line for each (`x86_64-pc-windows-msvc/rcmw.exe` is the one a coordinator serves).
  Neither the release nor the wheel is published unless both smoke tests pass. (M17)
- **A Windows computer can be the first main, and a main can be handed over to or from Windows
  (M17).** When the search finds nobody, a Windows computer becomes the main only when rcm can tell
  the search could have been answered: it ended without an error, every network it counts (up, IPv4,
  not loopback or a virtual or tunnel adapter) is Private or Domain, and the firewall for those
  networks is off or lets the answers in. A Public network, a network Windows is still identifying,
  a firewall of another maker, an inbound block rule that applies to rcm or a value that cannot be
  read is unsure: setup says why and asks, with `coordinator-worker` as the default, and with no
  terminal it stops with exit 2. The check of a handover target no longer refuses Windows
  (`target_windows` is gone), the new machine's files are written as private files on Windows, and
  the retired server binds its port exclusively. A Windows computer that retires as the main
  leaves the `revert-wanted` mark: it says the firewall rules and the
  network category are unchanged and that `rcm setup --revert-network` undoes them, and
  `rcm doctor` shows that on its `network` row and reads the registered server task (missing,
  disabled, another Python and unreadable are each told apart). (M17)
- **A handover to or from Windows asks for no administrator permission (M17).** The permission is
  asked once, ahead of time, by `rcm setup --prepare main` (the new machine: a standby server task
  that is never started, and the firewall rules for the port) or `rcm setup --prepare worker` (the
  retiring coordinator: its worker task); `rcm setup` for a coordinator prepares the worker task as
  well. A handover that finds the preparation missing refuses with the reason and the command
  (`target_windows_not_prepared` from the new machine, `handover_not_prepared` from the old
  coordinator), and the retired Windows coordinator keeps its server task in the retired mode. The
  retirement always prints `rcm setup --revert-network` and leaves the revert-wanted mark before
  it starts the worker, and `rcm doctor` there reads the computer as a worker. (M17)
- **`scripts/ci/rcm-ci.sh` runs on a Linux worker.** A run takes the Linux path when `uname -s` prints `Linux` and `RCM_CI_PYTHON` is empty; anything else, including a missing or failing `uname`, stays on the build machine path. On the Linux path the script sets `umask 022`, puts `~/.local/bin` first on `PATH`, uses `python3.11` and `python3.14` from `PATH`, finds Chrome by the names the browser tests use (`google-chrome`, `google-chrome-stable`, `chromium`, `chromium-browser`) and exports it as `RCM_CHROME`. ([#393](https://github.com/monocsp/remote_ci_monitor/pull/393))
- **A `tools` check and exit code 75 for a machine that cannot run `rcm-ci`.** On the Linux path the script looks, stage by stage and only as far as the plan needs, for Python 3.11.x and 3.14.x, node 22.x, gitleaks 8.19 or newer, git, the system `env` (`/usr/bin/env` or `/bin/env`, not a shadowing copy), cargo and cc where Rust tests or mutation tests run, and Chrome on a full run. A `mutcheck=only` run checks node, Chrome, cargo and cc as well, because some mutants run node tests. A missing or wrong tool prints `::rcm::fail::tools` and `cannot run rcm-ci here: …` naming every tool of that stage, posts `error` · `rcm job N unavailable at tools` when a GitHub token is readable (never `failure`), and ends with exit code 75. Each tool found is logged as `rcm-ci: <name> from PATH: <path>`, followed by ` (<x.y.z>)` when the tool has a version that is checked. A Linux machine with no `HOME` also ends with exit code 75 and `cannot run rcm-ci here: HOME` instead of dying with exit 1, but posts no `error` status, because nothing can be posted before git and gh are looked at. ([#393](https://github.com/monocsp/remote_ci_monitor/pull/393))
- **`rcm-ci.sh --preflight`.** It prints one line per tool with its path and version and exits 75 when anything is missing (or, with no `HOME`, the single line `rcm-ci preflight: HOME missing`), without a job, a checkout, `git` or `gh`. It asks for the Python 3.14 the job would ask for: `RCM_CI_SMOKE_PYTHON` when set, otherwise `python3.14` from `PATH`. On the build machine it prints one line and exits 0. ([#393](https://github.com/monocsp/remote_ci_monitor/pull/393))
- **`tools/ci_plan.py --anonymous` reads public commit statuses without `gh` or a token.** It asks `https://api.github.com/repos/<slug>/commits/<sha>/statuses?per_page=100` with the standard library, sends no `Authorization` header (whatever `GH_TOKEN` holds) and follows no redirect. The same rules decide what counts as green: the latest `rcm/ci` status, posted by the expected account, in one of the two description shapes, with a full run in the last seven days. Any failure plans `full`, never `reuse` or `docs`: a refusal such as GitHub's limit of 60 unauthenticated requests an hour per address, a network or certificate error, a timeout, an answer that is too large or cannot be read. The tool does not retry and does not fall back to `gh`. One read (connect, status line, headers and body) must end within 60 seconds, and all reads of one plan share 120 seconds (the budget belongs to one process of the tool; the Rust clock read is a second process with its own), so a server that drips bytes, even the status line or headers, cannot hold the job: the read runs in a thread the tool stops waiting for at the deadline, and whatever that thread brings later is thrown away. Once the time is spent the next read is not even sent. The repository name must be plain ASCII (no `..`), and a page of 100 statuses counts as unknown because it may be cut off. The request asks the caches to revalidate (`Cache-Control: no-cache`), but GitHub serves unauthenticated answers with `max-age=60`, so the answer can be up to one minute old: a status posted in the last minute may not be seen yet. ([#394](https://github.com/monocsp/remote_ci_monitor/pull/394))
- **A Linux worker without a GitHub login no longer runs every step for every commit.** On the Linux path, when the token cannot be read, `scripts/ci/rcm-ci.sh` asks the plan tool with `--anonymous`, and reads the last full Rust run at the tip of `dev` the same way before it skips the Rust tests. When that read fails the Rust tests run. With a readable token both paths read through `gh` as before, and a failed read through `gh` does not fall back to the anonymous one. ([#394](https://github.com/monocsp/remote_ci_monitor/pull/394))
- **An example preset and install steps for `rcm-ci` on a Linux worker.** `examples/preset/rcm-ci-linux.toml` lists the keys to add to the `rcm-ci` preset in two stages (by hand with `--pool linux`, then `placement = "any-capable"` with one job per computer) and a launcher `argv` that finds the installed script on each machine and ends with exit code 75 when it is not there. `CONTRIBUTING.md` ("rcm-ci on a Linux worker") has the install order (a file you run with bash: it downloads first, stops at the first failure and prints the line and the command that failed, writes down what you had before it replaces anything, and after a run that was cut off it refuses to start until the rollback has run), the rollback (it acts only on those markers, puts back what the order copied, leaves no dangling link, is safe to run twice and from any point where the install stopped, ends non-zero and keeps its flag when it could not take everything back, and a list names what stays behind by design), a build machine check that needs the service's own `HOME` and `PATH`, the gates and what to do when the worker fails. It also now says that the build machine posts `rcm/ci` for a job that ran on a Linux worker, through its watcher, and that a job submitted by hand needs `--pool mac2` to run on the build machine. ([#395](https://github.com/monocsp/remote_ci_monitor/pull/395))

### Changed

- A failed job shows its whole exit code up to 4294967295. Codes above 2147483647, which is how
  Windows reports a crash, were shown as `exit ?`. (M5y)
- **On Windows, rcm's settings, data, state, cache and logs live under `%LOCALAPPDATA%\rcm`**
  (`config`, `data`, `worker`, `state`, `cache`, `logs`) instead of `.config`, `.local` and `.cache` in
  the user profile. A computer set up before this keeps using the old places, prints one line saying
  so, and moves nothing. When both places hold the same file, the new one is used and one warning names
  the old path. A place you name yourself (`--config`, `data_dir`, `XDG_*`, `RCM_*`) always wins. While
  the installer moves the files, other rcm commands print `rcm is moving its files to
  %LOCALAPPDATA%\rcm; run the Windows installer again to finish` and exit 1; `rcm doctor` prints it and
  goes on. macOS and Linux keep their places. (M17)
- **The coordinator runs on Windows 11.** `rcm init server`, `rcm token`, `rcm serve` and the other
  coordinator commands no longer stop with "not supported on Windows". The server takes its
  port exclusively, so a second `rcm serve` on 8787 fails with `Address already in use` instead of
  sharing the port, and after a restart it waits up to 15 seconds for a port that nothing answers on.
  If the port stays refused, the error says so and names `netsh int ipv4 show excludedportrange
  protocol=tcp` instead of claiming the port is in use. The pairing key, the tree cache, the release
  secrets, the data folder `rcm token` creates and an included preset file are private to your
  account by their access list, not by mode bits. Moving or deleting a file another program holds
  open is retried for two seconds instead of failing, in every module of the server. mDNS advertises
  and searches on every IPv4 interface, because the default route on a Windows PC is often
  Tailscale. The service logs of a Windows worker go to `%LOCALAPPDATA%\rcm\logs`. (M17)
- **`rcm setup --role coordinator` and `coordinator-worker` work on Windows 11.** Setup writes
  `server.toml` and a Task Scheduler file, then asks for one administrator prompt. That step registers
  the boot task `com.remote-ci-monitor.server`, which runs `rcm serve` under the keeper without a
  password and without administrator rights, opens the firewall for the server's port and for mDNS on
  Private and Domain networks (bound to the port, not to Python), and, only if you answer yes (the
  default is no, and `--yes` never changes it), changes the Public network that carries the server
  (the adapter that holds `--bind`, or the default route's) to Private and no other. A task of that
  name that is not the one setup writes is never overwritten: setup stops with exit 1 and prints the
  `schtasks /End` and `schtasks /Delete` lines. "No" at the prompt changes nothing and exits 1. What
  was done is recorded in `%ProgramData%\rcm\installed.json`, a folder only administrators can write
  and the only file the administrator step trusts. `rcm setup --revert-network` undoes the rules and
  the network change, from the account that runs the worker; a recorded network that is not connected,
  or whose adapter is on another network now, is not reverted and the command exits 1. If the
  administrator step leaves no result, setup says `result unknown`, keeps its files and exits 1. Before
  the administrator step does anything it checks every Python file of rcm against what you saw at the
  prompt, inside the command line the prompt shows; rcm then runs only the bytes it checked, held
  in memory, and a compiled file inside the package makes it refuse; if one changed it exits 2 and
  setup says nothing was done. The Python installation itself is not covered. When setup
  cannot tell which network carries the server, a revert that would make a recorded network Public
  again asks first (Enter keeps it Private); a virtual or tunnel adapter on the default route does not
  count as the server's network. `rcm init worker --service-file` also works on Windows. This
  replaces the earlier entries that say setup for a coordinator stops on Windows. Not yet run against a
  real Windows restart. (M17)
- **Windows coordinator setup tells what it knows and what it does not.** Each step of the
  administrator step ends as not changed, done (read back and checked) or unknown. A time-out or a
  change that could not be read back is `result unknown: <the step>`: setup keeps every file and
  every record and exits 1, and only a run in which every step was seen not to change anything
  puts its files back (and names any file it could not put back). Setup says the server runs only
  when it read the task's state back as running, restarts a running task when the port changed
  (the old port's rule stays until the restart is confirmed, else `restart required`), refuses
  `--config` and `--service-file` that are the same file, and takes one machine-wide lock for the
  whole administrator step so two setups cannot run it together. A firewall rule is removed only
  if the record says rcm made or adopted it; a record that only says "about to make it" deletes
  nothing. A recorded network is kept by its adapter and its name, so a second network on the same
  adapter cannot overwrite it, and a recorded network that is not the one connected now keeps its
  record. An unreadable `installed.json` no longer counts as an empty one: while a revert is
  waiting, setup sets no network back in that run. A task of the same name is the same only if its
  actions, triggers and settings match too; ending a task is checked before it is started again
  or deleted. The token lines are written for PowerShell, and the removal lines end with
  `rcm setup --revert-network`. (M17)
- **Windows coordinator setup is stricter about what it trusts and what it undoes.** A step that
  started something and could not read the result back is `unknown`, also when it was the read
  that failed. Setup puts its files back only when no step changed anything, refuses to put back a
  config that another setup has written since, and says so when it cannot take the config lock
  (exit 4 of the administrator step: another step holds the lock). A record with a malformed
  entry is refused whole and left as it is; a summary that does not name every step or task state
  that was asked for is `unknown`, and a summary that could not be written is never a success. A
  network record left by an earlier run is settled by reading the profile (adapter and name)
  before anything else, and the `Public again` warning is given only for a network that was set
  back. A task of the same name must match in program arguments (case-sensitive), working folder,
  priority, restart-on-failure and trigger properties. A missing task state is `unreported`, not
  `registered`. The `rcm setup --config … --service-file …` refusal of two files for one place
  applies on every platform. The keeper restarts a failed server every 10 seconds (the worker
  keeps its growing delay). (M17)
- **Windows coordinator setup keeps its lock while it waits for the prompt, and counts every
  change it makes.** A second setup that starts while the first one waits for the administrator
  prompt stops with `another setup is running` before it writes anything. Setup puts its files back
  after the prompt only when a file is still the one it wrote, and says whether a file it left was
  changed, deleted or could not be read. A change of a network category alone is a valid result, a
  worker claim that could not be undone is reported, and an intent withdrawn in the same run is not
  counted as a change. A restart that was not seen through is asked for again on the next run, and
  the old port's rule is removed only after the new server task was seen running. The task
  comparison also looks at settings that can stop a start (run only if idle, only if the network is
  available, start when available, start on demand), and the firewall error "rule exists" is told
  apart by its kind, not its text. The administrator step says `the administrator step changed
  nothing`; exit code 4 covers a busy lock and a lock that could not be opened. The acceptance
  script (`scripts/acceptance/m17_pr7_live.sh`) takes a network or a task as its own only on
  proof, and asks about the same network interface that setup picks. (M17)
- **A restart that setup asked for survives a failure in an earlier step, and an unresolved network
  record is never reverted on a guess.** The administrator step writes the "restart this task"
  note before its first change, so a revert that changed the machine and then failed on the task
  does not lose it; a run that changed nothing takes the note back. A failed attempt to withdraw
  a network or rule record is reported as `result unknown`, not as `nothing was changed`. The
  revert leaves a network that reads Private for a record that only says setup was about to change
  it, because the user may have set it: it keeps the record, exits 1 and says how to drop it.
  An accepted `/End` is recorded as asked to stop; "stopped" is written after the stopped state
  was read. The exit code 4 line says `the administrator step changed nothing`, so a failed
  restore of a file cannot contradict it. (M17)
- **An ordinary setup never turns an unresolved network record into a change either.** A record
  that only says setup was about to set a network to Private stays as it is when the network reads
  Private, with a line saying so; only the change this run made and confirmed is recorded as
  changed, so a later revert cannot set a network Public that the user made Private. (M17)
- **`rcm leave` works on a Windows worker.** It removes the worker's settings and data under
  `%LOCALAPPDATA%\rcm` like on macOS and Linux. A file that another program holds open is not deleted
  in place: the result names it, the leave marker stays, and the next start of the worker or the next
  `rcm leave` finishes the job. A folder that is a junction or belongs to another account is never
  touched. On an administrator account the SSH key line in the administrators' key file cannot be
  removed without elevation; rcm leaves an empty flag `state\ssh-admin-wanted` and says so. When the
  worker data folder is the coordinator's `data_dir` (default place, `RCM_SERVER_DATA_DIR` or
  `server.toml`), lies inside it, or is a link, `rcm leave` writes nothing and ends in the state
  `failed` with `why` `data_dir_refused` (exit 1). (M17)
- **`rcm worker` can run the Rust worker on Windows.** `rcm worker` stays as a small front end that
  starts `rcmw.exe` inside a Job Object, so closing the front end ends the worker and every job it
  started. It hands the configuration over through an inherited handle, holds the worker's session
  lock itself, and lets go of it only when `rcmw.exe` ends for a restart, `leaving` or `left`. The
  server now publishes `x86_64-pc-windows-msvc/rcmw.exe` next to the macOS file, and a file that is not
  a Windows executable is refused. Jobs get the same base environment (`SystemRoot`, `TEMP`, ...) as
  under the Python worker, and the worker's configuration travels in a private file that disappears once
  `rcmw.exe` has read it. (M17)
- **The one-line installer puts both `rcmw` binaries on a coordinator, and `rcm check` looks for both.**
  A coordinator serves the Windows worker whatever system it runs on, so the installer now fetches
  `rcmw-x86_64-pc-windows-msvc.exe` too, checks it against its `SHA256SUMS` line and places it in the
  version folder. A release from before the Windows file is installed as before, without a word. The
  `local rcmw` row of `rcm check --config` lists both targets and warns when either is missing. (M17)
- **The job log of `rcm-ci` lists the slowest tests.** The first pytest run of a full or documents-only plan now ends with pytest's table of the 40 slowest phases that took 2 seconds or more (`--durations=40 --durations-min=2.0`, setup and teardown included), so the log shows where the time goes. Which tests run, the worker count, the rerun of failed tests (which does not print the table), exit codes and status texts do not change. ([#398](https://github.com/monocsp/remote_ci_monitor/pull/398))
- **A `mutcheck=only` run that cannot read the GitHub token now ends with exit code 75** and the line `cannot post rcm/mutcheck: no gh token on this machine`, before any step runs. It used to run to the end and exit 0 with nothing posted. This holds on both paths; a trial run (`RCM_TRIAL=1`) posts nothing by design and is unchanged. ([#393](https://github.com/monocsp/remote_ci_monitor/pull/393))
- **A `mutcheck=only` run whose final status could not be posted now ends with exit code 75** and the line `cannot post rcm/mutcheck: the final status was not posted`. The token was readable at the start, but the last post to `rcm/mutcheck` failed, and the job used to end 0 with only `pending` left on the commit. A red mutation result still ends 1, a trial run (`RCM_TRIAL=1`) is unchanged, and a normal run ends as before when its last post is lost. ([#396](https://github.com/monocsp/remote_ci_monitor/pull/396))
- **Nothing else changes on the build machine:** steps, status texts and exit 1 for every failure stay as they were. The installed copy of the script is replaced only when the owner reinstalls it (`CONTRIBUTING.md`, "What `rcm/ci` runs"). ([#393](https://github.com/monocsp/remote_ci_monitor/pull/393))
- **On the build machine nothing changes when the GitHub token cannot be read:** the plan tool is not started, the plan is `full` with the same reason line, and the Rust tests run. ([#394](https://github.com/monocsp/remote_ci_monitor/pull/394))
- **A status the watcher relays (`passed · #N · …`) is still not a green ancestor for skipping, whoever reads it.** This clarifies a rule that already held; no behaviour changed. ([#394](https://github.com/monocsp/remote_ci_monitor/pull/394))

### Fixed

- **Removing or registering a service no longer prints a traceback when the system tool answers in
  another encoding (M17).** On a Korean Windows with `PYTHONUTF8=1`, `schtasks` prints cp949 and rcm
  read it as UTF-8: the reading thread died with `UnicodeDecodeError` and the tool's text was lost.
  Bytes that cannot be read are now replaced. The same holds, on macOS and Linux too, for the
  other places that read a tool's text: a `git` query, `rcm doctor`'s probes and host facts, the installer's steps, the
  keystore check, the SSH and Visual Studio checks, and the `rcm_ci_watch.py` and
  `rcm_candidate.py` scripts that the skills copy into a repository.
- `rcm discover` and the first search of `rcm setup` ask on every network interface, not only on
  the default route, on macOS and Linux as well as Windows. A Mac on two networks (for example
  Wi-Fi and Ethernet) found no server on the network that was not its default route. A Windows
  main now puts only the address of the interface an answer leaves on into that answer, so a Mac
  no longer picks the address of the WSL virtual adapter or of Tailscale, which it cannot reach.
  It also sends the answer to a searching computer out of the interface on that computer's own
  network (never a tunnel or virtual one), so a Tailscale subnet route that covers the LAN no
  longer swallows it. When a server answers with several addresses, the one on the network the
  answer came from is used first.
- A handover to or from Windows no longer asks for administrator permission, deletes a task or
  starts something on its own. A standby task starts only when the handover has written its
  activation mark, so it cannot start at boot or on registration; a computer that went live as the
  main stops its old worker task and turns it off instead of deleting it; a merge of two coordinators
  needs the same preparation as a handover and gives the worker at least one lane. "Prepared" now
  means the task is the one rcm registers and the firewall rules are there as rcm made them,
  read from Windows now and not from `installed.json`. A refusal at the time of retirement undoes
  the handover on both sides, a service call that ran out of time can no longer start the task
  after the rollback, the rollback stops only a task that is rcm's own and keeps its record until
  everything is put back, and a local error after the old coordinator confirmed the retirement does
  not undo a handover that happened. The copy folder is checked again on every resume and a
  download never reuses a partial file. `rcm doctor` accepts only the exact keeper line and a
  known task state for the server task, and a Windows computer that retired or merged says the
  network is unchanged, prints `rcm setup --revert-network` and is not told to revert twice.
  The first-main decision does not trust a network view that disagrees with itself, and the task
  list reads every action of a task. (M17)
- `rcm doctor` leaves out the server role of a computer that handed the coordinator over on every
  system, not only on Windows: such a computer is read as a worker on a Mac or Linux machine too.
  On Windows it shows the `rcm setup --revert-network` reminder even when `--role` is needed to
  pick a role. The copy folder of a handover stays mode 0700 on Mac and Linux. (M17)
- A Windows computer no longer becomes the first main on a search it could not have been
  answered on: a counted network the search did not ask on, an adapter that matches several IP
  settings or profiles, an unreadable list, a link-local network, a rule on the answering port or an
  already registered rcm task each make it ask instead. `rcm doctor` reads the server task of a
  Windows coordinator as the server's (not a worker's), shows nothing of an unrelated task's
  arguments or program, and says unknown, not ok, when it cannot read the task's state. (M17)
- **The bars on the host cards fill up again.** The page's own content security policy dropped their
  widths, so CPU, memory, disk and GPU bars looked empty while the numbers beside them were right.
  The upload bar in the queue had the same fault.
- **The 1.0.0 modules import on Windows.** `rcm` itself, the leave command and the worker helper failed
  with `No module named 'fcntl'`. On Windows their locks now use a byte past the end of the lock file,
  so another process can still read a locked file's contents. (M17)
- **On Windows, a worker that leaves its coordinator removes its `worker-sessions` folder.** The cleanup
  kept its own lock files open while it moved the folder aside, and Windows refuses to move a folder with
  an open file in it (`access denied`), so the folder stayed and the leave ended with a list of kept
  files. The cleanup now closes those locks first (the worker's own session lock and the locks of dead
  sessions); if another program opens a file in that moment, the folder is still not deleted in place:
  the result names it, the marker stays, and the next start or `rcm leave` finishes. (M17)
- **On Windows, `rcmw.exe` reports the same host facts and host sample as the Python worker.** The
  registration and the capability report carry the Windows release (`11`, `10`, `2022Server`), the
  architecture (`x86_64`, `arm64`) and `null` for Rosetta, container, package manager and `os_like`;
  the heartbeat carries the host sample (memory, CPU from the second sample on, `nvidia-smi` when it is
  there; no load average, as before). Its host key is the machine's own id (`MachineGuid`), the same as
  the Python worker's, so one machine is one host whichever worker runs. (M17)
- **On Windows, `rcmw.exe` no longer starts a tool found through a relative `PATH` entry.** A `PATH`
  entry such as `.` or `tools` (anything that does not start with a drive letter and a backslash, or
  `\\server\share`) used to be searched under the job's folder, so a file of the same name in a
  checkout could run in place of `git`, a probe or a preset's program. Only absolute entries are
  searched now, the same as the Python worker. `nvidia-smi` is looked for in `%SystemRoot%\System32`
  and `C:\Program Files\NVIDIA Corporation\NVSMI` before `PATH`, its output is read up to 64 KiB, and a
  GPU reading that cannot be true (utilization above 100, a negative or overflowing memory size) is
  dropped. When the process token cannot be read, `root` is sent as `null`, not `false`. (M17)
- **`rcm check` says which line is missing when a served `rcmw` has no `SHA256SUMS` entry.** A binary that
  is in the folder but has no `<target>/rcmw[.exe]` line used to look like a missing binary; the
  `local rcmw` row and the server log now name the file and the missing line. (M17)
- **A rolled-back handover to Windows waits for the service call and moves data only after the server is seen stopped (M17).** The rollback no longer gives up on a stuck scheduler call and keeps the runner's lock until it ends; it stops only a task that is ours (same account, role and config) and leaves another config's task and data in place. Every outward call has a hard time limit and sees the cancel flag. (M17)
- **A late refusal that cannot be verified, or a second confirm, never undoes a retirement that was decided (M17).** An overlapping confirm gets the same proof, a refusal without the server's signature is asked again, and the confirm is not sent unless the "about to send" record was written. (M17)
- **A Windows standby task cannot start the server or the worker again once it is turned off, and its mark cannot be missed (M17).** The keeper checks the activation again before every restart, an unreadable or unknown `standby-left` mark counts as left, and setting the worker up again clears it. (M17)
- **The preparation check reads the firewall policy Windows applies now, the download keeps to its own folder, and the first-main decision and task list fail closed (M17).** A rule overridden by policy is not prepared; temporary download files live in `.rcm-part` and a link in the path is refused; an interface the search asked on but its own list lacks, an unclosed or unknown tail in the task list and a keeper-like task action that cannot be read each make the answer "unsure" instead of "none". (M17)
- **A merge closes the door in the same step as its last check, and a failed merge puts things back (M17).** No job can arrive between the check and the closing; a failed merge opens the door again, restores the worker task as it was, and names the command that prepares what is missing. (M17)
- **Recovery advice is correct and the retirement reminder goes away when it should (M17).** The `schtasks /Run` advice is given only when the task was turned on, the command carries the port and config, a computer that becomes the main again drops the revert reminder whichever way it goes live, `rcm setup --revert-network` records its completion before clearing the mark, and `rcm doctor` reads the server config before judging the server task and warns about a missing worker preparation on a retired Windows coordinator. (M17)
- **A second knock cannot reopen a merge that is joining, and a rollback does not repeat a handover that was decided (M17).** While a merge joins, the tick sends no second knock and a failed knock never cancels the closed row. A resumed rollback waits for the original folder to be back before it records that step or restores the config, a vanished task registration does not count as a stopped server, and a resumed confirm that finds its incoming marker gone is not rolled back. (M17)
- **A Windows new machine checks every file name before it downloads (M17).** A name with a drive letter or `:`, or two names that Windows would store as one file, refuse the handover with `target_file_names`; the temporary download files live in `.rcm-part` outside the copied tree, so a file of that name arrives too. (M17)
- **Setting the worker up again clears the "left the role" mark on every path, and the cancel flag is checked before every outward call (M17).** `rcm setup` without the administrator step and the Windows worker installer clear it, a keeper that stays down because of it says so in its log, a firewall rule restricted to another local address is not "prepared", and a merge of a worker whose state cannot be read changes nothing and puts the old config back before it turns the old worker on again. (M17)

- **The file-name check covers every name that lands on the new Windows machine (M17).** `ssh/`, release secret, repository token and included config names are checked with the copied files, before the download and again before anything is placed, and a rename that only changes case is not undone by the last sync. (M17)
- **A failed merge that cannot restore the old worker config leaves the computer marked as having left the worker role, and setting up another config no longer clears that mark (M17).** The mark is cleared only for the config it names; an unknown scheduler state is not read as "stopped"; the repair command is chosen before the new config is written and also covers a scheduler error. (M17)
- **`--prepare` no longer calls a firewall rule restricted to a local address "in place" (M17).** It reports the conflict and leaves the rule alone; a resumed handover finishes when the new server recorded it as done; a cancelled install starts no further account lookup. (M17)
- **A copied file cannot take the name of a handover control file, and an unreadable new-server database no longer rolls a finished handover back (M17).** On a Windows new machine a file called `handover-in.json`, `handed-over.json`, `rcm.sqlite3` (or a side file), `pair.key` or `.handover-…` in any letter case is refused with `target_file_names`; a failed merge whose left mark cannot be written moves the new worker config aside before it tries to restore the old one; the last sync keeps an old name only when it is the same file as the new one; and a cancelled install starts no account lookup after reading the current account. (M17)
- **Names that Windows may see as one file are refused up front, an unverifiable file identity stops the last sync, and a failed look at the new config no longer cuts the rollback short (M17).** Two copied names count as alike when their case-folded or their letter-by-letter upper-case forms match (`ß`/`ss`, `ᾀ`/`ᾈ`, `ı`/`I`); the last sync asks whether an old and a new name are one file and, when the disk cannot tell, keeps the old entry and file and rolls back before the database is fetched or anything is placed instead of treating them as one; and a failed merge whose new config cannot be inspected still unregisters the worker, restores the old config and warns. (M17)
- **The Windows installer's administrator step no longer trusts what a normal user can write (M17).** The OpenSSH programs are run from the system folder with a clean environment, a refused key request leaves the user's own key lines alone, the configuration and data it reads must be inside the account's profile, the key file is rewritten byte for byte into a checked folder with its final access list, `sshd` is not restarted before its configuration is verified, and a failed `sshd` set-up puts the files back and stops the service. (M17)
- **A Windows coordinator upgrade starts the new version itself and does not end on a queue it cannot read (M17).** A task with the same name is replaced only when the program path is the sole difference; an upgrade that stopped while stopping the old version is continued, and a pool or queue that is missing or malformed counts as busy. (M17)
- **The idle check before a Windows move needs this worker's own lanes and a verified main (M17).** A missing name, no lanes or a process tree without a worker now means "do not know" and the worker is left running. (M17)
- **The Windows move no longer trusts links, markers or tasks a user can write, and a half-finished move is recovered first (M17).** Links and junctions in the folders to move, an unknown or version-less marker, an enabling marker that still lists names, and a task that is not what rcm registered stop the move before it changes anything. The move waits for the job again after the task is switched off, locks every worker session, and a handover in flight stops it. The tasks the administrator step registers are turned on once, by that step, and the marker goes only after they are seen running. An installer that finds a half-done move finishes it before it pairs or looks for a configuration. (M17)
- **A running Windows worker is replaced or moved only when it is seen idle, and a crashed upgrade resumes from what the scheduler shows (M17).** The installer disables the worker task, rechecks that no job runs, ends it and sees it end before it registers a different task, whether or not files move. An upgrade writes a step into its journal only after that step is confirmed, takes back the queue pauses it made, and on a restart after the switch looks at the registered version and the service before it goes on. It holds the server task disabled while it restores the database and never starts the old version unless the database header is known to match. An unknown queue row state or an empty pool list counts as not idle, and a queue resumed while it drains is paused again. (M17)
- **The administrator step stays inside the account's own folders, and the installer decides the first coordinator from a reliable network reading (M17).** The elevated child no longer writes the worker's state or takes locks in a data folder outside the account's profile; the unelevated installer records the fetched key. A key line saved with Windows line endings is found and removed, and the record is deleted only after the line is seen to be gone. The installer picks a first coordinator only when the Windows network verdict is reliable, keeps `coordinator-worker` as a coordinator, and resumes an unfinished upgrade before it chooses a role. A profile path from the registry expands only `%SystemDrive%` and `%SystemRoot%`. (M17)
- **OpenSSH is never started before it takes keys only (M17).** A new sshd gets its default settings, the `rcm.conf` and its host keys before it starts, is checked with `sshd -T`, and only then started. A firewall rule that cannot be found or read is a failure and sshd stays stopped. The installer keeps a retired network Private when you say so, sends the real port when it upgrades a coordinator, records that a revert is done before it deletes the mark, replaces the stand-by server task when only its program differs (after checking both tasks first), and names the configuration path the runtime will read. (M17)
- **The Windows installer no longer ends a worker it just started, keeps a rotated administrator key to one line, and checks more before it touches files (M17).** A restarted worker is stopped only when it is seen idle, and the worker that starts after the replacement is left alone. Replacing the administrator key also removes the old key's line, even in a file saved with CRLF; a key file that is not owned and guarded by SYSTEM and Administrators is not copied into the new one. A coordinator first chosen automatically is looked for once more right before its files are written. Locks, the sshd folder, the AppData link check, the task's program name and the handover lock are checked before anything is stopped or written. (M17)
- **A Windows coordinator upgrade verifies what it undoes (M17).** A broken `upgrade.json` is reported instead of read as absent, and a leftover one runs recovery even when the task already points at the new version. A queue that stays paused or a token that cannot be revoked keeps the journal and says so. A cut-off database restore is finished on the next run and never overwrites a kept copy, the old build is not started on a database that is not the old version, and a refused administrator step puts the stopped service back. An installer that is older than the installed version refuses. (M17)
- **The Windows installer keeps the "administrator key wanted" mark until a key was written, and the administrator step reads only the requesting account's worker configuration (M17).** A step that ended with "the key was not received" no longer clears the mark, the mark is looked for in both state folders, and a configuration path outside the requesting account's profile (or not named `worker.toml`) is not opened with administrator rights. (M17)
- **Every writer of the worker's `ssh/state.json` reads and writes under one lock (M17).** Renewing the key line and writing a new one used to read the state, wait, and write over what another process had changed in the meantime; now the state is read after the lock is taken and the lock is never held across the network. (M17)
- **The Windows installer without `-Role` decides like `rcm setup` (M17).** `-Server` or `-Pair` means a worker, a computer that is already a coordinator or a worker keeps its role instead of joining the coordinator next to it, a search that was blocked or cut off is not read as an empty network (it stops and names the `-Role` lines to use), and an empty network is searched a second time before this computer becomes the coordinator. The PowerShell bootstrap also takes the installer lock before it downloads anything and uses a download folder of its own for every run. (M17)
- **A worker install on Windows does the unelevated preparation of the old worker installer, and the old `.cmd` no longer fails without a word (M17).** Git is looked for (and installed for this account), the "left the worker role" mark is cleared for an existing configuration too, `rcm` is put on the account's Path, the tool list is read for the computer's actual role, and the `revert-wanted` mark is deleted once the revert ran. `rcm-native-worker.cmd` alone, without `rcm-install-windows.cmd` beside it, says where to get the new file and does nothing; it downloads nothing, because a file fetched and run at once is what the original `.cmd` was built not to do. (M17)

## [1.0.1] - 2026-12-16

rcm 1.0.1 serves what projects that use rcm asked for. A string input can declare `max_length`
and the notify hook receives the whole inputs JSON. `RCM_LABEL` names a session, so `rcm jobs --mine`
and `rcm cancel` keep to that session's jobs. `rcm check --preset NAME --json` checks only what one
preset needs, `rcm presets --keys` prints the keys this rcm accepts, and `rcm skills install --into`
refreshes the generated candidate helper. `rcm logs` prints a whole log, a git_ref job's log is the
same wherever it ran, and the web page counts computers. The database does not change (v27).

### Added
- **`RCM_LABEL` names a session: `rcm jobs --mine` shows only that session's jobs and `rcm cancel N` refuses another session's job.** With `RCM_LABEL` set, a job is the session's when its requester or a joiner carries that label, or when this machine's rcm state file says the session submitted or joined it (`rcm run` now saves the label with each entry, so jobs sent with `--by` and jobs joined with the same token count). `rcm cancel N` reads the job first and, for a job that is not the session's, sends nothing and exits 2; a failed check exits 2 for a refusal (401, 403) and 3 when the server cannot be reached or answers 5xx. `--any-requester` skips the check, and `--cancel-token` or `--submission-id` never goes through it. With `RCM_LABEL` set, `rcm cancel` also picks this session's saved cancel token before one another session of the same token saved. Without `RCM_LABEL` nothing changes. See [commands](docs/commands.md). ([#387](https://github.com/monocsp/remote_ci_monitor/pull/387))
- **`rcm check --preset NAME` checks only what one preset needs.** A `FAIL` row that belongs only to other presets or other repositories (another pool without workers, another preset's missing tool or failed machine check, another repository's release profile) is printed as `warn` with ` · not needed by --preset NAME` at the end, and no longer makes the exit code 1. Rows every preset needs, and rows whose cause rcm cannot tell, stay `FAIL`; a name the server does not have adds a `FAIL` `preset` row. Repeat the flag for more presets. Without the flag the output, the exit code and the requests are unchanged. See [Checking for one preset, as JSON](docs/usage.md#checking-for-one-preset-as-json). ([#383](https://github.com/monocsp/remote_ci_monitor/pull/383))
- **`rcm check --json` prints the rows as one JSON document** (`check_version` 1: `ok`, `exit`, `presets`, `rows[]` with `name`, `state`, `detail`, `downgraded`), with the same rows, order and exit code as the text. A check that stops on an unexpected error still prints a document that ends in a `check` row with state `fail`, and exits 1. Both flags need a server that runs this release; an older client the installed `rcm` follows refuses them with exit code 2. ([#383](https://github.com/monocsp/remote_ci_monitor/pull/383))

- **A string input can declare `max_length` (1–4096) to take values longer than 256 characters.** Without it an input keeps 256 (`listing_json` 65536). A preset that declares one must keep its inputs within 4096 characters in all (an undeclared string counts 256, `listing_json` 65536, a choice its longest choice), and `duration_key_inputs` may not name an input longer than 256. `/api/status` adds `presets[].inputs[].max_length` (the effective limit, null for bool and int); `schema_version` stays 1. A server rolled back to 1.0.0 refuses a config with `max_length` — remove those lines first. See [configuration](docs/configuration.md). ([#390](https://github.com/monocsp/remote_ci_monitor/pull/390))
- **`rcm presets --keys` prints the config keys this rcm accepts** as one JSON document (`keys_version` 1: `rcm_version`, `preset_keys`, `input_keys`, `input_types`, `needs_keys`, `retry_keys`). It reads only `/api/health` and refuses with exit code 2 when this rcm's version differs from the server's (run it without `--no-follow`) or when this rcm is an editable or source install; it cannot go with `--json`, whose output is unchanged. See [commands](docs/commands.md). ([#390](https://github.com/monocsp/remote_ci_monitor/pull/390))

### Changed
- **`rcm jobs` prints the branch or ref in full.** `rcm top` still cuts it at 32 characters. ([#387](https://github.com/monocsp/remote_ci_monitor/pull/387))
- **The `rcm-ci-connect` watcher and the `rcm-release-driver` template check that a cancel worked.** Both call `rcm cancel N --any-requester` (and once more without the flag on an older rcm) and read its exit code. The watcher logs `cancel #N failed (…)` and tries again on the next round; the driver counts a job that already finished as cancelled, and `--abort` keeps its cache, names the job and exits 3 when a cancel fails. A project's generated driver copy changes when `/rcm-release-driver` runs again. ([#387](https://github.com/monocsp/remote_ci_monitor/pull/387))
- **The notify hook's `RCM_INPUTS` is no longer cut at 4096 bytes.** It carries the whole inputs JSON up to 64 KiB, the same bytes as before for anything up to 4096 bytes, and is empty past 64 KiB; the URL body still carries every input. See [configuration](docs/configuration.md). ([#390](https://github.com/monocsp/remote_ci_monitor/pull/390))
- **The web page's machines section counts computers.** Machines that report the same host_key (such as the server's own @local lanes and a worker on the same Mac) sit together, the rows after the first carry a "same computer" mark, and the header reads "3 computers · 4 workers" when there are more workers than computers. Each machine keeps its own row, checks, Recheck button and down mark. /api/machines and rcm machines are unchanged. ([#390](https://github.com/monocsp/remote_ci_monitor/pull/390))
- **`rcm/ci` runs the Rust tests only when Rust changed, and runs a failed test once more.** In a full run, when the files changed since the merge base with `origin/dev` are none of the paths listed in `RUST_PATHS` of `scripts/ci/rcm-ci.sh` (all of `src/`, `rust/`, the vectors and goldens the cargo tests read, the tests and helpers that drive `rcmw`, and `tests/conftest.py`), the job sets `RCM_SKIP_RUST=1` and `tests/rust_tool.py` skips the Rust test modules with its own reason (one summary line, not the red cargo-is-missing section); that is, only a change to documents, tests, tools, scripts or CI settings skips them. A full run that was not caused by changed code (an expired or missing green ancestor), a missing or unreadable merge base, an empty diff, a commit that is already on `dev`, `-f plan=full`, `RCM_CI_PLAN`, `RCM_CI_RUST=on`, and a `dev` tip with no Rust run in the last seven days all run them, and `RCM_REQUIRE_RUST=1` stays on, so a machine without cargo still fails where Rust is needed. The commit status says `rust skipped: no rust change · rust last <time>`, the time of the last full run that included the Rust tests, so a skipped run cannot restart the seven-day clock. When pytest ends with 1 and at most 5 tests failed (`RCM_CI_RERUN_MAX`), only those run again once (`--lf --lfnf=none`, cache under the job's temporary folder); a green rerun keeps the step green and the status says `reran N flaky: <names>`, so flakes stay visible. Collection and session errors, a rerun that is red, and more than 5 failures are never turned green, and neither is a run the session guards of `tests/conftest.py` flagged (a slow test without `@pytest.mark.slow`, a stale `tests/doc_readers.txt` line): the guards only change the exit code of an otherwise green run, so the first run records what they flag in a file the script reads (`RCM_GUARD_FILE`) before it reruns. The record ends with a done line; a branch whose `tests/conftest.py` does not write it (an older one) or a write that failed means no rerun. `tools/ci_plan.py` reads both status tails as full runs and counts the seven days from `rust last`. The build machine's installed copy of `scripts/ci/rcm-ci.sh` changes only when the owner reinstalls it (`CONTRIBUTING.md`, What `rcm/ci` runs).
- **`rcm skills install --into DIR` refreshes the project's generated `scripts/rcm/rcm_candidate.py`.** A copy whose first five lines carry `# generated by rcm-store-connect` is rewritten from the packaged template and printed as `updated`, with the old bytes in `rcm_candidate.py.bak` (or `.bak.1`, `.bak.2` … — an existing `.bak` is never overwritten) and the old permission bits kept; a copy without the marker is `skipped` and exits 1 unless `--force`. A symlink, a regular file where `scripts` or `scripts/rcm` should be a folder, or anything else that is not a regular file is left as is even with `--force`. Run it with an rcm that follows the server. See [commands](docs/commands.md). ([#390](https://github.com/monocsp/remote_ci_monitor/pull/390))
- **The usage guide says what to do when two jobs bind the same port, and the command reference says when `rcm check` fails the `client` row.** Jobs run at the same time on one computer, two of one preset included (`lanes` above 1, or a server and a worker on one Mac); a script that binds a fixed port fails with `Address already in use`. Bind `port 0`, or put the presets in one `concurrency_group` with `concurrency_scope = "host"`. The `client` row fails only below the server's `min_client_version`, the highest of the base floor (which rises only when the wire contract breaks) and the floors of features the server has turned on (cancel with the submission token, preset retries); a client above it is a `warn`. Nothing in rcm changes. See [usage](docs/usage.md) and [commands](docs/commands.md). ([#390](https://github.com/monocsp/remote_ci_monitor/pull/390))

### Fixed
- **`rcm logs N` prints the whole log of a finished job.** It no longer stops at 4 MiB: without `--follow` it reads until the server has nothing more, and stops when a read is empty or the next offset does not move. stdout still carries only the log bytes. See [commands](docs/commands.md). ([#390](https://github.com/monocsp/remote_ci_monitor/pull/390))
- **A git_ref job's log is the same wherever it ran.** A remote worker, Python or Rust, now sends the lines it writes while fetching (`[rcm] fetching <ref> from <repo>`, `[rcm] checked out <sha7>`, and `[git] …` when git fails) to the server's job log, as the server's own lanes already did; they stay in the worker's log file too. The fetch line names the repository, not its URL. ([#390](https://github.com/monocsp/remote_ci_monitor/pull/390))
- **`rcm check` no longer fails `local preset tools` and `service preset tools` for a preset that runs only in another pool.** A preset whose `pool` is not `default` and whose `pools` does not list `default` (such as the `linux-checks` example on a coordinator without `cargo`) is listed with ` · pool <name>` and does not make the exit code 1, with or without flags; the server's own lanes never run it. When the server does not say a preset's pool, the rows grade it as before. See [configuration](docs/configuration.md). ([#384](https://github.com/monocsp/remote_ci_monitor/pull/384))

## [1.0.0] - 2026-12-10

rcm 1.0.0 needs less by hand. The first machine on a network becomes the main, `rcm setup` finds
it, and a one-line installer sets up a worker or a coordinator. A paired worker, Python or Rust,
can take over as the main, and workers, clients and the web page follow a main that moved. A
worker can leave by itself (`rcm leave`) and prepares SSH for the main. Jobs go only to machines
that can run them, a proven tree is not run again, and the page says where a job goes and why.
The database does not change (v27).

### Added
- **A paired Rust worker can be made the main, like a Python one ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375)).** The Rust worker answers the old main's handover offer through a Python helper that runs the same runner (check, copy, seal, place), carries its progress in the heartbeat, stops claiming when the runner says the jobs must finish and restarts in the same process after a rollback. A worker that dies in the middle of a handover runs the Python worker until it ends (`handover-run.json`), a runner that refuses removes its own run file, two runners never run at once (`helper-handover.lock`), and the old main's worker removes the old server's secrets after it registered at the new main. See [A paired Rust worker](docs/operating.md#a-paired-rust-worker).
- **A Rust worker follows `rcm leave` and prepares SSH like the Python worker ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375)).** It reads the leave marker on every heartbeat and while it starts or retries to register (its own token only): `leaving` stops claims, cancels running jobs the usual way and hands the process over to the Python notifier; `left` blocks the token, waits for the jobs and cleans up. A paired Rust worker also runs a new helper `ssh` after registering and hourly, signed with the name the main registered it under. A helper process also no longer loses its start message to its parent watch (the cleanup helper sometimes hung). A verified 401 now ends a Rust worker with a cleanup of its computer too (start, dead queue, running; also in the front end before the binary is fetched), and `rcmw` sweeps the leftover `.rcm-left-<hex>` folders at start. `rcm leave` no longer treats a Rust worker specially: a beating process is the notifier. See [Leaving and SSH on a Rust worker](docs/operating.md#leaving-and-ssh-on-a-rust-worker).
- **The one-line installer turns on the worker's SSH server when it is off.** On a paired worker the administrator step that already asks for the password once now also turns on sshd (macOS Remote Login, or the distribution's `openssh-server`), keys only: `050-rcm.conf` is written and checked (`sshd -T -C`, no `Match`) before sshd is turned on, and `ssh-keyscan` on `127.0.0.1` has to answer. An sshd that a person turned on, a `Match` line or an unreadable state means no administrator action. A failed action undoes the ones before it, and the keys-only file is removed only after sshd is seen to be off; otherwise it stays and the summary says `sshd may still be running …`. Linux with a firewall on gets a second step that opens the sshd port. See [the installer's administrator steps](docs/operating.md#what-the-one-line-installer-does-as-administrator). Root never opens a file you own: the administrator step writes through a root-only folder (`mktemp -d`, bytes over standard input, `install -o root`, `cmp`), still under one password. The main's name is checked against a strict set; when it does not resolve to an IP, the name itself is used (it cannot change what the key-only check sees), so sshd is not silently skipped. When the written file does not match, the summary says whether rcm removed it, put the earlier file back, or could not. `scripts/acceptance/m10_sshd_live.sh` is the live check for a test Mac or Linux VM and refuses to run on a production build machine. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A paired worker prepares SSH for the main computer by itself: `ssh rcm-build-01`.** After it
  registers, a paired Python worker offers the coordinator a one-line key, with no question and no
  command (`POST /worker/ssh`, signed with the pairing key). The coordinator writes a key pair, an
  SSH config and a `known_hosts` per device under `<data_dir>/ssh/` and, only when its `data_dir`
  is the default, one marked `Include` block on top of `~/.ssh/config`. The worker proves first
  that its own sshd takes a key (`sshd -G`, the banner, a temporary key that it removes again) and
  writes one `restrict,pty,expiry-time=…` line to `authorized_keys` itself. The line lasts 7 days
  and is renewed hourly only while the coordinator answers heartbeats. `rcm leave` and a verified
  401 remove exactly that line, and the coordinator drops a device's files when its token is
  revoked or replaced. A worker that cannot prepare says why (`sshd_off`, `wsl`, `windows`,
  `custom_data_dir`, …). `GET /api/devices/ssh` shows the state to an admin, `rcm doctor` has an
  `ssh` row on both sides, `[server] device_ssh = false` turns it off, and the worker keys
  `ssh_port` and `ssh_authorized_keys` are refused by the Rust worker. See [SSH to workers](docs/operating.md#ssh-to-workers). ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **Coordinators on one network see each other.** An advertising coordinator looks for other servers once a minute and shows the result in `coordinators_seen` and in the band above the summary. A server that proves this server's own identity (a copied `data_dir`) makes a starting server stop with exit 2 and a running one pause itself (`paused.reason = identity_conflict`, never resumed by itself); a handover's old coordinator is no conflict. Another identity gets **Merge this main into <name>**: scheduled jobs refuse it, the queue here finishes first, then this server knocks on the other main, and once approved it becomes that main's worker. A coordinator with no jobs and no paired machine knocks by itself, once. A blocked search says "unknown", never "none". New route `POST /api/merge` (and `GET`), admin only. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The Nearby tab can make a paired worker the main, and the page follows a main that moved.** A worker row has **Make this the main**, or a line that says why it cannot be (not paired with a code, connection down, another handover under way). The dialog asks the machine first and shows what cannot run there before the start button appears, then the progress; a band above the summary tells everyone the main is moving and gives an admin **Start without the old main** and **Cancel the handover** where they apply, each behind a confirmation. A page open on the old main goes to the new one with the admin token in the part of the address after `#/moved/` (never sent to a server, removed from the address bar at once), and the retired main's page does the same for a bookmark. The new page keeps a token it already uses when that still works. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The one-line installer sets up a coordinator and upgrades it in place.** With `--role
  coordinator` or `coordinator-worker` (or by itself when nobody answers on the network) it also
  places the release's Rust worker binary after checking it against `SHA256SUMS` and writes
  `worker_binaries_dir`, turns on the version probes of the programs it finds on the service's
  `PATH`, opens the port when the firewall is on, and exits 0 only once `/api/health` answers with
  the installed version. Run the line of a newer release again on the coordinator and it upgrades
  it: it makes its own short-lived admin token with the old build, pauses the queue unless an
  operator did, waits for running and `irreversible` jobs, stops, switches, starts, resumes, and
  revokes the token. A run that is killed picks up from `upgrade.json` when the same line is run
  again; a new version that does not start goes back by itself when the database header is
  unchanged and asks before restoring the server's own backup when it changed. Over SSH the sign-in
  link names this computer's address. A coordinator that runs from a git checkout is not touched.
  See [operating](docs/operating.md#upgrade-a-coordinator-the-installer-set-up). ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The server turns on sending jobs where they finish first by itself, and turns it off when it
  does not help.** Once the record of an `any-capable` preset shows at least 50 decided jobs, 20
  of them moved and a positive `net`, a lane that is not the fastest leaves a job in the queue for
  a faster computer that is idle and quiet. The queue says `waiting_for_machine` (not an alarm,
  not in "needs action"). A job never waits longer than `yield_seconds` (default 300) in all; then
  the first free lane takes it and the record says `yield_expired`. If 20 jobs after the switch
  show a negative `net`, or `net` cannot be measured, the server switches it off again and keeps
  the time, the reason and the numbers (`routing_mode:<preset>` in `server_state`; the database
  stays at version 27). Preset keys `machine_choice` (`auto` by default, `fastest` or
  `first-free` to decide yourself) and `yield_seconds` (0–3600) are picked up by `rcm reload`;
  jobs sent with `--machine` or `--pool` are never held back. `GET /api/routing` lines gain
  `since`, `reason`, `override` and `current`. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The server records where an `any-capable` job would have gone.** When a worker takes one, the
  server writes which machine took it, every machine that could have run it with its expected
  time and CPU, and whether a rule that sends a job to the machine finishing first would have
  waited for another computer, with the reason when it would not (`one_machine`, `no_history`,
  `cpu_unknown`, `target_busy`, `target_unsure`, `target_late`, `best_here`, `small_gain`,
  `group_queued`). Nothing is moved: the lane that asks first still takes the job, and a failure
  to compute or write the record changes neither the claim nor any status document.
  `GET /api/routing?days=N` and `rcm machines --decisions [--days N]` count the records per preset
  (`decided`, `moved`, `error`, `saved`, `net`, and `ready` once there are 50 runs and 20 moves
  with a positive net). `/api/status`, `GET /jobs/<id>`, `rcm top --json` and `rcm jobs --json`
  gain `expected_lane` (the lane the queue calculation put a waiting job on) and `routing_choice`;
  `rcm top` and `rcm jobs` say `would go to linux-01 (not applied)` for a waiting job. Unknown
  seconds are `null`, never `0`; `schema_version` stays 1, the database stays at version 27. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The first machine on a network becomes the main without being asked.** `rcm setup` with no
  `--role` and no `--server` searches for a coordinator and, when the search ran cleanly and
  nobody answered, writes what `--role coordinator-worker --bind 0.0.0.0 --advertise` writes
  (`lanes = 1`, the default data_dir) and asks nothing, in a terminal or not. Once the files are
  written it says on stdout that a coordinator which is switched off, has `advertise = false`,
  listens only on Tailscale, is on another subnet or is behind a VPN does not answer, and how to
  undo it (run the `to remove:` line setup prints at the end, then run setup again while
  the other coordinator is on). When a machine is not made the main on its own, setup
  says why in one line. Right before the write it searches once more, and a coordinator that appeared
  meanwhile is used instead. A blocked search (a send that
  failed, such as `EHOSTUNREACH` while macOS has not granted Local Network) is never read as
  "nobody": setup waits 10 seconds and searches again, twice, then says
  `cannot search this network: <error>` and asks for the role with no default (exit 2 without a
  terminal). The same question comes inside WSL, where the search cannot say nobody is there, and
  Windows says it cannot be the main. A machine that already has settings (a worker or client
  config in any place setup can see, the file `--config` names, an installed rcm service),
  one whose port 8787 is in use, a system other than macOS and Linux, and a run with `--knock`,
  `--pair`, `--pool`, `--lanes` or `--by` do not become the main on their own. A coordinator seen
  in one try is not forgotten by a later empty one.
  Changed with it: when one coordinator answers and there is no terminal (or `--yes` is given),
  setup now connects to it the way `--knock` does and shows the code on stdout, where it used to
  stop with exit 2 (several answers still stop with exit 2); the role list calls
  `coordinator-worker` "the main" and `worker` "a sub"; and `r` on the list says in plain words
  when a coordinator answered but its address cannot be used.
  ([#373](https://github.com/monocsp/remote_ci_monitor/pull/373))
- **`rcm setup` without `--role` and `--server` finds the coordinator for you.** One coordinator
  on the network is used without a question (a plain `rcm setup` in a terminal connects like
  `--knock`), and the device screen names it above the code
  (`coordinator: <name> <address> (the only one that answered)`). Several are listed by number and
  nothing is sent until you choose; without a terminal, or with `--yes`, that is exit 2. Once a
  coordinator is chosen there are no other questions. What happens when one answers without a
  terminal, when nobody answers and when the search is blocked is in the entry above. A machine
  that is already a coordinator, or a run with a coordinator-only flag such as `--port`, does
  not search and gets the role question.
  Names and addresses that other computers send are shown with control characters removed, and
  addresses nobody can be reached at (`0.0.0.0`, multicast, broadcast) are ignored.
  ([#367](https://github.com/monocsp/remote_ci_monitor/pull/367))
- **A worker can see whether its tools are at the coordinator's version.** The coordinator now
  sends what it measured itself for each probe (`probes[].reference` in `GET /worker/spec`; `null`
  when it has no local lanes or has not measured yet). `GET /api/machines` gives every remote
  probe a `coordinator_match`: `same`, `differs`, `missing`, `uncompared` or `not_needed`
  (`not_needed` when no preset the machine can receive requires a tool that reads that probe), and
  the machines table of the web page draws it as a small tag: "same as coordinator", "differs from
  coordinator" with both values in the title, or "not compared" with the reason. A missing probe
  keeps the word it had, and an older server's document draws no tag. `rcm doctor --role worker
  --json` has two new top-level lists, `to_install` (a tool a preset needs that is missing, or
  whose value differs) and `versions_unknown` (a probe that could not be compared, with
  `old_server`, `no_coordinator_value` or `here_error`), and `reference` and `applies` on each
  probe. Neither list changes the exit code. A `[[tools]]` entry can now carry `install_argv`,
  `install_admin`, `version_probe`, `version_capture` and `bin_dirs`: steps for a tool that one
  fixed command can match. The server refuses a step that starts with `sudo`, a shell, `env` or an
  interpreter, or that runs a program the same config describes, and a worker checks each step
  again before it offers it. This release only lists the steps; nothing runs them. A server from
  before this release refuses these keys, so remove them before rolling back. See
  [Matching the coordinator's versions](docs/configuration.md#matching-the-coordinators-versions).
  ([#369](https://github.com/monocsp/remote_ci_monitor/pull/369))
- **Three routes for opening the coordinator's web page from this computer, already signed in.**
  `POST /api/login-tickets` (a client or admin token) and `POST /worker/login-ticket` (a worker
  token) hand out a one-use ticket that lives 10 minutes. `POST /api/login` swaps a ticket for a
  token named `<asking token>-web` without any token, and the answer to every refusal is the same
  403 `ticket_bad`. A ticket is not a token and is only ever kept as a hash. One computer has one
  browser token, a second exchange replaces the first, and the token dies with the token that
  asked for it: that very token, so pairing the same name again does not bring it back. A token has at most five live tickets. A hand-made token of the same name is never
  touched. No database change. Nothing prints a link yet; the installer and `rcm web` come with a
  later change.
  ([#369](https://github.com/monocsp/remote_ci_monitor/pull/369))
- **A tree that already passed is not run again.** When the same preset, inputs and tree passed
  within 7 days on a machine that still reports the same environment, a new upload of it ends
  `succeeded` (exit 0) at once and points at the job it copied: `reused_from`
  `{job_id, requester, ran_on, finished_at}` on the job, `reused job #N: passed on … not run again`
  on stderr of `rcm run` and `rcm wait`, `RCM_REUSED_FROM` in notification hooks and `reused #N`
  in `rcm jobs`. It is on for tree uploads without any setting. A `git_ref` preset and a preset in
  a shared `concurrency_group` reuse only when they write `reuse = true`; `irreversible`,
  `local_only`, `keep`, artifacts collected on success, check targets, release roles, a server
  with no `[[probes]]` and a server with `join_duplicates = false` never do, without an error.
  `reuse = false` or `rcm run --no-reuse` runs the job anyway. The server recomputes the tree hash
  from the file list the job runs and only such a pass can be reused, so a manifest and a tar can no
  longer both be uploaded to one job (`409` with code `manifest_sent` or `tar_sent`). Reused jobs
  stay out of the estimates and the failure history; the summary code `reused_result` is new, and
  so are the four event kinds `definition`, `source_verified`, `reuse_eligible` and
  `env_stale` (no new
  database version). See [answering from a job that already
  passed](docs/configuration.md#answering-from-a-job-that-already-passed).
  ([#370](https://github.com/monocsp/remote_ci_monitor/pull/370))
- **The web summary follows the computer you opened the page on.** On a server with remote workers
  the three answers above the queue (your jobs, what needs a look, host pressure) are drawn for this
  browser's computer: the page finds it by itself from the token, a `localhost` address, or the
  address the browser connects from (marked guess), and **Change** only corrects a wrong guess. Host
  pressure always names its owner, and a computer without a sample never borrows the server's
  numbers. A server with no remote workers looks as before. New read route `GET /api/here`
  (`{computer, how, guess}`, same read rule as `/api/status`; it carries no address); `/api/status`,
  `/api/whoami`, the database (v27), the CLI and the worker protocol are unchanged. A `#/token/…`
  login link is now wiped from the address bar on arrival; the swap of its one-use ticket for a token
  comes with the installer's link. See [Which computer is this?](docs/usage.md#which-computer-is-this).
  ([#371](https://github.com/monocsp/remote_ci_monitor/pull/371))
- **A remote worker downloads only the files it does not hold.** The worker asks for the job's file
  list and fetches the missing files, up to 512 per request, into `<data_dir>/tree-cache/`; the
  second run of the same tree costs the file list, and a tree with one changed file costs that
  file. It is on by default with a 4 GiB limit: `tree_cache_max_bytes` in `worker.toml` (`0` turns
  it off, any other value must be at least 64 MiB; there is no environment variable). The worker
  keeps 10 GiB of the disk free (below that it downloads the whole tar for the job), removes a
  file nobody used for 7 days, and creates the folder 0700 and the files 0600. It checks every
  file's SHA-256 when it arrives and when it copies it, refuses a bad file list or a link that
  leaves the workspace, and on anything wrong in this path deletes the workspace and downloads the
  whole tar as before. A dropped connection still ends the job `lost`. The server offers this only
  with `snapshot_cache_scope = "global"`: the registration answer has a new `tree_blobs` key, and
  `GET /worker/jobs/{id}/manifest` and `POST /worker/jobs/{id}/blobs` are new (the worker protocol
  stays 2, the database stays v27). The two routes share 8 transfer slots, apart from the request
  slots: when none is free the answer is 503 with `Retry-After`, the worker asks again after 0.5, 1
  and 2 seconds and then takes the whole tar, so a stalled reader cannot starve the server or make
  another worker's job `lost`. The file list is gzip-compressed for a worker that asks for it. A
  link target that is not in plain form (`./a/f`), or something that is not a plain file where a
  cached file belongs, no longer makes a difference between the cache and the tar. The Rust worker
  accepts the new key and does not use the cache yet. See
  [A worker's file cache](docs/operating.md#a-workers-file-cache). ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The Rust worker (`rcmw`) also downloads only the files it does not hold.** It keeps the same
  cache as the Python worker, in the same `<data_dir>/tree-cache/`, with the same checks (a bad
  file list, a link that leaves the workspace, a file whose SHA-256 does not match, or any OS error
  sends the job back to the whole tar), the same 0700 and 0600 modes, the same 10 GiB free-space
  floor and the same wait of 0.5, 1 and 2 seconds when the server's transfer slots are taken. So a
  machine that changes `implementation` between `"python"` and `"rust"` keeps its files. The Rust
  worker asks for the file list uncompressed, takes the whole tar for a file over 8 GiB, and reads
  `tree_cache_max_bytes` like the Python one (`0` turns its cache off). The Python worker also stops
  following a link in `tree-cache/aa`, the server drops a finished job's file list from memory
  at once, and a `POST …/blobs` body of JSON `null` is answered 400. See
  [A worker's file cache](docs/operating.md#a-workers-file-cache). ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A job is no longer sent to a machine that cannot run it.** The verdict for an `any-capable`
  preset now also looks at the OS, the scripts in the command, the repository and the disk: eight
  new codes in `rcm machines`, `/api/machines`, the queue's reasons and the `placement` of a
  submit answer — `os_mismatch`, `script_missing` (file names only, never a folder),
  `repo_not_on_machine`, `needs_secrets` (a role preset of a release profile is not sent to a remote
  machine), `disk_short`, `memory_short`, `gpu_busy` and `facts_missing` (a fact is unknown, which
  is not a refusal: an old worker that does not send the new columns only loses the jobs that need
  them). Scripts, repositories and secrets need no setting: rcm reads them from the preset. The
  operating system, free disk, free memory and the GPU are checked only for a preset that writes
  them in the optional `[presets.needs]` table (`os`, `disk_gb`, `memory_gb`, `gpu_max_percent`). A waiting job blocked only by memory or the GPU shows `held by load`, not `no
  capable machine`. A `pool` preset is not held back by any of these. Workers report a new
  top-level `repos` and `missing_paths` per preset (the Python and the Rust worker both), and
  `GET /worker/spec` lists `paths`, `needs_os` and `role` per preset. A job you send to a pool with `rcm run --pool` is
  still judged like a pool job: a failed check holds it. Numbers a worker sends that cannot be
  true no longer break `/api/machines` or `/api/status`. `rcm doctor` on a worker no longer
  calls a preset ready when its script or repository is missing there. Remove `[presets.needs]`
  before rolling back to an older build, which refuses the table. The `placement.mode` of the `POST /jobs` answer is now the placement the job really got:
  `pool` for a job sent with `--pool` or `--machine`, so `rcm run` prints no "no capable
  machine" line for it. The server also keeps when each remote lane last
  asked for a job, and has a CPU state function with the same rules as the load gate; both are for
  the next steps and show nothing yet. See
  [What a machine must have](docs/configuration.md#what-a-machine-must-have-scripts-repos-disk-memory-gpu).
  ([#374](https://github.com/monocsp/remote_ci_monitor/pull/374))
- **The queue page has a Workers section: what each worker runs and what waits for it.** On a server
  with remote workers, a section between the summary and the queue draws one worker card per worker
  (the main computer's lanes are one card). A card says working, idle, waiting — computer busy (with
  the highest CPU) or disconnected, shows that computer's load, one line per lane with the running
  job, and the jobs sent to that worker only. A line per pool counts the shared jobs, and one line
  below the cards counts jobs for any worker, jobs no worker can run yet, jobs waiting for a worker
  that is not in the list, and jobs running on an unknown worker. Every waiting job is counted once,
  so the numbers add up to the queue's own count; an unreadable queue is said, not shown as zero.
  The card of this computer is marked, and an admin token gets one link to the connected devices in the section head. At
  720 px and narrower a card folds into two lines, with 44 px buttons. A card keeps one line for the
  peak CPU or the reconnect note, so it does not change height when a worker drops or gets busy; a
  disconnected card never says "no job" when the queue could not be read; a pool nobody can serve does
  not promise a free worker; a late 401 from another tab keeps the open pairing window read, and a
  half-typed code in a dialog the new token opened. A server with no remote
  workers looks as before; no new route, `/api/status` and the database are unchanged. See
  [Workers](docs/usage.md#workers).
  ([#372](https://github.com/monocsp/remote_ci_monitor/pull/372))
- **Another computer proves itself before it takes the real jobs of an `any-capable` preset.**
  While a computer outside the preset's pool is idle, the server runs a job its own computer
  already ran on the same commit there — a trial run — and compares the end state, the exit code
  and, for a failure, the step. Ten equal results in a row make the computer eligible; until then
  its verdict is the new `trial_needed` (`rcm machines --machine NAME` shows `trial 4/10`, and the
  last difference). One different result, a new fingerprint or a replaced main sets the count back
  to 0, and so does a changed preset definition. Nothing to write: the optional preset key
  `trial_runs` (1–100, `0` = trust without proof)
  only overrides the ten. A preset that cannot be proven — work-tree only, `irreversible`,
  `local_only`, with `artifacts`, `retry` or `sample = false`, a check, a release role — or that the
  server's own computer cannot run or does not take (`local_accept_any = false`, a failed check), is
  taken as before and shows `ok` with the reason (`unproven`); `trial_runs` on such a preset is a
  configuration error. A trial is a `low`
  priority `git_ref` job of the requester `rcm:trial` with `RCM_TRIAL=1`: it sends no
  notification, stays out of the median times and the failure history, is never joined, and a real
  job that needs its lane or `concurrency_group` cancels it. At most one per computer at a time and
  ten a day; `rcm pause` stops them. `scripts/ci/rcm-ci.sh` posts no commit status when
  `RCM_TRIAL=1`; the build machine's copy is the one you installed. Queue rows and job documents
  gain `trial_of`. A server without `[[probes]]` repeats one trial a day on a proven computer. See
  [Proving another computer](docs/configuration.md#proving-another-computer-trial-runs). ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **One-line install for macOS and Linux (`examples/install/rcm-install.sh`), and `rcm web`.** The
  script is pinned to one release: it refuses root and WSL (without `--server`), finds Python
  3.11.4 or newer, downloads that release's wheel only from the release's own download address,
  checks its SHA-256 against the digest GitHub reports, and hands it to the Python code inside as a
  child process (never `exec`, so its temporary folder is always removed). The Python side
  (`remote_ci_monitor.install`) keeps its files in `~/.local/share/rcm-install/` behind a marker
  file and a lock that lives next to that folder, builds a virtual environment per version, swaps
  `current` atomically, runs `rcm setup` without a role (so the coordinator search and the
  first-machine rule decide), registers the service, waits 60 seconds for the worker to register
  (macOS: up to 5 minutes while Local Network is not allowed, restarting the worker every 30
  seconds), prints a one-time sign-in link and puts `~/.local/bin` on PATH with one marked line.
  It refuses services it did not install (a coordinator, a source checkout, several) before it
  writes anything, takes over one `pipx` worker service under the standard label (keeping the old
  file), and `--remove` undoes it (configs and data stay; a coordinator with running jobs
  refuses). `rcm web [--config PATH]` prints a new sign-in link for this computer. The page now
  swaps the link's ticket for a token itself (8-second limit; a link that cannot be used opens the
  token box and says so). `install.register_service`, `restart_service` and `remove_service` are
  the service functions other features call: launchd re-enables a label before it is loaded again,
  systemd restarts instead of `enable --now`, and a service entry that is a link loses only the
  link. The release guard refuses running the installer on a machine that runs production (reading
  it is fine). ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A reused result says so on the page, and one button runs it for real.** A job that was
  answered from an earlier pass now shows a `reused · #N` badge in Recent that jumps to job #N. Its
  requester (and an admin) also gets **Run again**: one click, disabled until the server answers,
  then a toast names the new job and the queue highlights it. The log drawer of a reused job no
  longer says "no log": it says which job's result was used, offers **Open job #N's log** and
  tells that this log is read by whoever submitted #N and by admins. New write route
  `POST /jobs/{id}/run-again` (Bearer token only, the job's requester or an admin, empty body)
  submits the same preset, inputs, priority, link and pool again with `reuse` off, through the same
  checks as `POST /jobs`: `git_ref` runs the same commit even if the ref moved; a tree needs its
  files on the server and otherwise answers `409 source_gone` (the page then shows the command to
  submit again with `--no-reuse`). `409 job_not_reused` for a job that did not reuse anything.
  No database change; the schema, exit codes and worker protocol are unchanged. See
  [Recent results](docs/usage.md#recent-results).
  ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **Workers, clients and `rcm wait` follow a coordinator that moved to another machine.** The old
  coordinator answers every request with `503 {"code": "handed_over", "to_url": …}`; a machine
  that gets it moves to that address. A paired machine first asks the new address to prove it is
  the coordinator it paired with and never sends its token to one that does not; an unpaired
  machine takes the old coordinator's word. The move is written to `server-moved.json` in the
  worker's `data_dir` (next to `client.toml` for a client) and the config file is not changed:
  at the next start a machine whose `server` is the file's `from` starts at `to`, and a `server`
  you edited makes the file be ignored and deleted. A paired Python worker or client with a fixed
  address that is not loopback also looks on the network after 5 connection failures and moves
  only when exactly one server proves itself (loopback servers and unpaired machines never look).
  `rcm worker --check` shows `using <new> (moved from <old> at <time>)`; `rcm wait` goes on after
  a move only when the same job number there is the job it was waiting for, else exit 3; the
  Rust worker (`rcmw`) writes the same file and restarts through `rcm worker`, and so does the
  front end that downloads `rcmw`. A retired coordinator answers a paired machine's identity check
  with the same 503; the machine takes the address as a hint and still has it prove itself. A
  worker's session folders keep their owner across a move (both spellings are accepted, in Python
  and Rust), so a result that was finished before it is still reported, and a dead session's report
  goes to the new server. A request that may already have reached the old server (a timed-out
  `POST /jobs`) is not sent again. `--server` or `RCM_SERVER` for one run leaves the remembered
  move alone, for the Rust worker and its front end too. They also stop after 3 moves in a row, as
  the Python worker does (the count is the file's `chain`, forgotten after 10 minutes), and the
  front end says once that an announcement points at the server itself.
  ([#374](https://github.com/monocsp/remote_ci_monitor/pull/374))
- **The Rust worker learns to prove the coordinator (M13, part 1 — nothing is wired in yet).**
  `rcmw` gets the pieces a paired worker needs before it may send a token: the pure pairing
  computations (`pairing.rs`: HMAC-SHA256 built on its own sha256, hello classification, the
  reject-MAC check against the bytes actually sent, address normalisation, the log sentences),
  the identity gate (`gate.rs`: a hello before every token request, 5 → 60 s back-off, asked again
  after 600 s or when a name's addresses change, one hello at a time, the whole hello inside 10 s
  and its answer read to 4096 bytes), and the writer of the pairing state file (`pair_state.rs`,
  the same bytes `rcm worker --check` and `rcm doctor` already read). Python and Rust both pass
  one shared vector, `tests/vectors/pairing/pairing.json`. The worker does not use any of it
  yet, so what a worker sends and does is unchanged. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The one-line installer asks for the administrator password once, installs the coordinator's
  tools, and brings its own Python when there is none.** After pairing it shows one screen and asks
  one question: what rcm itself will do as administrator (`loginctl enable-linger` on Linux, the
  macOS firewall allowance for the service's own Python) and the install commands the coordinator
  sent for tools this computer lacks. You type the password to `sudo` once; rcm never reads or
  stores it. Every administrator step is `sudo -n -- <absolute program>`, a failed step is undone
  and does not change the exit code, an interrupt undoes the running step and exits with 128 plus
  the signal, and `sudo -k` runs before any command as you and when the install ends. A file it
  replaces is kept as `.<name>.rcm-install-before`. The coordinator's commands are checked again on
  this computer and run only after a yes (the default is no when one needs administrator rights);
  tool folders go to the front of the worker service's `PATH`, the worker restarts once, and the
  summary says `same as coordinator`, `differs from coordinator` or `still missing` per tool.
  Without a usable Python the script downloads a standalone one, checks its SHA-256 against the
  release's stamp, and keeps a copy under `~/.local/share/rcm-install/python/`. See
  [Administrator steps](docs/usage.md#administrator-steps-and-the-coordinators-tools). ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The old coordinator can hand its job to a paired worker.** An admin token offers the move
  with `POST /api/handover` (`GET /api/handover/targets` says who can be chosen and why not),
  starts it with `POST /api/handover/start` and cancels it with `DELETE /api/handover`. The
  coordinator keeps working while the worker copies, then pauses the queue (`server.paused` gains
  `reason`, and a pause you set yourself stays as it was), refuses new jobs with 409
  `handing_over` while running jobs finish, and seals: a verified copy of the database, a worker
  token for its own machine, and the identity key, the SSH keys, the settings and the secrets
  in boxes only the chosen worker can open. Once the new machine proves it holds the identity and
  answers from its address, the old one retires: it writes `handed-over.json`, serves only a page
  that links to the new address (API requests get 503 `handed_over` with `to_url`) and becomes a
  worker of the new coordinator. A restart at any step lands in a known state, never in two
  coordinators. `/api/status` gains a top-level `handover` (`null` without one) and `/api/health`
  a `handover` key; `rcm token` exits 2 while a handover runs and after one. The new machine's
  half is not in this change, so nothing starts a handover from the web page yet.
  ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The web page says where a job goes and why.** A waiting job that any machine may take shows, under
  its reason, `going to linux-01 — done in ~8m, build-01 ~41m` (or `would go to linux-01 (not
  applied)` while the rule is not switched on), and the opened row lists every machine with its
  expected time and CPU. A trial run carries `trial · compared with #812`. The Machines section ends
  with a block named **Where jobs go**: one line per preset with the mode (`recording — 31 of 50
  runs, 8 of 20 moves`, `sending to the fastest machine`, `first free machine`), the reason (turned
  on or off by the server, or set by hand in `machine_choice`) and the numbers, and a machine still
  being proven shows `trial 4/10` with the last difference. An open worker card gains an **expected
  here** line that names the jobs for any worker the server expects it to take; it forecasts only
  and changes none of the counts on the card. A number the server does not know is `—`, never 0, and
  an older server that does not send the fields draws the page exactly as before. The page reads
  `GET /api/routing` and has no button for it. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A paired worker takes over the coordinator by itself.** When the old coordinator offers the
  move, the chosen machine's `rcm worker` checks that it can take the job (version, clock, disk,
  other services, production folders), copies the data first and only the difference after the
  seal, opens the key boxes, places the database, `pair.key` and the settings (setting aside, never
  deleting, what an older server of its own left), starts the server service and confirms. A
  failed step is undone and the old coordinator stays the coordinator; two minutes of silence
  before the seal undo it, silence after the seal never does. Once the old coordinator's worker
  joins the new one, the old machine's secrets and copied files are removed.
  `rcm become-coordinator` (`--server`, `--config`, `--yes`, `--cancel`, `--old-main-gone`; exit 0
  done, 1 refused or undone, 2 usage, 3 unknown, 130 after Ctrl-C) does the same through the API
  and is not followed to another server version. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A worker can leave by itself: `rcm leave`.** It asks the coordinator to remove this worker
  (`GET /worker/device`, `POST /worker/leave`), waits for the jobs to be cancelled and then removes
  this computer's worker settings, service and data. `--yes` skips the question and `--json` prints
  one line of ten keys. Exit 0 when the coordinator confirmed, 1 when it refused, 2 for a usage
  error or "no", 3 when it could not be reached: then a notifier (the service, or a background
  worker) tells it when it answers. The cleanup moves old data aside under a lock next to
  `worker.toml` and deletes only what it moved, so pairing the computer again at the same time is
  safe. A running worker watches the marker and removes itself after a verified 401; `rcm worker
  --check` and `rcm doctor --role worker` name the marker; `rcm setup --role worker` and the install
  line replace a computer that has left without `--force`, and a macOS worker's start line enables
  the label first. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **`rcm leave` and its notifier follow a coordinator that moved.** They start at the server that
  `server-moved.json` names and follow a 503 `handed_over` answer; a paired worker moves only to a
  coordinator that proves the same identity, and sends nothing with its token to one that does not.
  A worker that leaves while the coordinator handover is still `offered` or `copying` cancels the
  handover first (`target_left`). The retired coordinator writes its `worker.toml` under the same
  settings lock as `rcm leave`. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A paired worker can run on the Rust worker.** A `worker.toml` with `pair_secret` and
  `implementation = "rust"` now starts: `rcm worker` says hello to the coordinator before it
  downloads `rcmw`, `rcmw` sends its pairing proof with every registration, and a server that cannot
  prove it is the coordinator never sees the token. Refusals are judged as for the Python worker (a
  proved 401 finishes the running jobs and exits 0; an unproved one backs off 5 to 60 seconds), the
  state file `rcm worker --check` reads is kept, and a failed download that may pass (unreachable,
  not verified, 401, 5xx, cut off) is retried instead of exiting 2. `rcm worker --check` shows
  `rust binary` as `FAIL — skipped: server not verified` until the hello passes. `server = "auto"`
  and `https://` are still refused for the Rust worker. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A worker's own computer can disconnect itself from the web page, and the connected-machines
  rows show the SSH state.** The line that says which computer this is gets **Disconnect this
  computer (build-01)** when your token names a computer that has a paired worker (it reads
  **Disconnect build-01** when the connection address does not confirm it). The dialog reads the
  list first, lists the jobs it cancels, and sends the row it drew; it never sends again by itself.
  The server decides whether the page is on that computer: the token and the connection address must
  name the same worker, and a worker made without pairing is refused with `rcm leave` as the way
  out. After the server accepts, the browser's own login ends too, which is the normal end. New
  routes `GET /api/devices/here` and `POST /api/devices/leave`, for client and admin tokens. Each
  worker row of the Nearby tab has an **SSH** line (`ssh rcm-build-01`, or why it is not prepared);
  when the state cannot be read it says so and never says "not prepared".
  ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A preset with no placement written uses proven machines by itself, and a per-repository switch decides whether your code goes there.** A preset that writes none of `placement`, `pool` and `pools` still runs at home as before (a dedicated worker in its own pool keeps getting its jobs). Other machines take it only after they ran it on the same input with the same result; one that cannot be proven shows `trial_unavailable`. Sending a repository's code is **off by default**: turn it on in the machines section ("Send to other machines too", admin) or with `rcm machines --repo-share NAME=on`. While it is off a repository's `git_ref` jobs stay at home and no trial run starts; a working tree you send from a session still goes to proven machines. Turning it off cancels the queued trial runs. A new install starts with its first repository on; an upgrade changes nothing. Write `pool = "default"` on a preset to keep it at home for good.
  **Rolling back to a build older than this change:** jobs this build queued for presets with no placement written are stored as `any-capable` jobs. An older build has no rule that lets a dedicated worker (`accept_any = false`) of the preset's own pool take them, so on such a pool they can wait for ever. Before going back, let the queue empty, or cancel those jobs and submit them again from the older build. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A paired Rust worker finds the coordinator again and moves with it without restarting.** `server = "auto"` is now accepted for a paired worker on Rust: the front end keeps only a server that proves it is the coordinator. After 5 connection failures in a row `rcmw` asks a small Python helper process (no token, no pairing secret) for candidate addresses, says hello to at most 8 and moves when exactly one proves itself; a fixed loopback address never looks. On a `503 handed_over` to an address that proves itself the worker moves in the same process — the session and the running jobs stay — and writes `server-moved.json` with the text of `worker.toml` as `from` and its `pair_id`. The folder name under `worker-sessions/` is computed from that text in both workers. A `server-moved.json` stamped in the future no longer keeps the move chain alive, and a front end at the chain limit waits instead of exiting 2. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **The screen and the docs no longer say a Rust worker cannot do what a paired one does, and Re-pairing keeps the worker implementation.** The Connected machines row, the disconnect dialog and the SSH cell name only the hand-made token as the reason a worker cannot become the main, clean up after itself or prepare SSH. The operating guide no longer says every Rust worker keeps asking after its device is removed. Re-pairing keeps `implementation` and `rust_binary`: `rcm setup --pair` or `--knock` with `--force config` copies the two values of the old `worker.toml` into the new one when the file parses as TOML and both pass the start checks, so a Rust worker no longer turns into a Python worker by being paired again. An unreadable old file pairs as before with the template's lines. No change to the database (v27), `/api/status` (`schema_version` 1) or the worker protocol (2). ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))

### Changed
- **`scripts/ci/rcm-ci.sh` fetches `dev` itself before it asks for the plan.** The worker's mirror
  holds only the one ref of the job, so `origin/dev` was missing or old there and the run fell back
  to every step. The script now fetches `dev` from the public repository into
  `refs/remotes/origin/dev`, without a token and without a prompt (`GIT_TERMINAL_PROMPT=0`). It waits
  at most 60 seconds, counted by the script itself (no `timeout` command, which old macOS lacks),
  then stops the fetch and its children. A failed or late fetch never stops the job: the mirror's
  `dev` is used, and without one every step runs, as before. A run forced with
  `RCM_CI_PLAN`/`RCM_INPUT_PLAN` does not fetch. The build machine runs an installed copy, so this
  takes effect when the owner installs it
  ([CONTRIBUTING](CONTRIBUTING.md#what-rcmci-runs)).
  ([#368](https://github.com/monocsp/remote_ci_monitor/pull/368))
- **A restarted worker and `rcm run` wait while the coordinator is being replaced.** The
  coordinator answers `503 {"code": "handing_over"}` to a starting worker (Python and Rust) and
  `409 handing_over` to a new job. The worker used to exit 2 on that 503, which a worker started
  outside a service never recovered from; it now asks again every 5 seconds and says
  `the coordinator is being handed over — waiting` once, then once a minute. `rcm run` used to
  refuse the job; it now asks again every 5 seconds (Ctrl-C exits 130). 401, 403 and every other
  5xx still end a starting worker with exit 2. A fixed-address worker that finds nobody proving
  itself no longer overwrites its status file with `discovery_none`, so `rcm worker --check`
  keeps the reason the server could not be reached.
  ([#374](https://github.com/monocsp/remote_ci_monitor/pull/374))

### Fixed
- **A paired Python worker no longer stops sending heartbeats or ends while it runs a handover ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375)).** A worker that was finishing for a handover closed its token like a worker that was leaving, so the old main stopped hearing it, and it ended as soon as its lanes were idle, cutting the runner off. It now keeps its token and stays up until the runner ends. The Rust worker also passes every HTTP answer of the old main to the helper (a 503 counts as reachable), gives the claims back when its helper ends without an end, and asks again a minute later when the cleanup of the old server did not finish.
  A verified refusal or `rcm leave` during a handover still closes its token, a stop signal ends the copy within one chunk and leaves the run file, and the retry of the old server's cleanup waits 1, 2, 4 … minutes up to an hour.
- **A stopping worker no longer burns a CPU while its lanes finish their jobs.** After the stop
  was requested, the supervising loop waited on the already-set stop event, which returns at once,
  so it spun until the last lane ended. It now rests 0.2 seconds per turn. The Rust worker leaves
  that loop at the stop and was not affected.
  ([#372](https://github.com/monocsp/remote_ci_monitor/pull/372))
- **`POST /pair` no longer opens a window for an admin token revoked while the request body was
  in flight.** The server read the token first and the body after it, so a token revoked (or
  replaced under the same name) in between still opened a window. The check now runs where the
  window is made, against the token the request was authenticated with (and, for a browser token,
  its parent), and answers 401.
  ([#372](https://github.com/monocsp/remote_ci_monitor/pull/372))
- **Overlapping config reloads no longer apply a stale config.** The lock was taken after the
  config file was read, and the SIGHUP handler ran the reload on the main thread, so a second
  signal could finish inside the first and the first then installed the older file. The lock is
  now taken before the read, and the handler hands the reload to a short thread. That thread
  closes its database connection when it ends, and a thread that cannot start is logged instead
  of stopping the server.
  ([#372](https://github.com/monocsp/remote_ci_monitor/pull/372))
- **Right after a config change the coordinator no longer hands out a tool version measured under
  the old config as the reference.** The `@local` report of an older generation, or one read while
  the new config is being put in place, is now ignored, so workers see "cannot compare" until the
  coordinator has measured again.
  ([#372](https://github.com/monocsp/remote_ci_monitor/pull/372))
- **`rcm token list` no longer shows a browser token whose parent was revoked as alive.** Such a
  token already answers 401, but its own row has no revoked date. The `revoked` column now says
  `parent-gone` for it, the same rule the device list already used.
  ([#372](https://github.com/monocsp/remote_ci_monitor/pull/372))
- **The guides no longer promise what does not exist.** The usage guide (and its Korean mirror)
  said the installer prints the `#/token/…` login link, but nothing prints one yet. The usage
  guides and the operating guide no longer count the writes that take no token as two: the
  login-ticket exchange and the nearby-machine knock are more, and the security notes now name
  the two knock routes and what limits them.
  ([#372](https://github.com/monocsp/remote_ci_monitor/pull/372))
- **A late 401 can no longer erase a token that another tab just stored.** The Nearby tab, deleting
  a shelf item, cancelling a job, rechecking a machine and the Store actions now compare the token they sent with the
  current one before they treat a 401 as a rejection, the way the status poll already did. And when
  another tab changes the token, the header drops the old name at once instead of keeping it until
  the new token is checked.
  ([#372](https://github.com/monocsp/remote_ci_monitor/pull/372))
- **The one-line installer's `--remove` is stricter.** It refuses a coordinator when it cannot
  tell whether jobs are running (a missing, unreadable or empty database) and counts `cancelling`
  jobs as running. It refuses a file in the service place that is not an rcm service (unless
  the installer lists it), and a failed `systemctl enable` is an error instead of a success. The
  release guard also refuses `python -mremote_ci_monitor.install`, a `-c` text that imports the
  installer, `. rcm-install.sh`, `source rcm-install.sh` and the script piped into a shell, also
  through `curl -o -` or other commands in between. The installer finds `sudo` in
  `/usr/sbin:/usr/bin:/sbin:/bin`, not in your `PATH` (and says `not done (sudo not found)` when
  there is none), and SIGTERM or SIGHUP at the password prompt stops the install (only Ctrl-C is
  a refusal). The guard also treats `/dev/stdout`, `/dev/fd/1` and `/proc/self/fd/1` as standard
  output for `curl` and `wget`. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))
- **A running worker that turns into the leave notifier now cleans up with its own session.**
  The cleanup did not know the notifier's own session lock, read it as another running worker and
  left `worker.toml` behind after the notice was delivered. ([#375](https://github.com/monocsp/remote_ci_monitor/pull/375))

## [0.16.0] - 2026-12-04

The Nearby tab lists the connected machines and can remove one, and the queue page shows a pool that
has workers but no jobs (M5z). A Windows 11 computer can become a worker through WSL2 in one run.
`rcm check` now fails for a pool where jobs wait and no worker is registered. The database does not
change.

### Added
- **This repository's checks can run on a Linux worker as an extra rcm job.**
  `scripts/ci/linux_checks.sh` runs them, and `examples/preset/linux-checks.toml` is the preset for
  a pool of its own. Add the preset to the coordinator first: no job arrives before that. The job
  posts no commit status, so its failure does not block a merge, and it exits 75 instead of 1 when
  the machine could not run the checks. See
  [the Linux check job](CONTRIBUTING.md#the-linux-check-job).
  ([#344](https://github.com/monocsp/remote_ci_monitor/pull/344))
- **A Windows computer can be a worker through WSL2 and come back when you sign in after a
  restart.** The worker inside WSL is the ordinary Linux one. The new script
  `examples/windows/rcm-wsl-worker.ps1` registers, shows and removes a Task Scheduler task that
  starts the distribution at sign-in and holds it open, because systemd services alone do not keep
  WSL running. It asks for no administrator rights, has no time limit, goes on while on battery, and
  starts the holder again when it dies. It exits 1 with one line when the distribution does not
  exist or systemd is not running in it. Sleep, sign-out and `wsl --shutdown` still stop a job. The
  steps, and what is not verified yet, are in [Windows (WSL)](docs/usage.md#windows-wsl). Native
  Windows is still not supported.
  ([#345](https://github.com/monocsp/remote_ci_monitor/pull/345))
- **One run turns a Windows 11 computer into a worker.** `examples/windows/install-rcm-worker.ps1`
  (or a double-click on `install-rcm-worker.cmd`) installs WSL2 and Ubuntu 24.04 when they are
  missing, finds the coordinator, installs rcm in its version, shows a pairing code for the Nearby
  page, starts the worker and reads everything back. It can be run again at any point and never
  resets an existing distribution. The worker joins only the pool you asked for (`-Pool`, `linux` by
  default), even when another one was left in the page's window. A worker that is already paired with
  another coordinator is left as it is. Answers are remembered for later runs and printed. It turns
  off `systemd-timesyncd` in the distribution, which made the clock step back next to Windows' own
  setting. A second task,
  `rcm-wsl-worker.ps1 register -AtStartup`, is meant to start the worker before anybody signs in,
  without a stored password; that has not been tested over a restart yet, and on a computer where
  Ubuntu is new the task is registered before it can be checked. `-Uninstall` takes the worker
  out again. See [Windows (WSL)](docs/usage.md#a-windows-computer-as-a-worker-in-one-run).
  ([#350](https://github.com/monocsp/remote_ci_monitor/pull/350))
- **The Nearby tab lists the connected machines and can remove one.** An admin sees every worker
  and client with its role, pool, state, jobs, when it was connected and when it was last heard,
  and a machine without a registered service too. **Remove** shows the jobs that would be
  cancelled and asks first; the machine leaves the list once they have closed. When the answer is
  lost the page reads the list again instead of guessing. See
  [The Nearby tab](docs/usage.md#the-nearby-tab).
  ([#357](https://github.com/monocsp/remote_ci_monitor/pull/357))
- **The queue page shows a pool that has workers but no jobs.** A newly connected machine's pool used
  to stay out of the queue until its first job. It now has one line under the queue, such as
  `linux · build-01 idle · no jobs`. A worker that is down shows when it was last heard, and a paused
  server says so. When the configuration sends no preset to the pool's remote workers, the line says
  that too. A server with one pool looks the same as before, and so does a pool without a registered
  worker. "Jobs wait in other pools" is said only when another pool really has a job, not when its
  queue could not be read. `/api/status` has a new key, `pools[].presets_count`: how many presets the
  configuration lets a remote worker of that pool take, or `null` when the server could not count
  them. `local_only` presets are not counted, and whether a machine has the tools a preset `requires`
  is not looked at. `schema_version` stays 1.
  ([#356](https://github.com/monocsp/remote_ci_monitor/pull/356))
- **An admin can list the connected devices and remove one (M5z).** `GET /api/devices` lists workers
  and clients with their state, jobs and holds. `POST /api/devices/remove` takes a device away: it
  gets no new job, its running jobs are cancelled first, and its token is revoked only when they have
  closed. A worker that is not heard is waited for until the disconnect grace ends, also across a
  server restart. A client's token is revoked at once and its jobs keep running. The request carries
  `connected_at` and the job numbers from the list. When the device was paired again or got another
  job since, the server answers 409 and changes nothing. If it is paired again after the removal has
  begun, the answer is 409 too: the new connection stays, but jobs of the earlier one may already be
  cancelled. Both routes need an admin token. No database change. An older server does not know a started removal, so after a downgrade the worker gets jobs
  again until the new version is back. See
  [Connected devices](docs/operating.md#connected-devices-list-them-and-remove-one).
  ([#357](https://github.com/monocsp/remote_ci_monitor/pull/357))

### Changed
- **The README is written for someone who has never used rcm.** It goes in the order a newcomer
  needs: what it is, how it works, install, a five-minute try on one computer, the team setup, the
  daily commands, a first preset, the web page, exit codes, troubleshooting and security. It is about
  half the size it was. Every command with all its options and the exact exit code rules moved to the
  new [command reference](docs/commands.md), in English and Korean. ([#342](https://github.com/monocsp/remote_ci_monitor/pull/342))
- The Korean README has Korean headings, so links to its old English anchors no longer work. ([#342](https://github.com/monocsp/remote_ci_monitor/pull/342))
- **`rcm check` fails in more cases on its `pools` row, with exit 1.** A pool where jobs wait and no
  worker is registered is now in `pools_without_workers` of `/api/health`, and the row writes it as
  `linux (no workers)`. Those jobs could not start before either, but the row said ok. The row also
  fails when the server could not read its workers or jobs (`pools_without_workers: null`, formerly
  an empty list) and when the health request for the row fails; it no longer guesses from
  `/api/status`. An older client reads `null` as an empty list and still says ok.
  ([#357](https://github.com/monocsp/remote_ci_monitor/pull/357))

### Fixed
- The web page's host summary counts the age of its sample every second. It was redrawn only when a new
  status arrived, so it kept saying "1s ago" and looked stuck while the numbers were fresh.
  ([#351](https://github.com/monocsp/remote_ci_monitor/pull/351))
- The install instructions no longer name a PyPI package. rcm is not published there, so
  `pipx install remote-ci-monitor` and `uvx --from remote-ci-monitor` could not work. The apt line no
  longer covers Debian 12, whose Python 3.11.2 is too old for rcm. ([#342](https://github.com/monocsp/remote_ci_monitor/pull/342))
- The documentation says that `rcm pair` needs `--server` on a build machine without a
  `client.toml`, that the web page starts in Korean, and that a token lets its holder run code on the
  build machine. ([#342](https://github.com/monocsp/remote_ci_monitor/pull/342))
- A worker whose token was just revoked gets no job from a request it had already sent. Before, a
  claim that was waiting when you ran `rcm token revoke` could still be given a job, which the worker
  could not report on, so it was closed as `lost` after the disconnect grace.
  ([#357](https://github.com/monocsp/remote_ci_monitor/pull/357))
- When the server cannot read its worker table or whether it is paused, the server log says so and
  `/api/status` has the cause in `server.last_error`. Before, the remote workers with their pools, or
  the pause, were missing from the answer and nothing said why. The other values of the answer are as
  before. The same cause is written once until the read works again.
  ([#357](https://github.com/monocsp/remote_ci_monitor/pull/357))

## [0.15.1] - 2026-12-02

A patch release that fixes two worker races which made two tests fail now and then on a loaded build machine (M5x). A worker restarted after `kill -9` now closes a job whose process group has just ended at once instead of a minute later, and a worker with many lanes spreads their first claims so they no longer go over the server's limit of concurrent requests. Both the Python and the Rust worker. No database (still v27), wire or configuration change; restart the server and the workers.

### Fixed
- **A worker with many lanes no longer sends all its first claims at the same instant.** Lane 1
  claims at once as before; lanes 2 and up each wait a random 0 to 1 second before their first
  claim. With 48 lanes the first claims used to arrive within about 10 ms, went over the server's
  limit of 32 concurrent requests, and `/api/status` answered 503 at that moment. Both the Python
  and the Rust worker do this; the jitter after an empty answer is unchanged. ([#338](https://github.com/monocsp/remote_ci_monitor/pull/338))
- **A worker restarted after `kill -9` closes a job whose process group has just ended at once,
  instead of leaving it `running` for about a minute (M5x).** When the group ended while the new
  worker was checking it (the leader exited between two checks, or only an unreaped zombie leader
  or member was left), the check read it as "unknown" and the job waited for the recheck. Both the
  Python and the Rust worker now wait up to 2 seconds for such a group to disappear, then close the
  job as [the restart rule](docs/configuration.md#a-lost-connection-disconnect_grace_seconds)
  says. A group with a live member is still held and never signalled. All the checks of one start
  share those 2 seconds, so this new wait adds at most 2 seconds to a start; stopping a group that
  is still running (SIGTERM, then the worker's `grace_seconds`) takes its own time before
  registering, as before. When the group cannot be signalled and does not disappear, the worker
  logs `orphan #<N>: cannot signal process group <pgid> — not touching it`. ([#337](https://github.com/monocsp/remote_ci_monitor/pull/337))

## [0.15.0] - 2026-12-02

A minor release. A new machine can wait with `rcm setup --knock` and be connected from the coordinator's new Nearby tab by typing the code it shows, with no token copied by hand. The server gains the `_rcm-knock._tcp` browse and four routes (two anonymous, rate-limited); `rcm check --config` now checks the server of the file it is given. No database change (still v27) and no configuration change; restart the server and the workers.

### Added
- **A new machine can wait for the coordinator to connect it, with no token copied by hand
  (M5w).** `rcm setup --role worker|client --knock` shows a one-time code and a short mark, and an
  admin types the code on the coordinator's web page next to that machine. Without `--server` it
  announces itself on the local network under its own mDNS service, `_rcm-knock._tcp`, which
  `rcm discover` and `server = "auto"` never read as a server, and asks the coordinators it finds.
  The server's own `_rcm._tcp` advertisement keeps the same bytes. With `--server` it asks that one
  coordinator only (the way to use it under WSL2). The code never crosses the network between the
  machine and the coordinator, and the machine saves `worker.toml` or `client.toml` only when the
  answer proves the coordinator knows the code. Without `--force config` it does not overwrite a
  config file that appears while it waits, and SIGTERM or SIGHUP stops it like Ctrl-C (exit 130).
  It gives up after 60 minutes. See
  [Letting the coordinator connect this machine](docs/configuration.md#letting-the-coordinator-connect-this-machine---knock). ([#328](https://github.com/monocsp/remote_ci_monitor/pull/328), [#331](https://github.com/monocsp/remote_ci_monitor/pull/331))
- **The web page has a Nearby tab for admins.** `#/nearby` searches this network for machines
  waiting to be connected and lists each one's name, tag, address, OS, rcm version, wished role,
  when it was first and last seen, and a badge when those changed since its first request.
  **Connect** opens a dialog for the role, pool, token name and the code shown on the machine's
  screen; the code leaves the input box the moment it is sent and is kept nowhere. A failed search
  says so instead of showing 0 machines, an empty list explains the WSL2 `--server` path, and a
  section lists the computers that looked this server up. Without an admin token the tab only
  says why. See [The Nearby tab](docs/usage.md#the-nearby-tab). ([#329](https://github.com/monocsp/remote_ci_monitor/pull/329))
- **The coordinator side of the Nearby tab.** An admin can list the machines that knock
  (`GET /pair/nearby`, `POST /pair/nearby/search`) and open a knock window with the code shown on
  the machine (`POST /pair` with `knock_id` and `code`). The machine collects its token through two
  new anonymous routes, `POST /pair/knock` and `POST /pair/knock/claim`, which share a rate limit
  of 40 requests per address and 400 in total per 10 seconds (`429 knock_rate_limited`). The list,
  the search and the addresses that looked for this server stay in memory and are visible to
  admins only; the server never connects to a machine. See
  [Nearby machines](docs/operating.md#nearby-machines-the-nearby-tab-and-knock-windows). ([#330](https://github.com/monocsp/remote_ci_monitor/pull/330))
- **The README and the usage guide show the `--knock` path**, including `--knock --server` under
  WSL2, and an end-to-end test runs the real machine-side command against a real coordinator. ([#332](https://github.com/monocsp/remote_ci_monitor/pull/332))

### Fixed
- **`rcm check --config server.toml` checks the server of that file.** With no client config and
  no `RCM_SERVER`, it looked for a server on the network and checked the one it found, so a test
  install bound to `127.0.0.1` was checked against the running install on the same network. With no
  address given it now checks the file's `bind` and `port` (`0.0.0.0` and `::` become the loopback
  address) and does not look on the network; an address given with `--server`, `RCM_SERVER` or
  `client.toml` still wins, and a `warn  server config` row says when its port is not the file's.
  The token goes to the file's server even from a client that is not paired (the paired-client
  rule for `server = "auto"` is about servers found on the network); a paired client checks that
  server's identity first. `--server auto` and `RCM_SERVER=auto` still look on the network, a
  `bind` of `[::]` is checked on `[::1]`, a file without `port` on 8787, and `rcm check` does not
  follow the server's version when it checks the file's server. ([#325](https://github.com/monocsp/remote_ci_monitor/pull/325))

## [0.14.2] - 2026-12-01

A patch release. `rcm doctor` read the service's Python from pip's console-script trampoline and cut the quoted path at its first space, so on a new Mac — where pipx 1.19 installs under `~/Library/Application Support/pipx` — every role ended with exit 3 and a `cannot run ~/Library/Application …` row. No database, wire or configuration change; restart only.

### Fixed
- **`rcm doctor` reads the service's Python from an install path with spaces.** On a new Mac,
  pipx puts rcm under `~/Library/Application Support/pipx/venvs/`, and pip writes the `rcm`
  script as a `/bin/sh` trampoline with that Python's path in double quotes. `rcm doctor` cut the
  path at its first space, so every role ended with `cannot run ~/Library/Application to read its
  version` and exit 3; it now reads the quoted path whole and measures that Python. ([#323](https://github.com/monocsp/remote_ci_monitor/pull/323))

## [0.14.1] - 2026-12-01

A patch release. The release workflow's `rcmw` smoke test now accepts a host whose GPU utilization cannot be read (`null`), so the GitHub release of 0.14.0 — which stopped at that test on the hosted macOS runner — is published as 0.14.1 with the wheel, `rcmw-aarch64-apple-darwin` and `SHA256SUMS`. No database, wire or configuration change; restart only.

### Fixed
- **A release publishes its `rcmw` assets again when the build runner cannot read GPU use.** The
  release smoke test compared the Rust worker's heartbeat with the committed wire golden, which
  holds a GPU utilization number; a virtual Mac runner reports none (`util_pct` is `null`, as the
  Python worker sends there too), so v0.14.0's `rcmw-smoke` job failed and the GitHub release and
  wheel were not published. The golden now takes `null` for the GPU utilization and used memory;
  any other type there is still a difference. ([#321](https://github.com/monocsp/remote_ci_monitor/pull/321))

## [0.14.0] - 2026-12-01

The remote worker can now run as a Rust binary, `rcmw` (experimental and opt-in, macOS on Apple
silicon only). With `implementation = "rust"` in `worker.toml` a worker hands its checked
configuration to `rcmw`, which runs snapshot and `git_ref` jobs, uploads artifacts, reports what
its machine can do and drains on a server upgrade as the Python worker does; the default stays
`implementation = "python"`. The server hands out the `rcmw` of its own version from
`[server] worker_binaries_dir`, `rcm worker --check`, `rcm doctor` and `rcm machines` say which
implementation runs, and `tools/guard_production.py` refuses `rcmw` with the production config or
data directory as it refuses `rcm worker`. The database stays at v27, the worker protocol at 2 and
the `/api/status` `schema_version` at 1, so upgrading is a restart with no migration. To hand out
`rcmw`, set `worker_binaries_dir` and put the release's `rcmw` and `SHA256SUMS` there; to have the
`rcm-ci-connect` watcher check a paired server, copy its new template to the build machine.

### Changed
- **`tools/guard_production.py` sees the production port and abbreviated options.** On a machine
  with a production install it now refuses `rcm serve` on port 8787 over a test config
  (`--port 8787`, `--port=8787`, `RCM_SERVER_PORT=8787`) and a port the shell builds
  (`--port $P`). With neither `--port` nor `RCM_SERVER_PORT` it reads the `port` of the config
  rcm would pick, so a test config that names no `port` (rcm's default is 8787), says
  `port = 8787` or is there but cannot be read is refused too. It reads an option the way rcm's
  parser does, so `--conf`, `--data-d` and `--por` are judged like `--config`, `--data-dir` and
  `--port`; an abbreviation that fits two options counts as the guarded one, and an option name
  the shell builds (`--port$E`) is refused. A repeated option is read by its last value, as rcm
  uses it, so `rcm token --config <test> --config <production> …` is refused, and an empty
  `--config=` counts as no `--config`; when the values differ and the hook cannot tell which one
  rcm takes, it refuses. Words after a `--` that follows the subcommand are arguments, as rcm
  reads them: `rcm token --config <production> revoke -- --config=<test>` is refused, and `-h`
  after `--` is not help. A word that starts with shell syntax and may expand into an option
  (`$E--port 8787`, `{--port,8787}`, `add $NAME`) is refused, while an option's value
  (`--config $D/server.toml`) is not; a `--config` or `RCM_CONFIG` path written as plain letters
  that is not a file is refused, since an earlier part of the command could copy the production
  config there; and a `./rcm.toml` or XDG config that is a folder is skipped, as rcm skips it.
  Other ports and other options pass as before
  ([#306](https://github.com/monocsp/remote_ci_monitor/pull/306)).
- **`tools/guard_production.py` lets a command that only reads and prints text past the
  `rcm setup` net.** When every command in the line is `echo`, `cat`, `grep`, `head`, `tail`,
  `wc`, `ls`, `cut`, `tr`, `cd`, `true`, `false` or `:`, the hook reads where each word stands,
  and `rcm setup` in an argument, quoted text or a here-document body no longer gets the line
  refused: `echo "… rcm setup …" > note.txt`, `grep -rn "rcm setup" docs | head` and
  `cat <<'EOF' > note.txt` pass. A command substitution, `${`, `$'`, `$"`, `$~`, an
  assignment, a backslash, a comment, any other command or one called by its path, a
  redirection into a dot path (`~/.zshenv`, `.git/hooks/…`) or a service manager folder in any
  letter case, or a relative write in a line with `cd` keeps the line under the net, so
  `echo "rcm setup" | sh`, `python3 - <<'EOF' … EOF` and `git commit -m "… rcm setup …"` are
  refused as before ([#309](https://github.com/monocsp/remote_ci_monitor/pull/309)).
- **`docs/operating.md` says which Local Network entry a Rust worker needs.** After a launchd
  worker is switched to Rust, macOS judges the Local Network permission for `rcmw`, not for the
  Python the service file names: on a test service on macOS 27, `rcmw`, which had not been allowed,
  got `No route to host (os error 65)` to another machine on the LAN, and the kernel named the test
  service's process `rcmw` when it dropped that connection. A worker whose server runs on the
  same Mac is not affected. The section shows the worker's log line and says to allow `rcmw` and
  restart the worker; the run did not allow it, so the prompt and the registration after allowing
  it have not been checked yet. ([#318](https://github.com/monocsp/remote_ci_monitor/pull/318))
- **`rcm machines` no longer shows another pool's presets as `no report`.** Since 0.13.0 a worker
  reads only its own pool's presets, so it never reports the others, and every one of them showed
  as `unknown · report_missing`. They now show as `ineligible · other_pool` (`other pool` in the
  text table) in `rcm machines` and `GET /api/machines`, and the presets column no longer counts
  them as `no report`. `other_pool` is a new code; the meaning of the existing codes is unchanged,
  and placement is unchanged.
  ([#308](https://github.com/monocsp/remote_ci_monitor/pull/308))

### Added
- **The Rust worker's runner and session files, as a library.** `rcmw` now holds the pieces the
  Rust worker will run jobs with: the job runner (a fresh environment built like the Python
  runner's, a new session and process group, an empty signal mask, no inherited descriptors,
  timeouts, cancels and the `rcmw supervise` wrap for irreversible jobs), tool lookup with the
  Command Line Tools rule, process identity, the session folder lock, owner and orphan checks,
  and the report queue and log pieces. They read and write the same session files as the
  Python worker, byte for byte, so either worker can pick up the other's folder. Nothing runs
  them yet (`rcmw run` comes next); the Python worker is unchanged and no crate was added.
  ([#302](https://github.com/monocsp/remote_ci_monitor/pull/302))
- **`implementation` and `rust_binary` in `worker.toml` (experimental).** `implementation = "rust"`
  (or `RCM_WORKER_IMPLEMENTATION=rust`) hands a checked worker configuration to the `rcmw` binary
  at `rust_binary` (or `RCM_WORKER_RUST_BINARY`) in the same process. The configuration, token
  included, goes over an unnamed file, not the command line; a token given in `RCM_WORKER_TOKEN`
  stays in the worker's environment, as with the Python worker. A missing, non-executable,
  wrong-platform or wrong-version binary stops the worker with exit 2 — there is no silent
  fallback to the Python worker — and `rcm worker --check` shows the same check as a
  `rust binary` row. Before it looks for a server, `rcm worker` refuses what the Rust worker
  cannot run yet: `server = "auto"` or empty, `pair_secret` and an `https://` server. The
  default stays `implementation = "python"`. The Rust
  worker runs snapshot jobs end to end (the next entry adds the rest). See
  [the Rust worker](docs/configuration.md#second-build-machine-remote-worker).
  ([#311](https://github.com/monocsp/remote_ci_monitor/pull/311))
- **The Rust worker runs `git_ref` jobs, uploads artifacts, reports what its machine can do and
  drains on a server version change.** With `implementation = "rust"` a `git_ref` job is fetched
  into the worker's own mirror (`data_dir/mirrors/<repo>`, the same folder the Python worker uses)
  from the URL and `token_file` of the worker's own `[[repos]]`, and runs on the commit fixed at
  submit time; the failures close with the Python worker's codes (`repo_missing`,
  `commit_missing`, `git_failed`), and git's own messages stay in the protected job log. The
  worker now sends its host facts when it registers, a capability report (probes, missing
  tools, environment names the service does not have) before its lanes start and again when the
  server's configuration changes, and a host
  sample with its heartbeats, so it takes any-capable jobs and shows its load like a Python
  worker. When the server moves to another version, it stops claiming, finishes and reports the
  jobs it has, and restarts through the installed `rcm` in the same process, as the Python worker
  does. Artifacts are collected into the same bundle the Python worker builds and uploaded before
  the job's result is sent, so `rcm wait --fetch-artifacts` and `rcm artifacts --fetch` get them
  as from a Python worker; an upload that fails is retried, and a bundle that is gone from the
  worker's disk is reported as `failed` (`upload_failed`), never as `ready`.
  ([#314](https://github.com/monocsp/remote_ci_monitor/pull/314))
- **The server hands out the Rust worker binary, and Rust workers follow it.** A new
  `[server] worker_binaries_dir` holds `<version>/aarch64-apple-darwin/rcmw` and
  `<version>/SHA256SUMS`, the release assets as they are published; the server serves its own
  version's `rcmw` at `GET /worker/binary/<target>` to worker tokens, and answers
  `404 no_worker_binary` when it has none (or cannot read it). A Rust worker without
  `rust_binary` fetches it into `$XDG_CACHE_HOME/rcm/workers/<sha256 prefix>/rcmw` (a `0700`
  folder of its own, which keeps the three binaries used last), checks the size and the sha256,
  never follows a redirect, and runs it; after a server upgrade it drains,
  follows the server's new client and fetches the new `rcmw` in the same process. When the
  server has no `rcmw` for its version, the worker says `no rcmw <version> for <target> on the
  server — running the Python worker` and runs the Python worker; every other problem with the
  binary stops it with exit 2 and one line. On the server machine, `rcm check --config` shows a
  `local rcmw` row when the key is set: a warning when this version's `rcmw` is missing (the exit
  code does not change), ok when it is there. When the file is there but the server cannot open
  it, the row names the file and the reason, and the server log says so once. Only macOS on Apple
  silicon gets an `rcmw`; other machines keep the Python worker. Tagged releases now build
  `rcmw`, run a smoke test on that exact file, and attach it with `SHA256SUMS`; a failed smoke
  test stops the whole release. See
  [the worker binary](docs/configuration.md#the-worker-binary-the-server-hands-out-worker_binaries_dir).
  ([#316](https://github.com/monocsp/remote_ci_monitor/pull/316))
- **`rcm worker --check`, `rcm doctor` and `rcm machines` say which worker implementation runs.**
  `rcm worker --check` and `rcm doctor --role worker` have a `worker impl` row: `python`, or
  `rust` with the `rcmw` binary's path, version, target and sha256, and
  `(RCM_WORKER_IMPLEMENTATION)` when that variable chose it. When the binary cannot run, the row
  says how to fix it (a missing file, `chmod +x`, another platform or version), and a binary with
  the macOS quarantine
  attribute gets `xattr -d com.apple.quarantine <path>`. The server now reads the `worker_impl`
  key a Rust worker sends when it registers: `rcm machines --machine <name>` prints
  `impl     rust` (`—` for a Python worker, which sends no key), and `GET /api/machines` carries
  `"worker_impl": "rust"` to a request with a token. The value is kept in memory and replaced at
  every registration; a registration the pairing check refuses does not change it. Other keys and
  rows are unchanged. `tools/guard_production.py` now knows `rcmw`: `rcmw run` with the
  production config, data directory or a handoff that names it is refused like `rcm worker`, and
  `rcmw supervise` no longer hides the command it runs. With a production install, `rcmw run`
  passes only when the hook can read the handoff it is given and that handoff names a test data
  directory; a handoff it cannot read is refused whatever follows `--`. `cargo run --bin rcmw`
  (or `-p rcmw`) is judged the same way, and a redirection written in front of a command no longer
  hides it from the hook (this also holds for `rcm worker`). On such a machine the hook reads
  `rcmw` the way it reads `rcm setup`, from an allow list: a command with the word `rcmw`, a glob
  that matches it or `--handoff-fd` anywhere in its text (also behind `$'…'` escapes, a
  `$(…)` or `${…}` glued to letters, or a bracket glob such as `rc[!x]w`) passes only as one
  plain `rcmw` command on its own, with one line, no `cd`, wrapper, `NAME=value`, `$`, glob,
  backslash, quoted `~` or second command, and exactly one `<n><file>` for the handoff fd.
  Text-only commands such as `echo` and `grep`, the message of `git commit|tag|notes` and
  `gh pr|issue|release`, and one plain `cargo build|test|check|clippy|doc|fmt` with only listed
  options such as `-p`, `--bin` and `--release` (not `--config`) are outside that rule; anything
  else, such as
  `time cargo build -p rcmw` or a renamed copy of the binary, is refused with `cannot judge — …`.
  A crash of the hook while it judges a command that names `rcm`, `rcmw` or `cargo` is now a
  refusal rather than a warning. For every command the hook splits the text as the shell does and
  judges every line of a here-document, so a `\`-newline continuation, a backslash, `$'…'`, a
  single `&` (also right after a quoted redirection target, `echo >'f'& …`) and an apostrophe or a
  quote in a here-document no longer hide a command such as `rcm worker --config <production>`.
  `docs/operating.md` states what the hook does not see (a
  renamed binary called from a script, or a command that hides both names), and has a new section
  on switching a worker to Rust, going back, what it refuses, signing and Local Network.
  Without `rust_binary`, `rcm worker --check` shows the path and sha256 of the `rcmw` it fetched
  from the server, and `rcm doctor --role worker`, which does not download it, says
  `rust · the rcmw the server hands out (not checked here)` as a warning rather than a failure. A
  `rust_binary` this user cannot reach is refused with `cannot be read` instead of a traceback, a
  relative `rust_binary` is a config error (exit 2), as is one whose `~` names no home directory
  (it was a traceback), and a sha256 or quarantine attribute that
  cannot be read makes the `worker impl` row a warning rather than `ok`. Going back to the Python
  worker now waits for running jobs first and says how to make launchd and systemd read an edited
  service file.
  ([#315](https://github.com/monocsp/remote_ci_monitor/pull/315))

### Security
- **The `rcm-ci-connect` watcher checks a paired server before it sends the token.** When the
  watcher reads its rcm token from a `client.toml` that holds `pair_secret`, it now asks its
  `server` to prove it is the paired coordinator, as the rcm client does, before any request
  that carries the token (`GET /jobs/<n>`, the `rcm` it runs, `/api/whoami` in `--check`). A
  server that cannot prove it, or does not answer, gets no token: the watcher skips that round,
  posts nothing on GitHub and logs one line, and the next round asks again. The check holds for
  10 minutes or until the address behind a name URL changes, and `--check` shows it as
  `rcm server identity`. The rcm client the watcher runs asks the question in its own Python, so
  it must know pairing. A paired watcher does not follow a redirect on a request that carries the
  token: a checked server that sends it to another host gets one log line, and that host gets
  nothing. A malformed `pair_secret` stops the watcher with exit 2. A watcher with a
  token file or an unpaired `client.toml` is unchanged. Copy the new template to the build
  machine to get it ([#310](https://github.com/monocsp/remote_ci_monitor/pull/310)).
- **A snapshot with a link that reaches outside the workspace through a symlink is rejected.**
  On Python 3.11 the `tarfile` data filter let a hard link or symlink whose target passes
  through a symlink in the same archive point outside the destination. The worker now checks
  each link at the path it is created with and rejects such an archive with
  `snapshot rejected: link points outside the workspace`, the same as any other outside link,
  on every Python version. `rcm artifacts --fetch` applies the same check when it unpacks a bundle.
  A link whose own path is the destination folder is rejected as `member escapes the workspace`
  on Python 3.11 as on 3.14, and a hard link whose target is not in the archive is a
  `snapshot rejected: unreadable archive` instead of a crash that left the workspace behind.
  ([#313](https://github.com/monocsp/remote_ci_monitor/pull/313))

### Fixed
- **A worker that restarts right after a job ends no longer loses the job's result to a slow
  finish answer.** Before registering again, a restarted worker sends what the previous process
  left on disk and stops waiting after 300 seconds of server errors. It counted a job's finish as
  tried the moment it sent it, so when the server's answer took longer than that wait, the worker
  stopped the queue, registered, and the job closed as `restarted-without-job` instead of with its
  result. The finish now counts as tried only once its answer (or an error) comes back, so the
  worker waits for it, still no longer than the fixed 60-second wait for an owed finish. Requests
  and their order are unchanged.
  ([#312](https://github.com/monocsp/remote_ci_monitor/pull/312))

## [0.13.0] - 2026-11-29

### Breaking changes
- **Database v27 and the server's identity key.** The server migrates on its first start: tokens
  gain the pool, pairing id, host and address of a machine that joins by pairing (all empty for
  existing tokens). `rcm serve` also creates `<data_dir>/pair.key` (32 bytes, 0600) and refuses to
  start when that key is missing while paired tokens are still active, when the key is a
  symbolic link, the wrong size or readable by other users, or when the filesystem of `data_dir`
  cannot make hard links (the key is linked into place, never renamed over another). Back the key
  up with the database. An older rcm refuses the migrated database. See
  [the server's identity key](docs/configuration.md#the-servers-identity-key-pairkey).
  ([#293](https://github.com/monocsp/remote_ci_monitor/pull/293))

- **`server = "auto"` needs a paired machine, and a paired machine checks the server before it
  sends its token.** An unpaired worker with `server = "auto"` (or an empty `server`) now stops
  before it looks for a server (exit 2, for `rcm worker` and `rcm worker --check`), and so does an
  unpaired client that has a token; write the coordinator's URL in `server`, or pair the machine.
  A client without a token still finds the server but no longer runs the client of a server it
  found. A machine whose config holds `pair_secret` asks the server to prove its identity before
  every first token request, every 10 minutes and when the address behind a name URL changes
  (`rcm shelf get` with the config's own server URL included), sends nothing else to a server
  that cannot,
  follows no redirect, and keeps trying instead of stopping; a paired worker stops (exit 0) only
  on a refusal the coordinator proved, and retries any other refused registration in the process
  instead of exit 2. `rcm worker --check` gains the `server identity` and `worker state` rows,
  `rcm check` the `server identity` row of a paired client, and `rcm init worker` says to pair
  first. This replaces the question 0.11.0 added to `rcm worker --check` for a server found on
  the network ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268)): an unpaired `auto`
  worker stops before it looks, and a paired one asks nobody, since the server's proof stands in
  for the yes; neither waits for a terminal or exits 3 for it. `rcm doctor` no longer asks about
  a server found for an unpaired `auto` worker or a client with a token: it reports the config as
  a problem (exit 1). For a paired machine it checks the server the same way, and `--json` gains
  a `pairing` object and a `pairing` row (`hashlib.scrypt`). A paired client that has already
  sent something (`rcm wait`, `rcm top --watch`) stops with exit 3 when the server cannot prove
  itself, instead of reconnecting. `rcm worker`, `rcm worker --check` and
  `rcm doctor --role worker` send the worker's `pool` to `GET /worker/spec`, so a worker that has
  not registered yet is measured against its own pool's presets. See [a paired machine checks the server](docs/configuration.md#a-paired-machine-checks-the-server-before-it-sends-its-token).
  ([#296](https://github.com/monocsp/remote_ci_monitor/pull/296))

### Changed
- **A worker token reads only its own pool's presets.** `GET /worker/spec` now lists the presets
  of the token's pool, every `any-capable` preset and no `local_only` preset: the pool a paired
  token is bound to, otherwise the pool the worker registered with, otherwise `?pool=<name>` or
  `default`. Another pool's preset names and `env` values no longer reach that worker. A token
  made by pairing is bound to its window's pool: registering with another `pool` is
  `409 pool_mismatch`, and registering without the pairing proof is `403 pair_proof_required`
  (`403 pair_proof_invalid` with `reason` `bad_mac`, `expired` or `reused` when the proof is
  wrong). The server log names both addresses when a worker registers from a new one. See
  [a worker token's pool](docs/configuration.md#a-worker-tokens-pool-and-the-registration-proof).
  ([#295](https://github.com/monocsp/remote_ci_monitor/pull/295))

### Added
- **The server side of pairing.** An admin opens a short pairing window with `POST /pair`
  (one per kind, 10 minutes by default and at most 60, kept only in the server's memory); the
  one-time code is in that answer only. A new machine sends a proof made from the code, never the
  code itself, to `POST /pair/exchange` and gets its token and a server identity secret; five
  wrong proofs close the window, and every failure is the same `404 no_pairing_window`. A paired
  machine checks the server with `POST /pair/hello` before it sends its token. The answers that
  refuse a paired token (401, `403 pair_proof_required`, `pair_proof_invalid` `bad_mac`,
  `409 pool_mismatch`, `session_fenced`, `protocol_required`) carry `pair_reject_mac` when the
  request sent `X-RCM-Pair-Nonce`. `rcm pair` and `rcm setup --pair` (below) use these routes;
  backing up the key, resetting the identity, Docker and proxies are in
  [pairing and the server's identity](docs/operating.md#pairing-and-the-servers-identity).
  ([#293](https://github.com/monocsp/remote_ci_monitor/pull/293))
- Test harness (contributors): `python tools/worker_golden.py --record` records what the Python
  worker sends and writes on disk in eleven scenarios into `tests/golden/worker/`, and
  `tests/vectors/worker/` holds the worker's pure decisions as shared tables. The tests fail when
  the worker's requests, their counts and order, or its session files change without a new
  recording; re-record in the same PR and review the diff. Recording refuses to write this
  machine's home path, host or user name.
  ([#298](https://github.com/monocsp/remote_ci_monitor/pull/298))
- **The first piece of the Rust worker binary `rcmw`.** The repository now holds a Rust workspace
  in `rust/` (toolchain pinned in `rust/rust-toolchain.toml`, crates pinned in `rust/Cargo.lock`,
  only `libc` so far). `rcmw --version` prints the same version as `rcm`, and
  `rcmw supervise --parent <pid> --grace <seconds> -- <command>` keeps the job supervisor's
  contract: exit 125 and `[rcm] supervisor: not started: <reason>` when the command never
  started (also `not_group_leader` when it was started outside a process group of its own), the
  command's own exit code or signal otherwise, and the group ended when the worker dies. Nothing
  runs it yet; the Python worker and its supervisor are unchanged. The Python package still has
  no runtime dependencies. A release now bumps the version in three places (`__version__`,
  `rust/rcmw/Cargo.toml`, `rust/Cargo.lock`); a test fails when they differ. The test run's
  summary shows the Rust build times, the binary size and the cargo test count.
  ([#297](https://github.com/monocsp/remote_ci_monitor/pull/297))
- **`rcm pair --worker` and `rcm pair --client`.** On the coordinator, with an admin token, opens
  a pairing window (`--pool`, `--name`, `--replace`, `--ttl` 1–60 minutes) and prints the
  one-time code, the URLs the other machine can use, the expiry and the presets that reach the
  pool, then waits for the code to be used: exit 0 with who paired from where, 1 when the window
  closed unused or the server refused to open it, 2 for usage, missing admin rights or a server
  without pairing, 3 when the result is unknown (the server restarted, or stayed unreachable
  until 30 seconds after the expiry), 130 on Ctrl-C, SIGTERM or SIGHUP (a closed terminal),
  which cancels that window only. When its output closes (`rcm pair --worker | head -1`) it
  cancels that window too and exits 1, or exits 0 when the code was already used.
  `rcm pair --cancel --worker` closes the open window. It never opens the database, and it warns
  when the code and the admin token, or the token the other machine will get, cross the network
  in plain text.
  ([#299](https://github.com/monocsp/remote_ci_monitor/pull/299))
- **`rcm setup --role worker --pair` and `rcm setup --role client --pair`.** Pairs this machine
  with the window `rcm pair` opened: it reads the code at a prompt that does not echo it (or as
  one line on stdin, never as a flag), refuses a code of the wrong shape before sending anything
  (exit 2), sends a proof made from the code, and writes `worker.toml` or `client.toml` (mode 600,
  with the token, `pair_secret`, and for a worker the window's pool and the token's name) only
  after the answer proves the server knows the code. It then says hello to that URL once; when
  the address does not pass, the file stays and it exits 1. Every other refusal saves nothing and
  exits 1 with what to do, and an old coordinator without pairing is told apart from a wrong code.
  A config path that is a symbolic link is refused before the code is read (pass the link's
  target as `--config`), so the link never turns into a plain file that hides the old token.
  A Python without `hashlib.scrypt` stops before it asks for the code (exit 2). See
  [Second build machine](docs/configuration.md#second-build-machine-remote-worker).
  ([#299](https://github.com/monocsp/remote_ci_monitor/pull/299))
- **`rcm token list` shows `pool` and `paired from`** after its four columns: the pool a paired
  worker token is bound to and the host and address it paired from (`—` for other tokens).
  `rcm setup` for a coordinator now prints `rcm pair --worker` first, and the worker token command
  as the way without pairing.
  ([#299](https://github.com/monocsp/remote_ci_monitor/pull/299))

## [0.12.0] - 2026-11-27

### Breaking changes
- **Worker protocol 2: upgrade the server and every `rcm worker` together.** Each worker process
  now opens a session when it registers, numbers its claims and heartbeats, and the server checks
  that session on every `/worker/*` request. The server checks the version first, so an older
  worker follows the server's version and upgrades itself, or stops with exit 2 and its service
  starts it again; pin nothing across this release. A new worker that meets an older server of
  the same version string stops before it registers
  (`the server speaks worker protocol 1 — upgrade rcm on the server (this worker needs protocol 2)`,
  exit 3). During the upgrade a protocol 1 worker can still finish a job it claimed before; a
  finish without `group_gone` (the confirmation that the job's processes are gone) holds the
  group of an `irreversible` preset until `rcm release-hold`.
  ([#284](https://github.com/monocsp/remote_ci_monitor/pull/284))
- **Database v26.** The server migrates on its first start (worker sessions, the values a job's
  claim freezes, and the new group-hold table). An older rcm refuses the migrated database.
  ([#284](https://github.com/monocsp/remote_ci_monitor/pull/284))

### Changed
- **A remote job outlives a short loss of contact.** A worker the server has not heard for
  `worker_timeout_seconds` still shows `down`, but its running jobs keep running and become
  `lost` only after `[server] disconnect_grace_seconds` (default 600, at least
  `max(worker_timeout_seconds, 2 × worker_heartbeat_seconds + 50) + 35`). Time the server was
  stopped does not count. A second worker process with the same token replaces the first, which
  stops its jobs, reports them `lost` (`worker_replaced`) and exits 0; a claim of the first
  process that is still waiting then answers 409 `session_fenced` and takes no job.
  ([#284](https://github.com/monocsp/remote_ci_monitor/pull/284))
- **A remote job's log arrives whole, once, after any drop.** The worker writes each job's output
  and its finish to its data folder and sends them in order with a byte offset; the server writes
  each piece at the length it has committed, ignores what it already has and answers
  `409 log_gap` with the offset it expects. A worker restarted on the same folder sends what its
  last process left before it registers. Readers see only committed bytes. When the log or bundle
  of a finished job keeps getting server errors for 300 s the finish goes first, and after 24 hours
  without the server the finish goes without the rest of the log; a finish that still cannot go
  then is dropped with one log line
  ([report queue](docs/configuration.md#the-workers-log-and-its-report-queue)).
  ([#286](https://github.com/monocsp/remote_ci_monitor/pull/286))
- **A snapshot download cut off by a lost connection closes the job `lost`**
  (`snapshot_unreachable`, exit 3), not `failed`; a missing snapshot is still `failed`.
  ([#286](https://github.com/monocsp/remote_ci_monitor/pull/286))
- **An artifact bundle is `ready` only when the server has it.** A finish that says `ready`
  without the uploaded bundle (row, same hash, file) records `failed` (`upload_failed`, or
  `hash_mismatch`).
  ([#286](https://github.com/monocsp/remote_ci_monitor/pull/286))

### Added
- **`irreversible = true` for presets whose work must not run twice at once.** The worker stops
  such a job itself before the grace runs out (`worker_self_stopped`), the command runs under a
  supervisor that ends its process group when the worker is killed, and a close without a
  confirmation that the processes are gone holds the job's concurrency group (a preset without a
  group gets `irreversible:<name>`, global). A worker that cannot write the job's session folder
  before the start does not start the command (`launch_failed`). Waiting jobs of a held group show
  reason `needs_action` with `action.code = "irreversible_hold"`; `/api/status` and `/api/health`
  list open holds in `irreversible_holds` (when the server could not read them,
  `irreversible_holds` is `null`, not an empty list), and `GET /jobs/N` carries `hold`.
  ([#284](https://github.com/monocsp/remote_ci_monitor/pull/284))
- **A worker says when it replaced a running one.** The register answer carries
  `fenced_sessions`, the number of live processes of the same worker that this registration
  replaced, and the new process logs `replaced N other process(es) of worker NAME — a service
  worker with this token has stopped and will not start again by itself`: start that service again
  with `launchctl kickstart -k` or `systemctl --user restart`. A server that restarted less than
  `worker_timeout_seconds` ago answers `fenced_sessions: null` when it cannot tell, and the worker
  says so.
  ([#284](https://github.com/monocsp/remote_ci_monitor/pull/284))
- **An `irreversible` preset cannot also have `[presets.retry]`.** A retry runs the command
  again, so the server refuses to load that combination
  (`irreversible presets cannot have [retry]`). A job submitted with a retry before the mark is
  never retried once it is claimed as irreversible: its retry exit code ends it `failed`.
  ([#284](https://github.com/monocsp/remote_ci_monitor/pull/284))
- **`rcm release-hold N [--reason TEXT] [--json]`** releases a group hold after an admin checked
  the machine (exit 0 released, 1 no open hold, 2 refused, 3 unreachable or a server error).
  ([#284](https://github.com/monocsp/remote_ci_monitor/pull/284))
- **A job whose worker is out of reach says so in words.** While the disconnect grace runs, its
  reason is `worker_unreachable_grace` (listed right after `worker_down`, ETA `—`, and so is the
  ETA of a job waiting behind it in the same group): the web and `rcm top` say
  `lost contact with <worker> — the job goes on if the worker is back within the grace period`,
  and `rcm wait` and `rcm run` print one line while they wait when contact is lost and one when
  the worker is back, and keep waiting. A `lost` job's `rcm wait` adds its reason as one line
  (`#N lost: worker build-02 unreachable for 660s`), a late report from the worker as
  `#N late result: succeeded (exit 0) — not counted as this job's result`, and an incomplete log
  as one line in `rcm wait`, at the end of `rcm logs N` and in the web log view's header.
  ([#285](https://github.com/monocsp/remote_ci_monitor/pull/285))
- **Group holds are shown to people.** The web's «Needs a look» lists every open hold (even with
  no job waiting) and the held job's row carries a `group held` chip; `rcm wait` and `rcm run`
  (while they wait) and `rcm top` name the group and the job to release instead of the code;
  `rcm check` prints one `irreversible hold` warning per hold (the exit code does not change);
  `rcm doctor` on a worker or coordinator-worker prints a `needs action` line for each hold of a
  job that ran there, or one line saying the holds are unknown, and adds `irreversible_holds` to
  `--json` (`doctor_version` stays 1). A hold list with an entry rcm cannot read is shown as
  unknown everywhere, never as a shorter list.
  ([#285](https://github.com/monocsp/remote_ci_monitor/pull/285))
- **Holds and lost contact reach every estimate.** `rcm eta` for a preset of a held group, or for a
  job waiting on one, gives no wait, finish or `N ahead` and says why; with an empty queue
  `rcm top` no longer promises an immediate start while a group is held; the held job's own
  `rcm wait` names the group and `rcm release-hold N`. A job that was being cancelled when its
  worker went out of reach is cancelled when the worker is back, and the screens now say so. While
  contact is lost a job is never `overdue` or `stuck`, and the web row stops counting its time.
  ([#285](https://github.com/monocsp/remote_ci_monitor/pull/285))
- **Fewer false promises around holds and lost contact.** With a group held, the web's empty queue
  says `Queue is empty — a held group does not start until it is released.` (or
  `… group holds unknown.`) instead of «starts immediately». While contact is lost, the web
  progress bar shows no time scale and never `past the estimate` or `quiet`. `rcm eta <preset>`
  now reads the preset's `concurrency_scope` as a submitted job does: for a `host` scope group it
  only waits for that group's jobs on the same machine, so it can show an earlier start than
  before. When a cancel is asked for after `rcm wait` said the job goes on, it prints
  `#N cancel requested — the job is cancelled when the worker is back, or ends as lost after the
  grace period`. ([#285](https://github.com/monocsp/remote_ci_monitor/pull/285))
- **Hold notifications.** Every notification carries `RCM_EVENT`, `RCM_HOLD`, `RCM_HOLD_GROUP` and
  `RCM_HOLD_NOTE` (and `event` · `hold` in a webhook body); a `[[notify]]` rule with
  `on = ["irreversible_hold"]` is called once for each new hold. The default `on` is unchanged.
  ([#284](https://github.com/monocsp/remote_ci_monitor/pull/284))
- **`log_complete` and `late_result`.** A finished job's document, `rcm wait --json` and the recent
  rows of `/api/status` say whether the server received every byte of the job's log (`true`,
  `false`, or `null` when it cannot tell). A finish that arrives after the server closed the job as
  `lost` leaves the job as it is and shows up once as `late_result`; a worker finish's
  `finished_at` is kept between the job's start and the moment the server received it.
  ([#286](https://github.com/monocsp/remote_ci_monitor/pull/286))
- **A live acceptance run for the result loop.** `scripts/acceptance/m5tb_live.sh` starts its own
  test server, real `rcm worker` processes and a TCP relay on one machine, waits through real
  disconnect graces, fencing, supervisor kills and group holds, and prints one `PASS`, `FAIL`,
  `UNKNOWN` or `SKIP` line per check (`--list`, `--only`, `--self-test`). It refuses production
  ports and folders before it creates anything and does not use launchd. A check it could not
  read is `UNKNOWN`, never `PASS`, and a step that ends without a verdict gets an `UNKNOWN` line.
  It exits 1 on a `FAIL`, 2 when it refuses to start, 3 on an `UNKNOWN`, and 0 only when every
  check passed or was skipped on purpose. The 2026-11-27 run and its numbers are in
  [the acceptance report](docs/acceptance/reports/2026-11-27-m5tb-acceptance.md).
  ([#289](https://github.com/monocsp/remote_ci_monitor/pull/289))

### Fixed
- **`/api/status` no longer answers 500 when its queue section fails.** That section is `null`
  and the rest of the document is served, as for the other sections.
  ([#284](https://github.com/monocsp/remote_ci_monitor/pull/284))
- **The web's unreachable-worker banner no longer says the running jobs are lost.** It says they
  go on if the worker is back within the disconnect grace and end `lost` otherwise
  (`Worker mac2-worker unreachable — its jobs go on if back within the grace period, else end as
  lost`), in both languages.
  ([#285](https://github.com/monocsp/remote_ci_monitor/pull/285))
- **Korean screens pick the right particle after a name like `mac2-worker`.** A Latin word of
  three letters or more that ends in a vowel and `r` now takes the form without a final consonant
  (`워커 mac2-worker와`, not `mac2-worker과`); short acronyms such as `HDR` are still read letter by
  letter. ([#285](https://github.com/monocsp/remote_ci_monitor/pull/285))

## [0.11.1] - 2026-11-26

### Added
- **Windows (WSL) in the usage guide.** Section 3 has a new «Windows (WSL)» part for a session on
  a Windows computer: Ubuntu 24.04 in WSL2 (22.04's Python 3.10 is too old), pipx from apt, a
  client set up with the build machine's IP address, why discovery finds nothing under WSL2's
  default NAT network and what mirrored networking may change, Tailscale on the Windows side, the
  repository kept out of `/mnt/c` and free of CRLF scripts, and `--notify` printing a warning
  only. The README links it, and its install lines say that PEP 668 distributions (Ubuntu 23.04+,
  Debian 12+) install pipx with `sudo apt install pipx`. The usage guide and the configuration
  reference also say what happens when several rcm servers answer: a client stops and asks for
  `--server` or `server` in `client.toml`, a worker picks by `server_name`, and
  `rcm setup --role client` never searches the network.
  ([#281](https://github.com/monocsp/remote_ci_monitor/pull/281))

### Fixed
- **rcm on Windows itself says to use WSL instead of crashing.** Every command, `rcm version`
  included, died with a `ModuleNotFoundError` traceback there. It now prints
  `rcm: native Windows is not supported — install and run rcm inside WSL …` and exits 2. Native
  Windows stays out of scope.
  ([#281](https://github.com/monocsp/remote_ci_monitor/pull/281))
- **«No rcm server found» says what to do next.** `rcm discover`, the client commands and
  `rcm worker` now add `give its address with --server http://<address>:8787`, and inside WSL
  also that WSL2's default NAT network does not pass multicast.
  ([#281](https://github.com/monocsp/remote_ci_monitor/pull/281))
- **`rcm discover` finds every rcm server on the computer it runs on.** It used to see only the
  ones that could hear multicast on the network: a second or third server started from a
  terminal on the same Mac never heard the question, so `rcm discover` listed only the server
  that could and `rcm worker` with `server_name` stopped with `no rcm server named …`. The
  question now also goes over the loopback interface, and each server listens there too. A
  server on another computer still has to hear the network; on macOS, check the Local Network
  permission of the process that runs `rcm serve`. Several servers on one computer now all show
  up, so a client or worker that relied on finding exactly one now stops with
  `several rcm servers on this network: …` — a client picks one with `--server` or `server` in
  `client.toml`, a worker with `server_name` or `--server`.
  ([#280](https://github.com/monocsp/remote_ci_monitor/pull/280))

## [0.11.0] - 2026-11-26

### Breaking changes
- **`rcm worker --check` asks before it uses a server found on the network.** With
  `server = "auto"` it shows the server's name and address and waits for a yes in a terminal;
  without a terminal it exits 3 and sends nothing, where it used to go on with exit 0. Pass
  `--server URL` in scripts. The package now needs Python 3.11.4 or newer (`requires-python`),
  as 3.11.0–3.11.3 lack the safe `tarfile` filter rcm already required at run time.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))

### Added
- **A first run from start to finish.** The README's new «First run» section names the four
  roles, gives the shortest path in five lines and, on a machine that already runs rcm as a
  service, sends you to a test install first (also in the README's top links). The usage guide's
  new «Getting started» section walks it step by step: on one machine through `rcm setup`,
  installing the printed service, the token, `rcm doctor` and `rcm check` to the first
  `rcm run ok` and `rcm wait --notify`; then adding a worker or a client, a test install next to
  one that already runs (its own port, label, config and data folder), and undoing it all. The
  README is shorter: the Store tab's screens and the gate loop step by step moved to the usage
  guide (section 10 and section 4), and its Status line names the current release. The server
  template (`rcm init server`, `rcm setup`, `examples/server.toml`) ends with a commented toolchain
  catalog: `[[probes]]` and `[[tools]]` install hints for Flutter, Xcode, Android, Node and Python
  that pass the start checks once uncommented. Its `[[notify]]` comment now lists `RCM_MACHINE`.
  ([#275](https://github.com/monocsp/remote_ci_monitor/pull/275))
- **`rcm wait` says where the job ran, and what became of its artifacts.** Its end line for a
  finished job is `#381 succeeded on build-02 · 6m 31s · artifacts ready`: the machine, the time,
  the failed step of a failed job and the artifact state (left out when the preset declares no
  artifacts, and for a job that never started). Warning, log and shelf lines may follow it.
  Artifacts that `failed`, were `dropped`, are `unavailable` or `unknown` add a warning line, and
  artifacts still `collecting` or `uploading` add a line saying so; the exit code does not change.
  `rcm wait --notify` also shows a desktop notification on the computer that waits, after the
  JSON line (`osascript` on macOS, `notify-send` on Linux; without the tool, or on Ctrl-C while
  it runs, it warns once and exits as it would have). It is off by default and `rcm run` does not
  have it. Job documents (`GET /jobs/<id>`, `/api/status` rows, `rcm wait --json`) gain `ran_on`:
  the remote worker's name as it claimed the job, this server's host name for a local lane, `null`
  for a job that never started or for a local lane when this server does not know its own name.
  A local lane's `ran_on` is not stored: it follows the server's current host name. `worker` stays
  `null` for a local lane. `[[notify]]` hooks get `RCM_MACHINE` with the same value, empty when
  it is `null`. ([#273](https://github.com/monocsp/remote_ci_monitor/pull/273))
- **`rcm setup` sets a machine up as a client, worker, coordinator or coordinator-worker.** It
  writes the config file and, for the last three, a launchd plist or systemd user unit under the
  config folder's `service/`; it registers and starts nothing and prints the `cp -n` and start
  lines instead. `--role ROLE --yes` asks nothing and needs `--server` (client), `--server`,
  `--pool` and `--lanes` (worker) or `--bind` (coordinators), or it exits 2. Existing files are
  kept unless `--force`; a `data_dir` that already holds `rcm.sqlite3` is refused unless
  `--reuse-data-dir`, and setup never opens a database or creates a token; it prints the
  `rcm token` commands to run. `rcm` with no arguments, in a terminal on a machine with no config
  at all, asks whether to set it up; everywhere else it is the usage error (exit 2) it was.
  `rcm setup` does not follow the server's version, and `rcm doctor` finds a service installed
  under a `--label` of your own. It takes options by their whole name only, refuses a
  `--service-file` inside a folder the service manager reads (on macOS whatever the case), and
  writes systemd unit paths with spaces, `%` or `$` the way systemd reads them. An empty
  `--config`, `--service-file`, `--data-dir` or `--label` is a usage error, a `--config` inside a
  folder the service manager reads is refused like a `--service-file` there, and a run whose files
  are all written exits 0 even when the closing report fails or is interrupted. It prints the
  order that replaces a service already loaded or rewritten with `--force service`, a
  `to remove: …` line (it unloads and deletes the installed service file only when `cmp` finds
  it is the one setup wrote), the `loginctl enable-linger` line before the start on Linux and a
  worker's token line before its start, and its last `rcm doctor` line names the `rcm` the service
  runs. `--bind` takes an address, not a name, and an IPv6 one without brackets; a `server.toml`
  setup cannot read is a warning that `--force config` fixes; a service manager that does not
  answer is "could not tell", not "not loaded". Right before it writes, setup looks for the rcm
  services it can find on this machine (launchd and systemd, user and system places) and refuses,
  with exit 1 and no override, a config file, service file or `data_dir` that is one of theirs or
  inside their config, `data_dir`, virtualenv or source checkout, and their label unless
  `--force service` and the installed file is the one setup wrote (even then that service's config,
  `data_dir`, virtualenv and checkout stay refused). It looks under both `$HOME` and the account's
  home, counts a service's `--data-dir` and data-dir variable as its `data_dir` too, finds the
  virtualenv of a `python -m` service, and compares install places, `$XDG_CONFIG_HOME/systemd/user`
  among them, with symbolic links resolved. An rcm-looking service it cannot read or stat, or one
  with lines it does not follow (`EnvironmentFile=`) or `$VARIABLES` in its `ExecStart=`, stops
  it too; a file it may not read whose name is another program's only gets the warning `could not
  read <file> — skipped; if it runs rcm, setup cannot protect it`. Units are read the way systemd
  reads them (lines continued with a backslash, spaces around `=`), labels are compared without
  case on macOS, the refusal that keeps a service setup installed says to remove it first, and
  setup refuses when it cannot find the account's home. It also counts an `rcm` started under
  another name (a link to `rcm`, another executable in a virtualenv with rcm installed), refuses a
  service whose command line shows rcm in a form it cannot read (`sh -c "cd x;rcm serve"`,
  `$(which rcm)`) or a unit with two `ExecStart=` lines that start rcm, reads every `ExecStart=`
  of a unit's `[Service]` section and ignores the other sections, judges a file it cannot read for
  any reason by its name, and also looks in `~/.local/share/systemd/user`,
  `$XDG_DATA_HOME/systemd/user`, `/etc/xdg/systemd/user` and `/usr/local/lib/systemd/`.
  ([#272](https://github.com/monocsp/remote_ci_monitor/pull/272))
- **`lanes = 0` runs a server that only hands jobs out.** It runs no job itself: `@local` is not
  alive and never a candidate, its probes do not run, `--machine @local`, `rcm recheck @local`
  and `local_only` submissions are refused with 409, and jobs that lost their place wait with
  `no capable machine` and the reason `no local lanes (lanes = 0)` instead of failing.
  `/api/health` gains `capacity` (presets with a live machine to run on now, out of all, and the
  names of the rest) without changing its status code; `rcm check` draws it as a `capacity` row
  (FAIL when no preset has a machine, warn when some have none, and `server could not count
  capacity` when the server sends `null` or counts that do not add up — FAIL on such a server),
  and `rcm doctor --role coordinator` ends on it and names `pool` presets a capable worker in
  another pool could take. `pools_without_workers` counts the default pool on such a server. `rcm top`,
  `rcm machines` and the web page say `no local lanes` / `runs no jobs` instead of `lanes 0/0 busy`
  and `down`.
  ([#271](https://github.com/monocsp/remote_ci_monitor/pull/271))
- **`local_only = true` keeps a preset on the server's own lanes.** A remote worker never gets it:
  it is left out of `GET /worker/spec`, no remote claim hands it out, and `rcm machines` shows it
  as `local_only` on every remote worker. A submission the server's lanes cannot take — pinned to
  a remote worker, sent to another pool, `any-capable` with `local_accept_any = false`, or missing
  a required tool there — is refused with 409 before it joins or supersedes anything. Jobs already
  waiting when the mark is added show `no capable machine` with no ETA instead of being failed. A
  `local_only` pool preset must use the default pool, or the server does not start; an older
  server does not know the key, so upgrade every server that reads the preset first, and remove
  the `local_only` lines before rolling back below 0.11.0.
  `POST /machines/{id}/recheck` without names lists a check a remote worker cannot run under a
  new `skipped` key instead of as a failed job. `rcm run` exits 2 on these refusals, as no job
  was made. For a `local_only` preset no local lane can take, `POST /api/eta` now answers
  `ahead: null`; `ahead` was always a number before.
  ([#266](https://github.com/monocsp/remote_ci_monitor/pull/266))
- **`rcm doctor` says what this machine can build and test, and what to install first.** It
  measures in the service's environment (the service manager's defaults plus the service file's
  variables, not your shell), lists every preset that would come to this machine as `ready`,
  `needs check`, `missing` (with the coordinator's install hint) or `unknown`, checks rcm's own
  needs (Python 3.11.4+, git, the host sampler's commands), and exits 0, 1 (something is missing
  or nothing would come here), 2 (usage) or 3 (could not decide). Roles: `worker`,
  `coordinator-worker`, `coordinator` and `client`; `--json`, `--shell-path`, `--offline`,
  `--service-file`. It sends the server only read requests and opens no database. `--json` always
  carries every key (`null` when unknown) under `doctor_version: 1`. A systemd unit without
  `PATH` is not guessed (exit 3), a service file it cannot read is named (exit 3), a unit line it
  does not follow (`EnvironmentFile=`, a `%h` specifier) is named (exit 3), a server answer that is
  not the JSON it expects (an HTML page from the wrong port, an empty body, a field of the wrong
  type) is named with the route (exit 3), an error it did not expect ends in
  `could not decide: <kind>: <message>` (exit 3) rather than a traceback, an unreachable
  `[[repos]]` entry or a `git_ref` preset whose repository is missing from the worker's
  `[[repos]]` is a failure, and `--role coordinator` lists `local_only` presets as needing a local
  lane. What it cannot know stays unknown and exits 3, never 0 or 1: an answer missing a field it
  needs (`ok` or `version` from `/api/health`, a preset's `name`), a preset the server does not
  place (an older server without `placement` is not read as `pool`), a service file it cannot read
  (the default `PATH` is used only when there is no candidate file at all), a `token_file` or a
  git version it cannot read, a `git ls-remote` that timed out or could not run, a config the
  service starts with that it cannot read, a missing home folder. Without `--config` it measures
  with the config the service reads: the service file's `--config`, `--pool`, `--port` and its
  `RCM_CONFIG` and `RCM_SERVER_*` variables count, then `rcm.toml` in the service's working
  directory and the service's config folder; your shell's `RCM_CONFIG`, `RCM_SERVER_*` and
  `XDG_CONFIG_HOME` and the folder you run it in never do. A coordinator role with no server config
  anywhere is a usage error (exit 2) instead of asking port 8787 with the built-in defaults. A file
  in a standard service place that it cannot read, or that looks like rcm's but whose command it
  cannot resolve, leaves that place unknown; a file there that plainly starts something else (the
  `rcm-ci-connect` watcher) is not a candidate. A `--service-file` whose command it cannot resolve
  leaves `PATH` and config unknown. `%h` in a systemd user unit is the home folder; other
  specifiers stay unknown. `--json` `summary` counts presets that may come under
  `applies_unknown`. A `token_file` repository is checked with the worker's own credential
  helper. Unknown values are `null` in `--json`, never the word `None`, and `rcm worker --check`
  shows a `/worker/spec` that is not rcm's as a FAIL line instead of a traceback. `rcm doctor`
  never follows the server's version. `GET /worker/spec` now also carries each preset's `pool`,
  `pools`, `placement`, `checks`, `source_modes`, repository name (no URL) and
  `unreachable_checks` (the checks a remote worker cannot run, with a reason code), and the
  `[[tools]]` table; older workers ignore them.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))
- **`[[tools]]` in `server.toml` gives a tool an install hint.** `name`, `docs` and
  `[tools.install]` lines for `darwin`, `linux` or `any`; shown by `rcm doctor` next to a missing
  tool, never run. Control characters, lines over 300 characters, an unknown key, a name given
  twice, longer than 64 characters or with spaces around it stop the server from starting; a name
  no preset or probe uses is a warning. An older server does not know the table, so remove it
  before rolling back below 0.11.0.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))
- **Workers report host facts, and `rcm machines --machine ID` shows them.** OS version, real
  arch and Rosetta, container, root, package manager and Python come with registration and every
  capability report, are kept in memory only, and appear in `GET /api/machines` (new `host` key)
  only for a request with a client token (a worker token sent with Basic gets none). The server keeps only true or false for Rosetta, container
  and root, and a string of at most 64 characters without control characters for the rest;
  anything else, and what the worker could not tell, is `null`. Line and paragraph separators and
  bidirectional controls are removed too.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))
- **`rcm worker --check` shows a `version` row and a last line with the number of missing
  tools.** A different server version is a warning when registering will follow it and FAIL when
  this install cannot follow; the missing line is ok only when nothing is missing and never fails
  the check; the existing rows are unchanged, except that a `repos` row that timed out now reads
  `git ls-remote timed out after 10s` instead of `unreachable: timed out after 10s`.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))

### Fixed
- **A test install next to a running one no longer reads as if the running install were its
  own.** `rcm setup` with a `--config` outside the folder of an existing `worker.toml` names that
  file as another rcm install's, separate from this config, instead of saying this machine
  already has one. When `FILE` is outside the default config folder, `rcm doctor --config FILE`
  measures the service file `rcm setup` put in the `service/` folder next to `FILE` (or its
  installed copy, when one with the same label is installed) before the standard places, so a
  test install measures its own service instead of the running install's; with the default
  config, or when that folder holds none of the role's files, several or an unreadable one,
  doctor looks where it did before. A service found there that starts rcm with another config is
  named by label and file with the config it uses, and doctor says no service starts rcm with
  `FILE` (with `--service-file`, only that the given file starts rcm with another config); the
  exit code and the `--json` keys are unchanged. The `launchctl` lines `rcm setup` prints (`next —`, the swap order,
  `to remove:`) and the `next:` line of `rcm init worker --service-file` carry your numeric user
  id, `gui/501`, instead of `gui/$(id -u)`. The usage guide's test install runs its job from a small empty folder, keeps
  its commands in one terminal and says which commands still show the running install; its first
  job step tells the short `rcm run` line from the `rcm wait` end line and how to see a
  `--notify` notification. ([#277](https://github.com/monocsp/remote_ci_monitor/pull/277))
- **`rcm init worker --service-file` writes a systemd unit whose paths hold a space, `%` or `$`
  the way systemd reads them**, quoted, `%%` and `$$`, and refuses a path with a line break or
  another control character with exit 2 instead of writing a broken unit.
  ([#272](https://github.com/monocsp/remote_ci_monitor/pull/272))
- **A config file that is not UTF-8 stops `rcm serve`, `rcm worker` and the other commands with one
  line naming the file and the byte, instead of a traceback.** An included preset file is read the
  same way. `rcm doctor` reports it as a usage error (exit 2), as it does a `server.toml` whose
  `[server]` is not a table; the home folder in that line shows as `~`.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))
- **`rcm recheck` names the checks it skipped, and `rcm eta --job` no longer counts a line for a
  job no machine can take.** A `local_only` check a remote worker cannot run prints
  `<check> skipped on <machine> [local_only]` and is not a failure; a `no capable machine` job
  shows no `ahead` count, as `POST /api/eta` already did.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))
- **macOS Command Line Tools shims are no longer run when the tools are not installed.** A file
  directly in `/usr/bin/` that links `libxcselect` counts as missing (`needs Command Line Tools`)
  in the job's `requires` check, the server's tool measurements, `rcm check` (its `git` row too),
  `rcm worker --check` and worker probes, instead of opening the install dialog on a headless
  service. `rcm doctor` runs `git ls-remote` with the service `PATH`'s git in the service
  environment. `rcm serve` with `[[repos]]` refuses to start on such a shim
  (`git is missing (needs Command Line Tools)`), and `git_ref` jobs fail with
  `git is not installed on the build machine (needs Command Line Tools)` instead of running it.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))
- **`rcm doctor` finds system service files and no longer reads a server measurement of an older
  config.** `/etc/systemd/system/rcm-*.service` (where the documented Linux server install puts
  its unit) and `/Library/LaunchDaemons/com.remote-ci-monitor.*.plist` are searched too, measured
  as the user in `User=` or `UserName`; a user this machine does not know is exit 3. A server
  role with no service file at all no longer borrows the worker's `PATH`: its `PATH` is unknown
  (exit 3), and `measured_in` is `server_service_env` only when the server's measurement was read.
  Each `preset_env` entry in `GET /api/health` now carries a `digest` of the preset definition the
  server measured; `rcm doctor --role coordinator-worker` reads a preset's measurement only when
  it matches the `server.toml` on disk, and shows `unknown` (`not_reloaded`, exit 3) until the
  server reloads it. The `python` row says it is the Python that ran `rcm doctor`, and a
  `service python` row measures the one the service starts rcm with when that differs. The
  `linger` row is only for systemd user units (`unknown` without `USER`). `rcm doctor | head` and a
  terminal that is not UTF-8 keep the exit code instead of a traceback; Ctrl-C stops running probes
  and exits 130; a `git ls-remote` or `git --version` past its time limit is stopped with its
  helpers. A server name found on the network is cleaned to one line before the question, and
  server text and `[[tools]]` lose (or refuse) line separators and bidirectional controls as well
  as control characters.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))
- **`rcm doctor` never runs a service Python that is a Command Line Tools shim, and Ctrl-C leaves
  no `git` behind.** A service started with `/usr/bin/python3` on a Mac without the tools fails
  the `service python` row (`missing (needs Command Line Tools)`) instead of opening the install
  dialog. Ctrl-C during `git ls-remote`, `git --version` or the service Python's measurement stops
  them with their helpers and exits 130. A systemd `--service-file` that is neither in a user
  unit place nor in `/etc/systemd/system` gets an `unknown` `linger` row instead of none, and a
  closed stderr no longer turns the exit code into 120. `[[tools]]` text with a control character at its start or
  end (`\r`, a newline, a tab) now stops the server from starting, as one in the middle already
  did. The `server: found …` line and the "several rcm servers" messages of every command clean
  the name and address found on the network to one line.
  ([#268](https://github.com/monocsp/remote_ci_monitor/pull/268))
- **`tools/guard_production.py`: the `rcm setup` net now refuses when it crashes instead of
  allowing.** An error inside the net used to leave only a warning and let the Bash command run;
  now the hook refuses that command, as it already did for an error while judging `rcm setup`
  itself. The net of #272 is otherwise unchanged, and so is its over-blocking: a command that
  names rcm in quoted text (a PR title, a commit message, a comment body) next to `$`, `(` or a
  launcher word such as the `-x` of `tar -x` is still refused. Pass such text through a file
  (`gh pr create --body-file`, `git commit -F <file>`) and keep the rcm word out of the command.
  ([#274](https://github.com/monocsp/remote_ci_monitor/pull/274))

## [0.10.0] - 2026-11-23

A job can now wait for a time you name (`rcm run --at` / `--in`, the new states `scheduled` and
`expired`), and a preset can ask rcm to run a script that exits 75 ("not yet") again later (the
new states `retried` and `exhausted`). A job can say that a person has to act
(`::rcm::action::<code>::<note>`), and `rcm wait --return-on-action` comes back with exit 4 while
the job keeps running. The Store tab gains two optional roles: `status` reads both stores' review
state, and `golive` releases an approved build only when a person asks for it with the version,
the build number and a time. The fixed sentence about going live now says exactly that,
everywhere it appears.

### Breaking changes
- **Database schema v25 — schedules and retry chains.** `jobs` gains `not_before`,
  `start_deadline`, `no_supersede`, `chain_id`, `retry_of`, `attempt` and the retry policy frozen
  at submission (`retry_on_exit`, `retry_interval_seconds`, `retry_max_attempts`,
  `retry_disabled`). A v24 file is backed up (`backup/rcm.sqlite3.v24.bak`) and migrated on
  start; an older build refuses a v25 file and points at that backup. Restore the backup to go
  back. ([#253](https://github.com/monocsp/remote_ci_monitor/pull/253))
- **A server with a preset that retries raises `min_client_version` to `0.10.0`** in
  `/api/health`. An older client does not know `retried` and its `rcm wait` would wait forever, so
  its `rcm check` now shows the client row as FAIL. Upgrade the clients to 0.10.0 before you add
  `[presets.retry]` to a preset. ([#256](https://github.com/monocsp/remote_ci_monitor/pull/256))

### Added
- **`rcm run --at TIME` and `--in DURATION` run a job later.** The server reads the time
  (`HH:MM` today, `YYYY-MM-DDTHH:MM`, or ISO-8601 with an offset) in `[display] timezone`, or its
  own zone when that is empty, and the job waits as the new state `scheduled` until then; a past
  time is refused (400 `start_at_past`, never moved to tomorrow), as is one more than
  `[server] schedule_max_ahead_days` (14) ahead or one a daylight saving change skips or repeats.
  A lane must pick it up within `[server] schedule_start_deadline_seconds` (900) of its time — a
  preset's `start_deadline_seconds` overrides it, a submission may only shorten it — or it ends in
  the new final state `expired` (`rcm wait` exit 2). A schedule never joins another job and no
  job joins it; the same preset, inputs and source scheduled twice is 409 `schedule_exists`.
  Schedules survive `rcm reload` and a restart; on start-up the server closes the ones whose
  deadline passed while it was down and queues the ones that are due. HTTP: `start_at` /
  `start_in_seconds` on `POST /jobs`; `/api/health` says `schedule: true`, and `rcm run` refuses
  `--at` / `--in` with exit 2 on a server that does not. `rcm jobs --state scheduled`,
  `rcm cancel`, `rcm bump` and `rcm eta --job` work on them.
  ([#253](https://github.com/monocsp/remote_ci_monitor/pull/253))
- `/api/status` lists schedules under `pools[].scheduled[]` (with `scheduled_error` and
  `scheduled_error_code`), and queue and recent rows carry `not_before` and `start_deadline`.
  Keys added only — `schema_version` stays 1.
  ([#253](https://github.com/monocsp/remote_ci_monitor/pull/253))
- **Two optional Store-tab roles, `status` and `golive`.** A release profile may now name a
  `status` preset (both stores' review state, read-only, written to `status.json`) and a `golive`
  preset (`mode = plan|release`: `golive-plan.json` says which platform is approved, `golive.json`
  what the release did). `GET /api/repos/<repo>/release` carries `status` and
  `golive {plan, result}` (null until a job writes the file); #254 and #255 add the routes and
  the screen. `rcm check` fails a `golive` preset whose `mode` defaults to
  `release`, a `status` or `golive` preset that lacks the inputs rcm sends, and warns when either
  role is unset or `golive` has no `build_name_android`. `rcm_contract.py` validates the three new
  kinds `status`, `golive-plan` and `golive`, and `rcm-store-connect` ships two skeletons,
  `release_status.sh` and `release_golive.sh`, whose `--selftest` locks the exit codes: a plan
  that read the stores exits 0 whatever they said, and a release for a build that is not approved
  exits 2, never 75.
  ([#252](https://github.com/monocsp/remote_ci_monitor/pull/252))
- **The review panel shows both stores' review state and can check again.** With a `status`
  preset, the Store tab's review panel draws the App Store and Google Play state from
  `status.json` — one of eight words, `unknown` for any other, the store's own word beside it, how
  long ago it was checked and a note when that is older than `plan_max_age_minutes` — and
  **Check again** submits the preset through the new `POST /api/repos/<repo>/release/status`
  (any client token; `build_name` is optional). When the newest check failed, timed out or was
  lost, the panel says so above the older state, and a state written by a job that did not
  succeed carries that job's state word. `GET …/release` now reads each role preset
  through its own window of 500 jobs, so frequent `status` jobs no longer push the last plan or
  review out of the view, and they take at most 3 rows of their own in `jobs[]`; a running
  `status` job is not the Build · upload row's current step.
  ([#254](https://github.com/monocsp/remote_ci_monitor/pull/254))
- **A job can say that a person has to act: `::rcm::action::<code>::<note>`.** `code` is
  `[a-z0-9_-]{1,32}`, `note` up to 200 characters with control, bidirectional and zero-width
  characters removed — and never personal details, since it is readable without a token. The
  last one is the job's `action {code, note, at}` on `GET /jobs/<id>`, the `rcm wait` / `rcm run`
  JSON and the queue and recent rows of `/api/status` (added keys; `schema_version` stays 1), and
  stays after the job ends. A running job with an action has the new reason `needs_action`, first
  among the actionable reasons. `rcm wait` prints `#N needs action · <code> · <note>` on stderr;
  **`rcm wait --return-on-action`** returns with **exit 4** as soon as the job has an action, while
  the job keeps running (4 never appears without the flag, nor for a job being cancelled). Hooks
  get `RCM_ACTION_CODE` and `RCM_ACTION_NOTE`.
  ([#251](https://github.com/monocsp/remote_ci_monitor/pull/251))
- **`rcm check` warns when notification hooks failed** (`warn  notify  N hook deliveries
  failed…`). The count is the server's in-memory `notify_failures`, so a restart sets it back to 0.
  ([#251](https://github.com/monocsp/remote_ci_monitor/pull/251))
- **The web queue shows scheduled jobs.** Below the queue, **Scheduled (N)** lists
  `pools[].scheduled[]` in time order — the preset, its inputs, who asked, the time and the start
  deadline in the display time zone, and **Cancel** on your own — with no ETA. When the server
  could not read them the section is a red band, never an empty list, and «Needs a look» says
  `unknown — scheduled jobs unavailable` rather than `Nothing needs a look`. `rcm top` adds one line per
  pool, `scheduled — N · next HH:MM <preset>` (`scheduled — unavailable: …` on a read error). The
  web page draws the new states `scheduled`, `expired`, `retried` and `exhausted` with a glyph and
  colour of their own (an `exhausted` recent row opens like a failed one, with its rerun command), and `rcm top` gives `expired` and `exhausted` their own glyph in the recent
  list. ([#257](https://github.com/monocsp/remote_ci_monitor/pull/257))
- **The web page shows a job's action.** `needs_action` leads «Needs a look», and the status
  column reads `needs action · <code> · <note>` (`사람이 할 일 · …` in Korean) with the job's note
  untranslated. The header shows a `notify failures N` badge while notification hooks have failed
  since the server started (hidden at 0). ([#257](https://github.com/monocsp/remote_ci_monitor/pull/257))
- **Going live when a person asks for it: `POST /api/repos/<repo>/release/golive`,
  `rcm release golive` and the version page's «Schedule go-live».** `mode = plan` (any client
  token) reads approval and the approved build into `golive-plan.json`; `mode = release` (admin)
  goes live now or at `start_at` / `start_in_seconds` (`--at` / `--in`) with the approved build
  number a person typed — `auto` is not accepted. The server checks the gate once, when the
  release is asked for: 409 `golive_plan_required` (no succeeded plan for that `build_name`, or
  one that did not read a chosen platform), `golive_plan_stale` (older than
  `plan_max_age_minutes`), `golive_plan_blocked` (a chosen platform is not approved — only the
  chosen ones count, so iOS goes while Android is in review), `build_number_mismatch` (both
  platforms must share the typed number) and `golive_running` (a go-live job of that build is
  booked or running). A booked release is not refused later because its plan aged. A plan with a
  time is 400 `golive_plan_now_only`. A submitted draft takes `golive`; a discarded one is still
  409 `version_closed`. The web area opens only when `status.json` says that store approved this
  version, runs the plan first, lists what is booked with a cancel button, and draws the last
  `golive.json` — a platform the script never tried is «not attempted», not «failed».
  `GET …/release` carries `golive.live[]`, the booked and running go-live jobs.
  ([#255](https://github.com/monocsp/remote_ci_monitor/pull/255))
- `rcm release status [REPO] [--build-name X]` runs the `status` role, waits, and prints both
  stores' version, build, state and the store's own word.
  ([#255](https://github.com/monocsp/remote_ci_monitor/pull/255))
- `rcm-store-connect` installs `release_status.sh` and `release_golive.sh` and adds the presets
  `release-status` and `release-golive` (`priority = "high"`, `start_deadline_seconds = 3600`,
  `concurrency_group = "store-browser-<repo>"` shared with the project's Play Console sign-in
  preset, and `[presets.retry]` with exit 75 every 600 s, 12 attempts) and the two roles to
  `profile.release.toml`. The go-live selftest now proves the script
  never sleeps when a sign-in is lost (a recording `sleep` stub), and it now runs
  in under two seconds: the script starts Python a few times per run instead of once per field.
  ([#255](https://github.com/monocsp/remote_ci_monitor/pull/255))
- **A preset can run its script again later: `[presets.retry]`.** With `on_exit = 75`,
  `interval_seconds = 600` and `max_attempts = 12` (the defaults), an attempt that exits 75 ends
  in the new final state `retried` and, in the same transaction, the next attempt waits as
  `scheduled` for the interval — with no start deadline, so a busy lane or a held concurrency
  group never turns it `expired`. The last attempt that still exits 75 ends in the new final state
  `exhausted` (`rcm wait` exit 1). Only a preset that declares the table retries, and it must take
  `git_ref` sources only; the policy is frozen on the job at submission, and `"retry": false` in a
  submission turns it off for that job (a submission joins only a job with the same frozen policy,
  and a retry attempt supersedes nothing when it enters the queue). `rcm wait` and `rcm run`
  follow `retried_as` to the end of the chain (`--timeout` covers the chain, `--fetch-artifacts`
  takes the last attempt's files) and the final JSON carries `chain_id` and `attempts[]`;
  `rcm cancel` with any id of the chain stops the live attempt, with the first submission's
  cancel token. A cancel that lands as an attempt exits 75 wins and no next attempt is made. Job rows in
  `GET /jobs/<id>` and `/api/status` carry `chain_id`, `attempt`, `retry_of`, `retried_as` and
  `max_attempts`, presets carry `retry`, and `/api/health` carries `retry_min_client_version`
  (keys added only — `schema_version` stays 1).
  ([#256](https://github.com/monocsp/remote_ci_monitor/pull/256))
- **An `::rcm::action::` marker lasts across the attempts of a chain.** The chain shows the last
  marker of its most recent attempt that ran until an attempt runs to its end without one, so the
  next attempt keeps `reason: "needs_action"` and its `action` while it waits — as a schedule, in
  the queue, or running. `pools[].scheduled[]` rows gain `reason` and `action` (null without a
  marker). ([#256](https://github.com/monocsp/remote_ci_monitor/pull/256))

### Changed
- The usage guide shows the new screens in annotated screenshots: the Scheduled section with a
  job that needs a person and the `notify failures` badge, the Store tab's store review state, and
  the version page's «Schedule go-live» with the rule that nothing goes live on approval by itself.
  The README's Store tab section shows the go-live area, and every other screenshot is retaken
  from the current page and CLI. ([#261](https://github.com/monocsp/remote_ci_monitor/pull/261))
- A `[[notify]]` rule without `on` fires for `exhausted` but not for `retried`, so a two-hour chain
  is one notification; `on = ["retried"]` asks for each attempt.
  ([#256](https://github.com/monocsp/remote_ci_monitor/pull/256))
- `retried` attempts stay out of the recent list, the estimate samples and the failure counts;
  the chain shows as its last attempt. Only the last attempt collects artifacts and goes on the
  shelf, and a `retried` attempt keeps no workspace even with `keep_workspace_on_failure`.
  ([#256](https://github.com/monocsp/remote_ci_monitor/pull/256))
- No job joins a job that came from a schedule any more, before or after it enters the queue,
  whether or not it has a start deadline (a retry attempt has none).
  ([#256](https://github.com/monocsp/remote_ci_monitor/pull/256))
- The `rcm-ci-connect` and `rcm-release-driver` templates know the two new states: the watcher
  follows a `retried` job to its next attempt and posts `unavailable · #N · gave up after retries`
  for `exhausted`, and `release_check.py` maps both to exit 3. Copy the new
  `rcm_ci_watch.py`, `rcm_ci_config.py` and `release_check.py` into repositories that use them.
  ([#256](https://github.com/monocsp/remote_ci_monitor/pull/256))
- **The fixed sentence about going live changed everywhere** — the Store tab, the version page,
  the bottom sheet, the review panel, the submit dialog, the docs and the skill templates. It
  read «Approval does not release …»; it now reads «Nothing goes live on approval by itself. A
  release runs only when a person asks for it with the version, the build number and a time.»
  The review panel adds «Play has no API to publish a held release, so the project's go-live
  script publishes through a browser or asks a person.» Release after approval was never
  automatic and still is not; a person can now ask for it from rcm instead of the store consoles.
  ([#255](https://github.com/monocsp/remote_ci_monitor/pull/255))
- **`POST /jobs` refuses the `golive` role's preset with `mode = release`** for every token,
  admin included: 409 `release_route_required` (`rcm run` exits 2). Going live takes the golive
  route, which runs the gate. `review` and `upload` are unchanged.
  ([#255](https://github.com/monocsp/remote_ci_monitor/pull/255))
- **A plan whose `measured_at` is later than now is stale** — the plan, the review plan and the
  golive plan alike. Its age used to be cut to 0, so a script with a wrong clock kept an
  irreversible button open for ever; `age_seconds` still never goes below 0.
  ([#255](https://github.com/monocsp/remote_ci_monitor/pull/255))
- The release routes' answers (`plan`, `review`, `upload`, `golive`) carry `submission`, the cancel secret `POST /jobs` gives, and a scheduled golive answers 201
  with `not_before`, `start_deadline` and `timezone`; immediate ones stay 202.
  ([#255](https://github.com/monocsp/remote_ci_monitor/pull/255))
- **A `[[notify]]` rule without `on` now also fires for `expired` jobs**, because it fires for
  every final state. Give the rule an `on` list to keep the old set.
  ([#253](https://github.com/monocsp/remote_ci_monitor/pull/253))
- `rcm top` says `idle lane did not pick it up` where it said `not scheduled`;
  the reason code `not_scheduled` is unchanged. The old words read like the new `scheduled` state.
  ([#253](https://github.com/monocsp/remote_ci_monitor/pull/253))
- The Store tab's status panel no longer drops `Last check #N …` when a scheduled check follows
  the failed one, counts a check that ended `exhausted` or `expired` as failed, and the line now
  reads `Last check #N did not succeed (lost).`
  ([#257](https://github.com/monocsp/remote_ci_monitor/pull/257))
- `rcm run` exits 2 instead of 3 when the server refuses the submission with 409
  `schedule_exists` (as it already did for `release_route_required`): no job was made. Any other
  409 stays 3.
  ([#257](https://github.com/monocsp/remote_ci_monitor/pull/257))
- The web page now says `idle lane did not pick it up` (`빈 레인이 집지 않음`) where it said
  `not scheduled`, as `rcm top` does. ([#257](https://github.com/monocsp/remote_ci_monitor/pull/257))
- `rcm wait` no longer prints `#N needs action · …` for a job that has already ended (succeeded,
  failed, timed out, lost, expired), as it already did not for a cancelled one; the action is still
  in the final JSON. `rcm top` cleans the note's control characters once more, as `rcm wait` does.
  ([#257](https://github.com/monocsp/remote_ci_monitor/pull/257))
- The `rcm-ci-connect` templates treat `expired` as finished: the watcher no longer waits on it
  and the commit status is `error` · `unavailable · #N · did not start`, so the GitHub side runs
  the checks. Copy the new `rcm_ci_watch.py` and `rcm_ci_config.py` into repositories that use
  the skill. ([#253](https://github.com/monocsp/remote_ci_monitor/pull/253))

## [0.9.0] - 2026-11-22

### Added
- **`rcm-ci-connect` skill — run a repository's CI on the build machine, with GitHub as the
  fallback.** `.rcm/ci.toml` picks `github`, `rcm` or `both`; a build-machine watcher submits
  same-repository pull request heads and posts the `rcm/ci` commit status, a `[[notify]]` hook
  posts the result, and the workflow's required check waits for it and runs the checks on GitHub
  when rcm does not answer in time. Templates only — the server is unchanged.
  ([#238](https://github.com/monocsp/remote_ci_monitor/pull/238))
- **`tools/merge_pr.py <N>` is the one way to merge a pull request in this repository.** It pins
  the PR's head sha and refuses until every check the base branch's ruleset requires has passed
  on it, as a check run or a commit status (read from the rulesets API, so the switch from `test`
  to `rcm/ci` needed no change; the latest status of a context counts). `--wait` waits up to
  `--timeout` and refuses if the head moves. Checks the ruleset does not require are ignored,
  pending or failed. It needs a `verified: <head sha>` PR comment from the isolated verification
  (`--no-verify "<reason>"` posts the reason instead) and no conflict, then merges exactly that
  sha as a merge commit titled `<title> (#N)`. `--dry-run` changes nothing, `--delete-branch`
  removes the head branch. Exit codes: 0 merged, 1 refused, 2 usage, 3 GitHub did not answer.
  ([#237](https://github.com/monocsp/remote_ci_monitor/pull/237))
- **A `PreToolUse` hook, `tools/guard_merge.py`, refuses every other way to merge** in a Claude
  Code session: `gh pr merge`, `gh api … -X PUT …/pulls/<N>/merge` in any option order, the same
  through `curl`, and a script being written that runs one. A watcher had merged twice by REST
  with checks still pending.
  ([#237](https://github.com/monocsp/remote_ci_monitor/pull/237))
- **`tools/guard_production.py` refuses a build that would migrate an older database in place**:
  `rcm serve`, `rcm worker` or `rcm token` whose effective `data_dir` holds an `rcm.sqlite3`
  older than the build's `DB_VERSION` (read from the file header, without connecting). Prefix
  `RCM_ALLOW_MIGRATE=1` when that is the point. This works on machines without a production
  install too.
  ([#237](https://github.com/monocsp/remote_ci_monitor/pull/237))
- `python scripts/mutcheck.py -j N` runs N mutants at once (default 1; `-j 0` is half the CPUs),
  each with its own `TMPDIR`, Chrome mutants one at a time, and prints the results in list order
  with the same verdicts and exit code as a serial run.
  ([#244](https://github.com/monocsp/remote_ci_monitor/pull/244))
- `python scripts/mutcheck.py --list` prints every mutant with its file, description and count;
  `AGENTS.md` and `CONTRIBUTING.md` no longer carry a mutation count.
  ([#237](https://github.com/monocsp/remote_ci_monitor/pull/237))
- **This repository's CI is submitted on every push.** `.rcm/ci.toml` at the root says
  `mode = "rcm"`, `fallback = "none"`: the build machine's `rcm-ci-connect` watcher submits the
  `rcm-ci` preset for each same-repository pull request head and each push to `dev` within a
  minute, and posts `queued` on `rcm/ci`; the job posts its own progress and result. Nobody has to
  run `rcm run rcm-ci` by hand after a push any more.
  ([#245](https://github.com/monocsp/remote_ci_monitor/pull/245))
- **The `rcm-ci-connect` watcher reads its tokens from where they already are**:
  `rcm_client_config` (the rcm client's `client.toml`, its `token` or `token_env`) instead of
  `rcm_token_file`, and `github_token_command` (the first stdout line of a command such as
  `gh auth token --user <login>`, run each round) instead of `github_token_file`. Exactly one of
  each pair; nothing is copied into a new file, and a failing command skips that repository for
  the round without printing its output.
  ([#245](https://github.com/monocsp/remote_ci_monitor/pull/245))
- **The `rcm-ci-connect` watcher cancels the queued job of a closed or merged pull request.** When
  a head leaves the open pull requests, its job is cancelled if it is still queued, was submitted
  by the watcher alone (no joiners) and its commit is not the head of a watched branch such as
  `dev`. A running job is left to finish; its result only goes to that commit. A reopened pull
  request whose job was cancelled is submitted again. The watcher now reads every page of open
  pull requests, and cancels nothing in a round where it could not.
  ([#246](https://github.com/monocsp/remote_ci_monitor/pull/246))

### Changed
- `tools/guard_naming.py` no longer refuses a title or commit subject the shell fills in
  (`--title "$T"`, `"${T}"`, backticks, `$(…)` other than a heredoc): it cannot know the value,
  and the refusal used to stop the whole command, the `git commit` before it included. It now
  refuses `gh pr create|edit --body-file` with a name every session picks (`pr.md`,
  `pr_body.md`, `body.md`, …) and asks for `pr-body-<branch>.md`.
  ([#237](https://github.com/monocsp/remote_ci_monitor/pull/237))
- Tests stub reverse DNS unless marked `allow_reverse_dns`, and a test that takes more than 20
  seconds fails the run unless marked `slow`.
  ([#237](https://github.com/monocsp/remote_ci_monitor/pull/237))

### Fixed
- **A push that arrives while the rcm server restarts no longer blocks its merge.** The watcher
  used to post `error` once when `rcm run` could not reach the server (or timed out) and never
  submit that commit again, so the pull request waited for the next push. It now retries for
  three rounds, posting `pending` `queued · retrying submit (n/3)` meanwhile, and posts
  `unavailable` only after the fourth failure (a missing `rcm` executable is `rcm_missing`).
  Setup and token failures still post it at once.
  ([#246](https://github.com/monocsp/remote_ci_monitor/pull/246))
- **`pytest` starts without `pytest-xdist`.** `--dist loadgroup` in `pyproject.toml`'s addopts
  made pytest stop with `unrecognized arguments: --dist` when xdist was not installed.
  `tests/conftest.py` now chooses `loadgroup` itself when `-n` is on, so the Chrome tests still
  run on one worker.
  ([#246](https://github.com/monocsp/remote_ci_monitor/pull/246))
- **The `rcm-ci-connect` watcher no longer posts `pending` over a result.** When the job posted
  `success` or `failure` itself and the server still said `running` for a moment, the watcher put
  `running` on top and hid the result until it covered it again 120 seconds later. It now stops
  following once a non-pending status is there, and never replaces a `pending` it did not post.
  With `fallback = "none"` it also stops cancelling a job held by `worker_down` or `paused` —
  with nobody to take over, that only turned a paused deploy into failed pull requests.
  ([#245](https://github.com/monocsp/remote_ci_monitor/pull/245))
- **The web page no longer misses an event when it reconnects.** Two events published at the same
  moment could reach a live stream in the wrong order (244 before 243). A page that lost its
  connection right after 244 asked to resume after 244 and never got 243, so a job could stay
  shown in an old state until the page was reloaded. Events replayed on reconnect could also
  arrive after newer ones. Each stream now gets events in id order. Already in the v0.8.0
  build; its notes missed it.
  ([#242](https://github.com/monocsp/remote_ci_monitor/pull/242))
- **A version no longer stays `running` when its release round ends at once.** The server linked
  a version to a driver round only after the round had started, so a round that exited before
  the link (a driver that fails right away, or the confirm round that "build number: auto" starts)
  found no version to return to `editing`, and the version stayed `running` with nothing running
  until the server restarted. Starting a round and linking it now finish before that round's exit
  is handled. Already in the v0.8.0 build; its notes missed it.
  ([#240](https://github.com/monocsp/remote_ci_monitor/pull/240))

## [0.8.0] - 2026-11-20

### Added
- **A session's `rcm` runs the server's version by itself.** Before a command that talks to the
  server, the installed `rcm` (0.8.0 or newer) asks the server's version; when it differs, it
  downloads the server's own wheel, checks its sha256, unpacks it under `~/.cache/rcm/clients/`
  and runs the command with that code in the same process, upward or downward. The first download
  prints `rcm: following server v0.8.1 (installed v0.8.0) — fetched 707.7 KB`; a failure prints
  `rcm: not following …: <reason> — running installed v…` and the command goes on with the
  installed code. `RCM_CLIENT_VERSION` (`follow`, `installed` or a version) or the one-line file
  `~/.config/rcm/client-version` pins or turns it off, and `--no-follow` skips it for one command.
  An editable install does not follow unless told to. `rcm version` adds a `follow:` line and
  `rcm version --json` a `follow` object (`running` is the version a command would run); the
  `client` row of `rcm check` says `following (installed v…)`, `pinned by …` or why it did not
  follow. The server logs `client <token name> runs v<version>` once per token and version on an
  accepted submission. Following runs the server's code as the session user — read
  [the security note](docs/operating.md#keeping-clients-on-the-servers-version) before you rely on
  it on an untrusted network. ([#226](https://github.com/monocsp/remote_ci_monitor/pull/226))
- **A remote worker follows the server's version when it starts.** `rcm worker` from a wheel
  install asks the server's version before it registers (always afresh, never from the 10-minute
  record) and, when it differs, fetches the server's wheel and starts that version in the same
  process — the PID stays, so launchd and systemd do not count a restart. When the server refuses
  its registration for the version, the 409 now carries `server_version` and the worker follows it
  (`[rcm worker] register: server runs v0.8.1 — following`); when it cannot, it stops with exit 2
  and says why after the server's sentence (`· not following: sha256 mismatch`,
  `· pinned by RCM_CLIENT_VERSION`, `· not following (editable install)`). It reads the same
  `RCM_CLIENT_VERSION` and `client-version` file as a session, and `rcm worker --no-follow` keeps
  the installed version. `--once` follows only when it starts; `--check` never follows.
  ([#231](https://github.com/monocsp/remote_ci_monitor/pull/231))
- **A running remote worker follows the server when the server changes.** Every heartbeat answer
  now carries `server_version`. When it differs, a worker that follows drains: it takes no new
  jobs, lets the running ones finish and reports them with their own result, then starts the
  installed rcm again in the same process (`exec`, so launchd and systemd see the same PID and no
  restart), which follows the server from the beginning. The log says
  `[rcm worker] server runs v0.8.1 — draining: no new claims, restarting when running jobs finish`
  and `drained — restarting through the installed rcm for v0.8.1`. A lane whose new registration
  is refused for the version drains the same way instead of stopping the worker and losing the
  other lanes' jobs. The drain is cancelled if the server goes back to the worker's version. A
  job that finishes while the server is being replaced is reported again once the server answers
  (and before a restart or a new registration) for up to a minute instead of being given up after
  three tries. Within 5 minutes of such a restart
  (`RCM_WORKER_RESTARTED_AT`) a heartbeat does not drain again. A worker started from the cache
  whose registration is refused restarts through the installed rcm instead of exiting 2. Pinned,
  `installed` and editable workers do not drain and log one line
  (`server v0.8.1 — not following (editable install)`); `--once` ignores the heartbeat and, after
  a refused lane registration, exits 2 once its jobs are reported. A stop signal during a drain is
  an ordinary stop. A heartbeat refused because the server forgot the worker now says
  `heartbeat: worker not registered` instead of `server unreachable`.
  ([#234](https://github.com/monocsp/remote_ci_monitor/pull/234))

### Fixed
- **A worker whose lane could not register again now exits 2, not 0.** When the server forgot a
  worker and refused its new registration (a different version), `rcm worker` stopped its lanes
  and exited 0, so a service with `SuccessfulExit = false` or `Restart=on-failure` never started
  it again and the machine silently left the pool. It now exits 2 and is started again.
  `rcm worker --check` also strips control characters from the server's version in its `server`
  row and cuts it at 64 characters. ([#231](https://github.com/monocsp/remote_ci_monitor/pull/231))
- **A worker's messages about a broken or pinned cached copy say it once and say it right.** A
  worker pinned to a cached version that the server refuses now ends with
  `· pinned by RCM_CLIENT_VERSION`, not `· not following: already following v…`. A worker whose
  cached copy is broken prints `rcm: remove <folder> to fetch it again` once, also on the first
  start that finds it broken, and no longer logs `register: server runs v… — following` before
  saying it cannot. ([#234](https://github.com/monocsp/remote_ci_monitor/pull/234))
- **A tarball made with macOS `tar` no longer fills a shelf item with broken pictures.** Without
  `COPYFILE_DISABLE=1`, macOS `tar` adds an AppleDouble file (`._intro.png`, `._.`) for every file
  with extended attributes; the shelf unpacked them into `<name>.d/` and, ending in `.png`, they
  showed as broken images in the item's grid (23 of 48 files of one app-map-shots job). Unpacking
  now leaves out `._*`, `.DS_Store` and anything under `__MACOSX/` and lists them under the
  item's skipped members with the reason `apple_double`. Files the job declared itself are kept as
  they are, whatever their name. Items already on the shelf do not change.
  ([#229](https://github.com/monocsp/remote_ci_monitor/pull/229))

## [0.7.0] - 2026-11-19

### Breaking changes
- **Database schema v24 — the shelf.** `jobs` gains `keep` (frozen when a job is submitted) and a
  `shelf_items` table holds what is kept, with its own copy of the job's preset, inputs, branch
  and commit so an item outlives the job row. A v23 file is backed up
  (`backup/rcm.sqlite3.v23.bak`) and migrated on start; an older build refuses a v24 file and
  points at that backup. Presets refuse unknown keys, so add `keep = true` to a preset only after
  the server runs this version. ([#217](https://github.com/monocsp/remote_ci_monitor/pull/217))

### Added
- **A job's files can stay on the server and open in any browser: the shelf.** `rcm run --keep`
  (or `keep = true` on a preset, or `rcm keep N` while the job's bundle still exists) copies the
  job's artifacts into a folder on the build machine and prints a link,
  `shelf: http://macmini.local:8787/shelf/412/`. Anyone on the same network or tailnet opens it
  without a token: the job's details, its images (a `.tar.gz` of goldens is unpacked next to
  itself so the pictures show), a file table and a zip of everything. `/shelf/` lists the shelf
  and `/shelf/latest/<preset>?branch=dev` always opens the newest one. An item nobody used for
  `shelf_stale_days` (182) moves to cleanup pending, and one unused for `shelf_delete_days` (365)
  is deleted; opening, downloading or *Restore* starts its clock again. `rcm shelf` lists it from
  the terminal, `rcm shelf get N|URL --output DIR` (or `--latest PRESET`) downloads a kept job's
  files again from any computer without a token and checks each sha256, and `rcm shelf rm N`
  removes an item (admin). `rcm run --keep --no-wait` prints `shelf: <link>` and puts
  `shelf_url` in its JSON, for scripts. Notifications of a kept job carry
  `RCM_SHELF_URL` and a webhook's top-level `shelf_url`; `rcm check` has a `shelf` row (usage
  against `shelf_max_bytes`, warns past 90%, fails when the shelf's disk is missing) and, with
  `--config`, a `local shelf` row that counts folders the database does not know; `rcm gc
  --dry-run` says what the next sweep would do to the shelf. The web UI shows `shelf ↗` under a
  kept job's recent row, a remove button with a token, and a Shelf link in the header. Reading
  the shelf needs no token, so do not put secrets in artifacts. `rcm run --keep` against an older
  server stops before it sends anything.
  ([#220](https://github.com/monocsp/remote_ci_monitor/pull/220),
  [#221](https://github.com/monocsp/remote_ci_monitor/pull/221))

### Changed
- **The web queue's English confidence badge is shorter.** `high · measured n=12` became
  `high · n=12`, and hovering the badge spells it out (`high confidence: median of 12 measured
  runs`). The long badge made the arrival column wider than its fixed 152 px, and every time the
  sample count gained a digit the table re-divided its columns and the rows shifted. The Korean
  badge (`높음 · 최근 12회 기준`) fits and keeps its text; it gets the same tooltip. `rcm top` and
  `rcm eta` still print `measured n=12`.
  ([#212](https://github.com/monocsp/remote_ci_monitor/pull/212))
- **The store skill's candidate helper follows `include`.** `rcm_candidate.py` (installed by
  `rcm-store-connect`) pasted a project's presets at the end of `server.toml`. With presets moved
  to an included file that made a candidate rcm refuses (`preset 'gate' is defined in both`), and
  the candidate, written to a temporary folder, lost its relative include paths (`included file
  not found`). When `server.toml` starts with `include = [...]` and the presets file has the
  same name as an included file (or `--into <entry>` names one), the helper now merges the
  presets into a copy of that file, keeps `server.toml` for the profile, and writes both to a
  candidate folder (`--out` names a new or empty folder there; it never overwrites a file) with
  the other include entries as absolute paths, so `--check` reads the same files. Reading
  `include` needs Python 3.11 or later; an older `python3` stops with that message instead of
  pasting. A name also defined in `server.toml` or another included file stops it with both file
  names; `--check` refuses an `rcm` older than 0.6.0; the next steps it prints are the two copies
  and `rcm reload --dry-run` → `rcm reload`. A `server.toml` without `include` gets
  byte-for-byte the same candidate as before. Projects get it with
  `rcm skills install --into . --force` after upgrading rcm.
  ([#213](https://github.com/monocsp/remote_ci_monitor/pull/213))

### Fixed
- **The client wheel the server hands out now carries the packaged skills.** It shipped only the
  `.py` files under `skills/`, so a client installed from `/client/…whl` printed three of the five
  skills without a description in `rcm skills list`, and `rcm skills install` wrote no `SKILL.md`
  and no shell or TOML template (15 files). The wheel now holds the same files as the release wheel,
  with the same executable bits.
  ([#219](https://github.com/monocsp/remote_ci_monitor/pull/219))
- **A pause now stops a claim that was already on its way.** A local lane or a remote worker
  checked the pause, then went through the load gate, then claimed; a pause, submit and upload
  landing in between started the job while the server was paused, so a deploy that pauses,
  waits for zero running jobs and restarts could turn that job into `lost`. The claim now reads
  the pause in the same transaction and takes nothing while it is set.
  ([#222](https://github.com/monocsp/remote_ci_monitor/pull/222))

## [0.6.1] - 2026-11-19

### Fixed
- **Queue rows no longer jump in the last minutes before midnight.** When a waiting job's
  arrival time fell on the next day, the web queue's arrival column wrote it with the date
  (`Nov 19 · 00:02 · in 12m 24s`) on one line and grew past its fixed width; every update elsewhere
  in the table then re-divided the column widths and the rows shifted. The clock and the relative
  time now wrap onto separate lines inside the column instead.
  ([#209](https://github.com/monocsp/remote_ci_monitor/pull/209))
- **The server no longer drops connections that arrive in a burst.** Its listen backlog was the
  standard library's 5, so a sixth connection arriving before the server accepted the first ones
  could be reset on macOS (the client saw a broken pipe or a connection reset). Workers, web
  pages and several `rcm wait` clients can overlap like this. The backlog is now 128; the number
  of requests handled at once is still `max_concurrent_requests`.
  ([#207](https://github.com/monocsp/remote_ci_monitor/pull/207))
- **`rcm check` no longer fails a preset that sets the variable itself.** A preset that lists
  `JAVA_HOME` in `env_passthrough` and also sets it in `[presets.env]` (the fix this row
  recommends) was still drawn as `JAVA_HOME unset` in `service preset tools`, and the server's
  start line said the same, although the job received the preset's value. A name the preset sets
  now counts as present on the server, and on a remote worker once that worker runs this
  version (an older worker keeps reporting the name; it is shown, and never blocks placement).
  ([#208](https://github.com/monocsp/remote_ci_monitor/pull/208))

## [0.6.0] - 2026-11-18

### Added
- **A new push can clear your older job for the same branch.** A preset with
  `supersede = "waiting"` or `"all"` lets a new job, when it enters the queue, cancel the older
  jobs that ask the same question: same preset, repository, branch and inputs, a different tree or
  commit, the same requester and no one else joined. `waiting` clears only jobs that have not
  started; `all` also stops a running one the usual way (SIGTERM, grace, a remote worker hears it
  in its heartbeat). The cleared job ends `cancelled` with the summary `superseded by #N`, the
  new job takes over a higher priority, and `rcm wait` on the old job exits 2 with one more line,
  `#41 superseded by #57 — rcm wait --job 57`. Queue rows and `GET /jobs/<id>` gain
  `superseded_by` (`schema_version` unchanged); the web page links `#N`. `rcm run --no-supersede`
  (API `"supersede": false`) keeps the older job for one submission. The default is `"off"`, so
  nothing changes until a preset turns it on. A job with no repository name or aimed at one
  machine (`--machine`) neither clears nor is cleared, and on a server with
  `cancel_requires_submission_token = true` supersede is skipped with a warning in the log and in
  `rcm check` (`/api/health` gains `supersede_skipped_presets`).
  ([#203](https://github.com/monocsp/remote_ci_monitor/pull/203))
- **Presets can live in their own files.** `include = ["presets.myproject.toml"]` at the top of
  `server.toml` brings in more `[[presets]]` — relative to the `server.toml` folder, or an absolute
  or `~` path — instead of pasting them in. An included file may hold presets only (`[server]`,
  `[[repos]]`, `[[notify]]`, `[[probes]]` and a nested `include` are refused with the file's name),
  must be owned by the user the server runs as and not writable by group or others, and a preset
  name defined in two files is refused naming both. `rcm reload` re-reads the included files, and
  `rcm check --config` gains a `local presets` row with the count per file. rcm never fetches
  these files: whoever can change one decides what the server runs on the next reload. ([#201](https://github.com/monocsp/remote_ci_monitor/pull/201))
- **`rcm reload --dry-run` shows what a reload would apply and applies nothing.** It names each
  changed preset with the keys that differ — `gate (argv, timeout_seconds)` — never their values,
  and is refused for the same reasons a reload is (`POST /reload` with `{"dry_run": true}`,
  `--json` for the response). The reload response gains `includes` and `presets_changed_keys`,
  and `/api/health` gains `reload_dry_run: true`; the CLI sends a dry run only to a server that
  reports it, since an older server would ignore the body and apply the reload. ([#201](https://github.com/monocsp/remote_ci_monitor/pull/201))

- **Notification hooks get the names of what failed.** A command hook now receives
  `RCM_FAILURES` — the names the job reported with `::rcm::fail::` and its failed steps, in the
  order it printed them, one per line, at most 20 — and `RCM_FAILURE_COUNT` (all of them, `100+`
  when the job reported more than rcm keeps). A `url` hook's JSON body gains `failures`,
  `failure_count` and `failures_truncated` next to `job`. ([#202](https://github.com/monocsp/remote_ci_monitor/pull/202))
- **`rcm check` shows where job links point.** A `public url` row prints the link prefix
  notifications and `rcm run` will use, and warns (without failing) while `[server] public_url`
  is empty. ([#202](https://github.com/monocsp/remote_ci_monitor/pull/202))

### Changed
- **A failed job's summary names what failed instead of saying only `exit 1`.** When the script
  declared a failed step or reported names with `::rcm::fail::`, the summary reads
  `test: x_test.dart +1 more (exit 1)` (first name as its last path segment, cut at 80
  characters) or `analyze failed (exit 1)`; with nothing declared it is still `exit 1`. A timeout
  adds where the job was: `limit 40m (in test)`. A job's own `::rcm::summary::` line still wins.
  `summary_code` stays `exit_code` / `timed_out` — only `summary_args` gains keys (`step`,
  `first`, `more`, `more_truncated`; `last_step`) — and a remote worker's job gets the same
  sentence as a local lane's. The web page and `rcm top` no longer repeat the step after a summary
  that already names it. ([#202](https://github.com/monocsp/remote_ci_monitor/pull/202))

### Fixed
- **A submission no longer joins a job that is being cancelled.** The same preset, inputs and
  tree used to join a job in `cancelling`, so the joiner's `rcm wait` ended with exit 2 for a
  cancel that was not theirs. Such a submission now creates a new job.
  ([#203](https://github.com/monocsp/remote_ci_monitor/pull/203))
- **Job links no longer point at `0.0.0.0`.** With `public_url` empty and `bind = "0.0.0.0"` (or
  `::`), `RCM_URL` and the webhook's job URL were `http://0.0.0.0:8787/...`, which no other
  computer can open. They now use `http://<host>.local:<port>` when the server advertises itself
  over mDNS and `http://<hostname>:<port>` when it does not; a specific `bind` and `public_url`
  work as before, and so does the name a request reached the server under.
  ([#202](https://github.com/monocsp/remote_ci_monitor/pull/202))
- **The web page showed `undefined` as a timed-out job's summary.** It read an argument the server
  never sends; it now draws `limit 40m` from the job's limit like the CLI does.
  ([#202](https://github.com/monocsp/remote_ci_monitor/pull/202))

## [0.5.1] - 2026-11-18

### Fixed
- **A job a remote worker had just claimed is no longer marked `lost`.** The worker takes its
  job list for a heartbeat before sending it; when a lane's claim landed on the server in that
  moment, the heartbeat arrived without the new job and the server closed it as `worker <name>
  restarted without the job`. A job handed out since that worker's previous heartbeat now gets
  one more heartbeat to show up, so a job a worker really forgot is closed one heartbeat (about
  5 s) later than before. Seen as an intermittent CI failure since 2026-10-01.
  ([#197](https://github.com/monocsp/remote_ci_monitor/pull/197))

## [0.5.0] - 2026-11-17

### Breaking changes
- **Database schema v23 — jobs remember which machine ran them and how they were placed.** `jobs`
  gains `placement`, `display_pool`, `target_worker`, `concurrency_scope`, `host_key`,
  `fingerprint_hash` and `sample`, and three tables are added: `machines` (each worker's last
  fingerprint and the one before it, so a change is not missed across a restart), `fingerprints`
  and `machine_checks`. A v22 file is backed up (`rcm.sqlite3.v22.bak`) and migrated on start;
  existing jobs read as `pool` placement on the host that ran them. An older build refuses a v23
  file and points at that backup. `/api/status` `schema_version` is unchanged — keys were only
  added (`server.machines[]`, `server.generation`, `placement`, `display_pool`, `target_worker`,
  `concurrency_scope`, `host_key` and `placement_detail` on queue rows, `placement`, `checks`,
  `concurrency_scope` and `sample` on presets, the estimate source `measured_other` and the reasons
  `no_capable_machine`, `check_failed` and `check_pending`). ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))

### Added
- **A job can go to whichever machine can run it.** A preset with `placement = "any-capable"` is
  no longer tied to one pool: every worker measures its own environment and reports which
  `requires` tools each preset finds, and the job goes to a worker that has them — a worker
  missing a tool never sees it. Busy machines are waited for as usual; when no machine can run it
  the job still queues, `rcm run` prints one line (`gate: no capable machine — mbp: fvm missing ·
  mac2-worker: down`), and the queue row says why with an ETA of `—`. The default stays
  `placement = "pool"`, so existing configs behave as before. Meant for gates and tests: secret
  files never leave the server, so deploy and upload presets stay on their pool. A worker can
  refuse such jobs with `accept_any = false` (the server's own lanes: `local_accept_any`).
  `rcm check`'s `local preset tools` and `service preset tools` rows list such a preset with
  `any machine` and do not fail on a tool this server lacks. ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))
- **Each machine reports an environment fingerprint, and rcm notices when it changes.** `[[probes]]`
  in `server.toml` lists version commands (`xcodebuild -version`, `fvm flutter --version --machine`) that
  every worker runs in its own service environment, at registration and every
  `probe_interval_seconds` (600). A timeout keeps the previous value instead of counting as a
  change. The values are shown on the read routes, so pick commands that print only a version. ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))
- **`checks` — a machine proves a preset works before it gets it.** A preset with
  `checks = ["sim-check"]` goes only to workers where that check preset (which must accept
  `git_ref`; `check_ref` picks the ref) succeeded with the current fingerprint. When a fingerprint
  changes — Xcode updating itself overnight — rcm runs the check on that machine once by itself
  (`auto_checks`), and a red check holds the preset there and says so in `rcm check`,
  `rcm machines` and the web page (`scenario-qa: check_failed (sim-check #3620 · xcode 26.5 →
  27.2)`) instead of letting jobs break silently for days. It never retries a failed check on its
  own: `rcm recheck MACHINE [CHECK…]` (admin) or **Recheck** on the web page runs it again. A
  check that ended without a verdict (lost or cancelled) is not retried either, and says so —
  `check failed` with `did not finish — recheck`, never a silent `check pending`. ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))
- **`rcm machines [--json] [--machine ID]`** lists every worker with its host, pool, lanes,
  fingerprint and how many presets it can run, with the reasons for the rest; `--machine` shows one
  worker's verdict per preset. `GET /api/machines` is the same document. `rcm check` gains a
  `machines` row (environment changes in the last day, failed checks) and a `placement` row (how
  many machines can run each `any-capable` or checked preset now). The web page gets a machines
  table, an `env changed` chip next to the worker pill and the new reasons in "needs attention". ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))
- **`rcm run … --machine ID`** pins a job to one worker — any token for a check preset, an admin
  token for anything else. ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))
- **`concurrency_scope = "pool" | "host" | "global"`** says where a `concurrency_group` applies.
  `"host"` keeps two workers on the same computer — `rcm serve`'s lanes and an `rcm worker` beside
  them — from taking the simulator at once, which the pool-wide default could not. `"pool"`
  remains the default. ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))
- **Estimates per machine.** Medians are kept per host; a host with too few runs borrows the other
  hosts' median at confidence `low` (`measured_other`), and step medians never borrow, so a slower
  machine is not called stuck. The ETA picks the lane where a job would finish first. `sample =
  false` keeps a preset out of the medians (the default for check presets). ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))
- **`rcm init worker`** writes `worker.toml` (`[--server URL|auto] [--pool P] [--lanes N]
  [--name N] [--force]`), and `rcm init worker --service-file PATH` writes a launchd plist or
  systemd unit for it (new examples: `examples/launchd/com.remote-ci-monitor.worker.plist`,
  `examples/systemd/rcm-worker.service`). A worker with `server = "auto"` finds the server over
  mDNS (`server_name` picks one when several advertise) and looks again after 5 connection
  failures in a row. `rcm worker` without `--config` or `--server` reads the file `rcm init worker`
  wrote. `rcm token add NAME --worker` prints the command to run on the worker, and
  `rcm worker --check` adds `fingerprint` and `presets` rows. ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))
- `examples/server.toml` has a commented Flutter block: probes, a `sim-check` check preset, an
  `any-capable` gate with `concurrency_scope = "host"` and a preset with `checks`. The
  `rcm-gate-connect` skill no longer needs `rcm-store-connect` first and asks about `placement`,
  `checks` and `concurrency_scope`. ([#191](https://github.com/monocsp/remote_ci_monitor/pull/191))

### Changed
- **A cut-off name on the web page opens in full when you tap it.** Job names, machine and host
  names, worker pills and other text cut to fit a column open a small box with the whole text and a
  **Copy** button on a tap, a click or Enter; tapping again, tapping elsewhere or Escape closes it.
  This works on a phone, which has no hover. Long names are cut in the middle
  (`build-farm-mac…closet-22`), so names that share a long prefix still differ at the end. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))
- The worker strip in the header stays one line: when it overflows it scrolls sideways (arrow keys
  too) and a fixed `+N` badge counts the pills out of view — red when one of them is down or held —
  and lists them on a tap. When remote workers stop answering, the banner says how many
  (`2 workers unreachable — …`) and the names are behind **Show names**. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))
- After **and N more** opens a long queue, **show fewer** folds it back. On a desktop the queue's column
  headings stay at the top of the screen while you scroll. An expanded waiting row with many machines first
  counts them by verdict (`12 missing tools · 9 check failed · 3 down`), lists five, and hides the
  rest behind **show N more**, which the browser remembers per job. An expanded recent failure
  shows its failed names one per line (eight, then `+N more`), the server's summary in four lines
  with **show all**, and **open log**; a summary the row already shows in full is not repeated.
  The machines table's checks cell starts with the verdict, the check and the job
  (`failed · sim-check · #3620`), and the job number opens that job's log. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))
- On a phone, queue cards label the three fields that are easy to mix up: status, who requested
  it and the expected finish. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))
- Clearer Korean wording on the web page: `확인이 필요한 작업이 없습니다` instead of `모두 정상입니다`,
  `완료 예상` instead of `종료` for an ETA, `실행 가능한 머신 없음`, `머신 점검 실패`, `대기열 N번째`,
  `빈 레인까지 5m`, `시스템 부하` for the load average and `10초마다 확인` while polling. In English,
  "needs attention" now says `Nothing needs a look` instead of `Everything is fine`. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))

### Fixed
- **Long text no longer pushes the web page sideways.** A job name with no spaces, a long requester,
  a 300-character summary, a long machine, host or pool name, or a long link label stays inside its
  column on a phone and at desktop width: names are cut to one line with the full text on a tap,
  sentences are held to a fixed number of lines. Before, a 130-character name widened a phone page
  to 1064 px and a recent row pushed a desktop page to 2576 px. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))
- **Rows no longer jump when the page updates.** A waiting reason always takes two lines, an expanded
  row's step line is one line whatever the step is called, the worker pills sit in one strip that
  keeps the header on the same rows as lanes go busy and idle, a host card's lines stay one line
  each as its five-second samples change, and the live button keeps its width as its seconds tick —
  so a changing reason, a new step, a finished job or the clock no longer moves everything below it. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))
- A name that fits is no longer cut by a fraction of a pixel: `macmini` showed as `macmi…`, a job's
  time as `6m 2…`, and the end of a middle-cut name (`name-that-go…`). In the recent list, a job
  from another pool keeps its pool chip readable: it moves to the line under the name when the two
  do not fit, instead of turning the whole name cell into `gate …`. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))
- The machines table keeps its column widths with a long name, fingerprint or check list, and a host
  card's name, meters and process line stay inside the card. Disks of 1 TB and more read in TB. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))
- **The Store tab holds its boxes** with long secret names, long validation errors, long file names,
  a missing screenshot, a 300-character commit or an 80-character version name. The save badge and
  the character counter keep their size as they change, and on a phone its text fields no longer make
  iOS zoom in and push the page sideways. ([#192](https://github.com/monocsp/remote_ci_monitor/pull/192))

## [0.4.4] - 2026-11-11

### Added
- **`rcm check` now asks the server what the job's environment really looks like.** A new
  `service preset tools` row reports, per preset, the `requires` entries the job's `PATH` cannot
  reach and the `env_passthrough` names the service's environment does not have — measured by the
  server in its own environment when it starts, not in your shell. The old `local preset tools`
  row stays and still says it speaks only for this shell. The server logs the same answer at start
  as `preset env`, naming the preset. `/api/health` carries it as `preset_env`; a server too old to
  send it draws no row. ([#186](https://github.com/monocsp/remote_ci_monitor/pull/186))
- **`rcm reload` re-reads the config file without a restart.** A restart marks every job running
  in a local lane `lost`; adding or editing a preset no longer costs that. The server swaps in the
  new `[[presets]]` and `[[repos]]` and prints what moved by name. `POST /reload` (admin) works
  from any machine, and `SIGHUP` works on the build machine. Sections that long-lived threads read
  once at start — `[server]`, `[estimate]`, `[host]`, `[display]`, `[[notify]]` — still need a
  restart: if one of them changed, the whole reload is refused and names it rather than applying
  half the file. A config that does not parse changes nothing. A reload also re-measures what the
  job environment looks like, so the `service preset tools` row answers for the presets you just
  loaded. ([#187](https://github.com/monocsp/remote_ci_monitor/pull/187))

## [0.4.3] - 2026-10-27

### Breaking changes
- **Database schema v22 — a job can carry a link.** Two columns, `link_url` and `link_label`, are
  added to `jobs`. A v21 file is backed up (`rcm.sqlite3.v21.bak`) and migrated on start; jobs that
  were already there have no link. An older build refuses a v22 file and points at that backup.
  `/api/status` `schema_version` is unchanged — keys were only added. ([#183](https://github.com/monocsp/remote_ci_monitor/pull/183))

### Added
- **A job can link to the page it is about, such as its pull request.** `rcm run … --link URL
  [--link-label TEXT]` (or `link: {"url", "label"}` in the `POST /jobs` body) attaches one
  `http://` or `https://` address to the job, and the web UI shows it right after the job's name
  in the queue, in the recent list and in the log drawer's header — `PR #816 ↗`, opening in a new
  tab. rcm does not know what the page is; the caller does. The label is at most 40 characters
  (without one the chip shows the address's host and the end of its path), the address at most
  500, and anything else is refused with 400 (`rcm run` stops with exit 2 before it sends
  anything). The chip stays on one line and is cut with an ellipsis, so a long label never makes a
  queue row taller. A submission that joins an existing job keeps that job's link. Jobs carry
  `link` (`{"url", "label"}` or `null`) in `/jobs/<id>`, the queue rows and the recent list.
  A wrapper can test for support with `rcm run --help | grep -q -- --link-label`; an older server
  ignores the field and the job is queued without a link. ([#183](https://github.com/monocsp/remote_ci_monitor/pull/183))

### Fixed
- **A running row in the queue no longer grows and shrinks as its step changes.** The "now" line
  under the reason (`step 3/86 <name> 1m 02s`) was free text, so a long step name — a project's gate
  names steps like `QA batch harness self-check (qa-batch · qa-defect-loop)` — wrapped onto two or
  three lines and the row jumped every time the step changed. The step name now stays on one line
  and is cut with an ellipsis (the full name is in its tooltip), the elapsed time beside it always
  stays visible, and a long name can no longer widen the reason column and push the table sideways.
  `tests/test_web_layout.py` locks it at 390 and 1240 px in both languages. ([#181](https://github.com/monocsp/remote_ci_monitor/pull/181))

## [0.4.2] - 2026-10-14

A repository's git access no longer depends on which `gh` account is active on the build machine.

### Added
- **A repository can carry its own credential.** `[[repos]]` takes `token_file`, a file holding a
  token that can read that repository. Every network git call for it — resolving the ref at submit
  time, fetching into the mirror, the Store tab's fetch — uses that file and nothing else, so it no
  longer depends on which `gh` account is active on the build machine. That dependency is what
  broke submissions on 2026-10-14: the active account was switched for another project, the
  private repository came back as `Repository not found`, and every `git_ref` gate was refused
  before it reached the queue while the commit statuses — posted with a token file — kept working.
  The token never passes through rcm; only the path reaches git. `https://` URLs only. A missing
  file fails that repository's jobs with a plain message instead of a git error, and the server
  still starts.

## [0.4.1] - 2026-10-01

### Fixed
- **The release driver's self-test no longer fails at random, and the driver no longer calls a
  preset missing when it is there.** Under `set -o pipefail`, `… | grep -q` closes the pipe as
  soon as it finds its line; a command that is still writing then dies of SIGPIPE and the
  pipeline fails although the line was found. `rcm-release-driver`'s `--selftest` failed this way
  8 times in 30 runs, 42 in 100 under load (`--status must print stages: even without a name`);
  now 0. The same shape is gone from the rest of the skill templates and from
  `scripts/smoke_install.sh`: the driver's `preflight_remote` could answer «preset '…' is not on
  the server» once the preset list outgrew a pipe buffer — it now reads the list once instead of
  once per preset, and says «could not list the presets on the server» when it cannot — and
  `gate_wrapper.sh` could silently drop a step marker. Projects that copied the skills get the fix
  with `rcm skills install --into . --force` after upgrading rcm.
  ([#175](https://github.com/monocsp/remote_ci_monitor/pull/175))

## [0.4.0] - 2026-09-20

The Store tab is **version-centred** now. It opens on a list of versions instead of four status
rows; «New version» asks only for the version names; a version has a page of its own where the
previous version's copy is filled in and editable; and one bottom sheet on that page carries the
progress, what is still missing, and the only **Submit for review** button in the product. The
entries below follow that path from the screen down to the contract a project provides.

### Breaking changes
- **Database schema v21 — the server keeps store version drafts now.** A new `versions` table
  holds one row per «new version»: the two store version names, its state, the prefilled and the
  edited listing, and the jobs and driver round it is linked to (v21 adds that row's
  `upload_job_id` column). A v19 file is backed up (`rcm.sqlite3.v19.bak`) and migrated on start,
  and an older build refuses a v21 file and points at that backup — so **upgrade the server before
  the workers**. `rcm gc` and the retention sweeps never touch the new table; drafts are cleared by
  their own expiry rule instead (`version_ttl_hours`, below).
  ([#160](https://github.com/monocsp/remote_ci_monitor/pull/160),
  [#164](https://github.com/monocsp/remote_ci_monitor/pull/164))

### Added
- **The Store tab opens on a version list, and «new version» is one dialog.** `#/store/<repo>` is
  the list of versions now: a one-line status strip (credentials · source · store · blockers, red
  as soon as one of them is, and a link to the detail), «+ New version», every open draft with its
  state, age, edited-field count, whether a build exists and whether it has expired, then the live
  version and the last 20 submitted ones. The four rows (setup · source · build · store) moved to
  `#/store/<repo>/status`, which is otherwise the tab as it was, and a single version now has its
  own address, `#/store/<repo>/v/<id>`. «+ New version» asks only for the version names: it fills
  in the server's hints (the live name with its last number bumped), shows a checkbox and a field
  for each store the plan knows about, keeps «Create» closed — with the reason under the field —
  until a name looks like `major.minor.patch` and beats the live one, leaves an unchecked store
  out of the request, and answers 409 `version_exists` with a link to the draft that already has
  that name. A draft's row says what is happening to it by name, not in a tooltip: «creating ·
  job #n» while its create job runs, «running · release round #12 · upload job #650» while
  something holds it, «deleting in the store · job #88» from the moment «Discard» is confirmed for
  a draft with an App Store version, «expired — a person has to clear it», or the failure reason.
  A failed draft offers «Create again» under the same name. Opening a version address before the
  setup gate is complete sends you to the settings screen and brings you back to it once the gate
  opens. ([#166](https://github.com/monocsp/remote_ci_monitor/pull/166);
  the row naming what holds it and its «deleting in the store» line came with
  [#168](https://github.com/monocsp/remote_ci_monitor/pull/168), and a failed or expired row
  keeping its own colour while a round runs with
  [#170](https://github.com/monocsp/remote_ci_monitor/pull/170))
- **The version page is where you edit the previous version's copy.** `#/store/<repo>/v/<id>`
  draws the two stores side by side — App Store · iOS and Google Play · Android, in the same group
  order the review panel uses — with every copy field as an editable control filled in from the
  previous version. A field says which value it is showing: «same as the previous version», «your
  edit», «from the file» when only `store/` knows it, or empty. It carries its character counter
  against the store's own limit, gets a «changed» chip as soon as it differs from the prefill, and
  a «Revert» that puts the previous value back. An edit debounces 800 ms and sends
  `PUT …/release/versions/<id>/listing` with **only the keys that changed**; the page shows
  «saving…», «autosaved · n s ago», or the server's refusal with a «Save again» that resends the
  same body — and the text you typed stays on screen either way, including when the token
  disappears mid-edit. A value over the store's limit is still saved and the counter turns red:
  the store has the last word, not rcm. Screenshots and graphics are shown, not editable, and say
  so — rcm does not touch screenshot files — and the build, release-settings, review-information
  and app-content blocks stay read-only, drawn by the same code as the review panel. Without an
  admin token, or on a submitted or discarded draft, every field is read-only and one sentence
  says why. The five-second poll on `GET …/release/versions/<id>` — that route only, the one that
  runs no subprocess — keeps running while the page is open, and when it brings an edit made in
  another browser the page marks those fields «changed elsewhere»: a field you have typed in keeps
  your text, one you have not takes theirs.
  ([#167](https://github.com/monocsp/remote_ci_monitor/pull/167))
- **The version page carries a bottom sheet: progress, what is left, and «Submit for review».**
  `#/store/<repo>/v/<id>` now ends in a sticky sheet — and only that page has one. Collapsed it
  shows the version, one status line and the submit button, and **while a round, a build or a
  submission is in flight it also shows the bar and how far along**, in that one line. The line
  answers the question the state asks: «3 left before review · No build yet» while editing, «S5
  scenario QA · stage 7 of 10 · 66% · elapsed 38m · finishes 21:40» while running, «ready to
  submit · review plan 4m ago · build 181» when it is, «submitted 21:52 · waiting for review»
  after that. Expanded it adds the bar, the stage chips — `V S0…S8` when the profile declares a
  driver, this round's jobs when it does not — the basis in words, and two columns: «Left before
  review» and «Different from the previous version». Every line in the first column names the
  place that fixes it and goes there when clicked: a field that is over the store limit scrolls
  to and focuses that field, a stale plan goes to the status screen. The order is fixed — build,
  round running, review plan, build number, managed publishing, listing, skill and driver
  warnings, release type — so the first line is always the most important one. The submit
  conditions moved here whole: the store checkboxes, the per-submission managed-publishing check
  (never remembered, never pre-ticked), the auto/typed build-number toggle and its field, which
  still only ever accepts the plan's own number. Under them the sheet says what it is about to
  send, repeats that approval is not a release, and shows the store's answer after a submission.
  The request carries `version_id` and the draft's own version name. Open or closed is remembered
  per repository. The sheet reads what the version detail already gives it; the driver view, which
  runs `--status` on the build machine, is fetched on its own 15-second timer and only when the
  profile declares a driver.
  ([#168](https://github.com/monocsp/remote_ci_monitor/pull/168))
- **Store version drafts expire on their own, and `rcm release` makes one from a terminal.** The
  retention sweep — on its usual cycle and once at server start — now also looks at the version
  drafts. A draft nobody has touched is discarded once `version_ttl_hours` (default 24) have
  passed, down the very route the «discard» button uses, so the App Store version is deleted
  through a `mode = delete` job when the profile has a `version` preset and the row is simply
  closed when it does not. A draft that *was* edited is never deleted automatically: it is only
  marked as expired, with one line in the server log, and stays until a person discards it.
  Submitted versions, drafts still being created and drafts whose round is running are left alone,
  and a delete job is submitted at most once per draft.
  New command `rcm release`: `new` asks only for the version names — enter takes the server's
  hint, `-` skips that store, `--yes` takes both hints — then prints the new draft, its state and
  the address of its version page; `list`, `delete <id>` and `open <id>` are the rest. `rcm check`
  also warns now when the `version` preset's `mode` input cannot take `create` and `delete`, which
  used to surface only as a 400 at submit time.
  ([#162](https://github.com/monocsp/remote_ci_monitor/pull/162))
- **Store version drafts: the server routes.** `GET /api/repos/<repo>/release/versions` answers
  the live version names and the next-version hints read from the latest plan, the open drafts and
  the last 20 submitted ones; `POST` opens a draft (202 with a `mode = create` job when the
  profile has a `version` preset, 201 straight into `editing` when it does not) after checking
  that a name looks like `major.minor.patch`, is greater than the live one and is not already
  taken by an open draft (409 `version_exists`). `GET …/versions/<id>` is what one version page
  needs in one request — the row, the prefilled and the edited listing, their diff and the release
  view — `PUT …/versions/<id>/listing` saves one field at a time (allowed keys only, 16 KB each),
  `GET …/versions/<id>/diff` lists what changed, and `DELETE …/versions/<id>` discards a draft,
  deleting the App Store version through a `mode = delete` job when there is one. A finished job
  updates its row by itself, and a server restart re-applies the hook for a job that finished
  while it was down. ([#160](https://github.com/monocsp/remote_ci_monitor/pull/160))
- **`version_id` on plan, review, upload and start.** These take the draft's number instead of a
  typed `build_name` (a `build_name` that disagrees is 400 `build_name_mismatch`). review and
  upload carry the edited listing as `listing_json` when it differs from the prefill, and the
  Android name as `build_name_android` when the two stores get different names; a preset that
  declares neither input is refused (409 `listing_json_unsupported` / `split_version_unsupported`)
  instead of quietly dropping the edit or shipping one name to both stores. `start` passes
  `--version-id` to the driver and links the round to the draft, so `confirm`, `abort` and `retry`
  stay on the same version. ([#160](https://github.com/monocsp/remote_ci_monitor/pull/160))
- **Release contract: the `version` role.** A project may name a `version` preset
  (`[repos.<name>.release.presets] version = …`) whose `mode` input takes `prefill`, `create` and
  `delete` and **defaults to `prefill`**, the read-only one; rcm itself only ever sends `create`
  and `delete`, with `ios_version`, `android_version` and `asc_version_id`. It writes
  `version.json` (create · delete) and `prefill.json` (prefill · create), exit `3` = already
  exists, `4` = not deletable. `rcm check` fails when the preset lacks those inputs or its `mode`
  does not default to `prefill`, and warns when the `review` / `upload` preset has no
  `listing_json` input. New profile key `version_ttl_hours` (default 24, integer ≥ 1). `plan.json`
  may carry `store.play.production_name` and `next_version_hint`; the driver takes
  `--version-id <id>` (stage `V`).
  ([#159](https://github.com/monocsp/remote_ci_monitor/pull/159))
- **Release contract: two store version names.** One round may ship a different version name to
  each store (App Store 1.1.1 · Google Play 1.0.1), because the live names have drifted apart. rcm
  sends `build_name` as the representative name and adds the new optional input
  `build_name_android` to the `review` / `upload` presets only when the two differ; `rcm check`
  warns when a preset does not declare it, and a round with two names is refused (409
  `split_version_unsupported`) rather than built under one. `{version}` in `tag` is the shared
  name, or the two joined with `+` (`prod/1.1.1+1.0.1-181`); in `listing.release_notes` it is the
  iOS name, falling back to the Android one. `release_upload.sh` / `release_review.sh` read
  `RCM_INPUT_BUILD_NAME_ANDROID` and hand each store its own name through `platform_build_name`.
  ([#159](https://github.com/monocsp/remote_ci_monitor/pull/159))
- **Skills: `release_version.sh` and `listing_json`.** `rcm-store-connect` ships a fourth
  skeleton (prefill from the live listing or the `store/` files, create / delete an App Store
  version, `--selftest`), the `release-version` preset, the `version` profile line, and
  `rcm_contract.py` kinds `version` / `prefill`. `release_review.sh` / `release_upload.sh` read
  `RCM_INPUT_LISTING_JSON`, write `listing.json`, hand its path to the store hooks and echo its
  fields in the review-plan preview; an adopted script gets only that handling added.
  `rcm-release-driver` resolves the build name from rcm's version row with `--version-id`.
  ([#159](https://github.com/monocsp/remote_ci_monitor/pull/159))

### Removed
- **The big release bar at the top of the Store tab, and every submit control outside the bottom
  sheet.** The bar said the same thing the sheet now says, in a worse place. The review panel keeps
  only its two read-only store sections plus «Validate listing» and «Plan review» — no submit
  button, no checkboxes, no build-number box, on `#/store/<repo>/status` either — so there is one
  place to submit a version and one place that says why it is not open yet.
  ([#168](https://github.com/monocsp/remote_ci_monitor/pull/168))

### Fixed
- **The bottom sheet's bar no longer claims what the same screen denies, and the forbidden-button
  check is pinned to identity rather than wording.** The bar used to hard-code 99 % with the basis
  «the build is up — only the review submission is left» as soon as a bundle's `upload.json` said
  `status: "success"`, **without ever looking at the upload job's own state**: with that job
  `failed`, «Left before review» read «upload #3 failed — the build did not go up» while the bar
  right under it insisted the build had. A percentage is now shown only when the denominator was
  **declared in advance** — the driver's `V S0…S8` — and then the basis names it («10 declared
  stages»); without a driver the stage list is «the jobs that have run so far», a denominator that
  grows, so the bar is hatched and carries a sentence instead of an invented number. The sentence
  about the build being up needs both the document and the job state to agree. The test that
  guards this product's one hard rule — no release, publish or rollout button on any screen — was
  itself leaking: it exempted anything whose text matched `managed publishing`, which is the phrase
  a real publish control is most likely to carry, so injected `Publish now (managed publishing)`,
  `Managed publishing: Publish to production`, `Start rollout — managed publishing` and
  «관리형 게시로 지금 게시» all walked through, Korean words were missing from the pattern
  altogether, and the queue's job-input chip (`play_managed_publishing=confirmed-on`, an input
  *name* shown as text) made it non-empty on every live page. The exemption is now by identity —
  the sheet's «Left before review» rows (`data-sheet-fix`, which only scroll and focus) and that
  queue chip (`data-inputs`) — the pattern carries the Korean words, and a new test injects ten
  labels and proves every one is caught.
  ([#170](https://github.com/monocsp/remote_ci_monitor/pull/170))
- **The sticky sheet stays on screen at the bottom of the page, and its header is always
  reachable.** The space reserved for the sheet was `padding-bottom` on the sheet's own container,
  but a sticky element cannot descend into its containing block's padding, so at the bottom of the
  page the sheet was pushed up out of view (measured `sheetTop` −506 at 1280×900, and entirely
  off-screen at 390×844) whenever it was expanded. The reservation now sits on a sibling of the
  sheet, and the sheet as a whole is capped to the viewport so a panel taller than the screen can
  no longer push its own header — and its «Collapse» button — above the top edge.
  ([#170](https://github.com/monocsp/remote_ci_monitor/pull/170))
- **«submitted HH:MM» is the time the review job finished, and «uploaded HH:MM» appears at all.**
  Both read `finished_at` off the role entry, a key the server has never sent (`role_entry`
  carries `{job_id, state, doc}`), so the submitted line silently fell back to the draft's last
  edit — a review that finished at 22:35 was shown as «submitted 01:47» — and the build row's
  upload clock never rendered. Both now look the job up in `release.jobs[]`, and show «—» when it
  is not there. The web test stubs supplied that key although the server does not; they now match
  what the server actually returns.
  ([#170](https://github.com/monocsp/remote_ci_monitor/pull/170))
- **Smaller things the sheet and the version page were getting wrong.** «Left before review» put a
  warning (Google Play has no graphics) ahead of blocking entries, and the collapsed header named
  it while something blocking was unresolved — warnings now sort after blockers and the header
  always names the first blocking line. A `failed` draft's header names the failure reason instead
  of the first remaining item, and a running round no longer hides a row's own `failed` or
  `expired`. The graphics fix-link takes focus when clicked instead of only scrolling. A refusal
  whose body is not JSON — an HTML error page — is reported as its status code rather than 500
  characters of markup in the save badge, and any other message is capped. The «from the file»
  fallback asks for the draft's own version instead of the plan's, so a 1.2.0 draft no longer
  shows 1.1.1's release notes. The screenshot chip says what is true — rcm does not touch
  screenshots — instead of asserting sameness it never measured. «Your text is still here» now
  says what it actually protects: the fields you have typed in. Korean picks its particle in two
  more places (`이라/라`, `으로/로`, the latter reading a final ㄹ as open), and English counts to
  one («1 edited field»).
  ([#170](https://github.com/monocsp/remote_ci_monitor/pull/170))
- **`GET …/release/driver` no longer runs the driver once per poll.** Each request spawned
  `--status` on the build machine one for one — measured 7 requests and 7 process runs over 96
  seconds, four a minute per open tab, multiplied by tabs and by people. That one subprocess is
  now remembered for 20 seconds per repository, driver checkout SHA, `build_name`, round id,
  running flag and exit code, so a remembered answer can never outlive the round it describes;
  everything else in the response (the row, the log tail, the plan number) is still read fresh,
  and the page's 15-second timer is unchanged.
  ([#170](https://github.com/monocsp/remote_ci_monitor/pull/170))
- **A draft cannot be discarded while its upload is in flight, a failed draft no longer holds its
  name for ever, and the version detail is cheap enough to poll.** `POST …/release/upload` with
  `mode = upload` now links its job to the draft and holds the row in `running` until that job
  ends, the way `review` and `start` already did, so «discard» answers 409 `version_running`
  instead of firing a job that deletes the App Store version rcm is uploading to; a
  `mode = rehearsal` job writes nothing to a store and still leaves the draft open. Three things
  can hold a draft now — a review job, an `upload` job and a driver round — and whichever finishes
  first no longer hands the row back: it stays `running` until the last one ends, so a manual job
  that finishes mid-round can no longer reopen «discard» while the round is still uploading. A
  round or a job that is simply gone never pins a row: the same check closes dead rounds first,
  and a restart settles anything left behind. A draft whose create job
  failed no longer counts against `version_exists` — the store has nothing under that name, so the
  same name can be typed again — and the expiry sweep now discards such a draft too, locally and
  never through a store delete job. `GET …/release/versions/<id>` no longer carries `driver` and
  `listing`: it ran three subprocesses per request while the page polls it every five seconds.
  Those two documents keep their own routes, `GET …/release/driver` and `GET …/release/listing`,
  and the listing route now remembers its answer for 30 seconds per repository, checkout SHA and
  `build_name`. ([#164](https://github.com/monocsp/remote_ci_monitor/pull/164))
- **A request refused before its body was read no longer derails the next request on the same
  connection.** A body-carrying request answered 401 left the keep-alive connection parked in the
  middle of that body, so the next request on the socket was parsed starting inside the leftover
  bytes: a raw-socket check sent `PUT …/release/versions/2/listing` with a 28 byte body, got its
  401, and the `GET /api/health` that followed on the same connection came back
  `501 Unsupported method ('{"ios":{"subtitle":"abcde"}}GET')`. In a browser this is a token that
  dies mid-edit — the save fails with a clean 401, and «다시 저장» answers with a 400 or an HTML
  error page instead of another 401. The server now consumes a declared request body before it
  answers, whatever the status, so no early return can leave a connection mid-body; a body it
  cannot swallow — chunked, or larger than 1 MB — is still refused without reading a byte and
  closes the connection instead. The 401, 403, 411, 413 and 415 answers are otherwise unchanged.
  ([#169](https://github.com/monocsp/remote_ci_monitor/pull/169))
- **The plan now reports the live Android version name.** `store.play.production_name` and
  `next_version_hint` were in the contract but in no skill, so a project connected by
  `/rcm-store-connect` never emitted them and rcm never learned the Play live name — the «new
  version» dialog's Android hint and the version list's Play column were always empty. The
  `store_snapshot()` skeleton in `release_plan.sh` now asks for both live version names by name
  and carries an optional `next_version_hint` into `plan.json` (and omits it cleanly when the
  hook does not give one); the skill's artifact description and its verification step say why
  the names matter. ([#161](https://github.com/monocsp/remote_ci_monitor/pull/161))
- **A driver that does not know the `V` stage is no longer handed `--version-id`.** `--status`
  now always prints one `stages: V S0 … S8` line — with `--version-id`, with `--build-name`, and
  with neither — and rcm reads it before it starts a round: a driver whose list has no `V`, or
  that prints no such line at all, is called the old way with `--build-name` only, under the name
  rcm already read from the version row. Before this, a `version_id` request killed an older
  driver with `unknown argument` and exit 2, which already means «needs the build number» and
  «environment blocked», so nothing could tell the cases apart. `GET …/release/driver` carries
  the answer as `stages` and `knows_version_stage` for the page to say «this driver does not know
  the V stage — re-run `/rcm-release-driver`».
  ([#161](https://github.com/monocsp/remote_ci_monitor/pull/161))
- **One stage list, not two.** `release_check.py`'s `STAGES` was a dead constant that disagreed
  with what the driver's `--status` printed (it had no `S2`). The list now lives once, in
  `DRIVER_STAGES`; `STAGES` is derived from it, the new `release_check.py stages` prints it, and
  the driver's `stages:` line is that output verbatim.
  ([#161](https://github.com/monocsp/remote_ci_monitor/pull/161))
- **The status screen no longer describes a button it does not have, and one Korean message
  says 「작업」 like the rest.** `#/store/<repo>/status` still printed «Submit opens after a green
  plan …» under the review panel although submitting moved to the version page's bottom sheet; it
  now says where submitting lives. A git-failure message rendered 「잡 로그를 보라」 while its
  sibling one line below said 「작업 로그를 보라」. The Korean-wording check missed it because it
  rendered every message with one fixed argument set, so a message that branches on its arguments
  was only ever checked on one branch; it now renders each branch.
  ([#172](https://github.com/monocsp/remote_ci_monitor/pull/172))

## [0.3.3] - 2026-09-18

### Fixed
- **Store tab: the top release bar was always full.** Its fill width was an inline `style`
  attribute, which the page's Content-Security-Policy (`style-src 'self'`) drops; the fill now
  goes through the same `data-fill` pass as every other bar. While only a release job runs (no
  driver round) the bar's detail no longer talks about «0 of 9 stages» and no longer says
  «elapsed 0s» — it names the job, its own counter and the elapsed time from the queue row.
  ([#156](https://github.com/monocsp/remote_ci_monitor/pull/156))
- **Store tab: listing preview in table form is read.** Besides `key: value`, a preview line
  shaped `key   12자   value` (two or more spaces, an optional character count) under a section
  header such as `iOS (ko)` / `Android (ko-KR)` is a field; `name` is the title, `(비어 있음)`
  is empty. Lines that are not a known field stay under «other preview lines».
  ([#156](https://github.com/monocsp/remote_ci_monitor/pull/156))
- **Store tab: the Build · upload checklist shows this round only.** Jobs before the latest
  plan job fold into «earlier jobs · n». ([#156](https://github.com/monocsp/remote_ci_monitor/pull/156))
- **Store tab: `--status` gets `--build-name`.** The driver view passes the build name of the
  latest run or plan, so a driver that asks «which version?» (exit 2) answers instead.
  ([#156](https://github.com/monocsp/remote_ci_monitor/pull/156))

## [0.3.2] - 2026-09-18

### Added
- **Store tab: a big release bar at the top of the page while a round runs.** Version and build
  number in the title size, the current stage (`S5 scenario QA · stage 6 of 9`), the overall
  percentage (9 declared stages of equal weight, plus the running job's own progress inside its
  stage; capped at 99 until the round is done), the «Now:» line, elapsed time and the expected
  finish. Hovering the bar (or focusing it) shows the whole detail — stages done, current stage,
  the job's own counter, elapsed, finish, and the basis — and the same text is the bar's `title`
  and `aria-valuetext`. Colours follow the rows: blue running, ochre when a person's turn or store
  drift, purple when the result is unknown, red when failed. With no driver in the profile the bar
  belongs to the running release job alone. ([#153](https://github.com/monocsp/remote_ci_monitor/pull/153))
- **`[repos.<name>.release.listing] ref`** — the branch the store copy (preview, diff, release
  notes, screenshots, validate) is read from; default `default_branch`. A project that ships
  `dev → main` keeps the copy it is about to ship on `dev`, so it sets `ref = "dev"` and the
  review panel says «from dev @ sha». ([#153](https://github.com/monocsp/remote_ci_monitor/pull/153))

### Changed
- **Web: one type scale.** Five text styles — title 18/600 (page heading, the release bar's
  version), subtitle 14/600 (row, section and dialog headings), body 13/400, caption 12/400
  (`.sub`, footers, basis lines) and label 11.5/600 (column heads, `dt`, small headings) — as
  `--t-*` tokens on `:root`; the body went from 14 to 13 px and every heading and label now uses a
  token instead of its own size. ([#153](https://github.com/monocsp/remote_ci_monitor/pull/153))
- **Store tab: a «Build number: Auto (from the stores) · Type it myself» toggle.** The review
  panel and the Start form share it; the default comes from the profile's `build_number_policy`
  (`auto` → Auto, `manual` → Type it myself) and a click changes it for this page only. In Auto
  the page shows the plan's next build number (the number the plan read from App Store Connect
  and Google Play) instead of an input, **Submit for review** and the S2 **Confirm** open without
  typing, and the request carries `confirm_build_number: "auto"` (review, upload) or
  `build_number: "auto"` (driver confirm); the server fills in the plan's `n` itself. A round
  started with `build_number: "auto"` continues by itself when the driver stops at S2 with a
  `plan: N` line — the server re-runs it with `--confirm-build-number N` and the ledger row says
  `started_by: "<who> (auto)"`. Auto never invents a number: no plan, a stale plan, a blocked
  plan or a plan without `n` refuse exactly as before (409 `plan_required` / `plan_stale` /
  `build_number_mismatch`). Type it myself is unchanged. Database schema **v19** adds
  `releases.auto_n` (a v18 file is backed up and migrated on start). ([#152](https://github.com/monocsp/remote_ci_monitor/pull/152))

## [0.3.1] - 2026-09-17

### Fixed
- **Store tab, first use: «Refresh (release-plan)» asks for the version instead of failing
  silently.** With no plan yet the page sent `build_name: ""`; the server answered 400
  `build_name is required` and the message sat in the body of the folded grey Store row, so the
  click looked like nothing happened. Now, when no build name is known, the button opens a
  «Store snapshot for which version?» dialog (`major.minor.patch`, prefilled from the newest
  `prod/<version>-<build>` tag on the GitHub card, else the last plan's build name) and sends
  `{build_name, ref}` on Go; when the version is known the one-click refresh stays and a small
  «…for another version» button opens the same dialog. A refused plan call is now written in red
  in the Store row **head** and opens the row for that render, and a refused review call opens the
  review panel and repeats the code in its head.

## [0.3.0] - 2026-09-17

### Added
- **Store tab server API, part 2: the release routes and the driver.** Under
  `/api/repos/<repo>/release/…` the server now turns the profile into actions. `GET …/release`
  is the state of the release view — the latest job per role (`plan`, `review.plan`,
  `review.result`, `upload`) with the artifact document (`plan.json`, `review-plan.json`,
  `review.json`, `upload.json`) read from the job's bundle, its age and whether it is stale, plus
  the role presets' jobs newest first. `POST …/release/plan`, `…/review` and `…/upload` submit the
  role presets through the normal job path with exactly the contract's inputs; the irreversible
  modes (`review mode=submit`, `upload mode=upload`) need an admin token and the server itself
  refuses them without a fresh succeeded plan, a typed build number equal to the plan's `n`, a
  succeeded and unblocked review plan, and — for Android — `play_managed_publishing =
  confirmed-on` in that very request (409 `review_plan_required` / `review_plan_stale` /
  `review_plan_blocked` / `managed_publishing_unconfirmed` / `plan_required` / `plan_stale` /
  `build_number_mismatch`; a preset that declares `automatic_release`, `rollout` or
  `release_status` is refused with `unsafe_preset`). `GET …/release/listing` runs the profile's
  preview and diff commands in a checkout of `default_branch` from the mirror and lists release
  notes and screenshots (`…/listing/file?path=` serves one; `POST …/listing/validate` runs the
  validate command); `GET …/release/github` reads the last commits and release tags from the
  mirror (pull requests are `null` for now). When the profile names a `driver`, `POST
  …/release/start` runs it detached in its own checkout with the job environment, `RCM_SERVER`
  and a client token minted for that run and revoked when it ends; `…/confirm` forwards the build
  number a person typed only when it equals the log's last `plan: N = <n>`, `…/abort` and
  `…/retry` pass the flags, and `GET …/release/driver` shows the run, the log tail, `plan_n` and
  `--status`. Runs are recorded in a new `releases` table — database schema **v18** (a `v17`
  backup is written first, and older builds refuse the file); `rcm gc` leaves that table alone.
  All write routes answer 409 `setup_incomplete` until the secrets gate is open. Documented in
  `docs/configuration.md` («Release routes and the driver»). `schema_version` of `/api/status`
  is unchanged.
- **Web UI: the Store tab and its settings gate.** When `GET /api/repos` lists a repository
  with a release profile the header shows a **Queue | Store** switch (a select when there are
  several) and `#/store/<name>` opens the Store; a server without a profile has no tab and the
  queue keeps updating over the event stream either way. Until every required secret is present
  and verified, the Store route lands on the Settings screen: a banner with `n of m secrets set ·
  k verified` (red, then green) and a disabled **Enter Store**, one row per secret from the
  profile — kind, present, fingerprint, verified time or error — with a password dialog for
  values, a dropzone (drag-and-drop or file picker) for files and per-file dropzones for folders,
  plus **Verify all**. The page never keeps or shows a value; a non-admin token sees the table
  read-only with the reason in one line. Once complete, the Store screen shows four collapsible
  rows: Setup (the same table), Source (mirror age, `main` / `dev` SHAs, whether `main` is in
  `dev`, **Fetch remote**), and Build · upload and Store as grey "not available in this build"
  rows; green rows are collapsed, red and stale rows open, and a row a person opens or closes is
  remembered in the browser.
- **Web UI: the review panel and the Store / Build · upload rows.** With `GET
  /api/repos/<name>/release` the Store row summarises `plan.json` (App Store live and editing
  versions, the Play track, `next N`, blockers and warnings, the plan's age — red on blockers, amber
  when stale) with a **Refresh** that submits the plan preset, and the Build · upload row shows
  `upload.json` (version, build number, platforms, upload time, tag; a lost upload says so and offers
  no resubmit) or, while a release job runs, three layers: one long bar that names its basis
  (progress marker · declared steps · measured time · none), a «Now» line with the job's current
  step and marker, and a checklist of the round's jobs with the running job's bar and unit grid. The
  review panel below is laid out like an App Store Connect version page with the Google Play
  section beside it in the same group order — screenshots from the listing preview, copy fields
  with `current/limit` counters and `changed` chips from the diff, release notes counted against
  both limits, build/release with «fixed by the repo» and a managed-publishing pill that never turns
  green, review information as present/absent only — then the diff, five checkboxes, a build-number
  box and **Validate listing** · **Plan review** · **Submit for review…**. Submit is enabled only
  when the review plan is green and fresh, the typed number equals the plan's `n`, and, when Google
  Play is selected, the managed-publishing box is ticked in this submission (it resets with every new
  plan and after a submit); the confirmation dialog names the stores and says it cannot be undone.
  A `409` from the server shows its code next to the button; `unsafe_release_type` or an observed
  `auto_release: true` raises a red banner that cannot be dismissed; the result (`submitted` ·
  `partial` · `noop` · `failed`) with the observed store state replaces the panel body. There is no
  Release, Publish or Rollout button in any state. A server without the release routes shows the two
  rows and the panel as «not available in this build».
- **Web UI: the release-driver stepper, the GitHub card and the upload rehearsal.** With `GET
  /api/repos/<name>/release/driver` the Build · upload row shows the round as nine steps S0–S8 above
  the job cards, read from the driver's own `--status` lines and log tail (`stage S<n>` /
  `다음 단계 S<n>`; exit 0 is DONE, exit 2 is S2): done steps green ✓, the current one blue ▶, the rest
  grey ·. S2 is the human step — when the driver stopped with exit 2 and a `plan: N = <n>`, a dialog
  asks for the build number typed again and **Confirm N** opens only on an exact match, sending
  `POST …/release/confirm {build_name, build_number}`. With no round the row offers a Start form
  (version `X.Y.Z` · Android track · dry-run → `POST …/release/start`); while it runs the header names
  the stage and **Abort** is live; exit 1 is red with **Retry same version**, exit 3 is purple «result
  unknown — do not resubmit» with no retry, exit 4 is amber store drift, a closed PR is amber
  blocked; a `409` (`release_running`, `build_number_mismatch`, …) shows the server's code. The Source
  row gains a GitHub card from `GET …/release/github`: the mirror's last five commits (sha7 · subject ·
  author · time), its tags with `latest`, and «PR list: next (needs the GH token)». A **Rehearsal (no
  upload)** button posts `{mode: "rehearsal", build_name, confirm_build_number: <plan.n>}` to
  `…/release/upload`; there is deliberately no `mode=upload` button — the driver's S7 is the upload
  path. The Store row renders object values from `plan.json` (a Play track as `{name, status,
  codes}`) as their codes or name, never `[object Object]`, and the Setup head's «verified» time is the
  newest `verified_at` of any secret kind, with «n not checked» when a count is reported. Servers
  without the routes say «not available in this build».

- **A step can report its own progress.** `::rcm::progress::<done>/<total>::<unit>::<state>[::<note>]`
  at the start of a stdout line says how far the **current step** is — a chunk loop, a parallel set,
  a lock wait — with a denominator the script actually knows (`state` is one of `run · ok · fail ·
  skip · env · review · blocked · wait`). `progress` in queue rows and `GET /jobs/<id>` gains `sub`
  (the last line, or `null`), `units[]` (the last state per unit, first-seen order, 500 per step) and
  `units_truncated`. The web queue draws the bar from `sub` before declared steps and time
  (`60% · 41/68 · inquiry_photo/android`), adds `now: <unit> · <state>` to the progress line and,
  with two or more units, a grid of unit cells under the step list. A new `::rcm::step::` clears it;
  malformed lines are plain log lines; markers are stored as before, so there is no migration, and
  `schema_version` stays 1 because keys were only added.
- **The connect skills ship in the package.** `rcm skills list` now names five skills and
  `rcm skills install --into <project>` copies them: `rcm-connect` (one entry point: project ·
  repo name · platforms · optional tiers), `rcm-store-connect` (required tier: profile block,
  secrets list, `plan`/`upload`/`review` presets and script skeletons with `--selftest`, a
  candidate-config checker), `rcm-gate-connect`, `rcm-qa-connect`, `rcm-release-driver`. Skills
  write only into the project, adopt existing real implementations, verify with `rcm check` on a
  candidate copy of `server.toml`, and never run upload or submit. The contract they produce is
  `docs/release-contract.md`; the Store tab wireframe is `docs/wireframes/web-store.html`;
  README gained a «Store tab» section.
- **Release profiles and the connect skills.** `[repos.<name>.release]` in `server.toml` says
  which presets play the `plan` / `upload` / `review` roles (plus optional `gate`, `qa`, `dev`),
  which secrets the Settings screen will ask for, and how the store copy is previewed — the
  contract the Store tab reads (`docs/release-contract.md`). `rcm check --config` prints one
  `release <repo>` row per profile: FAIL when a required role is empty or names a missing preset,
  when a preset lacks an input rcm sends, when the irreversible `mode` (`upload` / `submit`) is a
  preset's default, or when secrets are listed without `secrets_dir_env`; warn when an optional
  role is unset or the secrets folder does not exist yet. `rcm skills list` and
  `rcm skills install --into <project>` copy the packaged `rcm-*-connect` skills into
  `<project>/.claude/skills/`, keeping identical files, refusing to overwrite changed ones
  without `--force`. `docs/configuration.md` gained a "Release profile" section and
  `examples/server.toml` a commented profile block.
- **The Store tab's server side: repositories, secrets and the setup gate.** `GET /api/repos`
  lists every repository with whether it has a release profile and how far its setup is;
  `GET /api/repos/<repo>` returns the profile (never a value), the mirror's age and the `main` /
  `dev` heads with `main_in_dev`, all read from the mirror; `POST /api/repos/<repo>/fetch` updates
  the mirror under the lanes' lock. Secrets live as files under `<config dir>/secrets/<repo>/`
  (folder `0700`, files `0600`, written atomically): `GET …/secrets` shows name, kind, presence,
  size and a fingerprint (first four characters of a value, eight hex digits of a file's SHA-256,
  `n/m files` for a folder) and never the value; admins `PUT` a value (`text/plain`), a file
  (`application/octet-stream`, at most `max_kb`) or a folder's file, and may `DELETE` only optional
  ones; `POST …/verify` runs the read-only checks — `github` and `keystore` are real, `asc` and
  `play` honestly answer `not implemented in this build` — and records the result. Jobs of a
  preset whose `repo` has a profile get the folder as `$<secrets_dir_env>` (when it exists) and
  their stdout masked: every value secret of 8+ characters becomes `****` in the log, for local
  lanes and remote workers alike. `setup.complete` (all required secrets present and verified)
  is the gate the release routes of the next change will enforce; none of these routes 409.
  Adding routes changes no status key, so `schema_version` stays 1.

### Fixed
- **A snapshot blob the server only *thinks* it has no longer kills the job.** The `blobs` table and the
  files on disk can drift apart — on one server every blob file written before 2026-09-13 was gone while
  6,579 rows stayed. The manifest negotiation answered "have it" from the table, the session skipped the
  upload, and materialization failed with `snapshot blob missing` on seven consecutive `gate-fast` runs
  while the same file kept failing. Now the negotiation checks the file, not the row, and drops rows
  without files; the retention sweep drops them too; and a worker that still hits `blob_missing` deletes
  that row so the next submission uploads the file. No migration.

### Changed
- **A job that has gone quiet is no longer called stuck.** A running job was marked
  `likely stuck` — the loudest red on the page — as soon as it went `no_output_seconds`
  (4 minutes) without writing a line. That is a normal shape for real work: the `gate` preset
  spends its last step running nine test shards, gitleaks and a web build in parallel, and those
  tools buffer their output until they finish. So `gate` tripped the alarm on **every healthy
  run**. Observed on 2026-09-15: 17m 24s elapsed, one times its own estimate, step 49/49 still
  advancing, and the screen said the job had stopped.
  Silence alone is now its own state, `quiet` — grey, not an alarm, and deliberately not in
  `ACTIONABLE_REASONS`, so it stays out of the "needs a look" summary. A job is called stuck when
  its **current step** has run past its own measured median (`[estimate] step_stuck_multiplier`,
  default 3), which the server learns from the step markers past successful runs already wrote;
  no migration, and the threshold never drops below `no_output_seconds`, so a step that normally
  takes half a second cannot be declared dead in a second and a half. The old whole-job rule
  (`elapsed > stuck_multiplier * expected`) is unchanged, and silence is still the verdict for a
  job that prints no step markers at all — there the screen has nothing else to go on.
  `estimate` gained three keys (`quiet`, `stuck_code`, `step_expected_seconds`) and `reason`
  gained one value; `schema_version` stays 1, because adding keys is free and the meaning of
  `estimate.stuck` did not change — what changed is the evidence behind it, which
  `no_output_seconds` already moved. `[estimate] step_min_samples` (default 3) is how many past
  runs a step needs before its median is trusted.
- **The reason for calling a job stuck now matches the evidence.** The screen appended
  `n× expected` to every stuck job whether or not the multiple was what tripped it, so a job
  caught by silence read `likely stuck · 1× expected` — a warning next to the evidence that it
  was exactly on schedule. The server now names the trigger (`over_step`, `over_elapsed`,
  `no_output`) and the screen prints only that.
- **The Korean screen says what it means.** 311 strings were read end to end against the
  translationese rules of [im-not-ai](https://github.com/cloudhat/im-not-ai). The classic
  patterns were already absent, but the copy leaned on implementation words — `잡`, `레인`,
  `키`, `소스`, `풀`, `프리셋`, `표본`, `load`, `스텝` — and on `멈춘 듯`, a literal rendering of
  Jenkins' `likely stuck` that is not a form Korean interfaces use. 47 strings changed:
  `잡` is now `작업` throughout, queue groups read `작업 중` and `대기열` while a row's own state
  reads `진행 중`, `멈춘 듯` is `응답 없음`, `레인 1/1 사용 중` is `동시 실행 1/1`, and
  `load 10.3` is `처리 대기 10.3 · 코어 10개 기준`. Three strings had drifted out of the
  catalogue's polite register and were brought back. Seven strings dodged Korean particle
  agreement by printing `이(가)`; a helper now picks the particle from the final consonant of
  whatever name the server sent, including digits and Latin letters read aloud. The emoji and
  box-drawing glyphs in twelve strings are inline SVG in the renderer — the pill glyphs stay,
  because those are the shape channel that carries state without color.
- **The queue table says a job is in trouble once, not three times.** The same fact was painted
  red in three places at once: the summary panel, a filled block inside the reason cell, and a
  hatched progress bar with its own label. A row now carries one 3px status rail on its left and
  one filled chip, the reason cell is plain text, and the progress bar moved inside the elapsed
  column, which drops a whole table row per running job. The label under that bar says only how
  far along the job is and what the number was measured against — `41% · 20/49 steps`, `88% · by
  measured time`. It no longer repeats the condition the chip and the status column have already
  said twice: inside a 168px column `41% · 20/49 steps · not responding` wrapped onto a second
  line and mid-phrase, and that row stood 13px taller than the ones around it. The condition is
  now carried by the bar's own colour and hatching, and it stays word for word in the bar's
  `aria-valuetext` and in the label's tooltip — it left the pixels, not the page.
  The summary cells and the host section
  are cards with a coloured top edge, and recent results carry a rail in their outcome's colour.
  No new colour tokens; the light-theme contrast figures in `style.css` were re-measured against
  the new backgrounds and the note updated.

### Fixed
- **A fetch that got nothing no longer exits 0.** `rcm run --fetch-artifacts` and
  `rcm artifacts --fetch` asked the server for the bundle and, for **every** state other than
  `ready`, returned no verdict at all — both callers read that as success. The comment defended
  two of them (`disabled`, `empty`: the preset declared no globs, or they matched nothing, and
  neither is a delivery failure). The code also covered `pending`, `collecting`, `uploading`,
  `dropped`, `failed`, `skipped`, `purged`, `expired`, `unavailable` and `unknown`. So fetching
  from a job that had not finished left an empty directory and exited 0, and a script read that
  as "I have the files". Now only `disabled` and `empty` are 0; everything else is the delivery
  code 5, and a state added later is 5 until someone decides otherwise. The reason is on the
  `artifact_fetch` JSON object, which now also appears for these states instead of being absent.
- **`--dry-run` no longer reports a clean preview as a failure.** It always returned
  `complete: false`, so a preview with nothing conflicting still exited 5. It now exits with the
  code the real run would have used — 0 for a clean plan, 5 if anything is `conflicted` — which
  makes it a cheap "would this apply cleanly?" check. Its summary line also stopped contradicting
  the table printed directly above it: it said `wrote 0, unchanged 0, conflicted 0` no matter what
  the plan held, and now reads `would write N, unchanged N, conflicted N`.
- **A job that never started now says so.** A job whose workspace could not be built — a snapshot
  the server could not unpack, a blob retention had already deleted, a `git fetch` that timed out,
  a repository no longer in `[[repos]]` — ended `failed` with a sentence and no code, which is
  exactly what a job whose tests failed looks like. Only one of these failures carried a code.
  Every one of them has its own now, and the code says which thing to fix: `snapshot_missing`,
  `snapshot_rejected`, `blob_missing`, `repo_missing`, `commit_missing`, `git_failed` and
  `snapshot_download_failed` for a workspace that could not be built; `launch_executable_missing`,
  `launch_permission_denied`, `launch_failed` and `log_unavailable` for a process that could not
  be started; `preset_missing` for a preset that left the config while the job waited;
  `tool_missing` as before. All of them have `exit_code: null`, so a script can tell "my tests
  failed" from "the job never ran" without reading the sentence. `summary_args` carries the
  arguments, so the web page says it in Korean or English instead of repeating the server's
  English — and `tool_missing`, which had never been added to either locale, is in both now.
  Remote workers report from the same table, so the code on a row does not depend on which lane
  picked the job up — including a preset deleted while the job waited, which the remote worker
  used to report as a launch failure. A worker still running an older build is the exception: the
  version is only checked when it registers, so until it is restarted it keeps reporting the
  sentence it used to and the server stores that with no code. Jobs that ended before this release
  keep their stored sentence and `summary_code: null`; nothing is invented for them.
- **Cancelling a job while its workspace is being prepared now wins.** A cancel accepted during a
  long `git fetch` was overwritten by whatever the fetch failed with, so a job you stopped was
  recorded as a failure. It ends `cancelled`, named after whoever cancelled it, the way a job
  stopped before a missing tool already did. This holds on a remote worker too: the server used
  to decide with a copy of the job state it had read before the cancel landed, and then write the
  failure unconditionally.
- **A snapshot member whose name is not valid UTF-8 no longer takes the lane down.** The rejection
  message carried the raw name into the database, the write raised, and the worker thread died
  `down` instead of failing that one job.

### Security
- **The job document no longer carries free text from a failure before the job starts.** A preset
  whose `argv[0]` could not be launched put that absolute path into the job summary, and
  `/api/status` is readable without a token in the default configuration — the same exposure that
  was closed for `requires` entries in 0.2.6. Scrubbing the text was not enough: a relative path,
  `~/…`, `$HOME/…`, a Windows or UNC path, a host name or a token-shaped string passes any path
  pattern. So these summaries no longer carry text at all. They carry a code from a closed list
  and arguments of a declared shape — an exception class name, a git operation, an exit code, a
  hex sha, a repository or preset name already in the job document. The original text — `argv[0]`,
  the git stderr, the exception — goes to the job log, which always needs a token, from a remote
  worker as well as a local lane. The name of a rejected archive member is kept, because it came
  from the snapshot you sent and it is what you need to fix it, but only its last segment, with
  `\` read as a separator and invisible and direction-changing characters removed. A remote
  worker's report is checked against the same table on the server: the worker is authenticated,
  not trusted.

## [0.2.9] - 2026-09-15

Starting the server says what it is turning on, one line per step.

### Added
- **Starting says what it is turning on.** `rcm serve` used to print nothing until everything was
  up, and then one `listening on …` line; a slow migration or an mDNS responder waiting on Local
  Network permission looked exactly like a hang. Startup is now ten steps — the port, the
  database, the presets, then the seven services — and each prints as it finishes with the seconds
  it took (`start 3/10 presets · 10 · gate, gate-fast, gate-commit …`). The banner still closes
  the sequence and still lists every preset. This is what to read after a restart that added
  presets: the count in the step line is the server's own, so a preset that did not load is
  visible before the first job is submitted.
  ([#128](https://github.com/monocsp/remote_ci_monitor/pull/128))

### Fixed
- **`rcm run --fetch-artifacts` now writes the files for a `git_ref` preset.** It checked the
  usage twice — `--output DIR` is required because there is no local tree, and it cannot be
  combined with `--no-wait` — and then skipped the fetch: the job went green, the exit code was
  0, and nothing was written. An empty hand looked like a pass, with no signal anywhere. On the
  build machine this was not an edge: **every preset that declares `artifacts` is `git_ref`**
  (`release-plan`, `scenario-qa`, `release-upload`, `build-dev`, `deploy-dev`), so the flag
  delivered nothing for any of them and the two-step `rcm artifacts <id> --fetch --output DIR`
  was the only way to get a file. The baseline is empty — there is no submitted tree to compare
  against — so an existing file still needs `--force`, the same rule `rcm artifacts` follows.
  A test now runs a `git_ref` job to the end and counts the files it received; refusing a bad
  usage was locked before, and that is what let the gap through.

## [0.2.8] - 2026-09-15

The page stops moving under your cursor while the build machine works, and the README walks
through a gate from a session.

### Fixed
- **The host section no longer opens and closes itself while you read.** On a build machine that
  is actually building, CPU crosses 85% every few seconds; the page re-applied that verdict to the
  section's open state on every refresh, so the host panel unfolded and folded again and the
  recent-jobs list below it jumped by 315 pixels each time — three times in two minutes on the
  reference machine, a cumulative layout shift of 0.245. Load now only colours the one-line
  summary. The section opens by itself for the things you have to act on — a stale sample, a host
  that cannot be read, a disk with less than 10 GiB free — and never folds itself back up;
  closing it is yours to do, and your own choice still wins over both. The `busy` verdict also
  gained hysteresis: it turns on at 85% and only clears once every value is below 80%, so the word
  beside the heading stops flickering with each sample. The percentages themselves still turn
  amber at 85%. ([#124](https://github.com/monocsp/remote_ci_monitor/pull/124))

### Changed
- **The README walks through a gate from a session.** A numbered section — `rcm check`,
  `rcm eta`, `rcm run` and its inputs, the exit codes and the JSON keys, logs and artifacts when
  it is red, detaching and `rcm wait`, cancel and join, lighter scopes, keeping the client
  current — now sits between the session set-up and the command table, mirrored in
  `README.ko.md`. ([#122](https://github.com/monocsp/remote_ci_monitor/pull/122))

## [0.2.7] - 2026-09-13

### Fixed
- **`rcm serve` takes its port before it opens the database.** Started next to a running
  service with the same config — another build, a copy of the config — it used to migrate the
  database first and only then print `cannot start server: Address already in use`, leaving the
  running service unable to restart. The socket is bound first; if that fails the database is not
  opened, not backed up and not changed. Also, `rcm serve` and `rcm token` now refuse in one
  `rcm:` line (exit 2) for every way the database cannot be opened — a file that is not a
  database, a read-only data directory, a migration statement that fails, a `data_dir` that is a
  file, another process holding the write lock — where before only a failed migration backup and
  a newer schema were one line and the rest was a traceback. (`rcm gc --dry-run` keeps its exit
  3 for the newer-schema case: it answers "unknown", the other two answer "fix the setup".)
  ([#118](https://github.com/monocsp/remote_ci_monitor/pull/118))
- **The client-update wrapper keeps to its own directory, keeps the token out of `ps`, and reads
  the status code instead of trusting it.** `examples/session/update-client.sh` verified the wheel
  in a private file but then moved it to a shared `$TMPDIR/remote_ci_monitor-<version>….whl` to
  install — two wrappers against two `dev` servers of the same version could install each other's
  bytes, and a file of yours at that name was overwritten. It also put `RCM_TOKEN` on curl's
  command line, where any user of the machine could read it with `ps`, and used `curl -f`, which
  died on a 503 that still carried a perfectly good wheel. Now everything lives in one
  `mktemp -d` (0700) deleted on exit, the token travels in a 0600 curl config file (`-K`), and a
  503 from `janitor stale` or a worker down is judged by its body. The same 503 no longer hides the
  compatibility verdict on the client side either: `rcm check` keeps its `client` row (the
  `server` row is `FAIL` with the reason) and `rcm run` still prints its warning, because
  `Client.health()` returns the 503 body rather than raising. And `/client/<name>.whl/` — the
  exact name plus a trailing slash — is a 404 like every other name, not an alias. The `rcm check`
  screenshot in both usage guides now shows the `client` row the text describes.
  ([#119](https://github.com/monocsp/remote_ci_monitor/pull/119) ·
  [Keeping clients on the server's version](docs/operating.md#keeping-clients-on-the-servers-version))
- **`rcm gc --dry-run --config` now exits 3 on every incomplete path, and the old-build refusal
  names a backup that exists.** A migration statement that failed on the temporary copy raised a
  raw `sqlite3.Error` past the command and `main()` — a traceback and exit 1, for exactly the
  failure the preview exists to catch before a restart; it is now one line on stderr and exit 3.
  A temporary directory that could not be created, or a copy that could not be removed afterwards,
  is exit 3 as well — the copy of the live database left in `$TMPDIR` is named on stderr instead
  of being reported as cleaned up. The `newer than this build` refusal used to compute the file to
  restore from the running build's own schema version, so a v15 database upgraded straight to a
  much newer build told a v16 build to restore a `v16.bak` that never existed; it now points at the
  highest `rcm.sqlite3.v<n>.bak` actually present in `backup/`, and says
  `no migration backup found` when there is none. A `backup/` directory that cannot be listed
  while pruning old backups warns instead of silently keeping every file.
  ([#117](https://github.com/monocsp/remote_ci_monitor/pull/117))
- **The production guard knows which virtualenv is the service's.** It used to take the venv of
  whatever `rcm` was first on `PATH`; in a shell with a worktree's `.venv` activated that is the
  worktree's build, so the guard called it "the service's own" and let it open the production
  database — the 2026-09-10 shape. The service venv is now the one whose editable install
  (`direct_url.json`) points at the primary checkout, never a linked worktree. `rcm serve` and
  `rcm worker` are judged by the data directory they would actually open, like `rcm token` — a
  copy of the production config or `RCM_SERVER_DATA_DIR` pointing at production is refused —
  `cd <dir> && rcm …` is judged in `<dir>`, `$XDG_CONFIG_HOME` is searched where the CLI searches
  it, and `env -i`, `env -u NAME`, `exec`, `nohup`, `time` and `( … )` groups no longer hide a
  command. Discovery no longer takes the session's `$XDG_CONFIG_HOME` for the service's config
  directory — a service unit does not inherit a shell's environment, and following it made a
  test config under XDG "production" while the real data directory went unguarded. The
  `RCM_<SECTION>_<KEY>` environment override and what an empty value means are now in
  [Configuration](docs/configuration.md).
  ([#89](https://github.com/monocsp/remote_ci_monitor/pull/89) review,
  [#93](https://github.com/monocsp/remote_ci_monitor/pull/93) review)
- **The `rcm gc` receipt no longer states what it does not know.** A job whose size could not be
  measured can still be deleted by the age rule; the receipt then printed `freed 0 B from 1 jobs`
  as if it had been measured. It now gives a lower bound — `freed ≥ 0 B from 1 jobs (1 of unknown
  size)` — and the JSON carries `unknown_count`. A delete that got only half way (workspace
  removed, snapshot tar not) was counted as a plain failure, so the inventory was not measured
  again and the size cache kept the old figure: `storage_after` equalled `storage_before` and
  `/api/status` went on showing bytes that were gone. The `failed[]` entry now says what went
  (`"removed": ["workspace"]`), the receipt counts it (`1 failed (EACCES · 1 partly deleted)`), the
  cache entry is dropped and the inventory is re-measured. In `rcm check`, a measurement failure
  while free space is under the floor read as `… and nothing left to delete` (FAIL), and one after
  the floor rule had paused itself read as `deleting stopped helping`; it now reads as the
  measurement failure it is (warn, with the error code) ahead of both, and the row for a budget that
  running jobs alone exceed says how old its number is like the other rows. A job directory
  the server cannot read (`jobs/<id>` without permission) used to fail the whole inventory as
  `scan_EACCES` — no age rule ran for anyone and every figure read `—`; now only that job's
  snapshot is unknown (`measure_EACCES`, `1 of unknown size`) and the rest is measured and
  purged as usual. `schema_version` unchanged — keys were only added. (M5l L2, review of #88)
- **A `main` merge that does not bump `__version__` no longer fails the `Tag release` run.** The
  existing `v<X>` tag is a no-op when it points at an ancestor of the merge commit (a docs-only
  merge, a follow-up after a release); only a tag on a commit that is *not* an ancestor — a reused
  version number — still fails. Re-running a release whose tag already exists is documented
  ([Releasing](CONTRIBUTING.md#releasing)): Actions **Re-run**, or delete the tag and push it again.
### Added
- **A cancel token per submission, so a shared client token cannot cancel another session's job.**
  Every `POST /jobs` — a join too — now answers with `submission: {id, cancel_token}`; the
  requester's token cancels the job, a joiner's only leaves the join list, and the server keeps a
  SHA-256 of it (database **v17**, table `submissions`, backed up as `rcm.sqlite3.v16.bak` before
  the upgrade and deleted with the job's metadata). `rcm run` saves the token in
  `~/.local/state/rcm/submissions.json` (mode 0600) and `rcm cancel N` sends it — or takes
  `--cancel-token` from a wrapper that kept the `--no-wait` JSON, which now carries `submission`
  before `url`. Nothing changes by default: `[server] cancel_requires_submission_token = false`
  keeps today's rules, so 0.2.x clients keep cancelling. With the key on, only a cancel token or an
  admin token cancels — there is no non-admin `--force` — and clients before 0.2.7 get 403;
  `/api/health` then raises `min_client_version` to 0.2.7 (with `cancel_min_client_version` saying
  why, so an old client's `rcm check` fails its `client` row), `rcm check` prints a `cancel` row, and
  the web **Cancel** button is disabled for non-admin tokens with the reason in the row. Ctrl-C
  still detaches the requester and only removes a joiner. Two sessions of the same user share the
  state file: `rcm cancel N` sends the newest token that this client token saved for that job —
  never one another token saved — so a session that joined only leaves (`--submission-id` picks
  another); a joiner's token is bound to the token
  name it was issued to and works once; a token that worked is removed from the file, which keeps
  200 entries and above that drops only finished jobs; the file is locked while written, and a
  save that fails is said in one line without a path. `rcm check` fails its `client` row whenever
  the client is below the server's `min_client_version`, even at an equal version number.
  ([Configuration](docs/configuration.md#who-may-cancel-a-job))
  ([#110](https://github.com/monocsp/remote_ci_monitor/pull/110))
- **Two lanes for a gate with a light phase and a heavy phase.** `docs/configuration.md` now has
  a section on the two-lane experiment: `lanes = 2` with the gate preset's `concurrency_group`
  removed is safe only when the script itself serialises its heavy section with a machine-wide
  lock (the example uses Python's `fcntl.flock`, which works on macOS and Linux, and stops the
  script when the lock cannot be taken). CPU admission is decided once, when a lane picks a job
  up — it is not a section lock — and there is no memory-based admission (decision 42). No
  configuration key changed. ([#106](https://github.com/monocsp/remote_ci_monitor/pull/106))
- **A finished job keeps its step times.** While a job ran, the queue showed how long each
  `::rcm::step::` took; once it finished those numbers were gone, and a team measuring its gate
  had to read the log. `GET /jobs/<id>` for a finished job now carries `step_timeline` — one entry
  per step with `started_at`, `ended_at`, `seconds` and `ok`, recomputed from the markers the
  server already stored, with the same `timing: "as_received"` caveat as live progress. `rcm run`
  and `rcm wait` print that document, so their JSON carries the key too — this is now part of the
  contract. A job that printed no step markers has `steps: []`; when the markers could not be
  read the key is `null` with `step_timeline_error_code`, never an empty list. The stored
  `failed_step` and `last_step` are unchanged, and `failures[].step` now recognises every step of
  the timeline, not only those two. The finished document also carries `concurrent_at_start`
  (how many jobs were running when it started, itself included — a job that ran alone reads
  `1`; `null` when unknown), the raw material for the two-lane experiment. `schema_version`
  stays 1 — keys were added.
  ([#108](https://github.com/monocsp/remote_ci_monitor/pull/108))
- **Presets can require tools.** `requires = ["fvm", "gitleaks"]` on a preset names the tools
  (or absolute paths) the job must find; right before the process starts, on the local lane or on
  a remote worker, rcm looks them up in the environment the job actually gets — `env_passthrough`
  then `[presets.env]`, an empty `PATH` if the job has none — and a job that would have silently
  fallen through to the wrong SDK now does not run: it ends `failed` with
  `summary_code: "tool_missing"` and `summary_args: {"tool": "fvm"}`, the name only, no `PATH` and
  no path anywhere — an entry declared as an absolute path is named by its basename in the job
  log too, and an entry without one (`/opt/bin/`) is a config error. A relative `PATH` entry is
  resolved against the job's workspace, where the process starts, not against the server's own
  directory. The job log says `[rcm] required tools: fvm ok · gitleaks ok` or
  `[rcm] required tool fvm: missing`. Such a failure carries no `failed_step`, no `last_step` and no
  failure ledger line, and it is left out of the failure window like a cancelled job — three real
  failures after one `tool_missing` read "every one of the last 3", not "3 of the last 4". A job
  cancelled while its workspace was being prepared ends `cancelled`, never `tool_missing`. Remote
  workers get `requires` in the claim and report the structured code on finish (a path in the
  reported name is cut to the name); a worker build that does not know the keys ignores them.
  `rcm check --config` gains a `local preset tools` row — a
  check in your shell, explicitly not the service's, whose `launchd` `PATH` is the usual reason a
  tool goes missing (`[presets.env] PATH = …` is the fix).
  ([Configuration](docs/configuration.md#required-tools),
  [#109](https://github.com/monocsp/remote_ci_monitor/pull/109))

## [0.2.6] - 2026-09-10

### Changed
- **A failed job's workspace no longer waits thirty days.** The log and the workspace used to share
  one date, but a failed job leaves a 50 KB log and a 720 MB workspace — fifty of those a day needs
  750 GB to reach a thirty-day limit, so the disk filled long before the limit ever applied. The
  workspace, and the snapshot it was unpacked from, now keep their own clock
  (`workspace_retention_days`, default **1 day**) while the log keeps the days it always had. Two
  byte rules catch the bulk before any date does: `workspace_storage_max_bytes` (100 GiB) and
  `min_free_bytes` (10 GiB). **This changes what an upgrade deletes on its first sweep** — see what
  it would take with `rcm gc --dry-run --config ~/.config/rcm/server.toml`, which needs no running
  server, and set `workspace_retention_days = 30` to keep the old behaviour. Evidence is never given
  up to make room, and a size that cannot be measured skips the byte rules for that sweep rather
  than guessing. ([Configuration](docs/configuration.md#retention-what-is-kept-and-for-how-long))
- **`rcm gc --dry-run` says what deleting would actually give back.** A workspace cloned from the
  git mirror shares its pack files with it by hard link; those bytes are charged to the workspace
  but deleting it does not free them — on one real machine that was a third of all workspace
  bytes, and `would free` overstated by as much. `would free` is now the reclaimable estimate, with
  the charged total and the shared part beside it
  (`would free 1.9 GB from 2 jobs (2.5 GB charged · 0.6 GB shared by hard links)`); the free-space
  floor and its no-progress check plan with the same estimate, while the byte budget still counts
  every link. `server.job_storage` gains `shared_bytes` and `estimated_reclaimable_bytes`
  (`schema_version` unchanged — keys were only added).
  ([#88](https://github.com/monocsp/remote_ci_monitor/pull/88))
- **The storage line says how old its number is.** `rcm check` prints
  `rcm data 30.9 GB · measured 57m ago` and the web host card `rcm 데이터 30.9 GB · 57m 전 측정`.
  A finished workspace is measured once and remembered for up to a day, and the age is that of the
  oldest measurement in the total — a cached figure is never shown as fresh. `server.job_storage`
  also carries `inventory_checked_at`, when the directories were last listed.
  ([#88](https://github.com/monocsp/remote_ci_monitor/pull/88))

### Added
- **A verified wrapper for gates that cannot be changed to print markers.** The server still records
  only what a script declares with `::rcm::fail::<name>` and `::rcm::step-end::fail` — it never
  parses output, and a failure that prints no markers has no name in the ledger, by design.
  `examples/preset/name-failures.sh` runs one command, passes its output through, and afterwards
  prints a marker for every line that matched the exact format the script already prints, keeping
  the command's exit code; `tests/test_examples.py` feeds its output to the server's own marker
  reader. The primary way — print the marker from the function that decides something is red — is
  shown next to it in [Naming what failed](docs/configuration.md#naming-what-failed).
  ([#92](https://github.com/monocsp/remote_ci_monitor/pull/92))
- **The server hands out its own client.** `GET /client/remote_ci_monitor-<version>-py3-none-any.whl`
  is the wheel of the code the server is running, assembled at start from the installed package —
  so `pip install http://<build-machine>:8787/client/remote_ci_monitor-<version>-py3-none-any.whl`
  brings a session machine to the server's version whether that version came from a release, a
  `dev` checkout or an offline network. `/api/health` names it (`client_wheel.path`, `.sha256`,
  `.bytes`) and says the oldest client it still accepts (`min_client_version`); `rcm check` gets a
  `client` row (`same as server` · `older — pip install …` · `newer`), red only below that floor,
  and `rcm run` prints one warning line when the client is that old. A wheel that could not be
  assembled is `client_wheel: null` plus `client_wheel_error`, and the URL answers 503 — never an
  old or empty file. [Keeping clients on the server's version](docs/operating.md#keeping-clients-on-the-servers-version)
  has a tested wrapper (`examples/session/update-client.sh`) that verifies the sha256 before it
  installs. ([#90](https://github.com/monocsp/remote_ci_monitor/pull/90))
- **A preset can collect its files only when the job fails** (`artifacts_on = "failure"`; the
  default `"always"` is unchanged). This is what makes the recommended way of leaving evidence
  affordable: put the heavy step's output in the workspace and declare it, print the verdict to
  stdout so it lands in the log, and stop paying for a bundle on every green run. Cancelled and
  timed-out jobs count as failures; a `lost` job is never collected.
  [Making a failure explain itself](docs/configuration.md#making-a-failure-explain-itself) shows
  the gate script side by side with the one that loses its evidence to `TMPDIR`.
- **`rcm gc` reclaims workspace storage now, and `--dry-run` shows what would go.** With an admin
  token it runs the same plan the sweeper does, and reports what it planned, what it deleted and
  what failed separately — a plan is not a receipt. `rcm gc --dry-run --config server.toml` runs
  **without a server at all** — it reads the config and the data directory and plans on a
  temporary copy of the database, so you can see what a new release would remove before you
  restart into it. A run that outruns `--timeout` (600 s) exits 3 (unknown), never failure: the
  server may still be deleting.
- **The screen says what the data directory holds and when the next sweep is.** `/api/status`
  carries `server.job_storage`, `/api/health` carries `storage`, `rcm check` prints one `storage`
  line, and the web host card shows it under the disk meter in both languages. What cannot be
  measured reads `—`, never `0`. (`schema_version` is unchanged — keys were only added.)
- **A job can now name what failed, and rcm remembers.** A preset script prints
  `::rcm::fail::<name>` for anything that broke — a step, a test file, a check — and rcm keeps
  those names per job. When a job fails, `GET /jobs/<id>` and `rcm run`/`rcm wait` report how
  often each name was red in the recent runs of the same key:
  `failed: flaky_test.dart — 2 of the last 8 gate runs · intermittent?`, or
  `first time in the last 8 gate runs` for something new, or `every one of the last 8 gate runs`
  for something simply broken. The question mark is deliberate — the counts are a suggestion, not
  a verdict, and runs that failed while naming nothing stay in the denominator and are reported
  (`note: 2 of those 8 runs failed without naming anything`) rather than quietly improving the
  odds. The window is the last `failure_window_jobs` (20) finished jobs of that key **up to and
  including this one**, so the answer does not drift as newer jobs arrive, and nothing is judged
  below `failure_min_jobs` (3). This history is on the single-job route only; `/api/status` is
  unchanged.
- **Upgrading also cleans up the labels the old inference left behind.** Cancelled and lost jobs
  lose the step label they should never have had, and a failed job written by an older build
  keeps its label but under `last_step` — the field that does not claim a cause — because
  after the fact there is no way to tell an inferred label from a declared one.
- **Every failed, cancelled or unknown wait now says where the log is.** `rcm run` and `rcm wait`
  end with `log: rcm logs 162 · <url>` — including exit 3, where you know least. A 404 from the
  server now carries a `hint`: `/api/jobs/162` answers with `job #162 is GET /jobs/162 · its log
  is GET /jobs/162/log with that job's token (try: rcm logs 162)`.
- **`rcm jobs` and the recent list say which code ran.** Each row carries `<ref|branch> @<short
  sha>`, and `rcm jobs --ref REF` keeps only the jobs whose ref or branch contains `REF` — useful
  when several sessions on one machine share a token, which made `--mine` mean "this machine".
  Tree jobs now send their branch name; it is display only and never changes `tree_hash`, so two
  sessions on different branches with the same tree still join the same job.
- **A progress bar on every running job.** The web page draws one bar under each running row and
  always says what it measured: `50% · 4/8 steps` when the job declares its step count with
  `::rcm::steps::N`, `70% · by measured time` or `by preset estimate` when it does not — so the
  number carries the worth of the estimate behind it. A job past its estimate reads
  `past the estimate`, one that finished every declared step without exiting reads `finalizing`,
  and a job nothing can be said about — likely stuck, preparing its workspace, or with no samples
  at all (the 600-second installation default is not a measurement) — reads `progress —`. **A
  running job never fills the bar**: a full bar means finished, so a forecast stops at 99% and the
  two "we are past what we know" states are hatched instead. The time bar grows every second
  instead of jumping between refreshes, and stops growing while updates are paused or lost.
  ([#70](https://github.com/monocsp/remote_ci_monitor/pull/70),
  [#73](https://github.com/monocsp/remote_ci_monitor/pull/73))
- **Parallel lanes you can actually turn on.** `[server] lanes = 2` was always there, but nothing
  stopped two heavy jobs from bringing the machine to its knees. Lane 2 and above now only pick up
  a job while the host CPU is below `[server] cpu_max_percent` (80), measured over
  `admission_samples` (3) consecutive host samples, with `admission_cooldown_seconds` (30) between
  admissions on one machine. **Lane 1 is never held**, so the queue keeps moving under any load,
  and an unknown or stale CPU reading closes a lane rather than opening it. A held lane shows in
  `rcm top` (`lanes 1/2 busy · 1 held (cpu 92%)`), on the web page, and as the queue reason
  `held_by_load`; `rcm check` reports it without failing, and warns if a lane has been held for
  more than five minutes. `admission = "always"` restores the old behaviour.
  ([#66](https://github.com/monocsp/remote_ci_monitor/pull/66),
  [#67](https://github.com/monocsp/remote_ci_monitor/pull/67))

### Changed
- **Breaking-ish: `failed_step` is now only ever a step your script declared as failed.** It used
  to be inferred — on a non-zero exit the *last started* step got the label — and that inference
  named the wrong step for any script that runs things in parallel and replays their logs
  afterwards: a real gate reported `build web` (which passed) while `test` was what broke, and a
  **cancelled** job carried a step label at all, which read as "this is what went wrong" next to
  its summary. Declare a failure with `::rcm::step-end::fail` or `::rcm::fail::<step name>` and
  nothing changes. Without a declaration `failed_step` is now `null`, and a new `last_step` field
  says where the job was when it ended, with no claim about the cause — displays read
  `exit 1 (last step build web)` instead of `(step build web)`. Cancelled and lost jobs carry
  neither field. Notification hooks get `RCM_LAST_STEP` alongside `RCM_FAILED_STEP`. Keys were
  added, not removed, so `schema_version` stays 1.
- **`rcm run --no-wait` now answers "where am I in the queue?".** It used to print a job id, a URL
  and `"state": "submitted"` — a state name the server never uses — so a session that submits and
  leaves had to run `rcm eta --job N` to learn anything. The JSON now carries the job's real
  `state` plus `position`, `reason`, `ahead_job_id`, `blocked_by` and the whole `estimate`, and the
  line on stderr reads
  `submitted job #155 queued · 3rd in line · wait 4m 12s · eta 16:02 · <url>`. A job that is
  already running has no position and that piece is left out, never printed as `0th`; a session
  that joined an existing job sees that job's own position; and a queue that cannot start at all —
  paused, or a pool with no live worker — reports no finish time, because there is none to give.
  The lookup is for display only: if it fails or the server is slow, the line and the JSON come
  back without those keys and the exit code is still 0 — `--no-wait` exits 0 because the job was
  submitted, not because it was looked up.
  ([#72](https://github.com/monocsp/remote_ci_monitor/pull/72))
- **An ETA says it is less sure while a job shares the machine.** Medians are measured from runs
  that mostly had the machine to themselves, so a job running beside another finishes later than
  the median suggests. The confidence badge now drops one step for as long as that is true — the
  estimate itself is not inflated by a guessed factor. `estimate.shared` carries the fact so the
  page and `rcm top` agree. Jobs also record how many were running when they started, so a future
  release can measure the real effect instead of guessing at it. Database schema 10.
  ([#74](https://github.com/monocsp/remote_ci_monitor/pull/74))
- **Queue rows now arrive folded.** Running rows used to open themselves, so two or three running
  jobs filled the screen with step lists and log tails. The row keeps what answers "how is it
  going" — the progress bar, `step 2/4 build 2s` in the reason column, and **Cancel** for your own
  job — and **▸** opens the step list and the log tail. The page remembers which rows *you* opened
  (`rcm.expanded` in that browser), not which ones you closed.
  ([#70](https://github.com/monocsp/remote_ci_monitor/pull/70),
  [#73](https://github.com/monocsp/remote_ci_monitor/pull/73))
- **Recent results show the job number.** `#412` is how you ask for a log, an artifact or a rerun,
  and it was the one place the page dropped it.
  ([#70](https://github.com/monocsp/remote_ci_monitor/pull/70))
- **`/api/status` gains three keys on `server.workers[]`** — `hold_code`, `hold_detail` and
  `held_since`, all `null` unless the load gate is holding that lane. `state` gains the value
  `held`. `schema_version` is unchanged.
  ([#66](https://github.com/monocsp/remote_ci_monitor/pull/66))
- **Behaviour change for anyone already running two or more lanes**, whether that is
  `[server] lanes` or a worker's own `--lanes`: those lanes now wait for the machine to be quiet.
  The server logs the effective policy at startup. Set `admission = "always"` to keep the old
  behaviour. ([#66](https://github.com/monocsp/remote_ci_monitor/pull/66))
- **The queue's lane accounting counts `(worker, lane)` instead of the lane number.** A pool with
  local lanes and a remote worker's lanes used to collapse them — a four-lane pool was estimated as
  two, and "behind #N" could name the wrong job.
  ([#59](https://github.com/monocsp/remote_ci_monitor/pull/59))

### Fixed
- **`rcm serve` and `rcm token` refuse in one line when the database cannot be opened** — a
  migration backup that could not be written, or a database a newer build has migrated —
  instead of a Python traceback with the sentence at the bottom. The sentence is the recovery
  path ([going back to the old build](docs/operating.md#going-back-to-the-old-build)), and the
  exit code is 2.
- **The offline `rcm gc --dry-run --config` migrated the live database.** A command documented as
  read-only opened the database the way the server does, which upgrades its schema on the spot —
  so running the preview from a newer build, as the upgrade procedure said to, left the *running*
  older build with a database it did not understand: failed jobs lost their step labels, and the
  service could not have been restarted. It now opens the live database read-only, copies it with
  SQLite's online backup into a private temporary directory, migrates and plans on the copy, and
  deletes the copy; if any step is incomplete it exits 3 (unknown) instead of printing an empty
  plan, and a data directory with no database is unknown too rather than a database being created
  there. ([#87](https://github.com/monocsp/remote_ci_monitor/pull/87))
- **Every schema migration now starts with a verified backup of the old database**,
  `<data_dir>/backup/rcm.sqlite3.v<old>.bak` (three kept). If the backup cannot be written the
  migration does not start and the server says so. An older build that meets a newer database
  refuses to start as before, and the message now names that backup and the restore steps;
  [Operating](docs/operating.md#going-back-to-the-old-build) says what a database-only downgrade
  loses. ([#87](https://github.com/monocsp/remote_ci_monitor/pull/87))
- **Step labels an older build wrote after such an upgrade are corrected once on the next start**
  (schema v16): a failed job's label that has no entry in the failure ledger is moved to
  `last_step`, and cancelled or lost jobs lose theirs — those were the old build's guesses, not
  declarations. ([#87](https://github.com/monocsp/remote_ci_monitor/pull/87))
- **`rcm jobs` showed the commit twice for a job started with `--ref <full sha>`** — the ref and
  the sha are the same forty characters, and the row read `092dc5854301a87eab47c0… @092dc58`. When
  the ref *is* the sha it now shows once (`@092dc58`; `dolomood @092dc58` in the queue). A ref that
  merely starts like the sha — a `092dc58` branch or tag — still shows both.
  ([#92](https://github.com/monocsp/remote_ci_monitor/pull/92)) The `submitted job #1 (gate · …)`
  line `rcm run` prints on submit follows the same rule: `(gate · @092dc58)` for a full-sha ref,
  `(gate · main @092dc58)` for a branch.
  ([#100](https://github.com/monocsp/remote_ci_monitor/pull/100))
- **`rcm wait --job 999` on a job that does not exist ended with `log: rcm logs 999`** — a hint
  pointing at nothing. The line is now left out only when the server answered a definite 404; a
  connection that was lost, or a `--timeout` that ran out first, still exits 3 (unknown) and still
  says where the log is, because the job may well exist.
  ([#92](https://github.com/monocsp/remote_ci_monitor/pull/92))
- **`rcm check` labelled the local config's data directory `data dir`, next to the `server` row,**
  as if it were the server's. The server never reports its `data_dir`, so the row is now
  `local data dir` and says which file it came from (`… · from ~/.config/rcm/server.toml`).
  ([#92](https://github.com/monocsp/remote_ci_monitor/pull/92))
- **`rcm gc --dry-run` on a freshly started server said `0 B would remain`.** The summary used the
  server's previous measurement, taken before the plan ran; it now uses the snapshot the plan
  itself measured. A real `rcm gc` also measures again after deleting: `storage_after` and the new
  `free_bytes_before` / `free_bytes_after` are what the disk said afterwards, and the receipt reads
  `freed 2.5 GB from 2 jobs · est. 1.9 GB reclaimable · free 600.0 GB → 601.9 GB · 28.9 GB left`.
  `freed_bytes` keeps its meaning — the planned size of what was deleted, now also as
  `deleted_charged_bytes` — so nothing that read it changes.
  ([#88](https://github.com/monocsp/remote_ci_monitor/pull/88))
- **The no-progress check could miss.** It only armed when the floor rule itself had picked
  something, so a sweep whose age or budget picks already covered the shortfall could delete under
  the floor, gain nothing, and never pause. It now judges every sweep that started under the floor,
  against what was actually deleted rather than what was planned, and not at all when nothing was.
  ([#88](https://github.com/monocsp/remote_ci_monitor/pull/88))
- **A workspace that could not be measured now says why.** `error_code` and the server log carry
  `measure_EACCES` (or whichever error it was) instead of a bare unknown.
  ([#88](https://github.com/monocsp/remote_ci_monitor/pull/88))
- **The web page came up broken on any server with a disk sample** — since the unreleased data
  directory line under the disk meter, the host card referred to a name that did not exist, the
  render stopped there on every refresh, the recent list stayed empty, and after thirty seconds
  the page reported a lost connection while the server was fine. The browser test now renders the
  shape a real deployment sends (a disk sample and `server.job_storage`), checks the line in both
  languages, and fails on any page error; on the Linux CI runner a missing Chrome is a failure,
  not a skip. ([#82](https://github.com/monocsp/remote_ci_monitor/pull/82))
- **The disk meter and the data-directory line were missing when `data_dir` was written with
  `~`** — which is what the example `server.toml` does (`~/.local/share/rcm`). The server handed
  the sampler the unexpanded string, the usage call failed on it, and the host sample carried
  `disk: null`, so neither the web page nor `rcm top` drew the disk. A path written in full
  was never affected. ([#84](https://github.com/monocsp/remote_ci_monitor/pull/84))
- **A remote worker collected no artifacts at all.** The server never put the frozen artifact
  policy in its `/worker/claim` reply, so the worker found no globs and skipped collection
  entirely: a preset with `artifacts` running in a remote pool produced nothing, while the job
  succeeded and nothing on the screen said otherwise. The tests missed it because they built the
  claim payload by hand instead of taking the server's. Local pools were never affected.
- **`server.artifact_storage.last_sweep_at` was always `null`.** It looked for an attribute the
  server does not have, so the time of the last retention sweep never reached `/api/status`.
- **A failed step that rcm only guessed at now says so.** When a job exits non-zero and its script
  never printed `::rcm::step-end::fail`, rcm still names the last step the job reached — but that
  name is a guess, and it was being reported as a fact. A gate that runs its steps in parallel and
  prints the markers afterwards in a fixed order always ends on the same step, so across two days
  of one repository's gate — 145 jobs, 55 of them failing — 16 were blamed on `build web`, which
  the log shows had *passed*; the real failure was `test`. Nothing can recover the true step from
  the markers alone, so rcm no longer pretends: `/api/status` carries `failed_step_guessed`, the
  recent results — on the web page and in `rcm top` — write `(guessed)` next to the step, and
  notification hooks get `RCM_FAILED_STEP_GUESSED`. A running job never carries a guess, because
  it has no exit code yet. A step confirmed by `::rcm::step-end::fail` looks exactly as it did
  before — print that marker and the blame is a fact. A job that was cancelled, timed out or lost
  reports its step as a guess whatever the markers say: it ended because it was killed, not
  because that step failed. Jobs that finished before this release report `null`: unknown, which
  is neither. Database schema v11 (one added column; `/api/status` `schema_version` is unchanged —
  keys were only added).
- **The server log now says what a 500 actually was**, not just the exception class. During the
  2026-09-08 outage it recorded `OperationalError` 314 times, which does not distinguish "database
  is locked" from "unable to open database file" — two different problems with two different
  fixes. The message is now appended to the log line, with paths redacted. `server.last_error` in
  `/api/status` is unchanged and still carries only the class: reads are unauthenticated by
  default, so the detail belongs in the log, which only whoever runs the server can read.
- **The example launchd service now raises the file-descriptor limit**, as the systemd unit
  already did. A launchd session defaults to `maxfiles 256`, and the server holds descriptors per
  request thread, per open event stream and per SQLite connection (the database, its `-wal` and its
  `-shm`). On 2026-09-08 a build machine ran out: `sqlite3` could no longer open the database, so
  every request answered with a database error and notification hooks died with `Too many open
  files`, and it stayed that way for twelve minutes until the service was restarted — the queue
  looked alive and answered nothing. The leak behind that particular outage was fixed in 0.2.2
  (request threads close their connection); this is the headroom that keeps the next one from being
  fatal. Both service files now say 4096, and [operating the build
  machine](docs/operating.md#run-as-a-service) says why. Anyone who wrote their own service file
  should set it too.
- **A waiting `rcm run` no longer holds the snapshot bookkeeping for the whole build.** The file
  list and per-file hashes were kept alive until the job finished, long after the tarball was
  uploaded and deleted: a 20,000-file tree sat at 64 MB for the length of the run instead of the
  a waiting client actually needs. On a machine short on memory, `rcm run --no-wait` plus
  `rcm wait --job N` is now documented as the pattern — if the operating system kills the waiting
  client, the shell sees 137, which is not the job failing.
- **`/api/status` barely notices how many jobs you have kept.** A status poll on a server holding
  50,000 finished jobs took 1.4 seconds and now takes about a millisecond. Two things cost that
  time: the median behind every ETA was rebuilt from 45 days of finished jobs on **every** request
  as full job objects (two extra queries and two JSON parses per row, for six fields it reads),
  and picking the eight most recent jobs sorted every finished job in the database. Samples are
  now read as plain rows and only re-read when a job actually finishes; recent jobs use an index.
  Database schema 9. ([#69](https://github.com/monocsp/remote_ci_monitor/pull/69))
- **Remote worker lanes are read in one query instead of one per worker**, which also cuts the
  work behind every server event — 552 statements down to 3 on a fleet of fifty workers.
  ([#69](https://github.com/monocsp/remote_ci_monitor/pull/69))
- **Retired workers are forgotten after a week.** Nothing ever deleted them, so every worker that
  ever registered kept adding `down` lanes to every status document. A worker with a job still
  running is never forgotten. ([#69](https://github.com/monocsp/remote_ci_monitor/pull/69))
- **A worker's log flush no longer stalls other lanes.** Every step marker in a batch opened its
  own SQLite transaction, so one 256 KB flush pushed another lane's claim from 0.03 ms to 275 ms,
  and a large body could exhaust the busy timeout and hand the worker an HTTP 500. Markers are now
  written in one transaction, and a busy database answers `503` with `Retry-After` instead of a
  server error. ([#59](https://github.com/monocsp/remote_ci_monitor/pull/59))
- **Claiming a job no longer scans every job the pool has ever had.** A dedicated index makes it
  constant-time (8.5 ms → 0.003 ms at 200k retained jobs). Database schema 8.
  ([#59](https://github.com/monocsp/remote_ci_monitor/pull/59))
- **Workers no longer poll in lockstep.** Their retry interval was a fixed one second, so a fleet
  that restarted together stayed synchronised and could fill the server's request slots. It is now
  spread over one to two seconds. ([#59](https://github.com/monocsp/remote_ci_monitor/pull/59))
- **The production guard stopped objecting to a worktree that has its own `rcm.toml`.** It read a
  bare `rcm serve` as "this would take the production config", but the search order stops at
  `./rcm.toml` (and `$RCM_CONFIG`) long before `~/.config/rcm/server.toml`, so a test server in a
  worktree was refused for no reason. Naming the production config or data directory explicitly is
  still refused. [Operating the build machine](docs/operating.md#from-a-git-checkout) now spells
  out the search order and what a test server's config should set.

## [0.2.5] - 2026-09-09

A job can send its files back, the queue page answers "did mine finish?" before anything else, and
the build machine can run from a git checkout.

### Added
- **A job can send its files back** (M5e). A preset that declares `artifacts = ["test/**/goldens/*.png"]`
  has those files collected before its workspace is deleted, and `rcm run goldens --fetch-artifacts`
  writes them into the same paths in the tree you submitted — the reason this exists is
  `flutter test --update-goldens`, whose PNGs previously had no way home. A file you edited while
  waiting is never overwritten: it is counted `conflicted` and left alone unless you pass `--force`.
  The result line separates what was compared from what was written (`wrote 12, unchanged 51,
  conflicted 1`). `rcm artifacts N` shows what is there and `rcm artifacts N --fetch --output DIR`
  fetches it later. Failed jobs deliver their files too — a golden diff is worth more than a passing
  one. ([#56](https://github.com/monocsp/remote_ci_monitor/pull/56) · [#57](https://github.com/monocsp/remote_ci_monitor/pull/57) · [#58](https://github.com/monocsp/remote_ci_monitor/pull/58))
- **Artifacts disappear when they are no longer needed** (M5e). Once your session has written every
  file it acknowledges the bundle; if nobody joined that job the server deletes it immediately, and
  otherwise it stays until `artifact_retention_hours` (24) so the others can fetch it too. That
  clock is the bundle's own: `retention_days_success = 0` still leaves it a full day. Deletion is
  reported only after the files are actually gone, and a download already in flight finishes even
  if the bundle expires mid-transfer. New keys: `artifact_retention_hours`, `max_artifact_bytes`,
  `max_artifact_files`, `artifact_storage_max_bytes`, `artifact_timeout_seconds`,
  `artifact_cancel_timeout_seconds`, `artifact_transfer_timeout_seconds`,
  `max_concurrent_artifact_transfers`. Over any limit the job still succeeds or fails on its own
  merits and only the artifacts are dropped, with the reason on the job.
  ([#56](https://github.com/monocsp/remote_ci_monitor/pull/56) · [#57](https://github.com/monocsp/remote_ci_monitor/pull/57))
- **The queue page and `rcm top` show the artifacts** (M5e). A finished job's row carries one line —
  state, file count, size, how long it has left — plus the command that fetches it, copyable. An
  unknown count prints `—`; `0` appears only when the collection really found nothing. File names
  never reach the public status document, so they are not on that line either.
  ([#57](https://github.com/monocsp/remote_ci_monitor/pull/57) · [#60](https://github.com/monocsp/remote_ci_monitor/pull/60))
- **Motion says what is still moving** (M5d-3). A running, queued, uploading or cancelling job now
  pulses; a finished one is still. That is a second channel beside colour, so a glance at the
  corner of the screen separates "still going" from "done" — and every animation sits behind
  `prefers-reduced-motion: no-preference`, so a viewer who turns motion off gets none of it. A
  test proves both halves: zero animations under `reduce`, and at least one without it (a control
  that would otherwise pass on a page that simply has no motion).

### Changed
- **The answer you came for is the biggest thing on the page** (M5d-3). "Your jobs" — did it
  finish, did it pass — is the question this screen gets most often, and it was set at 13px, one
  step *smaller* than body text. It is 20px now, with the other two summary cells at body size, so
  size carries the priority instead of weight alone.
- **Running the build machine from a git checkout is written down.** The service's virtual
  environment can point at a working copy (`pip install -e`) instead of a released wheel, which
  turns an upgrade into `git pull --ff-only` plus a restart. [Operating the build
  machine](docs/operating.md#from-a-git-checkout) now says what keeps that safe: the checkout stays
  on `main` and nothing is edited in it, development happens in a worktree with its own virtual
  environment, and a test server gets its own config, `port` and `data_dir`. The upgrade section
  also shows how to copy the database first — `sqlite3 ".backup"`, not `cp`, which misses the
  write-ahead log. For sessions using Claude Code the rule is enforced rather than trusted: a
  `PreToolUse` hook (`tools/guard_production.py`, wired in `.claude/settings.json`) finds the
  production checkout from the machine's own editable install, refuses edits to it and to the
  server's config and data, and asks before a deploy. A machine with no such install sees nothing.
  ([#61](https://github.com/monocsp/remote_ci_monitor/pull/61))
- **The page reads like a page, not a terminal** (M5d-2). Sentences, labels, buttons and state
  words are set in the system sans face; the monospace face is now kept for what it is for —
  job ids, keys, commit shas, refs, repository URLs, step names, logs and the `rcm run …` command.
  Numbers line up in columns (`tabular-nums`), section headings carry weight instead of
  `text-transform: uppercase` (which gave Korean no hierarchy at all and mangled the Latin mixed
  into it — `5s ago` became `5S AGO`), and the monospace stack finally names a Korean fallback.
- **The host section is folded** (M5d-2). It is the fourth question the page answers, not the
  first, and it was taking a third of the screen. A one-line summary beside the heading says which
  machines are reporting and how they are doing; the section opens itself when a machine is busy or
  a sample has gone stale, and if you open or close it yourself that choice is kept.
- **The queue stopped repeating itself** (M5d-2). The Source column shows the commit alone — the
  repository URL, identical on every row, moved into the expanded block — and the columns have
  fixed widths so the reason takes the slack instead of leaving a hole in the middle of the table.
  In Host pressure, the free space now reads as part of the disk figure (`Disk 30% (699 GB free)`)
  instead of trailing off the end of the line where it looked like it belonged to the GPU.

### Fixed
- **The phone layout had never actually been tested on a phone** (M5d-3). The mobile test opened
  Chrome at `390,844`, but a macOS Chrome window will not go below 500px, so the viewport was 500
  and the assertion (`<= 720`) passed anyway. It now overrides the viewport through CDP and pins
  it at exactly 390 — and checks that the key and requester cells still have both text *and* size,
  which is what a `max-width: 0` regression breaks while leaving the text in place. The phone
  screenshot in the guides is a real 390px too.
- **Four state pills failed contrast in the light theme** (M5d-3). Measured against their own
  backgrounds, `succeeded` was 3.79:1, `cancelling` 3.72:1, `queued`/`cancelled` 3.83:1 and
  `failed` 4.32:1, where 12px semibold text needs 4.5:1. The hues are unchanged; only their
  lightness moved. Dark already passed everywhere.
- **`queued` and `cancelled` had no shape of their own** (M5d-3). `queued` drew the same faint `·`
  used for "unknown", and `cancelled` drew the same filled square as `cancelling` — so those pairs
  were told apart by colour alone. They are now a hollow circle and a hollow square: filled means
  moving, hollow means stopped. (`rcm top` keeps its own glyphs; a terminal has no colour to fail
  back to.)

## [0.2.4] - 2026-09-08

The page speaks Korean, the host card says how much disk is left, and a running step's seconds
count up instead of standing still and then jumping.

### Added
- **How much disk is left, next to CPU and memory** (M5d-2). A host sample now carries `disk`
  (`used_bytes`, `free_bytes`, `total_bytes`, `path`) for the filesystem the jobs actually write
  to — the server's data directory, or a remote worker's own — not the root partition. The host
  card gains a meter reading `Disk 120 GB / 460 GB` with the remaining amount spelled out beside
  it, and Host pressure counts it. Two thresholds decide "full", because one gets it wrong: 85%
  used, **or** under 10 GiB free. A 4 TB disk at 90% is fine; a 60 GB disk at 80% cannot unpack a
  snapshot. API `schema_version` stays 1 — the key is added. ([#48](https://github.com/monocsp/remote_ci_monitor/pull/48))
- **Step timers count up instead of jumping** (M5d-2). A running step used to show whatever second
  the server put in the last status document and then leap ten or twenty seconds when the next one
  arrived. Progress now ships `job_started_at` and per-step `started_at`/`ended_at`, and the page
  counts from those anchors once a second, so `analyze 9s` becomes `10s`, not `26s`. Finished jobs
  keep the server's fixed number, and a browser whose clock offset is unknown keeps showing the
  server's value rather than quietly counting on its own clock. ([#48](https://github.com/monocsp/remote_ci_monitor/pull/48))
- **The queue says what is running** (M5d-2). Rows are split under two headings, "Running now" and
  "Waiting", each with a count, and an empty group says so instead of vanishing. A running row now
  carries what it is doing right now — `step 2/4 analyze 12s` — without being expanded. ([#48](https://github.com/monocsp/remote_ci_monitor/pull/48))

- **The web page speaks Korean, and you can switch it** (M5d-1). It opens in Korean regardless of
  the browser's language and a button at the top right flips it to English; the choice is kept in
  that browser and follows into other tabs. Everything the page writes comes from one catalogue
  (`web/i18n.js`), including the server's outcome codes from M5d-0, so a job the server closed
  reads in the viewer's language while a summary the *job* printed stays exactly as the team wrote
  it. Identifiers never move: preset names, job keys, requester labels, commit shas, refs,
  repository URLs, step names, logs and the `rcm run …` command are the same in both languages.
- **The server says what happened in codes, not sentences** (M5d-0). Every summary the *server*
  writes now carries `summary_code` and `summary_args` beside the English `summary`, so a client
  can render the same fact in its own language: `cancelled_before_start`, `server_restarted`,
  `upload_abandoned`, `snapshot_too_big`, `worker_unreachable` and thirteen more, collected in one
  table (`core/outcome.py`). Arguments are raw values (bytes, seconds, exit codes, names) — the
  side that shows them decides how to format. A summary the *job* printed with `::rcm::summary::`
  has no code; it is the team's own sentence and travels unchanged. The four `*_error` fields, the
  server's `last_error` and a host's `gpu_note` gained `*_code` companions the same way. Database
  schema 5 → 6 (migrates on start); API `schema_version` stays 1 — keys are only added.

### Fixed
- **A remote worker's host sample was being thrown away whole** (regression from M5d-0). M5d-0 added
  `gpu_note_code` to the host document, but the heartbeat parser rejected any sample containing a
  key it did not know, so an up-to-date worker's CPU, memory and GPU silently disappeared from its
  pool's host card. Unknown top-level keys are now ignored and the sample is kept; a sample with no
  recognised key at all is still rejected, and every value is still validated as strictly as before.
  This is what lets a newer worker talk to an older server without going blank. ([#48](https://github.com/monocsp/remote_ci_monitor/pull/48))

### Changed
- Documentation: say plainly that **discovery resolves the address, not who you are**. A token is
  only ever created on the build machine (`rcm token add` writes to the server's database; there
  is no API that hands one out), so a session that has just found the server and shows a green
  `server` row next to a red `token` row is in the expected state, with one step left. Leaving
  `server` out of `client.toml` is also now stated to need 0.2.2+ on both machines, since an older
  client has no discovery and does not compare versions the way `rcm worker` does. And `mode 600`
  on a file holding a token is documented as refused, not merely advised.
  ([#44](https://github.com/monocsp/remote_ci_monitor/pull/44))

## [0.2.3] - 2026-09-08

The documentation rewrite, and discovery failures that explain themselves.

### Changed
- **The documentation was split up.** `README.md` is now a front door (what it is, install, a first
  job, where to go next) and the depth moved into `docs/`: a step-by-step
  [usage guide](docs/usage.md) with annotated screenshots in both languages,
  [configuration](docs/configuration.md), [operating the build machine](docs/operating.md), and
  `CONTRIBUTING.md`. `README.ko.md` mirrors the English README section for section.
  ([#41](https://github.com/monocsp/remote_ci_monitor/pull/41))
- The screenshots are generated by `tools/screenshots/` (headless Chrome capture, then the numbered
  boxes), so they can be regenerated when the UI changes. What each document owns and what a pull
  request has to update is written down in `docs/documentation.md` and the `docs` skill.
  ([#41](https://github.com/monocsp/remote_ci_monitor/pull/41))

### Fixed
- Discovery failures now say **why**. A responder that cannot send logs the errno by name
  (`mdns: send failed: EHOSTUNREACH`) instead of `OSError`, once per cause rather than per packet,
  and on macOS the line names the Local Network permission that a launchd service is denied by
  default. Two consecutive failures set `/api/health.advertise.error`, so a server that advertises
  but cannot be reached no longer reports itself as advertising; `rcm check` shows it as a `warn`
  row (`server cannot be discovered: …`) without failing the check.
  ([#40](https://github.com/monocsp/remote_ci_monitor/pull/40))

## [0.2.2] - 2026-09-08

LAN auto-discovery (M5c) and the fixes from the first week of real use.

### Added
- **LAN auto-discovery** (M5c): a server bound to a non-loopback address advertises `_rcm._tcp`
  over mDNS/DNS-SD (stdlib responder, coexists with mDNSResponder/avahi on port 5353; `advertise`,
  `advertise_name`); sessions with no `server` configured (or `server = "auto"`) find it —
  `rcm discover [--json]`, `rcm check` marks `(found on this network)`, `/api/health.advertise`.
  A multi-homed server (wired + Wi-Fi) listens on every interface and answers with the address
  that routes to the querier first; Tailscale (100.64/10) addresses sort last. `advertise = true`
  with a loopback `bind` logs a warning (found, but unreachable from other machines).

### Fixed
- A notification hook that times out is now killed as a whole process group — grandchildren
  (`python`, `gh`) no longer survive as orphans.
- `rcm run`/`rcm wait` treat a transient `500` from the server like `502/503/504` (retry within
  the 60 s budget) instead of giving up with exit 3.
- `rcm run` checks the token (`/api/whoami`) before building the snapshot, so a rejected token
  fails in a second instead of after packing a large tree.
- "cannot reach" messages are no longer prefixed twice.

### Changed
- README (both languages): "Run as a service" now records three deployment lessons — the
  service `PATH` is the presets' `PATH` (never put the rcm venv first), macOS TCC blocks launchd
  services from `~/Documents`, and notification hooks must read tokens from files.

## [0.2.1] - 2026-09-08

First fixes from real use (a Flutter monorepo gate moved onto rcm) plus the Korean guide.

### Fixed
- Snapshots skip nested git checkouts (`.claude/worktrees/<x>/`, submodule-like directories)
  instead of failing with `snapshot failed: Is a directory`.
- Notification hooks now inherit `PATH`, `HOME` and `LANG` from the server (a hook calling
  `date` or `$HOME` used to exit 1).

### Added
- `README.ko.md` — Korean end-user guide with annotated screenshots (`docs/images/ko/`).
- Notification env carries the job source (`RCM_SOURCE_MODE/REF/SHA/BASE_SHA/DIRTY/REPO`) and
  `RCM_INPUTS`, so a hook can post a commit status for the tested commit.

## [0.2.0] - 2026-09-07

M5: priority, content-addressed snapshot cache, notifications, worker pools and remote workers
(`rcm worker`). Database schema 3 → 5 (migrates on start). API schema stays `schema_version 1`
(additive keys only). Upgrade: install the same release on the server and on every worker
(`rcm worker` refuses a version mismatch).

### Added
- **Priority** (M5a): `rcm run --priority low|normal|high`, preset `priority` defaults that non-admin
  sessions cannot exceed, `rcm bump N` (admin), queue order by priority then age, `queue[].priority`
  and `presets[].priority` in the status document.
- **Snapshot cache** (M5a): content-addressed upload — `POST /jobs/{id}/tree/manifest` returns the
  missing hashes and `PUT …/tree` with `X-RCM-Tree: blobs` sends only those files; blobs are
  purged by age/size but never while an active job references them; `snapshot_cache`,
  `snapshot_cache_days`, `snapshot_cache_max_bytes`, `snapshot_cache_scope`; `source.uploaded_bytes`
  and `source.cached_bytes`; `--no-cache`.
- **Notifications** (M5a): `[[notify]]` rules (argv or url) on job completion, exactly once per
  (job, rule) including after restarts; `server.notify_failures`.
- Database schema version 3 (`priority` column, `blobs` and `notifications` tables); migrates on start.
- **Pools** (M5b-1): `pools[]` in the status document now has one entry per worker pool
  (`default` first); jobs carry `pool`, presets `pool`/`pools`, `rcm run --pool`, `rcm eta --pool`,
  `rcm jobs --pool`; a pool without workers shows `worker_down` and no ETA. Schema version 4
  (`pool` column). All additive keys.
- **Remote worker protocol** (M5b-2): worker tokens (`rcm token add NAME --worker`, `kind` column in
  `rcm token list`, `/api/whoami.kind`), `POST /worker/register|claim|heartbeat`,
  `GET /worker/jobs/{id}/tree` (cache jobs are assembled into a tarball on demand),
  `POST /worker/jobs/{id}/phase|log|finish`; a worker only ever touches jobs it claimed; a
  worker silent for `worker_timeout_seconds` is `down` and its running jobs become `lost`;
  re-registering closes the old jobs as lost; unconfirmed cancels are closed by the server.
  `server.workers[]` gains `worker` and `display_name`, `pools[].lanes` counts live remote
  lanes, remote host samples appear in the pool's `hosts[]` with `source = "worker"`,
  `/api/health` reports `pools_without_workers`. Config `worker_timeout_seconds`,
  `worker_heartbeat_seconds`, `worker_claim_wait_seconds`. Schema version 5 (`tokens.kind`,
  `jobs.worker_name`, `workers` table). Server restarts no longer mark remote running jobs lost.
- **`rcm worker`** (M5b-3): a remote worker process for a pool — `rcm worker --server URL --pool
  NAME --lanes N [--config worker.toml] [--data DIR] [--check] [--once]`, token via
  `RCM_WORKER_TOKEN` or `worker.toml`; downloads snapshots (cache jobs are assembled by the
  server), fetches `git_ref` jobs from its own `[[repos]]`, streams the raw log, reports the
  outcome, heartbeats with a host sample; SIGTERM reports running jobs as `lost` (`worker
  stopped`). Job execution (`runner.py`) is shared with the local worker. `examples/worker.toml`.
- **Multi-pool display** (M5b-4): remote pool headers in `rcm top` always name the pool
  (`queue — empty (pool linux)`, `· paused`), more than five remote worker pills fold into
  `+N workers` (down workers never fold), remote worker host samples are cards in the web Host
  section (`build-02 · pool linux`), `rcm check` gains a `pools` row that fails when every worker
  of a pool is down, and `server.workers[]` entries carry `pool`.

## [0.1.0] - 2026-09-06

First release. One package for the build machine (`rcm serve`) and every session (`rcm run`).
Python 3.11+ standard library only — zero runtime dependencies. API schema: `schema_version 1`.

### Added
- **Server, queue, worker** (M0): SQLite (WAL) queue that survives restarts, worker lanes running
  registered presets only (argv arrays, inputs via `RCM_INPUT_*`), working-tree snapshot upload
  with safe `tarfile` extraction, step markers, SIGTERM → grace → SIGKILL, per-client bearer
  tokens (SHA-256 at rest), `rcm run` / `rcm wait` with exit codes 0/1/2/3 (3 = unknown, never a
  fake failure). Jobs running during a restart become `lost`; nothing disappears from the queue.
- **Visibility** (M1): host sampler (CPU · memory · GPU on Apple Silicon and NVIDIA · top
  processes · 5-minute history), median-based ETAs with confidence, join of identical
  submissions, live events over SSE with polling fallback, `rcm top` / `eta` / `jobs` / `logs` /
  `presets` / `cancel` / `pause` / `resume`.
- **Web UI** (M2): static, dependency-free queue page — Your jobs · Not moving · Host pressure,
  queue with reasons and ETA confidence, host card with sparklines, recent results, log drawer,
  cancel, token entry, mobile layout, dark/light, Lost-connection banner, `#/jobs/N` deep links.
- **Operations** (M3): `git_ref` source mode for deploy presets (`rcm run deploy --ref v1.2.3`,
  commit pinned at submit time, local mirror, detached checkout), retention cleanup of logs,
  snapshots, workspaces and old job records, `read_auth = "basic"` (username = token name,
  password = token; writes stay Bearer-only), launchd and systemd unit examples, concurrency-group
  and signal e2e coverage.
- **Packaging** (M4): `rcm init server` / `rcm init client --server URL`, `rcm version --json`,
  `rcm check` Python row (with `--config server.toml` also data-dir and git rows), install smoke script, release workflow (GitHub Release + optional
  PyPI trusted publishing), Linux server `Dockerfile`.

### Known limits
- Windows is out of scope. GPU numbers exist only on Apple Silicon (`ioreg`) and NVIDIA
  (`nvidia-smi`); other machines report `gpu: null` with a note.
- No partial-upload resume: an interrupted snapshot upload ends as `cancelled`; run `rcm run` again.
- Basic auth is clear text — use it only behind TLS (Tailscale HTTPS or a reverse proxy).

[Unreleased]: https://github.com/monocsp/remote_ci_monitor/compare/v1.0.1...HEAD
[1.0.1]: https://github.com/monocsp/remote_ci_monitor/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.16.0...v1.0.0
[0.16.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.15.1...v0.16.0
[0.15.1]: https://github.com/monocsp/remote_ci_monitor/compare/v0.15.0...v0.15.1
[0.15.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.14.2...v0.15.0
[0.14.2]: https://github.com/monocsp/remote_ci_monitor/compare/v0.14.1...v0.14.2
[0.14.1]: https://github.com/monocsp/remote_ci_monitor/compare/v0.14.0...v0.14.1
[0.14.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.13.0...v0.14.0
[0.13.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.12.0...v0.13.0
[0.12.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.11.1...v0.12.0
[0.11.1]: https://github.com/monocsp/remote_ci_monitor/compare/v0.11.0...v0.11.1
[0.11.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.10.0...v0.11.0
[0.10.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.9.0...v0.10.0
[0.9.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.8.0...v0.9.0
[0.8.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.6.1...v0.7.0
[0.6.1]: https://github.com/monocsp/remote_ci_monitor/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.5.1...v0.6.0
[0.5.1]: https://github.com/monocsp/remote_ci_monitor/compare/v0.5.0...v0.5.1
[0.5.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.4.4...v0.5.0
[0.4.4]: https://github.com/monocsp/remote_ci_monitor/compare/v0.4.3...v0.4.4
[0.4.3]: https://github.com/monocsp/remote_ci_monitor/compare/v0.4.2...v0.4.3
[0.4.2]: https://github.com/monocsp/remote_ci_monitor/compare/v0.4.1...v0.4.2
[0.4.1]: https://github.com/monocsp/remote_ci_monitor/compare/v0.4.0...v0.4.1
[0.4.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.3.3...v0.4.0
[0.3.3]: https://github.com/monocsp/remote_ci_monitor/compare/v0.3.2...v0.3.3
[0.3.2]: https://github.com/monocsp/remote_ci_monitor/compare/v0.3.1...v0.3.2
[0.3.1]: https://github.com/monocsp/remote_ci_monitor/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.9...v0.3.0
[0.2.9]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.8...v0.2.9
[0.2.8]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.7...v0.2.8
[0.2.7]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.6...v0.2.7
[0.2.6]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.5...v0.2.6
[0.2.5]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.4...v0.2.5
[0.2.4]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.3...v0.2.4
[0.2.3]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.2...v0.2.3
[0.2.2]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.1...v0.2.2
[0.2.1]: https://github.com/monocsp/remote_ci_monitor/compare/v0.2.0...v0.2.1
[0.2.0]: https://github.com/monocsp/remote_ci_monitor/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/monocsp/remote_ci_monitor/releases/tag/v0.1.0
