# Operating the build machine

Running rcm as a service, upgrading it, what it exposes, and how to check the numbers it shows.
For what goes *in* the config file see [Configuration](configuration.md); for a first job see the
[usage guide](usage.md).

## Run as a service

Keep `rcm serve` alive across logins and reboots with the example units in `examples/`:

- **macOS (launchd)** — `examples/launchd/com.remote-ci-monitor.server.plist`. Create the
  dedicated user in System Settings → Users & Groups (Standard, no admin). Replace every
  `/Users/rcm` in the file (7 places: the `rcm` binary, `server.toml`, WorkingDirectory, the two
  log paths, `PATH`, `HOME`), then as that user `mkdir -p ~/Library/Logs/rcm ~/Library/LaunchAgents`,
  copy the file there and run
  `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.remote-ci-monitor.server.plist`
  (`launchctl bootout gui/$(id -u)/com.remote-ci-monitor.server` to stop). launchd does not create
  the log directory (a missing one makes the job exit silently) and does not expand `~`, so every
  path in the file is absolute. Logs go to `~/Library/Logs/rcm/server.log`.
- **Linux (systemd)** — `examples/systemd/rcm-server.service`. Copy to `/etc/systemd/system/`,
  then `sudo systemctl daemon-reload && sudo systemctl enable --now rcm-server`;
  `journalctl -u rcm-server -f` shows the log.
- Both raise the **file-descriptor limit to 4096** (`SoftResourceLimits`/`NumberOfFiles` in the
  plist, `LimitNOFILE` in the unit). The server holds descriptors per request thread, per open
  event stream and per SQLite connection — the database, its `-wal` and its `-shm` — and a launchd
  session defaults to `maxfiles 256`, which is not enough. When they run out, `sqlite3` cannot open
  the database and *every* request fails with a database error until the service is restarted; the
  queue looks alive and answers nothing. If you wrote your own service file, set this.
- Both send **SIGTERM** on stop: the server shuts down cleanly and jobs that were running are
  marked `lost` (exit 3 for waiting sessions); queued jobs survive and start after the restart.
- **The log says what is being turned on.** Starting is ten steps — the port, the database, the
  presets, then the seven services the server brings up — and each prints as it finishes, with the
  seconds it took:

  ```
  [rcm] start 1/10 port · http://0.0.0.0:8787 (0.00s)
  [rcm] start 2/10 database · schema v17 (0.31s)
  [rcm] start 3/10 presets · 10 · gate, gate-fast, gate-commit … (0.00s)
  …
  [rcm] start 10/10 discovery · macmini._rcm._tcp.local. (0.02s)
  [rcm] rcm 0.2.8 listening on http://0.0.0.0:8787 · lanes 1 · presets … · data …
  ```

  The `listening on …` banner still closes the sequence and still lists every preset. The steps
  are what to read after a restart that added presets, and they are where a slow start shows
  itself — before this the log stayed empty until everything was up, so a long migration or an
  mDNS responder waiting on Local Network permission looked the same as a hang.
- The `PATH` in the unit is what presets inherit (`env_passthrough`) — add Homebrew and your
  toolchains there. Keep the machine awake (`pmset -a sleep 0` on macOS).
- **A worker on another machine** — `rcm init worker --service-file PATH` writes the launchd plist
  or systemd user unit for `rcm worker` (the same shape as
  `examples/launchd/com.remote-ci-monitor.worker.plist` and `examples/systemd/rcm-worker.service`)
  and prints the command that starts it; see
  [Second build machine](configuration.md#second-build-machine-remote-worker).
- **A worker on Windows itself** is started by a Task Scheduler task. `rcm setup --role worker` writes
  its file and prints the `schtasks` lines that register, show, stop, start and remove it;
  registering takes an administrator window. The task runs a keeper that starts the worker again
  when it dies: after 10 seconds at first, later up to 300 seconds apart. The task has not been
  registered for real yet. `examples/windows/rcm-install-windows.cmd` does all of it in one run, and
  also makes a coordinator, upgrades one and moves the files of a 1.0.x computer; see
  [Windows](usage.md#windows).
- **A coordinator on Windows itself** is set up by `rcm setup --role coordinator` (or
  `coordinator-worker`). Setup writes `server.toml` and the Task Scheduler file, then asks for one
  administrator prompt that registers the boot task `com.remote-ci-monitor.server` (it runs the keeper
  with `--role serve`), opens the firewall for the server's port and for mDNS on Private and Domain
  networks, and, only if you answer yes, changes the Public network that carries the server to Private
  (no other network). It does not overwrite a
  task of the same name that is not its own. What it did is recorded in
  `%ProgramData%\rcm\installed.json`, and `rcm setup --revert-network` undoes it; see
  [Windows](usage.md#windows).
- **A worker inside WSL** on a Windows computer runs with that systemd user unit, and a Task
  Scheduler task (`examples/windows/rcm-wsl-worker.ps1`) holds the distribution open from sign-in on.
  `examples/windows/install-rcm-worker.ps1` sets all of it up in one run;
  see [Windows (WSL)](usage.md#windows-wsl).

Three things learned from a real deployment (a Flutter monorepo gate on a Mac mini):

- **The service `PATH` is what your presets run with** (`env_passthrough` hands it over). Put the
  toolchains first and never the interpreter of the rcm install itself: if the venv that holds
  `rcm` comes first, a preset's `python3` silently becomes that venv's Python (no packages) —
  reference the `rcm` binary by absolute path in the service file instead. On macOS include
  `/usr/sbin` (`sysctl`, `ioreg` feed the host card).
- **macOS privacy (TCC) applies to launchd services.** A service cannot read `~/Documents`,
  `~/Desktop` or `~/Downloads` unless the user grants it, and the failure looks like a hang or
  `Operation not permitted`. Keep `data_dir`, presets, `[[repos]]` mirrors and every script a
  notification hook runs under `~/.local/share` or `~/.config`.
- **One `gh` account is active per machine.** If git's credential helper is `gh auth
  git-credential`, every github.com fetch uses the active account. Running `gh auth switch` for one
  project cuts the server off from a private repository only the other account can read — the
  queue looks healthy while every `git_ref` submission is refused with `Repository not found`.
  Give such a repository its own `token_file` (configuration.md, "Credentials per repository")
  so it no longer depends on which account is active.
- **Hooks have no keychain.** A `[[notify]]` command that calls `gh`, `aws` or similar must read
  its token from a file (mode 600) via an environment variable; the interactive keyring is not
  available and the call blocks until the hook times out.
- **A failed hook is not sent again.** `rcm check` shows `warn  notify  N hook deliveries
  failed…` while the server's failure count is above 0. The count is kept in memory: restarting
  the server (a deploy, a reboot) sets it to 0 and the row goes away, so look in the server log
  (`notify <rule> #<job>: …`) for failures from before the restart.
- **macOS blocks local-network traffic for services you have not allowed.** On macOS 15 and later
  a process without Local Network permission cannot send to the LAN at all — multicast *and*
  ordinary unicast fail with `EHOSTUNREACH` — and launchd services are denied by default. Incoming
  HTTP still works, so the queue looks healthy while `rcm discover` finds nothing and the server log
  says `mdns: send failed: EHOSTUNREACH`. Grant it once in System Settings ▸ Privacy & Security ▸
  Local Network (the entry is the interpreter or binary named in the service file; a Rust worker's
  entry is `rcmw`, see [Local Network permission](#local-network-permission)) and restart the
  service. Until then sessions reach the server by address — `server = "http://<host>.local:8787"`
  in `client.toml` works on the same Wi-Fi without any permission.

## Set a machine up: `rcm setup`

`rcm setup` writes the config file and the service file for one of four roles, from the same
templates `rcm init` uses:

| role | what the machine does | what setup writes |
|---|---|---|
| `client` | sends jobs and reads their results | `client.toml` (mode 600) |
| `worker` | a sub — runs the jobs the main hands it | `worker.toml` (mode 600) and a worker service file |
| `coordinator` | queues jobs and hands them to other machines; runs none itself | `server.toml` with [`lanes = 0`](configuration.md#a-server-that-only-hands-out-jobs-lanes--0) and a server service file |
| `coordinator-worker` | the main — hands out the work and also runs jobs on this machine (today's `rcm serve`) | `server.toml` with `lanes = 1` and a server service file |

The role is not stored anywhere: rcm reads it back from the config files that exist, the same way
`rcm doctor` does. In a terminal `rcm setup --role ROLE` asks for each value, with the
template's defaults; a plain `rcm setup` first searches the network (see *Finding the
coordinator* below) and asks for the role only when it cannot tell. `rcm setup --role ROLE --yes`
asks nothing, and neither does a run without a terminal. Then these flags must be given, or it
stops with exit 2 before writing anything
(options are taken by their whole name only: `--data-dir`, never `--data`; an empty or blank
`--config`, `--service-file`, `--data-dir` or `--label` is a usage error too):

| role | needed with `--yes` | optional |
|---|---|---|
| `client` | `--server URL` | `--by LABEL`, `--config PATH` |
| `worker` | `--server URL`, `--pool NAME`, `--lanes N` | `--label`, `--service-file PATH`, `--config PATH` |
| `coordinator`, `coordinator-worker` | `--bind ADDRESS` | `--port`, `--data-dir`, `--label`, `--advertise` / `--no-advertise`, `--service-file`, `--config` |

```sh
rcm setup                                                   # finds the main, or becomes it
rcm setup --role worker --server http://macmini:8787 --pool linux --lanes 2 --yes
rcm setup --role coordinator --bind 100.101.102.103 --yes   # a Tailscale address
```

**Finding the coordinator.** `rcm setup` with neither `--role` nor `--server` searches the network
for a coordinator before it asks for a role (the same mDNS question as `rcm discover`; a failure
to send is told apart from nobody answering). One answer is used without asking and connects the
machine the way `--knock` does, with or without a terminal (the code is shown on stdout), several
are listed and chosen by number (with no terminal, or with `--yes`, setup stops with exit 2 and
sends nothing), and nobody answering makes **this machine the main**: no question is asked, and
setup writes what `--role coordinator-worker --bind 0.0.0.0 --advertise` would write
(`lanes = 1`, the default data_dir). Once the files are written it says on stdout that no
coordinator answered, that a coordinator which is switched off, has `advertise = false`, listens
only on Tailscale, is on another subnet or is behind a VPN does not answer, and how to undo it:
run the `to remove:` line that setup prints at the end — it stops the service if you started it
and deletes the config file and the service files, also after you ran the `next —` lines — and
then run setup again while the other coordinator is on, and it joins that coordinator. Deleting
only `server.toml` is not enough: an installed service would still refuse the next run. When a
machine is not made the main on its own, setup says why in one line (what it found, and the flags
that make it one anyway). Just before the write, after the plan, the service
scan and the port check, setup searches once more; a coordinator that has appeared since is used
as above and nothing is written. A search that saw a coordinator in any earlier try is not read
as "nobody" by a later empty one either, and neither is an answer whose address could not
be used. A port that cannot be checked counts as a reason to ask. A search
that is blocked (a send failed, for example `EHOSTUNREACH`, which macOS gives while the Local
Network permission is not granted) is never read as "nobody": setup searches again after 10
seconds, twice, and if it is still blocked it says `cannot search this network: <error>` and asks
for the role with no default answer (with no terminal it stops with exit 2). The same goes for
a search that comes back empty inside WSL, where WSL 2 in NAT mode does not pass mDNS, so setup
cannot say that nobody is there, and for a Windows computer whose network setup rcm cannot be sure
of (next paragraph). Once a coordinator is
chosen there are no other questions (one lane unless `--lanes` says otherwise, the default
service name). An existing config file or a missing `hashlib.scrypt` stops setup before the list
is shown. It does not search when a `server.toml` already exists in the default config folder
(readable or not; `--config` does not change which folder this looks at), when a coordinator-only
flag (`--port`, `--bind`, `--data-dir`, `--advertise`) is given, or with `--role` or `--server`;
running it again on a machine that already is a main says so. A machine that already has a worker
or client config (in the default folder, a broken link there, the file `--config` names,
`./rcm.toml`, or `RCM_TOKEN`, `RCM_SERVER` and `RCM_WORKER_TOKEN` in the environment), an rcm
service installed under any label, port 8787 in use, a system other than macOS, Linux or Windows
(Cygwin and MSYS are not Windows here: they ask), or a run with `--knock`, `--pair`, `--pool`, `--lanes` or `--by`
never becomes the main on its own: a blocked or empty search falls back to the role question.
`--knock` and `--pair` runs search as often as the plain run does (three times, 10 seconds
apart, saying why when blocked). WSL is recognised by the kernel name or by `WSL_DISTRO_NAME` or
`WSL_INTEROP`.

**A Windows computer as the first main.** An empty search on Windows is read as "nobody is there"
only when rcm can tell that the search could have been answered. The search must have ended
without an error, and every network rcm counts must be one it sent its question on. A network is
counted when its adapter is up and has an IPv4 address (a link-local `169.254.x.x` one too) and is
not one of these, which are left out: the loopback adapter, an adapter of interface type 53
(virtual) or 131 (tunnel; Tailscale and most VPNs are one of these), and an adapter that has
neither a connection profile nor a default gateway (the `vEthernet` of WSL and Hyper-V is that).
Which adapters are left out is decided by that type and that test, not by the name. A counted
network must be Private or Domain. A Public one makes the answer unsure, and so does one with a
default gateway but no profile yet (Windows is still identifying it), however many other counted
networks are Private. It is unsure as well when one adapter matches several IP configurations or
profiles or none, when a counted network is not one the search asked on, and when any list it
reads (adapters, firewall rules, products) is missing or has a value rcm does not know. A rule
list that is genuinely empty is read as empty. For each counted network's firewall profile the
firewall must be off or let multicast answers in: not blocking all inbound connections, not
disabling unicast responses, and no enabled inbound UDP block rule that applies to the port the
search answered on (or to every port when that is unknown), to rcm's Python or to every program.
A firewall of another maker, or a value that cannot be read, is unsure too. When it is unsure
setup says why on stdout and asks for the role, with `coordinator-worker` as the default answer
(an empty answer takes it); with no terminal it stops with exit 2 and never makes the computer
the main. A task of rcm's that is already registered in Task Scheduler, under any name, or a task
list that cannot be read, also keeps the computer from becoming the main on its own, as an
installed service does. Opening mDNS
5353 in the firewall is not what is checked: it is the answer to the search that matters.

The search ignores `0.0.0.0`, multicast and broadcast addresses, `localhost` and loopback
addresses sent from another computer (also when they arrive as the server's host name), keeps at
most 64 servers (answers that cannot be listed do not count) and 4 addresses per server, and
tells two servers with the same name and port apart by their host name. If rcm servers answered
but none of the answers could be listed, the search ends with the error `EADDRNOTAVAIL`, so it
reads as blocked, never as "nobody" (a packet that is not an rcm answer does not count). Setup
writes nothing until the coordinator has proved the code. See
[Letting the coordinator connect this machine](configuration.md#letting-the-coordinator-connect-this-machine---knock)
and the usage guide's
[second machine](usage.md#11-a-second-machine).

**`rcm` with no arguments.** In a terminal (stdin and stderr both), on a machine with no config at
all, `rcm` asks `No rcm config on this machine yet. Set it up now?` and runs `rcm setup` on yes.
Everywhere else it prints the usage and exits 2, as before: without a terminal, after a no, and
when any config is there. A config is `$RCM_CONFIG`, `./rcm.toml`, `server.toml` or `client.toml`
under `$XDG_CONFIG_HOME/rcm` or `~/.config/rcm`, `worker.toml` in `$XDG_CONFIG_HOME/rcm` (or
`~/.config/rcm` without `XDG_CONFIG_HOME`), or only environment variables: `RCM_SERVER` or
`RCM_TOKEN` for a client, `RCM_WORKER_TOKEN` for a worker. An `$RCM_CONFIG` that names a missing
file is a usage error, and nothing is asked.

**Where it writes.** Config files go to `$XDG_CONFIG_HOME/rcm` (or `~/.config/rcm`), or to
`--config PATH`. The service file goes next to them, in `<config dir>/service/<label>.plist` on
macOS, `<config dir>/service/<unit>` on Linux or `<config dir>\service\<label>.xml` on Windows,
or to `--service-file PATH`. It does not go to
`~/Library/LaunchAgents`: launchd would start anything there at the next login. A `--service-file`
or `--config` inside a folder the service manager reads (`~/Library/LaunchAgents`, `/Library/LaunchAgents`,
`/Library/LaunchDaemons`, `~/.config/systemd/user`, `/etc/systemd/user`, `/etc/systemd/system`)
is refused with exit 2; on macOS the match ignores case, as the disk does
(`~/library/launchagents` is the same folder). The label is
`com.remote-ci-monitor.server` or `com.remote-ci-monitor.worker` unless you pass `--label`; the
systemd unit of a standard label is `rcm-server.service` or `rcm-worker.service`, and of any
other label `<label>.service`. The server service file has the file-descriptor limit of 4096,
`HOME`, `WorkingDirectory`, a `PATH` with `/usr/sbin` and without the venv's `bin`, and a log
named from the label: `server.log` and `worker.log` for the standard labels, `<label>.log`
otherwise, under `~/Library/Logs/rcm` (launchd) or `~/.local/state/rcm` (systemd); the worker's
systemd unit gets the same `HOME` and label log. It runs the `rcm` that ran setup by its absolute
path; setup warns when it could only find an `rcm` on `PATH`.
In a systemd unit a path with a space, `%` or `$` is written the way systemd reads it (quoted,
`%%`, `$$`); a path with a line break or another control character is refused with exit 2.

**It registers and starts nothing.** It prints the lines to run yourself, with absolute paths and
your numeric user id in `gui/<uid>` (`gui/501`, what `id -u` prints), so a pasted line holds no
shell substitution:

```sh
mkdir -p <log folder> <LaunchAgents folder>
cp -n <config dir>/service/<label>.plist <LaunchAgents folder>/<label>.plist
cmp -s <config dir>/service/<label>.plist <LaunchAgents folder>/<label>.plist && launchctl bootstrap gui/<uid> <LaunchAgents folder>/<label>.plist || echo "not started: the installed file differs from the one setup wrote, or the start failed; to replace an installed one: launchctl bootout, cp without -n, launchctl bootstrap"
```

On Linux the start is `systemctl --user daemon-reload && systemctl --user enable --now
<unit>`, and before it setup prints `sudo loginctl enable-linger $USER`: on a machine nobody logs
in to there is no user manager to start the service otherwise, and without it the service stops
when you log out. `cp -n` never replaces a file already installed, and the start runs only when the
installed file is the one setup just wrote. When a service with the same label is already loaded
(setup only asks: `launchctl print`, or `systemctl --user is-active` and `is-enabled`), it says so
and leaves it alone. Then, and when `--force service` rewrote a service file that was there, it
also prints the order that replaces the installed one: `launchctl bootout gui/<uid>/<label>`,
`cp` without `-n`, `launchctl bootstrap gui/<uid> <file>`, or `systemctl --user disable --now
<unit>`, `cp`, `systemctl --user daemon-reload`, `systemctl --user enable --now <unit>`. Only
launchd's `Could not find service` and systemd's `is-active` exit 3 with `inactive` or `unknown`
on its output count as not loaded (`activating` or `reloading` does not, and `failed` means the
unit is there, so it counts as loaded); any other
answer (no user session, `Failed to connect to bus`) is "could not tell", with a warning that the
printed start may fail on that machine. Once the file is installed, `rcm doctor` reads the
installed copy, `--label` or not.

**To remove it.** Unload the service, then delete the installed file and the files setup wrote.
On macOS: `launchctl bootout gui/<uid>/<label>` and `rm -f ~/Library/LaunchAgents/<label>.plist`;
on Linux: `systemctl --user disable --now <unit>`, `rm -f ~/.config/systemd/user/<unit>` and
`systemctl --user daemon-reload`. The config file and `<config dir>/service/<file>` go the same
way; a `data_dir` and its database stay until you delete them. setup prints this as one
`to remove: …` line with its own paths, just before its last line. In that line the service is
unloaded and its installed file deleted only when `cmp -s` finds the installed file is the one
setup wrote (`cmp -s <staged> <installed> && { launchctl bootout …; rm -f <installed>; }`), and
deleted even when the unload fails (a service already stopped); a file someone else installed
under that name is left alone. The line just above it says so: if the service is still running
when the unload fails, stop it first. When a service with the label was already
loaded before setup ran, the line adds that it may not be one setup wrote.

**What it refuses or warns about.**

- **A production service's files.** Just before it writes, and once more right before the first
  write, setup looks for the rcm services on this machine: every `*.plist` in
  `~/Library/LaunchAgents`, `/Library/LaunchAgents` and `/Library/LaunchDaemons`, and every
  `*.service` in `~/.config/systemd/user`, `~/.local/share/systemd/user`,
  `$XDG_CONFIG_HOME/systemd/user`, `$XDG_DATA_HOME/systemd/user`, `/etc/systemd/user`,
  `/etc/xdg/systemd/user`, `/etc/systemd/system`, `/usr/local/lib/systemd/system` and
  `/usr/local/lib/systemd/user` that starts `rcm` or `python -m remote_ci_monitor[.cli]` (or is
  named like one). An `rcm` started under another name counts: a link whose target is named `rcm`,
  or another executable in the `bin` of a virtualenv that has rcm installed. The user places are
  read under both `$HOME` and the account's home from the password database, so a `HOME` pointed
  elsewhere does not hide them. For each service it reads the `--config` it starts with, every
  `data_dir` it may use (the config's, the unit's `--data-dir` and the data-dir variable in its
  environment, all of them, whichever wins), the virtualenv of the executable it runs (for
  `<venv>/bin/python -m …`, the folder that holds `bin/python`) and that virtualenv's editable
  source checkout; it opens no database. A config file, service file or `data_dir` that is one of
  these or inside one is refused with exit 1, `this is <label>'s <service
  file|config|data_dir|venv|checkout> — refusing`, and nothing is written; no flag overrides it. A
  label equal to an installed rcm service's label (or unit name) is refused the same way unless you
  pass `--force service`, that service's file sits in the label's install place and it is byte for
  byte the one setup writes now (or the copy under its config folder). That exception covers the
  label only: the service's config, `data_dir`, virtualenv and checkout stay refused, so to rewrite
  a service setup installed, remove it first; the refusal says so (``remove the installed service
  first — see the `to remove:` line from the run that installed it``). An rcm-looking service whose
  `--config` or `data_dir` setup cannot resolve (no `--config`, `sh -c`, a `~` with no known home),
  or that has lines setup does not follow (`EnvironmentFile=`, a specifier in `Environment=`, `$VAR`
  or `${VAR}` in `ExecStart=`, a line it cannot parse), also stops it, naming the file, and so does
  a command line that shows rcm in a form setup cannot read (`sh -c "cd x;rcm serve …"`, `(rcm …)`,
  `'rcm'`, `$(which rcm)`: `… looks like an rcm service, but its command line runs rcm in a way
  setup cannot read … refusing`) or a unit with more than one `ExecStart=` that starts rcm. Units
  are read with systemd's rules for continued lines and comments, but C-style escapes (`\x2f`, `\s`)
  are not decoded: a line ending in a backslash goes on with the next, comment lines in between are
  skipped, spaces around `=` do not count, only lines in `[Service]` count (and lines before any
  section header), and every `ExecStart=` is read, an empty one clearing those before it; an
  `ExecStart=` that still cannot be parsed stops setup when the file mentions rcm. A file setup is
  not allowed to read or stat, or cannot read for another reason, is judged by its name: one that
  looks like rcm (or links to a file that does), or a name setup cannot judge, stops it; a file
  named for another program only gets the warning `could not read <file> — skipped; if it runs rcm,
  setup cannot protect it`. When setup cannot find the account's home in the password database it
  refuses (`cannot find this account's home — refusing`) rather than trust `$HOME` alone. Paths are
  compared with symbolic links resolved and, on macOS, without case, and so are labels; install
  places are compared the same way, so a link to a folder the service manager reads is that folder.
  This holds for the services setup can find in those places only. It does not see a server started
  by hand, a service loaded straight from a file outside those places (`launchctl bootstrap <path>`,
  `systemctl link <path>`), another user's services, units under `/run`, `/usr/lib` or `/lib`, a
  unit path or command written with systemd escapes, template (`name@.service`) and transient units,
  drop-ins (`<unit>.d/`), the contents of an `EnvironmentFile=` (it refuses instead), a unit created
  after the last check, an unreadable file whose name does not look like rcm (it warns instead), or
  a wrapper script that starts rcm from a service whose label and command do not look like rcm.
  Nothing in setup stands between those and their files.
- An existing config or service file is kept: the run stops with exit 1 and writes nothing.
  `--force config`, `--force service` or `--force` (both) replace them. When a write fails part
  way, what was already written is undone. An existing `server.toml` that is not TOML or not
  UTF-8 does not stop setup: it warns `could not read <path>` and goes on, and only
  `--force config` replaces that file.
- A `data_dir` that already holds `rcm.sqlite3` is refused with exit 1. `--reuse-data-dir` keeps
  using it; setup then reads the schema version from the file's header, without opening the
  database, and warns when it differs from this build's (the service migrates an older one when it
  starts). `--data-dir` is written as an absolute path.
- A port something already listens on gets a warning. setup binds the port once to check and
  connects to nothing.
- `--bind` must be an address of this machine or `0.0.0.0`, written as an address: a name
  (`localhost`, `macmini.local`) is refused with exit 2, `give an address, not a name`, because
  setup looks no name up. An IPv6 address goes without brackets (`[::1]` is refused with exit 2
  and that hint) and is written in its short form, so `0:0:0:0:0:0:0:0` is `::`, every address.
  A Tailscale address is the
  recommended choice: setup writes `advertise = false` (mDNS would hand LAN workers an address
  they cannot reach, so give workers the URL) and warns that everyone on the tailnet can read the
  queue. A LAN address or `0.0.0.0` gets the warning that anyone on the network can read the queue,
  the shelf and the machine list, and a LAN address also the advice to reserve it in your router.
  `127.0.0.1` gets a warning that no other machine can connect.
- A `coordinator-worker` on a machine that already has `worker.toml` gets a warning: the two run
  two sets of lanes on one host. When `--config` puts this config outside the folder that
  `worker.toml` is in (a test install next to a running one), the warning names that file as
  another rcm install's, separate from this config.
- A flag the role does not use (`--lanes` for a coordinator, `--pool` or `--server` for a
  coordinator, `--advertise` for a client) gets one warning line naming them.
- When setup cannot tell whether the port is free, or whether a service with the label is already
  loaded, it says so instead of staying quiet.
- When a file cannot be put back after a failed write, the error names it (`could not restore
  <path>`).

**A second install on the same machine.** To try rcm next to an install that runs as a service,
give the test its own port, label, config and data folder, and keep it off the network:

```sh
rcm setup --role coordinator-worker --bind 127.0.0.1 --port 8790 --no-advertise --label com.example.rcm-test --config ~/rcm-test/server.toml --data-dir ~/rcm-test/data --yes
rcm serve --config ~/rcm-test/server.toml
```

Start it in a terminal like this rather than installing its service file: launchd starts an
installed plist again at every login. Clear `RCM_*` from the shell, then reach it with
`RCM_SERVER=http://127.0.0.1:8790` and a token made with
`rcm token --config ~/rcm-test/server.toml add NAME`. The refusals above keep setup off the running
service's files. Nothing keeps another build from opening the running install's database when you
give it that `--config` or `--data-dir`, and opening it migrates it.

**Tokens.** setup creates none, opens no database and prints no token. A coordinator prints the
two commands to run once its service is up, with the same `rcm` the service runs, so that no other
build opens (and migrates) its database: `<rcm> token --config <server.toml> add CLIENT_NAME` (a
client token, never `--admin`) and `<rcm> token --config <server.toml> add WORKER_NAME --worker`.
It prints them on a machine without launchd or systemd too. A client is told to get a token from
the coordinator and set `RCM_TOKEN`; a worker to put the worker token in `worker.toml` as
`token = "…"`, because a service does not see the `RCM_WORKER_TOKEN` of your shell, and it gets
that line before the lines that start its service: a worker without a token is refused and
restarted over and over.

**At the end** it runs the checks that need no server (Python, SQLite, the open-files limit of the
service file it wrote, whether the config file reads, and the host) as advice that does not change
the exit code, then the `to remove: …` line, and last says to start the service and add the
token (a worker: the token first) and run `<rcm> doctor --role <role>`, with the `rcm` the service
runs and any `--config` or `--service-file` you gave.
Exit codes: 0 written (also when the closing report fails or is interrupted after every file is
written: the last line is `files written; the report failed: …` or `files written; report
interrupted`), 1 not written (an unexpected error is one line, without a traceback, that says what
is on disk), 2 usage, 130 interrupted before every file is written. `rcm setup` does not follow
the server's version.

### What the one-line installer does as administrator

`examples/install/rcm-install.sh` (see [Usage](usage.md#one-line-install-macos-and-linux)) runs as
you. Anything that needs administrator rights comes after pairing, on one screen, with one
question, and is done through `sudo` with these limits. They are what to audit.

- One `sudo -v` asks for the password, and `sudo` reads it from the terminal itself. The installer
  has no `-S` or `-A`, drops `SUDO_ASKPASS` from the environment, and keeps the ticket warm with
  `sudo -n -v` every 60 seconds only while administrator steps run. Every other call is
  `sudo -n -- <absolute argv>`. `sudo` itself and the first word of each argv are looked up in
  `/usr/sbin:/usr/bin:/sbin:/bin` (never in your `PATH`); a program the coordinator named by an
  absolute path is used only when it and every folder above it belong to root and nobody else can
  write them. There is no `sh -c`, no shell and no text from the coordinator's `install` hint.
- A step is a list of actions: write a file (with `/usr/bin/install`), run a command, or check
  one. Each action carries its undo. A step stops at its first failed action and undoes the
  actions that succeeded, newest first; the failed action's own undo never runs. An undo with a
  guard (for example "only if the service is really off") is skipped when the guard fails or an
  earlier undo failed, and the line says `left in place: …`. Failed steps are listed in the
  summary and do not change the exit code.
- Root never opens a file that you own. A file the installer writes is made in a folder that root
  creates for it (`mktemp -d /var/tmp/rcm-admin.XXXXXXXX`, mode 0700, root only): the bytes go in
  through standard input (`tee`), `install -m <mode> -o root` puts them in place, `cmp` compares
  the result with the staged bytes, and the folder is removed (`rm -rf`). All of this runs inside
  the one `sudo` session, so there is still one password prompt. If `cmp` finds a difference, or
  cannot run, the new file is removed (or the earlier one is put back) and the summary says which
  of the two it was; if even the removal or the putting back fails, the path is recorded under
  `kept` and the summary says rcm could not remove it or could not put the earlier file back.
- A file that was already there is copied first to `.<name>.rcm-install-before` and the copy is
  kept; the path is recorded in `rcm-install.json` under `kept`. A copy that a dead run left
  behind (`.<name>.rcm-install-undo`) stops the write: `… already exists and may hold the earlier
  file — move it away and run this line again`. `--remove` never calls `sudo`; it prints
  `the earlier file … is kept at …` and leaves the copy.
- SIGINT, SIGTERM and SIGHUP are held only while administrator steps run: the running action
  finishes, the rest is skipped, the step is undone, `sudo -k` runs, and the exit code is 128 plus
  the signal number. At the password prompt only Ctrl-C counts as a refusal; SIGTERM or SIGHUP
  there stops the install the same way. A computer whose sudo has `timestamp_timeout=0` is
  detected and asked at each step instead.
- The coordinator's tool commands run only after you answer yes, once, and each one is checked
  here again with the rules the server uses. Those that need no administrator rights run after
  `sudo -k`, as you, in a new session with no terminal.
- **sshd.** On a paired worker whose SSH server is off, the same password also turns it on, accepting keys only (decision 620). The step is one `sshd` step. Before anything runs, the installer reads without administrator rights whether sshd is already on (a service state, never the banner on port 22), which package manager exists and whether a `Match` line makes a keys-only setting impossible; an sshd that is on, masked or unreadable, or a `Match` line, means no administrator action at all. Otherwise it writes `/etc/ssh/sshd_config.d/050-rcm.conf` (`PasswordAuthentication no`, `KbdInteractiveAuthentication no`) before it turns anything on, checks with `sshd -T -C …` and a `Match` grep that the result is keys-only, turns sshd on (macOS: `launchctl enable` and `systemsetup -setremotelogin on`, falling back to `launchctl bootstrap`; Debian, Fedora, SUSE and Arch: the package manager and `systemctl enable --now`) and asks `ssh-keyscan 127.0.0.1` whether it answers. On Linux with a firewall on, a second step opens the sshd port. A failed action undoes what came before it; the conf file is removed only after sshd is seen to be off, otherwise it stays and the summary says `sshd may still be running or start at boot here … check sshd before you remove that file`. A failed sshd step is listed as `not done (failed): sshd — …` with a reason line `sshd_off — …` and does not change the exit code. Nothing rcm did to firewall rules is undone, and an sshd package, host keys and the access group stay. `rcm leave` does not turn sshd off (that needs administrator rights). The live check (`scripts/acceptance/m10_sshd_live.sh`, LV115) refuses to run on a production build machine.
- On Linux, `loginctl enable-linger` runs only when `loginctl show-user` says `Linger=no`. On a
  macOS worker, `socketfilterfw --add` and `--unblockapp` for the service's own Python run only
  when the firewall is on and that Python lives under the installer's `python/` folder; a shared
  Python is never allowed (the summary says so).

### The coordinator role of the one-line installer

Run with `--role coordinator` or `--role coordinator-worker` — or with no role on a network where
nobody answers, when the installer becomes the coordinator by itself — the installer also does
this, and nothing else, for the coordinator:

- **The Rust worker binaries.** It fetches `rcmw-aarch64-apple-darwin`,
  `rcmw-x86_64-pc-windows-msvc.exe` and `SHA256SUMS` of its own release from GitHub, compares each
  binary with its line (`aarch64-apple-darwin/rcmw`, `x86_64-pc-windows-msvc/rcmw.exe`; and each
  asset with the `digest` GitHub reports; `SHA256SUMS` is not taken without one), and puts the
  ones that match in `~/.local/share/rcm-install/worker-binaries/<version>/` with mode 0755, after
  looking at every folder on the way: a symbolic link, a path that is not a folder or a folder that
  is not yours stops it. The same folder is written to `worker_binaries_dir` in `server.toml`. The
  macOS binary is required; the Windows one is placed when the release has it, and a release from
  before it existed is installed without a word about it. When anything fails it prints `Rust
  workers will run the Python worker` and the exit code stays what it was.
- **Version probes.** For each commented `[[probes]]` and `[[tools]]` group of the template whose
  program is found on the service's `PATH`, the comment is removed. A `server.toml` that already
  holds a `[[probes]]` table is left as it is.
- **The firewall.** Only when it is on — read without administrator rights — one step opens the
  port (`socketfilterfw --add` and `--unblockapp` for the service's Python on macOS, `ufw allow
  <port>/tcp` or `firewall-cmd --add-port` on Linux). The step has no undo: it could remove an
  opening that was there before. When the state cannot be read, the summary says so and names the
  port.
- **"Done" means answered.** The installer exits 0 only when `GET /api/health` answers with the
  installed version within 60 seconds; otherwise it exits 1 with the service log's last lines.
- **The sign-in link.** The last line is `http://127.0.0.1:<port>/#/token/lt-…`, good once for ten
  minutes. Installed over SSH on a computer with no screen, the link names this computer's address
  from `SSH_CONNECTION` and the ticket also opens from the SSH client's address; when that address
  is not this computer's the link stays on loopback and says it opens only on this computer.

## Check a machine before you use it: `rcm doctor`

`rcm doctor` says what this machine can build and test, and what to install first. It measures the
way the service will run, not the way your shell does: it starts from an empty environment, adds
what the service manager sets (launchd: `HOME` `USER` `LOGNAME` `SHELL` `TMPDIR` `PATH`; systemd
user units: `HOME` `USER` `LOGNAME` `SHELL` `XDG_RUNTIME_DIR` `PATH`) and the variables in the
service file, and runs the server's probes and `requires` checks there. A `JAVA_HOME` exported in
your shell does not count. For a system service (`/etc/systemd/system`, `/Library/LaunchDaemons`)
`HOME`, `USER`, `LOGNAME` and `SHELL` are those of the user in `User=` or `UserName` (root
without one), read from this machine's user database; when this machine does not know that user,
the report says so, does not look for that service's config in your home folder, and exits 3.

```sh
rcm doctor                                    # the role the config files on this machine name
rcm doctor --role worker --service-file ~/Library/LaunchAgents/com.remote-ci-monitor.worker.plist
rcm doctor --role coordinator-worker --json   # the server's own service measurements
```

| role | what it reads | what decides the exit code |
|---|---|---|
| `worker` | `worker.toml` (or `RCM_WORKER_TOKEN` and `--server`), the service file, and the server's `/worker/spec` | a tool missing for a `pool` preset of this machine's pool, rcm's own needs, or no preset that would come to this machine |
| `coordinator-worker` | the local `server.toml` (never the database) and the server's `/api/health` and `/api/machines`, read with a client token | the same rules, for the server's own lane as its service measured it — for each preset only when the server measured the definition the `server.toml` on disk has |
| `coordinator` | the same files and routes | rcm's own needs and `capacity` from `/api/health`: 1 when no preset has a machine to run on, a warning naming the presets that have none; a `pool` preset that a capable worker in another pool could take is named with that worker (changing it to `any-capable` is yours to decide; rcm changes no preset). With `lanes = 0` and a server that does not report `capacity`, exit 3 |
| `client` | `client.toml` or `RCM_SERVER` / `RCM_TOKEN` | the server answers and the token works |

Without `--config`, `rcm doctor` reads the config the service reads. When a service file is found,
its command line is read with rcm's own parser: `--config` there names the file (`--config=X` and
shortened options too), and its `--server`, `--pool` and `--lanes` (worker) or `--bind` and
`--port` (server) apply as they do for the service. A server service started without `--config`
reads `RCM_CONFIG` from the service file's environment, then `rcm.toml` in the service's working
directory (`WorkingDirectory`; without it launchd starts the service in `/` and a systemd user
unit in the home folder), then `server.toml` in the service's config folder; a worker service
started without `--config` reads `worker.toml` from the service's config folder (the service's
`XDG_CONFIG_HOME`, else `~/.config/rcm`). `RCM_SERVER_*` count only from the service file's
environment. Your shell's `RCM_CONFIG`, `RCM_SERVER_*` and `XDG_CONFIG_HOME`, and the folder you
run `rcm doctor` in, never decide what the service reads. When rcm cannot tell the working
directory (a systemd unit outside `~/.config/systemd/user/` without `WorkingDirectory=`) and an
`rcm.toml` may be there, the report exits 3. Without a service file, the places `rcm init` writes
are read (`~/.config/rcm/worker.toml`, `~/.config/rcm/server.toml`); pass `--config` for a file
anywhere else. `--config` and `--server` given to `rcm doctor` win, with a warning when the
service starts with another `--config` (or a relative one, which depends on the service's working
directory and is not compared). That warning says no service starts rcm with the config given,
names the service it found by label and file with the config that service uses, another
install's, and says the given file was measured as given; with `--service-file` it only says that
the given file starts rcm with another config. With a `--config` outside the default config folder,
the service file `rcm setup` put next to that config (in its `service/` folder) is looked at first,
or its installed copy when one with the same label is installed, so a test install next to a
running one measures its own service. When that folder holds none of the role's files, several,
or one rcm cannot read, doctor picks nothing from that folder and looks in the places it always
has; a test install without one of its own falls back to the running install's service, with that
warning. With the default config, doctor only looks in those places. A `coordinator` or `coordinator-worker` report
with no server config anywhere is a usage error (exit 2): it does not ask whatever answers on port
8787 with the built-in defaults. When the service file cannot be read and no `--config` is given,
or the config the service names cannot be read, rcm does not know what the service runs with: the
report names it, asks the server nothing, and exits 3.

The server's own lane is judged from the server's measurement (`preset_env` in `/api/health`),
but the presets come from the `server.toml` on disk. Each `preset_env` entry carries a `digest`
of the definition the server measured (`requires`, `env_passthrough`, the names in the preset's
`env` and its `PATH`). When it differs from the definition on disk, the server has not reloaded
that config yet: the preset is `unknown` with code `not_reloaded` (run `rcm reload`), and the
report exits 3. A server that sends no `digest` cannot say which definition it measured, so its
presets are `unknown` too.

Each preset shows one state: `ready` (it starts taking jobs once the service reports), `needs
check` (its tools are there and rcm runs its check presets once after the worker registers — not
"ok" yet), `missing` (with the install hint and docs link from the coordinator's `[[tools]]` when
there is one), or `unknown`. An `any-capable` preset that misses a tool is "not coming to this
machine" — a warning, not a failure. A preset for another pool is not listed: the server sends a
worker only its own pool's presets (a worker outside `default` that has not registered yet is
checked against `default` for now). On a remote worker, a preset whose `checks` name a
`local_only` check is "not coming (check is local-only)",
not "needs check": that check never runs there. The server names those checks for each preset in
`GET /worker/spec` (`unreachable_checks`), and `rcm doctor` reads only that key; it does not guess
from which presets the spec leaves out. Against a server that does not send the key, a preset with
`checks` is `unknown` (code `check_unknown`) and the report exits 3. `rcm doctor --role
coordinator` lists every `local_only` preset as "needs a local lane", judged by the same rule the
server places jobs with. A preset the server does not place — an older server that sends no
`placement`, a placement rcm does not know, or no `pool`, `pools` or `checks` where the judgement
needs them — is `unknown` with `applies: unknown`: it is never read as a `pool` preset, so a tool
it misses does not exit 1, and "nothing would come to this machine" is not claimed while it might.
The coordinator's `[[tools]]` hints show for the server's own lane too.

The service file is found in this order: `--service-file`; with `--config FILE`, the one `rcm setup`
put in the `service/` folder next to `FILE` (its copy in the install place instead, whenever a copy
with the same label is installed there — bytes and `--config` are not compared); this step runs
only for a `--config` outside the default config folder, and when that folder holds none of the
role's files, several, or one rcm cannot read, it picks nothing and the next place is tried, so a
config in the default folder goes straight to the standard order; the standard places
(`~/Library/LaunchAgents/com.remote-ci-monitor.*.plist`, `~/.config/systemd/user/rcm-*.service`,
and the system places `/Library/LaunchDaemons/com.remote-ci-monitor.*.plist` and
`/etc/systemd/system/rcm-*.service`, where the Linux server install above puts
`rcm-server.service`); `~/.config/rcm/service/`. Only files that start the role's command (`rcm worker` or `rcm serve`)
count; a file in those places that looks like rcm's but whose command rcm cannot resolve to one of
its own (`env rcm worker`, `sh -c "exec rcm worker"`, arguments rcm would refuse, a label ending in
`worker` or `server` that starts something else) is named as unreadable, since it may be this
role's service. A file there that plainly starts something else — no `rcm` executable or
`remote_ci_monitor` module in its command, and a label that does not end in `worker` or `server`,
like the `rcm-ci-connect` watcher `com.remote-ci-monitor.ci-watch.plist` — is not a candidate. A
file given with `--service-file` is used as given; if it starts another role's command the report
warns, and if rcm cannot resolve its command, the `PATH` and config of what it starts are unknown
(exit 3). Two in the same place need `--service-file` (exit 2 without a terminal). With none, a
worker is measured with the worker's default service `PATH` (the one `rcm init worker` writes) and
the report says so; a `coordinator` or `coordinator-worker` report does not borrow it — the
server's `PATH` is unknown, `measured_in` is `none` unless the server's own measurement was read,
and the report says "no service file for the rcm server was found" and exits 3. A system unit
without `WorkingDirectory=` starts in `/`. A launchd plist without `PATH`
gets launchd's default, `/usr/bin:/bin:/usr/sbin:/sbin`. A systemd unit without
`Environment=PATH=…` is not guessed — the default differs between distributions — so the report
shows no `PATH`, measures no tool and exits 3 until the unit sets one. A unit line rcm does not
follow (`EnvironmentFile=`, `PassEnvironment=`, `UnsetEnvironment=`) and an `Environment=` or
`ExecStart=` value with a systemd specifier rcm does not expand are named by line and key, and the
report exits 3. `%h` in a user unit (`~/.config/systemd/user/`, `~/.config/rcm/service/`) is your
home folder and is expanded; any other specifier, and `%h` in a unit given with `--service-file`
from another folder (it may be a system unit, where `%h` is `/root`), is not. When the line
can change `PATH` (`EnvironmentFile=` always can), the service `PATH` is unknown and no tool is
measured. Write `PATH` out in full in an `Environment=` line. A `$` is kept as written: systemd does
not expand variables in `Environment=`. A service file rcm cannot
read (XML cut short, a plist whose top level is not a dictionary, an argument or environment value
that is not a string, a unit line it cannot parse) is named with the reason, never its values, and
the report exits 3. When one in a standard place cannot be read, that whole place is unknown: rcm
does not measure with another file next to it, since the broken one may be this role's service,
and it does not go on to `~/.config/rcm/service/`, since the service manager reads the installed
file, not that copy. The service `PATH` is then unknown and no tool is measured, as it is for a
file given with `--service-file` that cannot be read. The worker's default `PATH` is used
only when no candidate file was found at all. `--shell-path` measures
once more in your shell and marks the presets whose result differs.

rcm's own needs are rows of their own: Python 3.11.4+ (the `python` row is the Python that ran
`rcm doctor`; when the service file starts rcm with another Python — a `python3.x -m
remote_ci_monitor.cli` command, or the `#!` line of its `rcm` script — a `service python` row
measures that one in the service environment, and is `unknown` when it cannot be run; a macOS
Command Line Tools shim such as `/usr/bin/python3` without the tools installed is not run, as it
would open the install dialog, and the row fails with `missing (needs Command Line Tools)`);
git, when a `git_ref` preset comes to this machine (2.31+ with `token_file`); every `[[repos]]`
entry reachable with `git ls-remote` (a FAIL, since `git_ref` jobs cannot run without it); for a worker, the repository of each `git_ref` preset
in its `[[repos]]` (a FAIL naming the repository, else the job fails with `repo_missing`); the host
sampler's commands on the service `PATH`; and a warning when the rcm install's own `bin` folder
is on that `PATH`. A `[[repos]]` entry with `token_file` is checked the way the worker calls git,
with a credential helper that reads only that file. A row rcm cannot measure is `unknown`, not a
FAIL, and the report exits 3: a git version it cannot read, a `token_file` the user running
`rcm doctor` cannot read (run it as the service's user), repositories when the service `PATH` is
unknown, a `git ls-remote` that timed out or could not run. A `git ls-remote` or `git --version`
that runs past its time limit is stopped with its whole process group, so no credential helper or
`git-remote-https` is left behind. On macOS it also reminds you of Local Network permission and
of keeping the machine awake; rcm checks neither. On Linux a systemd user unit gets a `linger`
row (`loginctl enable-linger`); a system unit does not, and when neither `USER` nor `LOGNAME` is
set the row is `unknown`. A `--service-file` outside both the user unit places and
`/etc/systemd/system` may or may not be a user unit, so its `linger` row is `unknown` too.

| exit | meaning |
|---|---|
| 0 | every preset that comes to this machine is `ready` or `needs check`, and rcm's own needs are met; warnings allowed |
| 1 | a tool is missing, rcm's own needs fail (Python 3.11.4+, git 2.31+ for `token_file`, an unreachable or missing repository), nothing would come to this machine, an unpaired `auto` worker or token-holding `auto` client, a server that cannot prove it is the coordinator this machine paired with, or a paired worker's state file that shows a failure |
| 2 | usage: a bad flag, a config file you gave or that sits in a standard place that does not exist, is not UTF-8 or TOML, or whose `[server]` is not a table, no server config at all for a coordinator role, a server URL that does not start with `http://` or `https://`, several roles or service files to choose from |
| 3 | could not decide: the server is down or older, an answer from it that is not the JSON rcm expects (an HTML page from the wrong port or a proxy, an empty body, a field of the wrong type, a field rcm needs that is missing, `null` or, for a name, empty, such as `ok` and `version` in `/api/health`, `kind` in `/api/whoami`, `presets` and each preset's `name` in `/worker/spec`, `machines` in `/api/machines`), a preset the server does not place, a row rcm cannot measure, a probe timed out, no token or a refused one, a server found on the network that nobody confirmed, a paired machine's server that does not answer its check (or none, or several, found that prove it), a paired worker's state file rcm cannot read or that does not settle it (out of date, written by a process that is gone without saying how it ended, verified but not registered yet, or unknown), a systemd unit without `PATH` or with a line rcm does not follow, a service file it cannot read, a config the service starts with that it cannot read, no home folder |

1 wins over 3, and 3 over 0. `rcm check` keeps its own exit codes. An error rcm did not expect
ends the report with exit 3 and one line, `could not decide: <kind>: <message>` (home folder as
`~`), on stderr and in `undecided`, not with a traceback. Exit 3 also covers a server that has not
reloaded the config on disk, no service file for a server role, a system service whose user rcm
does not know, and a service Python rcm cannot run. The exit code stays the verdict when the
output cannot be written: `rcm doctor | head -1` ends quietly, and on a terminal that is not
UTF-8 the text report replaces the characters it cannot print while `--json` writes them as
`\uXXXX`; a closed stderr drops the usage and could-not-decide lines quietly. Ctrl-C stops the
probes, the `git` and the service Python that are running, with their helpers, and exits 130.

What it never does: it sends the server only read requests (no registration, no capability
report — the server's judgement stays the server's), opens no database, runs no install hint and never uses
`sudo` (as root, as in a container, rcm's own hints drop it; the coordinator's `[[tools]]` text is
shown as written, after control characters, line separators and bidirectional controls are
removed). It prints no home folder (`~` instead),
no preset `env` value and no value from the service file, only the names. Which server it asks
depends on the config. For a client without a token, a server found by mDNS gets no request before
you confirm it in a terminal; `--server URL` skips the question. The name and address it shows in
that question come from the network and are cleaned to one line first. An unpaired worker with
`server = "auto"`, and an unpaired client with a token and `server = "auto"`, are reported as a
problem without looking for a server, and a paired machine asks nobody: it sends its token only to a
server that proves it is the coordinator this machine paired with, found by mDNS or written in the
config ([a paired machine checks the server](configuration.md#a-paired-machine-checks-the-server-before-it-sends-its-token)).
`--offline` skips `git ls-remote` for `[[repos]]` and still asks the coordinator.

`--json` prints one document with these keys, always all of them; a value rcm does not know is
`null`, never a missing key. `doctor_version` is `1`; a later version only adds keys, so ignore the
ones you do not know.

| key | what it holds |
|---|---|
| `doctor_version` · `role` · `exit` | `1`, the role measured, the exit code |
| `measured_in` | `clean_service_env` (worker), `server_service_env` (coordinator-worker, when the server's own measurement was read), `none` |
| `host` | `os` `os_release` `os_like` `arch` `machine` `rosetta` `container` `root` `package_manager` `python` `rcm`; `rosetta` and `container` are `null` when rcm could not tell |
| `server` | `url` `found_by` (`flag`, `config`, `mdns`) `state` (`ok`, `not ok` when the server answers `ok: false`, `unreachable`, `token refused`, `unreadable answer`, `not confirmed`, `not verified` when a paired machine's server did not prove itself, `not checked` for an unpaired `auto` config that rcm refuses, `—`) `generation` `version` (`null` when the server does not say) |
| `pairing` | `paired` (the config holds `pair_secret`), `server_identity` (`verified`, `failing`, `unknown`) and `reason` from this report's own check of the server, and `worker_state` (`state`, `text`, `updated_at`) read from a paired worker's [state file](#reading-a-paired-workers-state-file); `paired: false` and the others `null` for an unpaired config and for the coordinator roles |
| `service` | `file` `manager` `path` `env_names` (names only); `null` for `client` |
| `shell` | `{"path"}` with `--shell-path`, else `null` |
| `rcm_requirements` | rows of `name` `state` (`ok` `warn` `fail` `info` `unknown`) `detail` `needed_for` `install` |
| `presets` | rows of `name` `applies` (`pool` `any-capable` `not_coming` `other_pool` `local_lane_only` `unknown`) `state` `missing` (`tool` `install` `docs`) `checks` `code` `tools` `warn` `note` `shell_differs` |
| `probes` | probe name → `state` `value`, and for the worker role `reference` (what the coordinator itself measured for that probe, `null` when it did not) and `applies` (a preset this machine can receive requires a tool whose `version_probe` is this probe) |
| `to_install` · `versions_unknown` | role `worker`; `[]` for the other roles; not part of the exit code. `to_install`: rows of `tool` `reason` (`missing`: a tool a preset of this machine requires is not here; `differs`: its probe value differs from the coordinator's) `presets` `install` (the text of `[[tools]]` for this OS, else `any`; `null` when there is none) `docs` `here` `coordinator` `method` (`{steps, admin, bin_dirs}` with `{version}` filled in and every step checked again, `null` when the config has no steps for this OS; a step that fails the check leaves `null` and a `method_refused` line). `versions_unknown`: rows of `probe` `why` for an applying probe that could not be compared: `old_server` (the spec has no `reference` at all), `no_coordinator_value` (the coordinator sent `null`: no local lanes, or not measured yet), `here_error` (the probe failed, printed nothing, timed out, or is missing here although the tool is present). rcm lists the steps; nothing in this version runs them. On Windows a step is only the winget command of the worker's own list, `admin` is always `false`, and a step that is not in the list leaves `method` `null` with a `method_refused` line that ends with the command to type ([Windows workers](configuration.md#windows-workers)) |
| `remote_machines` | coordinator roles: rows of `name` `pool` `alive` `eligible` `presets`, each `null` when the server does not say; else `null` |
| `summary` | counts of `ready` `needs_check` `missing` `unknown` among presets that come to this machine, and `applies_unknown`: presets the server does not say whether they come here |
| `problems` · `undecided` · `warnings` | the lines behind exit 1, exit 3 and the warnings; every `unknown` preset that might come, `unknown` probe and `unknown` row of rcm's own needs has its line in `undecided` |
| `irreversible_holds` | roles `worker` and `coordinator-worker`: the open [group holds](#when-a-group-is-held-rcm-release-hold) of jobs that ran on this machine, rows of `job_id` `preset` `group` `scope` `worker` `cause` `since` (`[]` when there is none); `null` when rcm does not know (the server is unreachable, does not send them, or sent one it cannot read) and for the other roles. Not part of the exit code |

macOS Command Line Tools shims: `/usr/bin/git`, `make`, `xcrun` and the other tools that only
forward to the Command Line Tools open an install dialog when the tools are not installed. rcm
treats a file directly in `/usr/bin/` that links `libxcselect` as such a shim and, when
`xcode-select -p` fails, reports it as `missing (needs Command Line Tools)` without running it —
in `rcm doctor`, in the job's `requires` check, in the server's tool rows, in worker probes and
in the `git` row of `rcm check` and `rcm worker --check` alike; `git ls-remote` for `[[repos]]` is
then not run. `rcm serve` with `[[repos]]` does not start on such a shim (`git is missing (needs
Command Line Tools)`), and `git_ref` jobs fail as `git is not installed on the build machine (needs
Command Line Tools)` without running it, so a headless service does not open the
dialog for every job. `rcm doctor` runs `git ls-remote` with the git on the service `PATH`, in the service
environment, not your shell's. `/usr/bin/java` and the other Java stubs are not detected this way.

A worker sends the same host facts (OS version, real arch and Rosetta, container, root, package
manager, Python) when it registers and with each capability report. The server keeps them in
memory only, never in the database, so after a server restart they show `—` until the next
report. `rcm machines --machine ID` prints them on its `host` line. `GET /api/machines` carries
them only to a request with a client token, even when `read_auth = "none"` lets anyone read the
rest; a worker token sent with Basic under `read_auth = "basic"` does not get them.

`rcm worker --check` keeps its rows and adds two: `version` (ok when it matches the server; a
warning when registering will follow the server's version; FAIL when this install cannot follow,
such as an editable or pinned one) and a last line with the number of missing tools that points
at `rcm doctor --role worker`. That line is ok only when nothing is missing, and a warning when
something is or when the server sent no spec to count from (`—`); it never fails the check. A
`/worker/spec` answer that is not rcm's (a list, a string, an HTML page, a probe timeout that is
not a number) is a FAIL on the `presets` row, as a health or whoami answer of the wrong shape is
on the `server` and `token` rows, never a traceback. A server version or token name the server
does not send is left out of the line, not printed as `None`.

With `server = "auto"`, `rcm worker --check` no longer asks about the server it found, as it did
in 0.11.0. An unpaired worker stops with exit 2 before it looks
(`server = "auto" needs a paired worker — …`). A paired worker asks every server it finds (at most
8) to prove itself, checks the one that does, and shows the result in its `server identity` row;
none or several, and that row is a FAIL. In both cases nothing waits for a terminal, so scripts no
longer need `--server URL` for it. The `worker state` row reads what the running worker last wrote
([its state file](#reading-a-paired-workers-state-file)).

## Trial runs on other computers

When more than one computer can take an `any-capable` preset, the server proves a computer before
it sends real jobs there: it runs a job the server's own computer already ran, on the same commit,
on the idle computer and compares the results
([the rules](configuration.md#proving-another-computer-trial-runs)). What that means for the person
who runs the build machine:

- **Nothing to set.** The count is the key `trial:<worker>:<preset>` in `server_state`; a new
  fingerprint, a replaced main or a different result sets it back to 0, and
  `rcm machines --machine NAME` shows `trial 4/10`. A preset that cannot be proven keeps going to
  the machine as before, and so does a preset with `trial_runs = 0`.
- **Real work wins.** A trial runs at the lowest priority, only on a computer whose CPU is below
  `cpu_max_percent`, at most one per computer, and the server cancels it the moment a real job
  could use its lane or its `concurrency_group` (`cancelled_by` shows `rcm:trial`). It sends no
  notification.
- **To stop all trials**, `rcm pause`: nothing new is made while the server is paused (a trial that is
  running is cancelled only by a real job). To stop them for one preset, write `trial_runs = 0`
  on it and `rcm reload`; that also lets every other computer take its jobs without proof.
- **What a script must know.** The environment of a trial has `RCM_TRIAL=1`. A script that publishes
  something (a commit status, a deploy, an upload) must publish nothing then. `scripts/ci/rcm-ci.sh`
  posts no `rcm/ci` status for such a run; the copy the build machine runs is the one you installed,
  so install the new file (see [CONTRIBUTING.md](../CONTRIBUTING.md), the `.bak-` way back) before a
  trial can reach it.
- **Rolling back.** The build before this one does not know `trial_runs`: remove the key first. The
  counts stay in the database, unread.

## Docker (Linux build machine)

`Dockerfile` builds a server image (`python:3.12-slim` + git for `git_ref` presets, non-root user
`rcm`, config at `/config/server.toml`, data volume `/data`, port 8787). macOS build machines should
use launchd instead — the toolchains live outside containers there.

```sh
docker build -t rcm .
docker run -d --name rcm -p 127.0.0.1:8787:8787 \
  -v rcm-data:/data -v "$PWD/server.toml:/config/server.toml:ro" rcm
docker exec rcm rcm token add laptop --data-dir /data
```

Machines that pair with a server in a container need `public_url` set to the address they use
([Docker, proxies and `public_url`](#docker-proxies-and-public_url)), and `pair.key` lives in the
`/data` volume: back it up with the database.

Publish the port on `127.0.0.1` or a Tailscale IP only. Inside a container `ps` and `/proc` see
just the container, so **Host pressure** is less accurate than with a native service, and GPU
numbers need an NVIDIA base image plus `--gpus all`. Your presets' toolchains must be in the image.

A container inherits its file-descriptor limit from the Docker daemon rather than from the image,
so check it (`docker exec rcm sh -c 'ulimit -n'`) and pass `--ulimit nofile=4096` if it is lower —
the same reason as the service files above.

## Change a preset without a restart

A restart marks every job running in a local lane `lost`. That is the right price for new code;
it is the wrong price for adding a preset. `rcm reload` (admin) makes the server re-read its
config file and swap in the new **presets and repos** — nothing is interrupted, and the next job
to be claimed sees the new definition.

```sh
rcm reload                 # from any machine with an admin token
kill -HUP <pid>            # or on the build machine itself
launchctl kill -HUP gui/$(id -u)/com.remote-ci-monitor.server
```

It prints what moved, by name:

```
preset added ipf-verify, ipf-verify-tree · repo added image_place_follower
config: /Users/build/.config/rcm/server.toml
```

**Only `[[presets]]`, `[[repos]]` and `[[probes]]` reload.** A reload starts a new generation:
every worker fetches the new preset and probe list and measures its environment again, and until
it has, it takes no `any-capable` job. `[server]`, `[estimate]`, `[host]`, `[display]`
and `[[notify]]` are read once at start by threads that keep their own copy — the workers, the
janitor, the notifier, the host sampler — so a live swap would not reach them. Rather than apply
half the file, rcm refuses the whole reload and names the section:

```
config unchanged — [server] changed and only takes effect on a restart
```

A job already running is not touched: it was handed everything it needs when it started. A job
still **queued** is matched when a lane claims it, so it runs under the edited definition.

A reload also re-measures the job environment, so `rcm check`'s `service preset tools` row
answers for the presets you just loaded rather than for the ones the server started with.

A reload re-reads the files `server.toml` brings in with `include` too
([presets in their own file](configuration.md#presets-in-their-own-file-include)). To see what a
reload would apply before applying it:

```
$ rcm reload --dry-run
would reload /Users/build/.config/rcm/server.toml (+ presets.dolomood.toml)
  presets changed: gate (argv, timeout_seconds), test-narrow (env)
  presets added:   game-web-smoke
  nothing applied (--dry-run)
```

The server runs the same load and the same refusals as a real reload and stops before swapping
anything in: no generation is started, no worker re-measures. For a changed preset it names the
**keys** that differ, never their values — `env` and `argv` may hold things that should not leave
the machine. `--json` prints the response (`dry_run: true`, `presets_changed_keys: {"gate":
["argv", "timeout_seconds"]}`, …). An older server would ignore the request body and apply the
reload, so `rcm reload --dry-run` asks the server first and sends nothing to a server that does
not know dry runs.

Removing a preset is the one edit to think about. A queued job whose preset is gone does not
wait — it fails at claim with `preset_missing`, the same way it does after a restart. Reload the
removal while jobs are queued against it and you fail them; check `rcm top` first, as you would
before a restart.

Change one of those and you are doing an upgrade-shaped restart; the section above covers it. The
same refusal protects you from a broken file: if the config does not parse or a preset is
invalid, **nothing changes** and the error says why. The running server is never left in a worse
state than before you typed the command. `nothing changed` means the file rcm read is not the
file you edited, or what you edited was in a section that does not reload.

## Upgrade

The order matters. The database migrates one way on the first start of the new build, and an
editable checkout starts serving new code the moment it is pulled — so the running service must
be stopped **before** the code moves, and the preview must not touch the live database. The
sequence below is the same for a wheel and for a git checkout; only the "move the code" line
differs. Before an upgrade to a release with pairing, look at the other machines first
([before you upgrade](#before-you-upgrade)): an unpaired `server = "auto"` worker stops once it
follows the new version.

1. **Verify the new build somewhere else first** — a separate venv or worktree with its own
   config, `port` and `data_dir`.
2. **Preview from that build, against the real config**:
   ```sh
   <new build>/bin/rcm gc --dry-run --config ~/.config/rcm/server.toml
   ```
   This opens the live database read-only, copies it with SQLite's online backup into a private
   temporary directory, migrates and plans **on the copy**, and deletes the copy. The database
   itself is not changed. If the copy cannot be made or migrated — a `StoreError` or any SQLite
   error from a migration statement alike — the command exits 3 (unknown) and says why in one line:
   that is the migration failing *before* your restart, which is the point. If the copy cannot be
   removed afterwards, the command also exits 3 and names the directory that was left behind.
3. `rcm pause` (admin token), then confirm nothing is `running`, `cancelling` or `uploading`
   (`rcm top`). Pausing stops the queue, not submissions: stop the service right after the check,
   or a job that starts uploading in between is cancelled by the stop. Pausing does not stop the
   clock of a [scheduled job](configuration.md#running-a-job-later---at-and---in): one whose time
   falls inside the pause, the stop and the start, plus its start deadline (15 minutes by
   default), ends `expired` instead of running. Look at `rcm jobs --state scheduled` first and
   pick a window that misses them.
4. Stop the service (`launchctl bootout gui/$(id -u)/com.remote-ci-monitor.server` ·
   `systemctl stop rcm-server`).
5. Keep your own copy of the database at this moment (see below), so there is one that predates
   the new build regardless of what the build does.
6. Move the code: `pipx upgrade remote-ci-monitor` (or `pipx install --force <wheel>`), or
   `git pull --ff-only` in the checkout.
7. Start the service. The first start migrates the database — and before it changes anything it
   writes `<data_dir>/backup/rcm.sqlite3.v<old>.bak`, a verified copy of the old database (the
   three newest are kept). If that backup cannot be written, the server refuses to start and the
   database stays as it was. The server takes its port before it opens the database, so a build
   started by mistake next to the running service stops at `Address already in use` without
   touching the database.
8. `rcm check`, the web page, then `rcm resume`.

Queued jobs and a paused queue survive; jobs that were running when the service stopped become
`lost` (exit 3 for waiting sessions). Sessions may run a different patch version — `rcm check`
shows both versions. From 0.8.0 sessions and remote workers follow the new server by themselves:
the next command fetches the server's client, and a running worker finishes its jobs and starts
again on the new version. `RCM_CLIENT_VERSION`, `~/.config/rcm/client-version` or `--no-follow`
keeps one where it is ([keeping clients on the server's version](#keeping-clients-on-the-servers-version)).

Upgrading to worker protocol 2 (database v26): a worker of protocol 1 that already claimed a job
before the upgrade can still finish it. Its finish carries no `group_gone`, the confirmation that
the job's processes are gone, so a job of an
[`irreversible`](configuration.md#jobs-that-must-not-run-twice-irreversible) preset closed that
way holds its concurrency group until you check the machine and run
[`rcm release-hold`](#when-a-group-is-held-rcm-release-hold). Upgrade the workers right after
the server. A job claimed before the upgrade whose preset is no longer in the configuration
counts as `irreversible`, because the server cannot tell: closed that way it holds its
`concurrency_group`, or `irreversible:<preset name>` when it had none.

A copy you make yourself, with the server running, must use SQLite's own backup — `cp` misses
the write-ahead log:

```sh
sqlite3 ~/.local/share/rcm/rcm.sqlite3 ".backup ~/rcm-before-upgrade.sqlite3"
```

### Upgrade a coordinator the installer set up

Run the one-line installer of the new release again on the coordinator. Nothing else needs to be
typed: it builds the new version next to the running one, and then:

1. Creates a short-lived admin token of its own, `rcm-install-upgrade-<8 hex>`, with the **old**
   build (`rcm token add … --admin`), and checks `/api/whoami` says `admin: true`. If not, it
   revokes the token, pauses nothing and exits 1.
2. Places the new `rcmw` (see above), then pauses the queue — unless an operator already paused it,
   in which case that pause is left alone — and waits until no job is `running`, `cancelling` or
   `uploading`. A running [`irreversible`](configuration.md#jobs-that-must-not-run-twice-irreversible)
   job counts; held groups are never released. Scheduled jobs are named first: one that comes due
   while the coordinator is stopped starts late. Ctrl-C while waiting gives the queue back, revokes
   the token, removes the journal and exits 130.
3. Stops the service, records the database header version, switches `current` to the new version,
   starts the service and waits up to 60 seconds for `/api/health` to answer with the new version.
4. Resumes the queue only if it was this upgrade's token that paused it, revokes the token and
   removes the journal.

The journal is `~/.local/share/rcm-install/upgrade.json`: the stage, the old and new version, the
token **names** (never a value) and the header version. Kill the installer at any point and run the
same line again; it revokes every name in the journal first, writes a new name before it creates
the token, and goes on from the stage it died in. After the stop it makes its token only once the
service answers; if that token is not an admin token it leaves the queue paused, says so and keeps
the journal. A journal for another version stops the line with exit 2:
`an upgrade to <to> was interrupted here — run the v<to> line again`.

If the new version does not answer in 60 seconds: with the database header unchanged the installer
goes back by itself (`current` to the old version, start, resume, revoke) and exits 1. With a
header the new version raised and a backup `backup/rcm.sqlite3.v<old>.bak` that still holds the old
header it asks `[y/N]`; yes moves the changed database to `backup/rcm.sqlite3.failed-<to>-<time>`
(it is never deleted), puts the backup in its place and starts the old version. With no terminal,
an empty answer or an unreadable header (`-wal` not empty) it prints `Going back to <old> needs you`,
leaves everything and keeps the journal; see [Going back to the old build](#going-back-to-the-old-build).

A Ctrl-C from stopping the service until the new build answers (the start and the 60-second health
wait), and through a database restore and the start of the old build, is only noted: the service is
started again first, then the installer stops with exit 130 and keeps the journal. When the coordinator cannot
be asked (an error from `/api/status`, `pause` or `resume`) the installer gives the queue back and
exits 1 before the stop; after the start it revokes its token, keeps the journal and says the
queue stays paused. When going back needs you, an unchanged database header revokes the upgrade
tokens with the old build; a changed or unreadable header leaves them active and says so.

A coordinator that does not run from `~/.local/share/rcm-install/versions` (an editable checkout,
or a service the installer did not write) is not upgraded: exit 2 and
`this coordinator was not installed by rcm-install`, with no pause, token or restart. Use the steps
above.

### Going back to the old build

An old build refuses a database a newer build has migrated:

```
database schema version 16 is newer than this build (15) — stop the service, restore
~/.local/share/rcm/backup/rcm.sqlite3.v15.bak (and remove rcm.sqlite3-wal/-shm), or upgrade
```

That refusal is correct — a migration can rewrite data, and reading the columns it knows would
silently show wrong facts. The file the message names is the highest `rcm.sqlite3.v<n>.bak` that
actually exists in `backup/` — after an upgrade that skipped versions it is older than the build
you are going back to, and if there is none the message says `no migration backup found` and
leaves you the copy you made in step 5. Restoring the `.bak` is a **database-only downgrade**:
stop the service, copy the file the message names over `rcm.sqlite3`, delete `rcm.sqlite3-wal`
and `rcm.sqlite3-shm`, start the old build. What you lose is everything that happened after the backup was taken — job rows
finished since then are gone from the database while their `jobs/<id>/` logs and
`workspaces/<id>/` directories are still on disk (the sweeper treats those as orphans and counts
them but does not delete them), and a job number handed out after the backup will be reused. Do
this only when the new build cannot run at all; otherwise fix forward.

Before you roll back below 0.11.0, remove `local_only = true` from every preset, `include` files
included, and the top-level `[[tools]]` tables: an older server does not know either key and
refuses to start.

### From a git checkout

The service's virtual environment can point at a working copy instead of a released wheel:

```sh
~/.local/share/rcm-venv/bin/pip install -e /path/to/remote_ci_monitor
```

The build machine then runs whatever that folder has checked out, and an upgrade becomes `git pull
--ff-only` in it plus the same restart. Keep it on `main`: `main` only takes pull requests from
`dev`, so it is the branch CI has already passed on.

| rule | why |
|---|---|
| Nothing is edited in that folder | its files *are* the running server, and the next `git pull` conflicts with local changes |
| Development happens in a `git worktree` with its own `.venv` (`pip install -e ".[dev]"`) | the code you are changing is never the code the machine is running |
| A test server gets its own config file, `port` and `data_dir` | sharing `data_dir` means two servers writing one SQLite database |

A test server is one file away: the config search order is `--config`, `$RCM_CONFIG`, `./rcm.toml`,
then `~/.config/rcm/server.toml`, so an `rcm.toml` in the worktree is found before the production
one — and that name is already in `.gitignore`. Give it `port = 8788`, its own `data_dir` and
`advertise = false`, so discovery keeps pointing sessions at the real server.

Pull and restart together, with the queue empty. Between the two the running process still holds
the old modules, so a job that starts in that window can load a mix of both.

Claude Code sessions have this wired as a `PreToolUse` hook: `.claude/settings.json` runs
`tools/guard_production.py`, which finds the production checkout from the machine's own editable
install, refuses edits to it and to the server's config and data, refuses a command that would
open the production database with a build other than the service's own (`rcm token …`, `rcm
serve`, `rcm worker` — a different build migrates the database on open), and asks before a
deploy. `rcm gc --dry-run --config` is allowed: it plans on a temporary copy. It also refuses
`rcm serve` on 8787, the production port, even over a test config: `--port 8787`,
`--port=8787` or `RCM_SERVER_PORT=8787`, and a port the shell builds (`--port $P`), since the
hook cannot tell what that becomes. With neither `--port` nor `RCM_SERVER_PORT`, the server
takes the `port` of the config it finds (the search above): a test config that names no `port`
binds the default 8787 and is refused, as are `port = 8787` and a config file that is there
but does not read as TOML with a whole-number port. A `--config` or `RCM_CONFIG` path written as
plain letters that is not a file when the hook looks is refused for every `rcm serve`, `rcm
worker` and `rcm token`, since an earlier part of the same command could copy the production
config there; a path the shell builds (`$D/server.toml`) is not judged. Like rcm, the hook
skips a `./rcm.toml` or `$XDG_CONFIG_HOME/rcm/server.toml` that is a folder.
It reads an option the way rcm's own parser does, so an abbreviation such as `--conf`, `--data-d`
or `--por` counts as the full option, and one that fits two options (`--d` for `--data-dir` and
`--debug`) counts as the guarded one. A repeated option counts by its last value, the one rcm
uses (`--config test.toml --config <production>` is refused), and an empty `--config=` counts as
no `--config`; when the values differ and the hook cannot tell which one rcm takes, it refuses.
Words after a `--` that follows the subcommand are arguments, not options, as rcm reads them:
`rcm token revoke -- --config=x` names a token `--config=x`, and `-h` there is not help. An
option name the shell builds (`--port$E`, `--data-dir$E`) is refused, and so is a word before
that `--` that starts with shell syntax and may expand into an option (`$E--port`,
`{--port,8787}`, a token name `$NAME`); the value of an option (`--config $D/server.toml`) and
the target of a redirection are not judged that way. A machine with no such
install sees nothing. For `rcm setup` the hook does not try to read arbitrary shell. On a
machine with a production install it lets setup through only as **one plain command**: optional
`NAME=value` words, then `rcm` (any path ending in `/rcm`, or `python3 -m remote_ci_monitor`),
then `setup` and its arguments — no `;` `&` `|` `$` `` ` `` `(` `)` `<` `>`, backslash, glob or
line break anywhere, quotes only around a whole value, and `--config`, `--service-file`,
`--data-dir`, `HOME` and `XDG_CONFIG_HOME` given as absolute or `~` paths (a relative path is
refused wherever the session stands). `rcm setup --help` passes in that shape only. For such a
command it asks setup's own resolver where it would write, and refuses a setup that would write
its config or service file anywhere an edit is refused (the production checkout, the service
virtualenv, the server's config folder or data directory) or into a folder the service manager
reads, use a production label, or point a server at the production `data_dir`; paths are
compared as written and with symbolic links resolved. Anything else that could reach setup — a
command naming rcm (or with a variable where the command goes) that holds the word `setup`
anywhere, or where the word after rcm is something the shell builds (`${S}tup`, `` `…` ``,
`s{e,}tup`) — is refused with "run `rcm setup` as one plain command: no ; & | $ ` ( ) < > or
backslash, absolute or ~ paths only". So are `cd /x && rcm setup …`, `env rcm setup …`, a
command line setup would reject, and a failure of the hook itself. If the net itself fails (an
internal error), the hook treats the command as one that can reach `rcm setup` and refuses it.
The hook also refuses any command that holds both a word that could be rcm (`rcm`, a path ending
in `/rcm`, the module word `remote_ci_monitor[.cli]`, a glob such as `r?m`, or — after the launcher — a `$` variable or
`` `…` `` whose last path part is not a plain other name) and, anywhere in it, a launcher that
feeds arguments (`xargs`, `parallel`, `find … -exec`, `fd -x`, `entr`, `rush`, `xe`), whose
arguments come from input the hook cannot read, or one that gives a terminal (`script`,
`unbuffer`, `expect`, `socat`, `tmux`, `screen`, `ssh -t`, Python's `pty`), where the first-run
question would start setup. The refusal names the launcher and the word, and says to split the
command into two Bash calls. The hook does not look at where the launcher stands — `<f xargs rcm`
and `2>/dev/null xargs rcm` are refused like `xargs rcm` — so `git ls-files | xargs grep -n rcm`
is refused too; search text with a tool that is not a launcher. A path through the source tree
(`src/remote_ci_monitor/…`) is not an rcm word, and a variable before the launcher or one that
ends in a plain name (`xargs ruff check "$PWD/x"`) is not either, so `find src/remote_ci_monitor
-name '*.py' -exec ruff check {} +` and `git ls-files src/remote_ci_monitor | xargs ruff check`
pass. Text that only mentions it, such as `git commit -m "… rcm setup …"`, is refused as well.
The one exception is a command that only reads and prints text: when every command in the line
is one of `echo`, `cat`, `grep`, `head`, `tail`, `wc`, `ls`, `cut`, `tr`, `cd`, `true`,
`false` or `:`, called by that plain name, the net reads where each word stands and words in
arguments, quoted text or a here-document body are not commands, so `echo "… rcm setup …" >
note.txt`, `grep -rn "rcm setup" docs | head` and `cat <<'EOF' > note.txt` pass. One thing the
hook cannot read exactly as the shell does puts the whole line back under the net: `$(`,
`` ` ``, `${`, `$[`, `$'`, `$"`, `$~`, an assignment, a backslash (inside quotes too), a `#`,
`(` or `)`, any other command or a command called by its path, a redirection with no command,
or a redirection that writes to a path with a part starting with `.` (`~/.zshenv`,
`.git/hooks/…`), a `LaunchAgents`, `LaunchDaemons`, `systemd` or `autostart` folder in any
letter case, a letter outside ASCII, or shell syntax in it. A line with `cd` that writes to a
relative path is under the net too, since the hook does not follow the `cd`. So
`echo "rcm setup" | sh`, `cd .git/hooks && echo … > post-commit` and
`python3 - <<'EOF' … EOF` (Python runs the here-document) are still refused.
The net refuses some ordinary commands too — a command that names rcm in quoted text next to `$`
or `(`, or a launcher word such as `fd -x` or `expect` anywhere in the line. This is accepted:
pass text through a file (`git commit -F <file>`, `gh pr create --body-file <file>`,
`gh pr comment --body-file <file>`; a title can come from `--title "$(cat <file>)"`) and split
long chains into separate commands.

The hook is the first line, not the last. It judges shell text, and every closed list it keeps
(launchers, shell metacharacters, where a word stands) has an outside: a variable where the
command goes, `sed … | sh`, an interpreter that builds the command, a glob or `r(c)m` in the
command word, a launcher it does not list. Those are left to setup itself, which refuses a
production service's files before it writes (see **What it refuses or warns about** above).

The *service virtualenv* is the one whose editable install (`direct_url.json`) points at the
primary checkout — not whatever `rcm` is first on `PATH`, which in a shell with a worktree's
`.venv` activated is the worktree's build. The hook looks at `~/.local/share/rcm-venv`, then at
the `rcm` named by the installed launchd or systemd unit, then at every `rcm` on `PATH`, and
takes the first with an editable source. The first two are what the service runs, so they count
wherever they sit — a service run from a worktree, such as `remote_ci_monitor-service`, or one
that runs the `.venv` inside its checkout. An `rcm` found only on `PATH` counts only when its
virtualenv lies outside its source and the source is not a linked worktree, so your own
worktree's `.venv` is a development build. What counts is the data
directory the command would *actually* open, in the CLI's own order: `--data-dir`, then
`RCM_SERVER_DATA_DIR`, then the `data_dir` of the config it would pick (`--config`,
`$RCM_CONFIG`, `./rcm.toml`, `$XDG_CONFIG_HOME/rcm/server.toml`, `~/.config/rcm/server.toml`).
So a **copy of the production config** that only changes `port` is refused too — its `data_dir`
is still the production one — and so is a test config run with `RCM_SERVER_DATA_DIR` pointing at
production. `cd <dir> && rcm …` is judged in `<dir>`; `env -i`, `env -u NAME`, `env -S '…'`, `exec`,
`nohup`, `time`, `nice`, `timeout <duration>` (`30`, `1.5m`, `.5`, `1e1`, `inf`), `command` and a `( … )` or `{ … }` group do not hide the command. The hook does not look
inside `bash -c '…'`, `xargs`, `uv run` or `$(…)`, and does not resolve symlinks.
A redirection in front of a command (`2>/dev/null rcm worker …`) does not hide it either.

The Rust worker `rcmw` gets the same refusals. `rcmw run --handoff-fd <n> -- <words>` is judged
as `rcm <words>`, but `rcmw` reads its configuration only from the handoff on fd `<n>`, not from
those words. So on a machine with a production install it passes only when that fd is filled
from a plain file (`3<handoff.json`, in front of the command or after the `--` as well) whose
`data_dir` is not production's. A pipe, a here-string, an `exec 3<…` in an earlier command,
`3<&4`, `3<>` or a `$` in the file name is refused, whatever the words after `--` say.
`cargo run --bin rcmw -- …` (also `--bin=rcmw`, `-p rcmw`, `--package rcmw`) is judged the same
way, and `rcmw supervise … -- <command>` by the command it runs.

The hook judges an `rcmw` command the way it judges `rcm setup`: from a short list of shapes it
reads for certain, and nothing else. On a machine with a production install, a command is under
the `rcmw` net when **anywhere** in its text, quoted text, arguments and here-documents included,
there is a word whose name (the last part of a path) is `rcmw`, a glob that could match `rcmw`
(`r?mw`, `*`), the word `--handoff-fd`, or `--handoff-fd` hidden behind `$` or a glob
(`--handoff-f$X`). The hook reads a word the way bash builds it: it decodes `$'…'` escapes
(`$'\x72cmw'` is `rcmw`), drops the `$` of `$"…"`, takes a `$(…)`, backticks, `${…}` or `$X`
glued to other letters as "anything" (`r$(:)cmw`, `r${X}mw`), and takes one bracket expression
as one letter (`rc[^x]w`, `rc[!x]w`, `rc[[:alpha:]]w`). A word that is only a substitution
(`"$HOME"`) is not a name. The hook does not look for the command's place. Only three kinds of
text are outside the net:

- a command that only prints or searches text (`echo`, `cat`, `grep`, `ls`, as for `rcm setup`);
- the message that `git` or `gh` only stores: `-m`, `--message`, `-F` or `--file` of `git commit`,
  `git tag`, `git notes add` and `git notes append`, and `--title`, `--body`, `--body-file` or
  `--notes` of `gh pr|issue|release create|edit|comment`, also as `"$(cat <<'EOF' … EOF)"`, and a
  here-document when the whole text is that one command line and one `<<'EOF'`
  (`git commit -F - <<'EOF'`). Words outside the message count, and so does a `$(…)` or
  backticks in it. Text that git runs is not a message (`git -c alias.x='!…'`, `git rebase -x`,
  `git bisect run`, `GIT_EDITOR=…`);
- one plain `cargo build|test|check|clippy|doc|fmt …` on its own (`cargo build -p rcmw`), with no
  second command, redirection, `$`, backslash or glob, and before `--` only these options:
  `-p`/`--package <name>`, `--bin <name>`, `--test <name>`, `--lib`, `--tests`, `--release`,
  `--locked`, `--frozen`, `--offline`, `--workspace`, `--all-targets`, `--no-run`, `--no-deps`,
  `-q`, `-v`. Any other option (`--config`, which can make `rcmw` the runner or the
  rustc wrapper, `-Z`, `--manifest-path`, `--target-dir`, `+toolchain`) puts it back under the
  net. The words after `--` (a test-name filter) still count, so does `--handoff-fd` anywhere, and
  `cargo run` is not this case.

The price is that ordinary commands naming `rcmw` are refused unless they are written that way:
`sudo cp target/release/rcmw /usr/local/bin`, `command -v rcmw`, `time cargo build -p rcmw`,
`cd rust && cargo test -p rcmw`, `cargo build -p rcmw > build.log`,
`cargo test -p rcmw --features x`, `rm -rf build/*`, `git add src/[A-Z]*`, `cat ${LOG}w`,
`git grep -e '--handoff-fd'` and `rg -- --handoff-fd`. Each line of a here-document is judged too,
so a document or message whose body holds a refused command line (`rcmw run …`) is refused; write
it with an editor or the Write tool and pass the file (`git commit -F <file>`).

A command under the net passes only as **one plain `rcmw` command** on its own, and then gets the
judgement above:

- one line of printable ASCII, with none of ``; | $ ` ( ) { } \ * ? [ ] # ! ^``, so a single
  command: no `&&`, `||`, pipe, background `&`, `cd`, `pushd`, wrapper (`nohup`, `env`, `sudo`,
  `time`, `tmux` …), `NAME=value` in front, command substitution, glob or backslash;
- the command is `rcmw` (by name or path) or a `cargo run` that picks `rcmw` with `--bin rcmw`,
  `--bin=rcmw`, `-p rcmw` or `--package rcmw`; a `cargo run` that names no binary is not read;
- a `~` only as the unquoted start of a path (`3<~/h.json`); bash leaves a quoted one as it is
  (`3<'~/h.json'` is `./~/h.json`), so that shape is refused;
- `rcmw run --handoff-fd <n> [-- <rcm worker words>]` exactly as `rcmw` takes it (not
  `--handoff-fd=<n>`), and fd `<n>` is filled by exactly one `<n><file>` (`<file>` for fd 0). A
  second redirection of the same fd is refused rather than guessed: bash uses the last one and
  zsh's MULTIOS joins them. Output redirections (`>log`, `>>log`, `2>&1`, `&>log`) are fine;
- `rcmw supervise … -- <command>` follows the same rule for the command it runs, which must not
  be a wrapper or `NAME=value`.

Anything else gets `cannot judge — …` and is refused, even with a test handoff, for example a
copy of the binary under another name (`/tmp/w run --handoff-fd 3 …`), `tmux new -d "rcmw run …"`,
`cd -P /other && rcmw run …`, `cp prod.json h.json && rcmw run …`, or `3<good.json 3<prod.json`.
When the command would be refused on its own too (a production handoff or config), that reason
follows. Run the plain `rcmw` command as its own Bash call, for example
`rcmw run --handoff-fd 3 3<handoff.json`, or start the worker with
`rcm worker --config <test worker.toml>`.

The hook stops mistakes. It does not see a deliberate way around it: a renamed binary called from
a script file, a command that hides both names (a variable or a brace such as `r{c,}mw` for the
name, and a variable that builds `--handoff-fd`), or an alias or function from a shell profile.
This is the same line as the `rcm` rules. The hook does not promise to see through every name or
`--handoff-fd` hidden on purpose with quotes, escapes, substitutions, globs or variables; it is
there to stop mistakes. It does not resolve symlinks either: a renamed copy is
out of reach anyway, and a renamed `run` still shows `--handoff-fd`, so it falls outside the plain
shape and is refused.

A crash of the hook while it judges a command that names `rcm`, `rcmw` or `cargo` is a refusal
too; for any other command the hook warns and lets it run. For every command the hook splits the
text as the shell does: a `\`-newline joins two lines, a backslash escapes the next character,
`\'` inside `$'…'` does not end it, and a single `&` starts a new command, also right after a
quoted redirection target, so `true & rcm worker --config <production>` and
`echo >'f'& rcm worker --config <production>` are refused. A here-document body is split as a
text of its own, so an apostrophe in it (`it's`) does not hide the command after its closing word,
and a quote over two lines of a body that `bash <<'EOF'` runs is read as bash reads it. The closing
line is judged as well, so a `<<` that the shell does not open (in a comment or `$[1<<2]`) hides no
line.

## Keeping clients on the server's version

A session machine runs the server's version of `rcm`. Before a command that talks to the server
(`rcm run`, `wait`, `jobs`, `check`, and commands this `rcm` does not know yet), the installed
`rcm` asks the server which version it runs. When the two differ, it downloads the wheel the
server hands out, checks its sha256, unpacks it under `~/.cache/rcm/clients/` and starts itself
again from there. It is the same Python and the same process (`exec`), so the exit code, signals
and the JSON on stdout are the command's own; `ps` shows the followed process as
`python -P -c …` followed by your arguments. On Windows it is a second process instead
([Following on Windows](#following-on-windows)). Upgrading the server is enough: each session
follows on its next command, upward or downward. The first download prints one line on stderr:

```
rcm: following server v0.8.1 (installed v0.8.0) — fetched 707.7 KB
```

Later commands run straight from the cache and print nothing. The server's version is asked at
most every 10 minutes per server address (`rcm check` always asks). A server that did not answer
is remembered for 60 seconds, so a script that calls `rcm` in a loop does not wait 3 seconds on
every call.

The installed `rcm` is now the bootstrap: the bootloader that decides which code runs. Each
session machine needs `0.8.0` or newer installed once, and `examples/session/update-client.sh`
(below) is the way to put it there. After that, upgrading the server reaches the sessions by
itself.

Some commands never follow, because they are the server or work without one: `rcm serve`,
`rcm token`, `rcm init`, `rcm discover`, `rcm version`, `rcm skills` and `rcm gc --config …`.
`rcm doctor` does not follow either: it measures what this install can do. Nor does `rcm setup`,
which writes this machine's own config.
`rcm worker` follows at its own moments, described in [remote workers](#remote-workers) below. A call with `--help` or `--version` always shows the installed rcm's help
and version. The help of a command that only the server's version has appears once the installed
rcm is upgraded.

An editable install (`pip install -e`) does not follow by default and runs the installed code.
That is the `.venv` of a development checkout, and the service virtual environment of a build
machine that runs from a checkout: code under development is never swapped for the production
version. `RCM_CLIENT_VERSION=follow` makes it follow anyway.

### Pinning a version or turning it off

| setting | where | values |
|---|---|---|
| `--no-follow` | after `rcm` or after the command, for one call | runs the installed rcm |
| `RCM_CLIENT_VERSION` | the environment | `follow`, `installed`, or a version such as `0.8.0` |
| `client-version` | a one-line file: `$XDG_CONFIG_HOME/rcm/client-version`, else `~/.config/rcm/client-version` | the same three values; `#` starts a comment |

The flag wins over the variable, and the variable over the file. With none of them a wheel install
follows and an editable install does not. A wrong value (`lates`, `../x`) stops a following
command with exit 2 and names the variable or the file, so a typo never silently follows or
silently stops; `rcm version` shows it on its second line. Only the installed rcm reads the file.
It is not a `client.toml` key, because an older version refuses keys it does not know.

A pinned version `X` runs the installed rcm when that is `X`, else a cached `X`, else the server's
wheel when the server runs `X` right now. Otherwise the installed rcm runs with a warning. Once
fetched, a pinned version keeps running from the cache after the server has moved on.

Going down to an older server means that version's parser runs. A flag only a newer version knows,
such as `rcm run --no-supersede` against a 0.5.0 server, ends in that version's usage error
(exit 2). The server would not understand it either.

### When it cannot follow

The command goes on with the installed rcm and says why in one line on stderr. Stdout stays the
command's own, so `rcm run --no-wait` still prints its JSON line:

```
rcm: not following server v0.8.1: sha256 mismatch — running installed v0.8.0
rcm: not following http://macmini.local:8787: cannot reach the server — running installed v0.8.0
```

| reason | when |
|---|---|
| `cannot reach the server` | no answer within 3 seconds (5 in all), an error status, or a redirect — redirects are never followed, so a token never travels to another host |
| `the server's health has a malformed …` | `version`, `client_wheel.path`, `.sha256` or `.bytes` in `/api/health` failed its format check |
| `the server has no client wheel (…)` | `client_wheel: null`, or `/client/…` answered 404 or 503 |
| `the server is too old to hand out its client` | a server before 0.2.6 |
| `the server needs a token to hand out its client` | `read_auth = "basic"` and no token; with a wrong token, `the server refused the token for its client (HTTP 401)` |
| `sha256 mismatch` | the downloaded bytes do not hash to `client_wheel.sha256`; nothing is kept |
| `cannot unpack: …` | a full disk, permissions, a broken zip, or an entry outside `remote_ci_monitor/` and its `.dist-info` |
| `the wheel says v…` | the unpacked `__version__` is not the server's |
| `needs Python …` | the wheel's `Requires-Python` is above this interpreter, or not a plain `>=X.Y` |
| `… is writable by others` · `… belongs to another user` | the cache folder is not yours alone, or its parent is writable by others without the sticky bit |
| `v0.8.0 is not installed or cached and the server runs v0.8.1` | a pinned version that cannot be found |
| `the cached client v… did not load before` | that cached copy failed to start once and is not used again; the next line, `rcm: remove <folder> to fetch it again`, names the folder to delete |
| `cannot start the cached client: …` | the `exec` itself failed |
| `not supported on this platform` | not macOS, Linux or Windows; on Windows also a server of v0.15.1 or older, whose rcm does not run there ([Following on Windows](#following-on-windows)) |

When the server is down but answered before, the cached copy of the version it reported last
(with the same sha256) runs without a warning. An `rcm wait` across a server restart keeps the
server's version, and the command itself reports the lost connection.

### What you see

`rcm version` adds a second line when following is configured, or when the default server has a
record. `rcm --version` is always one line with the installed version:

```
$ rcm version
rcm 0.8.0 (Python 3.12.4, darwin arm64)
follow: on (default) · server http://macmini.local:8787 v0.8.1 checked 3m ago · cached 0.8.1, 0.8.0
```

`rcm version --json` carries the same under `follow`: `mode`, `pin`, `source`, `install`,
`server`, `server_version`, `checked_at`, `cached`, `installed` and `running`. `running` is the
version a following command would run now, and it is what a script should read instead of
`rcm --version`. Nothing in it asks the server.

`rcm check` ends its `client` row with what happened to this call:

```
ok    client        v0.8.1 · same as server · following (installed v0.8.0)
warn  client        v0.8.0 · server v0.8.1 · older · not following: sha256 mismatch — pip install http://macmini.local:8787/client/remote_ci_monitor-0.8.1-py3-none-any.whl
warn  client        v0.8.0 · server v0.8.1 · older · pinned by RCM_CLIENT_VERSION
ok    client        v0.8.1 · same as server · not following (editable install)
```

`same as server` is `ok`; `older`, `newer` and `different build` are `warn` (a heads-up, exit 0).
`older` turns `FAIL` only below `min_client_version`, and then `rcm run` prints one warning line
on stderr before it goes on; the refusal itself, when it comes, is the server's 400. When a
session follows a server down to a version before 0.8.0, that version prints its own older row.

The server logs one line the first time it sees a token's client version on an accepted
`POST /jobs`, for example `client macbook runs v0.8.1`. It keeps no record in the database.

### Remote workers

`rcm worker` reads the same setting: `RCM_CLIENT_VERSION`, the `client-version` file, or
`rcm worker --no-follow`. A wheel install follows by default and an editable install does not. The
worker follows at three moments:

- **When it starts.** Before it registers, the worker asks the server for its version. It always
  asks afresh and never uses the 10-minute record, because a restart is usually the moment the
  server changed. When the versions differ, it fetches the server's wheel and starts that version
  in the same process, exactly as a command does, with the same `rcm: following …` and
  `rcm: not following …` lines. If following fails, the worker registers with the installed
  version. When the server could not be reached and the worker started the version it last saw
  from its cache, a server that moved on in the meantime refuses that registration, and the worker
  restarts through the installed rcm (below) instead of stopping.
- **When the server refuses its registration for the version.** That refusal (a 409) now carries
  `server_version`. A following worker asks the server again and starts that version, logging
  `[rcm worker] register: server runs v0.8.1 — following`. When it cannot, it stops with exit 2
  and puts the reason after the server's sentence:

```
rcm: worker version 0.8.0, server 0.8.1 — install the same release · not following: sha256 mismatch
rcm: worker version 0.8.0, server 0.8.1 — install the same release · pinned by RCM_CLIENT_VERSION
rcm: worker version 0.8.0, server 0.8.1 — install the same release · not following (editable install)
```

- **While it runs.** Every heartbeat answer carries the server's `server_version`. When it differs
  from the version the worker runs, a following worker *drains*: it takes no new jobs, lets the
  jobs it already has run to the end and reports them, and then starts the installed rcm again in
  the same process, which follows from the beginning. Nothing is lost: a job that was running
  ends with its own result, not `lost`. The same happens when a lane finds that the server forgot
  the worker and refuses its new registration for the version. The log reads:

```
[rcm worker] server runs v0.8.1 — draining: no new claims, restarting when running jobs finish
[rcm worker] drained — restarting through the installed rcm for v0.8.1
rcm: following server v0.8.1 (installed v0.8.0) — fetched 707.7 KB
```

If the server goes back to the worker's own version before the jobs finish, the drain is cancelled
(`server runs v0.8.0 again — drain cancelled`) and the lanes take jobs again; if it moves to a
third version, the worker restarts for that one. A job that finishes while the server is away
(for example during the few seconds it is being replaced) is not given up: the worker keeps the
job's log, its artifacts and its result in a queue on disk and sends them in order once the server
answers again. A lane takes no new job until the queue of its last job is sent. At the end of a
drain the worker waits up to a minute for that queue; then it logs
`job #<id> still not reported — restarting anyway`, leaves the queue on disk, and the restarted
worker sends it before it registers again, so the new registration does not close that job as
lost. The restarted worker waits for that queue for at most 300 seconds of server error answers
(connection failures do not count, because the server is not answering then). After that it logs
`dead session <session> queue not delivered after 300s of server errors — registering; job #<id>
will close as restarted-without-job` (`<session>` is the first 8 characters of the old worker
session's id), registers and takes jobs again, and that job ends `lost`
(`worker_restarted_without_job`). The log and the artifacts are sent again for up to 24 hours
after the job ends. When that window has passed, the worker gives them up and sends the finish
alone, with the size of the log it had (`log_bytes`), logging
`#<id> report: log and artifacts not delivered in 24h — sending the finish without them`; the
server then marks the job's log incomplete. When the finish itself cannot be delivered within those
24 hours, the worker drops the job's queue and logs
`#<id> report: finish not delivered in 24h — dropping the report`. The restart leaves `RCM_WORKER_RESTARTED_AT` in its environment: within 5 minutes of
it, a server version change seen in a heartbeat does not drain again
(`server runs v0.8.1 — not draining: restarted 60s ago`), and jobs go on being served. A refused
registration drains at any time, because that lane cannot take jobs. While the server does not
know the worker, its heartbeats say `heartbeat: worker not registered`. A stop signal during a
drain is an ordinary stop: running jobs are reported as `lost` and the worker does not restart. If
the restart itself fails, the worker logs `restart failed: <reason>` and exits 1, and the service
manager starts it again.

A worker that does not follow (pinned, `installed`, `--no-follow` or editable) never drains. It
logs one line the first time a heartbeat shows another version, for example
`[rcm worker] server v0.8.1 — not following (editable install)`, keeps running, and stops with
exit 2 only when a lane's registration is refused, with the same reason after the server's
sentence. A worker older than this release does not read `server_version` and keeps its version
until it restarts.

A worker started from the cache does not follow by itself a second time. If the server moved again
between its start and its registration, it restarts through the installed rcm, which follows the
new version. Within 5 minutes of a drain restart it stops with exit 2 instead
(`· not following: already following v0.8.1`), and the next start begins again from the installed
rcm. A worker pinned to a cached version stops with `· pinned by RCM_CLIENT_VERSION`.
`rcm worker --once` follows when it starts, stops with exit 2 when its registration is refused,
and ignores a server change while it runs; if a lane's registration is refused, it finishes the
running jobs and exits 2 without restarting. `rcm worker --check` never follows: it runs the
installed rcm and shows the server's version in its `server` row. With `server = "auto"` on a
paired worker, the address found over mDNS is handed to the restarted process, which checks the
server again before its first token request, as every new process does, but does not look for the
server again. An unpaired `auto` worker is refused before it looks, so there is nothing to hand
on. The worker's requests for the health and the wheel carry the worker token; a paired worker
sends them only after the server proved itself.

Under launchd or systemd, starting the server's version and restarting after a drain are an
`exec`: the PID stays the same, the service manager does not count a restart, and the log goes on
in the same file. Before the `exec` the lanes have finished, the heartbeat has stopped and any
capability probe still running is ended. A worker that stops with exit 2 is started again by the
service files that `rcm init worker --service-file` writes (`SuccessfulExit = false` for launchd,
`Restart=on-failure` for systemd), and that start follows from the beginning. A cached copy that
failed to start once is marked and not entered again. The start that finds it broken ends with
`· not following: the cached client did not load`, each later start with
`· not following: the cached client v0.8.1 did not load before`, and both print the line
`rcm: remove <folder> to fetch it again` once, not a traceback. Delete that folder.

If one of its lanes has to register again and the server refuses the version, a worker that does
not follow stops with exit 2, so the service manager starts it again. Before, it stopped with
exit 0 and stayed down. A worker that follows a much older server reads its `worker.toml` with that
version's code, so a key that version does not know (for example `server_name` on a server before
0.5.0) stops it with exit 2.

Worker protocol 2 adds two exits a service manager sees. The server checks a worker's version
before its protocol, so an older worker meets the version refusal above: it follows the server's
version, or it stops with exit 2. An older worker that reports the same version string (a source
checkout) is refused with `worker protocol 2 required: upgrade rcm on this worker` and also stops
with exit 2. A new worker that finds a server of its own version that does not speak protocol 2
stops before it registers with
`the server speaks worker protocol 1 — upgrade rcm on the server (this worker needs protocol 2)`
and exit 3, so the service manager starts it again until the server is upgraded. A worker
replaced by a second process with the same token stops its jobs, reports them `lost` and exits 0,
so it is not started again and the two processes do not take turns. Restarting a worker no longer closes its running jobs
at once: the server waits the [disconnect grace](configuration.md#a-lost-connection-disconnect_grace_seconds),
and the new process checks what its last process left behind.

That exit 0 also means a service worker stays down when you start a second `rcm worker` with its
token by hand. The second process says so when it registers:

```
[rcm worker] replaced 1 other process of worker build-02 — a service worker with this token has stopped and will not start again by itself
```

The server keeps the time it last heard each process in memory only. For `worker_timeout_seconds`
after the server restarts it cannot tell whether a process it has not heard from yet was still
running, so the register answer carries `fenced_sessions: null` and the second process says
`the server restarted recently and cannot tell whether this replaced another process of worker
build-02` instead. Check the service yourself in that case.

When you are done with the second process, start the service again:
`launchctl kickstart -k gui/<uid>/<label>` (launchd) or `systemctl --user restart <unit>`
(systemd).

A worker that stops before it could tell the server how a job ended (the server was unreachable,
or the process was replaced) leaves that job's folder in its `data_dir`. The next worker process
started there finds the folder, checks that the job's processes are gone and tells the server, so
the job closes without holding its group.

Change a worker's `server` or `server_name` only while it runs no job: stop the worker and wait for
its jobs to end first. A paired `auto` worker does not use `server_name` to choose its server (it
uses the one server that proves its identity), but the key still names the owner of its session
folders. The worker keeps a session folder per process under its `data_dir`, owned by the server
it was set up for. After the change it takes its old folders for another worker's,
so it does not stop what an old job left running and does not tell the server; those jobs close
as `lost` only when the disconnect grace runs out.

### Following on Windows

rcm on Windows itself follows by the same rules, as a client and as a worker. An `exec` on Windows loses
the exit code, so the installed rcm stays as a *front*: it starts the server's version as its child,
waits for it and ends with its exit code. Ctrl-C reaches the child. When the front ends, the child and
its jobs end too.

- **A worker is two rcm processes**, the front and the worker, from its start and after any number of
  changes. When the version changes, the worker finishes its jobs and ends, and the front starts the
  next one.
- **The front stays on the installed version**, and so does the keeper, the program that the Task
  Scheduler task starts. Only a new installation changes them, with the worker ended.
- **A second change waits.** For 300 seconds after a change of version the worker does not drain for
  another one, as on every system. On Windows, going back to the version before was measured at 294 to
  296 seconds after the server answered again; jobs went on being served meanwhile.
- **A server of v0.15.1 or older is not followed**, because those releases refuse every command on
  Windows. A client goes on with the installed version. A worker of another version is refused its
  registration and ends with exit 2. The keeper starts it again, up to 300 seconds apart, so it joins
  by itself once the server is upgraded.

The cache folder and `clients/` in it are made for this account only: its access list may name you,
SYSTEM and administrators. The folder above the cache may be read by others but not changed by them.
When that is not so, or when one of the two is a link (a junction too), nothing is fetched or run from
there.

| line on stderr | what it means | what to do |
|---|---|---|
| `rcm: not following …: <folder>: other accounts can open it or own it: <SIDs> — …` or `… is a link — …`, then `rcm: remove <folder> — rcm makes it again for this account only` | the cache itself may hold code that is not the server's | delete the folder that the second line names. Repairing its access list is not enough: what is in it may have been changed already |
| `rcm: not following …: <folder>: other accounts can replace it: <SIDs> — …` without a second line | others can change the folder above the cache | set `XDG_CACHE_HOME` to the full path of a folder of this account that no other account can change, as a variable of the account and not only of one window. Then end and start the worker. Whether the task sees the variable has not been tried |
| the same lines with `its access list cannot be read` | rcm cannot tell who may change the folder | as above, depending on whether there is a second line |
| `rcm: cannot start the worker: <reason>` | the front could not start its child. It does not become a worker itself and ends with exit 1 | nothing, when the task runs it: the keeper starts it again after 10 seconds, later up to 300 seconds apart. In a terminal, run it again |
| `rcm: cannot restart: <reason>` | a change of version did not happen, and rcm has ended | the same. The next start begins from the installed version and follows again |

`cannot restart` has these reasons besides the one Windows gives:

- `rcm: cannot restart: could not see the last process of rcm end and read what it asked for`: the front
  does not start a second worker while the first may still run.
- `rcm: cannot restart: the last process of rcm ended before it said what to start`: it was ended in
  between.
- `rcm: cannot restart: the installed rcm does not understand the running version`: install the
  server's release on this computer, with the worker ended.

Following up, back down and up again was run with a real worker under its keeper, started from a
terminal. It has not been run from the registered task.

### The cache

`$XDG_CACHE_HOME/rcm/` (by default `~/.cache/rcm/`) holds `follow.json`, the last version seen per
server address, and `clients/<first 16 characters of the sha256>/`: one unpacked wheel per folder,
completed by a single rename, with `.rcm-client.json` naming its version. Right after a download
it keeps the three most recently used versions and any that a running `rcm` holds, and removes the
rest. Both folders must belong to you and be writable by no one else; they are created with mode
0700, and `rcm` refuses to run code from them otherwise. So does each unpacked folder, and the
parent of the cache folder must not be writable by others unless it has the sticky bit. Windows has no
modes; there the access lists decide ([Following on Windows](#following-on-windows)). Deleting the
folder is always safe: it is filled again from the server.

### Security: the session runs the server's code

Following means a session machine runs the code the server hands out, as the user who typed
`rcm`. That code reaches everything this user can read: the GitHub token of `gh`, git credential
helpers, the keys in `~/.ssh`, cloud credentials and every other repository on the disk. This is
new: before, the server only returned results and artifacts to a session.

Plain HTTP on a LAN lets a man-in-the-middle swap the wheel. The sha256 arrives over the same
channel (`/api/health`), so it catches a broken download, not a forged one.

A `.local` name is resolved over mDNS even when you write it out, as in
`server = "http://macmini.local:8787"` instead of `auto`. Anyone on the network who answers that
name first becomes your server, so leaving discovery off does not make a `.local` address safe.

What rcm does guard against: it never follows a redirect, checks every value of the health answer
before it becomes a path, unpacks only `remote_ci_monitor/` and its `.dist-info`, and refuses a
cache folder other users can write to. Those close the paths of a leaked token and a swapped cache,
not a forged server.

A paired machine is the exception: it reads the health answer and downloads a wheel only from a
server that has just proved it holds the coordinator's `pair.key`
([pairing and the server's identity](#pairing-and-the-servers-identity)). A client without a token
that found its server over mDNS never follows it and runs its installed client; it says
`rcm: not following v… of the server found on this network …` only when that server's version
differs from the installed one. The check does not encrypt
anything: a man-in-the-middle that relays to the real coordinator still passes it and can still
swap the wheel on plain HTTP, so the advice below stands.

On a network you do not trust, connect over the server's Tailscale address: WireGuard encrypts the
channel and authenticates the node, which makes both attacks hard. To turn following off, choose
one of three: `export RCM_CLIENT_VERSION=installed` in your shell profile, a line `installed` in
`~/.config/rcm/client-version`, or `--no-follow` for a single command.

### Serving the wheel

The server hands out the client for the code it is running. It assembles the wheel once at start,
from its own installed package (no build tools, no GitHub), and serves it at one exact name:

```
GET /client/remote_ci_monitor-<version>-py3-none-any.whl
```

`<version>` must be the server's own `version` — any other name is a 404 whose `hint` says the
right one. The file name sits at the end of the URL so `pip` recognises it as a wheel:

```sh
pip install --upgrade http://<build-machine>:8787/client/remote_ci_monitor-0.2.6-py3-none-any.whl
```

`/api/health` tells a script everything it needs in one call:

| key | meaning |
|---|---|
| `version` | what the server runs |
| `client_wheel.path` · `.sha256` · `.bytes` | where the wheel is and what it must hash to |
| `client_wheel: null` + `client_wheel_error` | the wheel could not be assembled (for instance the installed metadata is missing); the URL answers 503 with the same code — the server never serves an old or empty wheel instead |
| `min_client_version` | the oldest client the server still talks to; it moves only when the wire contract breaks |

The wheel follows the read rule, like `/api/status`: open with the default `read_auth = "none"`,
token or Basic credentials with `read_auth = "basic"`. It is the code of a public repository, so
it is not treated like job artifacts (which always need a token).

Without following (pinned, `installed`, or a client before 0.8.0), `rcm check` prints the
same `client` row next to `server` with the command that installs the server's wheel:

```
ok    server    http://macmini.local:8787 · v0.2.6
warn  client    v0.2.4 · server v0.2.6 · older — pip install http://macmini.local:8787/client/remote_ci_monitor-0.2.6-py3-none-any.whl
```

### Installing or upgrading the bootloader

Following never touches the installed package, and there is no `rcm self-update`: swapping the
package under a running process is different for every install (venv, pipx, uv, editable). Use
`examples/session/update-client.sh` for the first install of the bootloader and when the
bootloader itself needs a fix. It is the wrapper the tests run — copy it as it is. What it does,
and what the inline sketch below keeps:

- **One private directory.** Everything — the health document, the wheel, the curl config — lives
  in its own `mktemp -d` (mode 0700) and is deleted on exit, success or failure. There is no shared
  `$TMPDIR/remote_ci_monitor-<version>….whl`: two wrappers running at once against two servers of
  the same version each install exactly the bytes they verified, and a file of yours at that name
  is never touched.
- **The token is never an argument.** `RCM_TOKEN` is written to a 0600 curl config file inside
  that directory and passed with `-K`; `ps` on a shared machine shows no `Authorization: Bearer`.
- **The status code is read, not trusted.** `curl -f` would stop on a 503 — but `janitor stale`
  or a worker down is a 503 whose body still carries `version` and `client_wheel`. The wrapper
  judges by the body, says `server health is 503 (…) but its client wheel is fine` on stderr and
  installs. A response with no `version` (a 500, a proxy page) is exit 3 with the status and the
  body's `error`; a wheel URL that is not 200 is exit 3 too; a sha256 mismatch is exit 4; a
  version that does not match after the install is exit 5. `pip` itself failing half-way is the
  one step the wrapper cannot undo — its exit code is pip's, and the environment is what pip left.

```sh
server=http://macmini.local:8787
umask 077
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
printf 'header = "Authorization: Bearer %s"\n' "$RCM_TOKEN" >"$tmp/curlrc"   # or leave it empty
status=$(curl -sS -K "$tmp/curlrc" -o "$tmp/health.json" -w '%{http_code}' "$server/api/health")
path=$(jq -r '.client_wheel.path // empty' "$tmp/health.json")
expected=$(jq -r '.client_wheel.sha256 // empty' "$tmp/health.json")
[ -n "$path" ] || { echo "no client wheel ($status)" >&2; exit 3; }
curl -sS -K "$tmp/curlrc" -o "$tmp/$(basename "$path")" "$server$path"
actual=$(python3 -c 'import hashlib,sys; print(hashlib.sha256(open(sys.argv[1],"rb").read()).hexdigest())' "$tmp"/*.whl)
[ "$actual" = "$expected" ] || { echo "sha256 mismatch" >&2; exit 4; }
python3 -m pip install --upgrade "$tmp"/*.whl
rcm version
```

Point `RCM_VENV` at the virtual environment that holds `rcm` when it is not the one on `PATH`,
and set `RCM_TOKEN` on a server with `read_auth = "basic"`. `pipx` users run
`pipx install --force "$tmp"/*.whl` in place of the `pip install` line.

## The Rust worker (experimental)

A remote worker can run on `rcmw`, the Rust implementation of the worker, instead of the Python
one. The service file does not change: it still starts `rcm worker --config <worker.toml>`, which
reads and checks the config as always and then hands the worker over to `rcmw` in the same
process, so launchd and systemd see the same PID and `rcm doctor` reads the service as before.
The default stays `implementation = "python"`; nothing switches by itself.

### Switching a worker to Rust

1. Wait until the worker runs no job (`rcm top`). Restarting it reports its running jobs as
   `lost` (`worker stopped`), as with any restart.
2. Put an `rcmw` of the same version as `rcm --version`, built for this machine, where the
   service can read it — not under `~/Documents`, `~/Desktop` or `~/Downloads` on macOS. Build
   it with `cargo build --release --locked` in `rust/` at that release's tag, or take the one the
   server hands out (`worker_binaries_dir` in the server keys, see
   [Configuration](configuration.md#the-worker-binary-the-server-hands-out-worker_binaries_dir)).
3. In `worker.toml`, set `implementation = "rust"` and `rust_binary = "<absolute path to rcmw>"`,
   or leave `rust_binary` out to run the `rcmw` the server hands out. The path must be absolute
   (`~/` is fine); a relative path is a config error (exit 2), because the shell that runs
   `--check` and the service may start in different folders.
   `RCM_WORKER_IMPLEMENTATION` and `RCM_WORKER_RUST_BINARY` in the service environment win over
   the file. `PATH` is never searched.
4. Run `rcm worker --check --config <worker.toml>`. Its `worker impl` row says
   `rust · <path> · v<version> · <target> · sha256 <hash>`; compare the hash with the release's
   `SHA256SUMS`. Without `rust_binary` the check fetches the server's `rcmw` as the start does,
   and `<path>` is the file in the cache. When the binary cannot run, the `rust binary` row is a
   FAIL with the line `rcm worker` would stop on (exit 2), and the `worker impl` row says how to
   fix it: a missing file, a path this user cannot reach (`cannot be read`), `chmod +x`, a binary
   for another platform or another version. When the sha256 or the quarantine attribute cannot be
   read, the row is a warning that says which. `rcm doctor --role worker` shows the same
   `worker impl` row: `ok` with those facts, `warn` for a binary that runs but carries the macOS
   quarantine attribute or a fact it could not read, and `fail` for a binary or a config
   `rcm worker` refuses. doctor does not download the server's `rcmw`: without `rust_binary` its
   row is a `warn` that says `rust · the rcmw the server hands out (not checked here)`, and
   `rcm worker --check` is the way to see that binary.
5. Restart the service: `launchctl kickstart -k gui/<uid>/<label>` or
   `systemctl --user restart <unit>`. If you put the variables above into the service file, edit
   the installed copy, `~/Library/LaunchAgents/<label>.plist` on macOS or
   `~/.config/systemd/user/<unit>` on Linux, not the file setup wrote under `<config dir>/service`.
   A restart does not read the changed file: on launchd run `launchctl bootout gui/<uid>/<label>`
   and `launchctl bootstrap gui/<uid> ~/Library/LaunchAgents/<label>.plist`, on systemd
   `systemctl --user daemon-reload` and then the restart.
6. `rcm machines --machine <name>` now shows `impl     rust`, and `GET /api/machines` carries
   `"worker_impl": "rust"` for that machine to a request with a token. A Python worker shows `—`
   and has no key: it does not send one, and the server does not fill one in. The value lives in
   the server's memory and is replaced at every registration. A worker keeps its registration
   across a server restart, so after one the machine shows `—` until the worker itself restarts.

### Going back to the Python worker

1. Wait until the worker runs no job (`rcm top`), as when switching: restarting it reports its
   running jobs as `lost` (`worker stopped`). When you go back because `rcmw` itself stopped
   (its binary is gone or broken, so `rcm worker` exits 2 at each start), there is nothing to
   drain: no worker is running, and the jobs it ran when it stopped were already reported `lost`.
2. Set `implementation = "python"` in `worker.toml` (or delete the line), and remove
   `RCM_WORKER_IMPLEMENTATION` from the service environment if you put it there.
3. Then restart the service. `launchctl kickstart -k` and `systemctl --user restart` restart the
   process but `kickstart -k` does not read the service file again, and systemd keeps the unit it
   loaded, so after you edit the service file's environment use `launchctl bootout
   gui/<uid>/<label>` then `launchctl bootstrap gui/<uid> ~/Library/LaunchAgents/<label>.plist`
   on launchd, or `systemctl --user daemon-reload` then `systemctl --user restart <unit>` on
   systemd. The file to edit is the installed copy, `~/Library/LaunchAgents/<label>.plist` or
   `~/.config/systemd/user/<unit>`, not the file setup wrote under `<config dir>/service`.

`rcm worker --check` shows `worker impl` as `python`, or as
`python (RCM_WORKER_IMPLEMENTATION)` when that variable chose it. Both workers use the same
`data_dir`: the reports a stopped worker left on disk are sent, and the orphan checks of the
previous process run, whichever implementation starts next. The server needs no change.

There is no automatic fallback for a broken binary: a Rust worker whose `rcmw` is missing or
wrong, or whose download from the server fails, stops with exit 2 rather than running Python.
The one way a Rust config runs Python is a worker without `rust_binary` whose server answers
`404 no_worker_binary` (it has no `rcmw` of this version): the worker writes
`rcm: no rcmw <version> for <target> on the server — running the Python worker` and runs the
Python worker
([the worker binary](configuration.md#the-worker-binary-the-server-hands-out-worker_binaries_dir)).

### Leaving and SSH on a Rust worker

A Rust worker follows `rcm leave` through the marker `left.json` in its `data_dir`, once per
heartbeat and only for its own token. It also looks while it is still starting (before the first
request, before the dead queues, before the capabilities report, and four times a second while it waits
for the coordinator to register), so a worker that is still retrying to register becomes the
notifier at once. On `leaving` it stops claiming, stops its running jobs the
way a cancel does (SIGTERM, the grace period, then KILL), sends no request that carries the token
and beats `left.lock` every 5 seconds; when no job is left, the same process starts the Python
front end again, which becomes the notifier. On `left` it only closes the token, waits for its
jobs and runs the cleanup helper. A marker of another token changes nothing. After it has
registered, and then every hour, a paired Rust worker also runs the helper `ssh` (90 seconds at
most, never inside the heartbeat), which prepares SSH exactly as the Python worker does; the
key line is renewed only if the coordinator answered a heartbeat within the last two hours.

A coordinator that proves it revoked the token (a verified 401) ends a Rust worker the same way
whichever request met it: at start-up, while sending a dead session's queue, or while running.
It waits until its running jobs are over, writes the marker `left` if there is none, stops its
other helpers, releases the locks of dead session folders and runs the cleanup helper, then
exits 0. A refusal that is not a revocation (`bad_mac` three times, `pool_mismatch`) cleans
nothing. If the helper cannot remove everything, the marker and `worker.toml` stay and the next
start finishes the cleanup without sending a request. At every start a Rust worker also removes
the leftover folders `.rcm-left-<32 hex>` that an earlier cleanup moved aside; a folder it cannot
remove is named in one log line and the worker goes on. `rcm leave` treats a Rust worker like any
other: a beat within 10 seconds means that process is the notifier, otherwise the service is
restarted once (or a notifier process is started when there is no service).

### What the Rust worker refuses

`rcm worker` refuses, before it looks for a server, a configuration the Rust worker cannot run
yet, and exits 2 with one line:

```
rcm: server = "auto" is not supported by the Rust worker yet — use implementation = "python"
```

The same line names `server = ""` and an `https://` server: the Rust worker has no TLS, and a
worker that is **not paired** does not look for a server by itself (it would send its token to
whoever answers). A paired worker may use `server = "auto"`: see
[A paired Rust worker](#a-paired-rust-worker). Run the others on the Python worker. The Rust worker does not follow
redirects either. A 3xx answer counts as a failed request: the worker backs off as for a 5xx,
keeps what it has to report, and logs once a minute

```
server answered 301 — rcmw does not follow redirects; set server to the final URL
```

The Python worker follows redirects, so a `server` URL behind a redirect works there.

The two SSH keys `ssh_port` and `ssh_authorized_keys` are not refused: a paired Rust worker
prepares SSH through its Python helper and reads both keys in the front end
([SSH to workers](#ssh-to-workers)).

### A paired Rust worker

A worker whose `worker.toml` holds `pair_secret` (written by `rcm setup --pair`) can set
`implementation = "rust"`; nothing else changes in the file. It then behaves like a paired Python
worker:

- With `server = "auto"` the front end looks for the coordinator on the network, keeps only a
  server that proves it is the coordinator, and hands that address to `rcmw`. After **5
  connection failures in a row** (then every 5th) `rcmw` looks again: it starts a small Python
  helper process (it carries no token and no pairing secret), asks it for candidate addresses,
  says hello to at most 8 of them, and moves only when exactly one proves itself. If none or
  several do, an `auto` worker writes `discovery_none` or `discovery_ambiguous` to its state
  file and keeps retrying; a worker with a fixed address leaves the file alone, and a fixed
  loopback address (`127.0.0.1`) never looks. A helper that does not answer in 15 seconds is
  ended, and it ends by itself when `rcmw` dies. `rcm worker --once` never starts the helper.
- When the coordinator is replaced (`503 handed_over`), the worker says hello to the new address
  and, if it proves itself, moves **without restarting**: the process, the session and the
  running jobs stay, and the next request goes to the new coordinator. It writes
  `<data_dir>/server-moved.json` (mode 0600) with the text from `worker.toml` as `from`. An
  address that does not prove itself gets no token and is asked again after 5 seconds (60 seconds when it
  did not answer at all, so one hello that waits for its 10 second limit never holds the heartbeat every beat).
- The folder name under `worker-sessions/` is computed from the text in `worker.toml` (`auto`
  for a found server), not from the address in use, so a worker that restarts after a move, or
  switches between the Python and the Rust worker, still finds the results of its finished jobs.
- `rcm worker` says hello to the coordinator **before** it asks for `rcmw`, for the version
  follow and for anything else that carries the token. A server that cannot prove it is the
  coordinator gets no token and no download request. The worker waits and tries again (5 → 60
  seconds), and a coordinator that comes back is found without a restart. The same applies to
  `rcm worker --check`: it shows `server identity` first and, when that fails, a `rust binary` row
  of `FAIL — skipped: server not verified`.
- A download that fails for a reason that may pass (the server is unreachable or not verified, 401,
  5xx, a cut-off body) is tried again with the same 5 → 60 seconds back-off. One that waiting
  cannot change (a 3xx, 403, a 404 without a code, a wrong sha256 or size) still ends with exit 2.
  A 404 `no_worker_binary` still runs the Python worker with the same file.
- `rcmw` itself sends its proof with every registration, judges refusals the way the Python
  worker does (a token the coordinator rejects *and proves* ends the worker after the running jobs
  finish and exits 0; the same answer without proof is retried), keeps the pairing state file
  (see [Reading a paired worker's state file](#reading-a-paired-workers-state-file)) and, on a
  restart through the installed `rcm`, writes `exited` before it hands over.
- The `pair_secret` reaches `rcmw` over the unnamed file like the token. It is never in the
  arguments, the environment, a job's environment, a log or the state file.
- A paired Rust worker can be made the main like a paired Python worker. When the old main offers
  the handover (`role: "target"` in the heartbeat answer), `rcmw` starts a Python helper that runs
  the same runner (`HandoverRunner`): the check, the copy, the seal, the placing. `rcmw` keeps its
  own part: it carries the runner's progress in the next heartbeats (only while the helper lives),
  stops claiming when the runner says the jobs must finish, and lets the running jobs end. A
  refused check or a cancelled offer ends with `stay`: nothing was stopped, the worker goes on in
  the same process, and the runner removes `handover-run.json` itself. A rollback after the jobs
  were told to finish ends with `restart`: once no job runs, `rcmw` restarts through the front end
  in the same process. A helper that dies without an end is started again after 5, 10, … 60 seconds
  and continues from `handover-run.json`. The helper works under
  `helper-handover.lock` in the worker's `data_dir`, so two runners never run at once; the second
  waits 30 seconds and then gives up without touching the run file.
  Every HTTP answer of the old main counts as "reachable", a 503 too: `rcmw` passes it to the
  helper, which keeps the old main's last-seen time current.
- If the worker or the machine dies in the middle of a handover, the front end finds
  `handover-run.json` and runs the **Python worker** until the handover ends, because the old main
  no longer hands out `rcmw`: it logs `a coordinator handover is in progress — running the Python
  worker until it ends`. After the rollback or the end the next start is Rust again.
- A worker that was the old main's own worker cleans the old server up by itself: after its
  registration at the new main succeeds (a heartbeat answered with 2xx) and `retired-server.json`
  names that main, `rcmw` starts the helper `retired` (60 seconds), which removes the old server's
  `pair.key`, database and copied files. Never before the registration succeeded.
  If the cleanup did not finish (the helper answers not ok, or runs out of its 60 seconds), the
  worker logs why and asks again a minute later, then after 2, 4, … minutes, never later than
  every hour; a success starts the count over.
- A paired Python worker keeps its token while it finishes for a handover, because the old main
  must keep hearing the runner. A verified refusal (a revoked token, a wrong pool, a wrong proof)
  or `rcm leave` that comes during the handover still closes the token and ends the worker as
  usual. A stop signal (SIGTERM) ends the copy within one chunk of the file in flight and leaves
  `handover-run.json`, so the next start continues.

- Re-pairing keeps the choice. `rcm setup --pair` (or `--knock`) with `--force config` writes a new
  `worker.toml` and keeps `implementation` and `rust_binary` from the old one when it parses as
  TOML and both values pass the same checks as at start (`implementation` is `python` or `rust`,
  `rust_binary` is empty or an absolute path). If the old file cannot be read as TOML or a value
  fails its check, pairing still succeeds and the new file has the template's lines (no
  `implementation`, so Python). A machine with no old file is set up as before.

Not in this release for a paired Rust worker: checking a move announcement against the pairing
key.

### Signing and the quarantine attribute

`rcmw` carries only the ad-hoc signature the linker puts on an arm64 macOS binary; it is not
notarized. A browser marks what it downloads with `com.apple.quarantine`, and macOS may then
refuse to run the file. `rcm worker --check` and `rcm doctor --role worker` name the attribute
and the fix:

```sh
xattr -d com.apple.quarantine <path to rcmw>
```

### Local Network permission

On macOS 15 and later, a launchd service without Local Network permission cannot send to the
LAN (`EHOSTUNREACH`, `No route to host`) while the queue still looks healthy
([run as a service](#run-as-a-service)). After the switch macOS judges the permission for
`rcmw`, not for the Python that the service file names. A test launchd service switched this way
on macOS 27 showed it: before `rcmw` was allowed its connections to another machine on the LAN
failed with `No route to host (os error 65)`, and the kernel log named the service's process `rcmw`
with the reason `NECP`, where the Python worker's connections from the same service went out. In
the same seconds the system log said `LocalNetwork: found bundle id rcmw by PID`; that line carries
no process ID and other `rcmw` processes were running on that Mac, so it was not tied to the
service. So a Rust worker whose server runs on another
machine is likely not to register until `rcmw` is allowed. This is inferred from that one
connection to the LAN's gateway; a worker with its server on another machine was not run. A server
on the same Mac is not affected, even at its LAN address: that traffic stays on the loopback
interface (`lo0`).

Until then the worker's log repeats

```
register: cannot reach <server>: No route to host (os error 65) — retrying in 5s
```

and `rcm machines` shows it `down`. Then allow `rcmw` in System Settings ▸ Privacy & Security ▸
Local Network and restart the worker. The prompt, the name the entry has in System Settings and
the registration after you allow it need a person at the screen and have not been checked yet.
`rcm doctor --role worker` keeps its `local network` reminder.

## A worker's file cache

A remote worker no longer downloads the whole tree again when it runs the same tree twice. It asks
the server for the job's file list and downloads only the files it does not hold. Nothing needs to
be set: the cache is on, up to 4 GiB, and the job runs the same way.

| | |
|---|---|
| Where | `<data_dir>/tree-cache/aa/<sha256>`, one file per content, in the worker's own data folder. The folder is mode 0700 and the files 0600, so another user of that computer cannot read the sources. |
| How much | `tree_cache_max_bytes` in `worker.toml`: 4 GiB by default, `0` turns the cache off, and any other value must be at least 64 MiB (otherwise the worker stops at start and names the key). There is no environment variable for it. |
| What the server must offer | `snapshot_cache = true` and `snapshot_cache_scope = "global"`. A server in `token` scope does not offer it, so that worker keeps downloading the whole tar and leaves nothing of several tokens' files on its disk. A job uploaded as a tar (`rcm run --no-cache`) and a `git_ref` job have no file list and go the old way. |
| The disk | The worker keeps 10 GiB free. Before each job it reads the free space; when what the cache may use (the setting, or cache plus free space minus 10 GiB, whichever is smaller) is under 64 MiB, it downloads the whole tar for that job and trims the cache down to that amount. When it cannot read the free space, it does the same. |
| How long | A file nobody used for 7 days is removed when the worker starts and again after each job, also when this server does not offer the cache. When the cache grows past its limit the oldest files go first, down to 90% of it. A half-written file older than one hour is removed at start. With `tree_cache_max_bytes = 0` the worker removes the folder an earlier run left. |

The worker does not trust what the server sends. It checks the file list the way the server does
(no absolute path, no `..`, no `.git/`, no duplicate, no file that is also a folder) and refuses a
link that leaves the workspace, also when the link goes through another link. Every file is
checked against its SHA-256 when it arrives and again when it is copied from the cache into the
workspace; a file that does not match is removed and downloaded once more. Something that is not a
plain file where a cached file belongs (a folder, a link, a FIFO) is removed and the file is
downloaded again; it never stops the worker. Whatever else goes wrong in this path, a full disk or
a file another job just removed included, the worker deletes the workspace and downloads the whole
tar once, as before: a job never fails because of the cache. A dropped connection is not a reason
to retry the other way: the job ends `lost`, as it did, and so does an answer cut short.

Both routes share a small number of transfer slots on the server (8), separate from the 32 request
slots, so workers that stop reading cannot use up the server. When no slot is free the server
answers 503 with `Retry-After`; the worker asks again after 0.5, 1 and 2 seconds and, if the slot
is still taken, downloads the whole tar instead of failing. The file list is sent gzip-compressed
to a worker that asks for it and uncompressed to an older one.

What it costs and what it does not promise. A tree with many small files can cost more bytes on a
cold cache than the tar (the list is JSON), up to two to four times as many, and a few hundred
small files can take longer than one tar; the gain is on a warm cache and on large files. Changing
one byte of a large incompressible file sends that file plus about 0.03% of framing, a little more
than the file's size. Files in the workspace get the time of the copy, not the time of the file on
the server; modes, empty files, names and links are the same as the tar gives. A link whose target
is not written in its plain form (`./a/f`, `a/b/`, `a/b/../f`) makes the worker take the tar for
that job, because the tar rewrites such a target.

You can see it in two places. The worker's log says `file cache not used (<reason>) — downloading
the whole tar` when it fell back. The server's log has one line per answer,
`worker tree #N: X of Y bytes sent`, with the bytes of files sent and the size of the whole tree.
Deleting `tree-cache/` is always safe; the next job fills it again. A Rust worker (see above) keeps
the same cache in the same folder with the same checks, the same 0700 and 0600 modes, the same
free-space floor and the same fall back to the whole tar, so changing `implementation` keeps the
files. It asks for the file list uncompressed, and a file larger than 8 GiB takes the whole tar
for that job. The Rust worker reads `tree_cache_max_bytes` from `worker.toml` like the Python one:
4 GiB by default, and `0` turns its cache off (it then removes the folder an earlier run left and
downloads the whole tar).

## When a worker cannot be reached

A remote job keeps running while the server waits the
[disconnect grace](configuration.md#a-lost-connection-disconnect_grace_seconds) for its worker.
The worker shows `down`, and the job is still `running`, with reason `worker_unreachable_grace`
in `/api/status`. Its finish time is unknown, so its ETA is `—`. A job waiting in the same
concurrency group behind it has no ETA either (`—`), and it takes no lane in the estimate: it
cannot start before the group is free. So the ETAs of later jobs on that lane assume that waiting
job does not use the lane, and they may come later than shown once the worker is back. People
see it in words, never the code:

| where | what it says |
|---|---|
| web queue and «Needs a look» | `lost contact with build-02 — the job goes on if the worker is back within the grace period`, listed right after `worker down` |
| `rcm top` | the same sentence on the job's reason line, `eta —` |
| `rcm wait` and `rcm run`, while they wait (stderr) | `#812 lost contact with worker build-02 — the job goes on if the worker is back within the grace period` once, and `#812 worker build-02 is back — the job goes on` if it returns |
| `rcm eta --job 812` | `#812 · running · elapsed …`, `eta —` and the same sentence; a job waiting in its group behind it gets `⛓ blocked by #812 · <group> · frees in —` |

A job that was being cancelled does not go on: the worker stops it when it is back. For such a
job the sentence is `lost contact with build-02 — the job is cancelled when the worker is back, or
ends as lost after the grace period`, and the line when the worker returns is
`#812 worker build-02 is back — the job is being cancelled`. When the cancel is asked for after
`rcm wait` already said the job goes on, it prints one more line, `#812 cancel requested — the job
is cancelled when the worker is back, or ends as lost after the grace period`. While rcm cannot
reach the worker it knows only what it heard last: the job is never `overdue` or `stuck` in that
time, nor `quiet`, and the web row stops counting its step and elapsed time, shows a grey lane instead
of the running one, and its progress bar has no time scale (`progress —`), only the steps it
heard were done.

One case has no lost-contact line. When a worker process is replaced by a newer one with the same
token while the first one cannot be reached (a network split), its jobs show `running`, with an
ETA and no lost-contact line, until the grace runs out and closes them: the worker name has a live
session, so its lanes are not `down` (see
[disconnect grace](configuration.md#a-lost-connection-disconnect_grace_seconds)).

Neither `rcm wait` nor `rcm run` ends during the grace: each ends with the job's own result when
the worker comes back, or with exit 3 when the grace runs out, or at its own `--timeout` with
exit 3. A job that
ends without its worker is `lost` (exit 3, no step) and its `summary_code` says why. `rcm wait`
prints that reason as one line, for example `#812 lost: worker build-02 unreachable for 660s`,
and the web shows the same sentence in both languages:

| `summary_code` | what happened |
|---|---|
| `worker_unreachable` | the grace ran out before the worker came back |
| `worker_self_stopped` | an `irreversible` job: the worker stopped it itself before the grace ran out |
| `worker_replaced` | a second worker process with the same token replaced this one |
| `worker_restarted_without_job` | the worker restarted and did not have the job |
| `orphan_unverified` | an `irreversible` job whose process rcm could not confirm gone: the job may still be running on that machine, check it |

A worker that comes back after its job was closed still reports how the job ended. `rcm wait`
shows that report as one line, `#812 late result: succeeded (exit 0) — not counted as this job's
result`; the job stays `lost` and the exit code stays 3. When the worker could not keep all of a
job's log, `rcm wait` and the end of `rcm logs N` (on stderr) say
`#812 log incomplete — the worker could not keep all of it; rcm logs 812 shows what arrived`, and
the web log view adds `log incomplete` to its header line. Neither line appears for a server that
does not send `late_result` or `log_complete`. The lines printed after the job ends (the `lost`
reason, the late result, the incomplete log) are `rcm wait`'s; `rcm run` ends as it did before.

## When a group is held: `rcm release-hold`

A job of an [`irreversible`](configuration.md#jobs-that-must-not-run-twice-irreversible) preset
that closed without a confirmation that its processes are gone holds its concurrency group.
Nothing of that group starts until the hold is released, and the hold does not expire: rcm does
not know whether the command is still running on that machine. You see it as reason
`needs_action` (`irreversible_hold`) on the waiting jobs and in `irreversible_holds` of
`/api/status` and `/api/health`; the job's page (`GET /jobs/N`) has its `hold`.

People see a hold in words, without the code:

| where | what it shows |
|---|---|
| web «Needs a look» | one entry per hold, even when no job waits on that group: `Group irreversible:ship is held: job #812 (ship) on build-02 closed without a stop confirmation. Check build-02 for a leftover process, then run rcm release-hold 812.` The held job's row in Recent carries a `group held` chip. With no job in the queue, the queue box does not promise an immediate start either: `Queue is empty — a held group does not start until it is released.` |
| `rcm wait` and `rcm run`, while they wait (stderr) | `#821 needs action · group irreversible:ship is held by job #812 — check that machine for a leftover process, then ask an admin to run rcm release-hold 812`; `rcm wait --return-on-action` ends there with exit 4 |
| `rcm top` | the waiting job's reason line: `needs action · group irreversible:ship is held by #812 — rcm release-hold 812 after checking the machine`. With no job in the queue it does not promise an immediate start: `queue — empty · a held group does not start until it is released`, then one line per hold, `group irreversible:ship is held by #812 — rcm release-hold 812 after checking the machine` |
| `rcm eta` | a preset of a held group, or a job waiting on one, gets `wait —` and `eta —` with the same reason sentence as `rcm top`, and no `N ahead`: the job does not move until the hold is released |
| `rcm wait` on the held job itself | after its `lost` line, `#812 group irreversible:ship is held — check the machine for a leftover process, then ask an admin to run rcm release-hold 812`; the exit code stays 3 |
| `rcm check` | one `warn  irreversible hold` row per hold; a hold is a warning, never a FAIL, so the exit code does not change |
| `rcm doctor` (roles `worker` and `coordinator-worker`) | a `needs action` line for each hold of a job that ran on this machine: `a job that ran here was closed without a stop confirmation — check for a leftover process, then ask an admin to run rcm release-hold N`; `--json` lists them in `irreversible_holds` (`null` when unknown). When rcm does not know them, the text output says so in one line, `group holds: unknown — rcm could not learn this machine's group holds from the server`, rather than nothing. The exit code rules do not change |

A job of the server's own local lane has no worker: the web and `rcm check` say «the server's
local lane» and «check the server». When the server could not read its holds
(`irreversible_holds: null`), the web says `unknown — group holds unavailable` instead of «nothing
to look at» (an empty queue says `Queue is empty — group holds unknown.`), and `rcm check` prints
one warning row saying so. An entry rcm cannot read (no job
number, no group, or no `worker` key: `worker: null` means the local lane, so a missing one cannot
be read as local) makes the whole list unknown in all three places, rather than a shorter list
that looks complete: the web says the same `unknown — group holds unavailable`, `rcm check` prints
`could not read every group hold the server sent — unknown`, and `rcm doctor --json` has
`irreversible_holds: null`.

Look at the machine first. On the worker named in the hold, `ps -g <pgid>` lists what is left of
the job's process group (the job's last log line and `rcm logs N` tell you how far it got). When
nothing is left and the work did not finish twice, release the hold with an admin token:

```sh
rcm release-hold 812 --reason "checked build-02: no process left"
# released the hold on group irreversible:ship (job #812) — queued jobs in that group can start
```

| exit | meaning |
|---|---|
| `0` | released |
| `1` | the job has no open hold |
| `2` | usage, or the server refused: not an admin token (403), no such job (404), no token (401) |
| `3` | the server could not be reached, or answered with a server error (5xx): try again |

`--json` prints the server's answer. The release is kept as an event on the job, with your token
name and the reason (control characters removed, up to 200 characters). A worker that comes back
and confirms the job's process group is gone releases the hold by itself; an admin release is for
the worker that never comes back.

## Pairing and the server's identity

A machine joins by pairing: `rcm pair --worker` (or `--client`) on the coordinator prints a
one-time code, and `rcm setup --role worker --pair --server <URL>` (or `--role client`) on the new
machine turns it into a config with a token and a `pair_secret`
([Second build machine](configuration.md#second-build-machine-remote-worker)). From then on that
machine sends its token only to a server that proves it holds the coordinator's key
([a paired machine checks the server](configuration.md#a-paired-machine-checks-the-server-before-it-sends-its-token)).
This section is what that means for whoever runs the coordinator.

The identity key stays on the coordinator, with one exception: a handover to another machine
([Moving the coordinator to another machine](#moving-the-coordinator-to-another-machine)). Then
the key travels once, sealed in a box that only the chosen machine can open. The box key comes
from that machine's own pairing secret mixed with a fresh key exchange made for this handover, so
someone who watched the pairing, or who holds a copy of that secret, cannot open it. Both
exchange values are signed with that secret, and the old coordinator refuses one that was swapped
in on the way. Only an
admin token starts a handover, and only the chosen machine's worker token can fetch the files and
the boxes. A worker token that leaks, without an admin token, does not hand over the identity.

### Back up `pair.key` with the database

The server's identity is one file outside the database, `<data_dir>/pair.key` (32 random bytes,
mode 0600). `rcm serve` makes it on the first start and never prints it. Back `pair.key` up
together with the database, and restore them together: each paired machine's `pair_secret` comes
from this key, and a database restored without it does not start while paired tokens are still
active:

```
cannot start server: <data_dir>/pair.key is missing but N paired tokens are still active — restore pair.key from the backup taken with this data_dir, or reset pairing: …
```

The server does not quietly make a new key, since every paired machine would then stop trusting
it. A key that is a symbolic link, is not 32 bytes or is readable by other users also stops the
start (`chmod 600`), and so does a `data_dir` on a filesystem without hard links
([the server's identity key](configuration.md#the-servers-identity-key-pairkey)).

Copying a `data_dir` with its `pair.key` to a second running server is not supported: both servers
would prove the same identity. A paired worker with `server = "auto"` that finds two of them uses
neither (`several servers prove this worker's identity — a copied data_dir is not supported`).

### Resetting the server's identity

There is no reset command. To give the server a new identity (the key leaked, or it was lost and
you cannot restore it):

1. Stop the server's service.
2. Find the paired tokens: `rcm token list` shows them with a host and address under
   `paired from`. Run `rcm token` with the rcm and `--config` the service uses (the `tokens —` line
   `rcm setup` printed); another build of rcm migrates the database it opens.
3. Revoke each of them: `rcm token revoke <name>`.
4. Remove `<data_dir>/pair.key`.
5. Start the service. It makes a new key.
6. Pair every machine again: `rcm pair --worker` (or `--client`) on the coordinator, then
   `rcm setup --role worker --pair --force --server <URL>` on that machine, then restart its worker
   service. A revoked token still holds its name, so a window with the default name (the other
   machine's host name) gets `409 name_taken` when the code is used, and setup says `the
   coordinator already has a token named '<name>' — …; nothing was saved`. Give the machine its
   old name back with `rcm pair --worker --name <name> --replace` (`--replace` also takes a revoked
   token, of the same kind), or a new one with `--name <new name>`.

Until a machine is paired again it cannot verify the new server and sends it no token: a worker
keeps trying and its `worker state` shows the failure, and a client command stops with exit 2.
A fresh `data_dir` (a new install, or one you emptied) is the same case: the server makes a new
`pair.key`, the old paired tokens are not in the new database, and every machine needs
`rcm setup --role worker --pair --force` (or `--role client --pair --force`) with a new code.

### Before you restore the database or revoke a token

Before you restore the database or revoke a paired token, find the worker that uses it
(`rcm token list`, `paired from`). A paired token that is revoked in the database the server now
runs on is a real refusal: the coordinator proves it with the pairing key, and the worker stops
for good (below). That holds for a token you revoked by mistake, and for one that was already
revoked in the backup you restored. Such a worker stays stopped until you pair it again, and the
revoked token keeps its name: pair it with `rcm pair --worker --name <name> --replace`, or with
`--name <new name>`. A window with the default name gets `409 name_taken`.

A token that is not in the database at all, because it was paired after the backup was taken or
was replaced since, gets a 401 the coordinator cannot prove. That worker does not stop: it retries,
and its `worker state` says `(not proved by the coordinator)`. Pair it again too.

### After `rcm pair --replace`

`rcm pair --worker --name <name> --replace` gives the name to the next machine that uses the code.
The old token stops working when the code is used. A worker still running with the old token gets
a 401 without proof, because the old token's row is gone, and logs `the server at <URL> answered
401 without proof from the coordinator — not stopping for it; if this worker was paired again
(--replace), restart the service; retrying`. Its running jobs go on, unreported, until the
[disconnect grace](configuration.md#a-lost-connection-disconnect_grace_seconds) closes them as
`lost`. When you paired the same machine again with `--force`, setup says `restart the worker
service — a running worker still holds the old token`: the running process read the old
`worker.toml` and does not read it again. Restart it: `launchctl kickstart -k gui/<uid>/<label>`
or `systemctl --user restart <unit>`.

### Docker, proxies and `public_url`

A paired machine checks the address it dialed (scheme, host and port). The server answers only for
the addresses it can see itself: the address and port a request arrived on, `localhost` on
loopback, `<host>.local` when it advertises, and `public_url`. Anything else gets
`421 host_not_this_server` (`this server does not answer to that address — set public_url if it is
reached through a name or a proxy`) and the machine sends no token. `rcm setup --pair` keeps the
file it wrote and exits 1 with `saved <path>, but the address check failed: the coordinator does
not answer to <URL> — set public_url on the coordinator, then rcm worker --check`.

- In Docker, the container sees its own address and port, not the host's published one. Set
  `public_url` to the URL the other machines use (for `-p 192.0.2.10:8787:8787`,
  `public_url = "http://192.0.2.10:8787"`); `rcm pair` then prints only that URL.
- Behind a TLS proxy (Caddy, nginx, Tailscale HTTPS), set `public_url` to the proxy's `https://`
  URL. An `https://` `public_url` without a port is checked on port 443.
- Behind a proxy that strips a path prefix (`https://proxy.example/rcm/…` reaches the server as
  `/…`), the check passes, but no refusal can be proved: the proof covers the path the machine
  sent, and the server sees another. A revoked or replaced worker there does not stop by itself;
  it retries and shows `(not proved by the coordinator)`. After you revoke a token behind such a
  proxy, stop that worker by hand (`launchctl bootout gui/<uid>/<label>` or
  `systemctl --user stop <unit>`), or serve rcm at the proxy's root.

### A paired worker that stopped for good

A paired worker stops with exit 0 only on a refusal the coordinator proved with the pairing key:
its token was revoked, three registration proofs in a row were rejected (`bad_mac`: the token and
`pair_secret` do not belong together), its token is bound to another pool, or a newer process with
the same token took over. Exit 0 is the code the service files do not restart
(`SuccessfulExit = false` for launchd, `Restart=on-failure` for systemd), so the worker stays down
on purpose. Except for the takeover, it first finishes the jobs it is running, takes no new one,
and cannot receive a cancel meanwhile. The log line says why and ends
`(stopping after running jobs; the service will not restart it)`. `rcm machines` shows its lanes
`down`, and `rcm worker --check` and `rcm doctor --role worker` keep showing the reason as a FAIL
until the worker registers again, also after a restart. To bring it back, pair it again with
`rcm pair --worker --name <its token name> --replace` (its old token, revoked or not, still holds
the name, so the default name gets `409 name_taken`; `--name <new name>` works too). For a pool
refusal, setting `pool` in `worker.toml` is enough. Then start the service:
`launchctl kickstart -k gui/<uid>/<label>` or `systemctl --user restart <unit>`.

Every other refusal and every answer the worker cannot verify (another machine on the address, a
coordinator that does not answer, a 401 or 409 without proof) never stops it for good. It retries,
5 to 60 seconds apart, logs one line and then one every 10 minutes, and shows FAIL or
unknown in its state, so a machine that took over the address can keep it from working but cannot
stop it for good.

### Reading a paired worker's state file

A paired worker writes what it is doing to `<data_dir>/pair-state/<pair_id>.json`, in the worker's
own `data_dir` (`~/.local/share/rcm-worker` unless `worker.toml` sets one). `<pair_id>` is the part
of `pair_secret` before the colon. The file is mode 0600, holds no secret, and is rewritten every
60 seconds and whenever something changes. `rcm worker --check` shows it as the `worker state` row
and `rcm doctor --role worker` as `pairing.worker_state`. The keys that tell the story:

| key | what it says |
|---|---|
| `server_identity` · `registration` · `reason` | the last check of the server (`verified`, `failing`, `unknown`), the registration (`none`, `registered`, `retrying`, `failed`) and why |
| `reject_verified` | for a refused token, proof, pool or session: `true` when the coordinator proved the refusal, `false` when it did not |
| `last_terminal` | `{reason, at, pid}` of the last proved refusal that stops this worker (`token_rejected`, `proof_bad_mac`, `pool_mismatch`, `fenced`). Written the moment the refusal arrives, so it survives a killed process and every restart; stopping the service or a version exit does not overwrite it, and only a successful registration clears it |
| `exited` | `{code, reason, at, pid}` of how the process that wrote the file ended (`stopped`, `fenced`, `protocol`, or a refusal reason). A new process starts with `null` |
| `updated_at` · `pid` · `process_start` | whether the process that wrote it is still running |

The first matching row decides:

| the file says | `worker state` in `rcm worker --check` | `rcm doctor` |
|---|---|---|
| no file | warn `no paired worker has run with this config yet` | warning |
| a file rcm will not read | warn `cannot read the worker's state file` | undecided (exit 3) |
| `last_terminal`, its process still finishing jobs | FAIL `stopping: <why> — waiting for running jobs` | problem (exit 1) |
| `last_terminal`, a new process running | FAIL `the worker stopped at <time>: <why>; a new process (pid N) is …` | problem |
| `last_terminal`, nothing running | FAIL `the worker stopped at <time>: <why>` | problem |
| `exited`, nothing running | warn `the worker is not running (stopped at <time>)` | warning |
| no `exited`, nothing running (killed) | warn `the worker that wrote this at <time> is not running` | undecided |
| running, but older than 3 minutes | warn `not updated for N min` | undecided |
| `verified` and `registered` | ok | — |
| retrying after a refusal | FAIL with the reason, `(not proved by the coordinator)` when `reject_verified` is `false` | problem |
| `verified`, registration `none` (not registered yet) | warn `verified — not registered yet`, or the reason when there is one | undecided |
| retrying after the coordinator rejected a pairing proof as `proof_expired` or `proof_reused` | warn `the coordinator rejected the pairing proof (expired) — registering again` (or `(reused)`) | undecided |
| `failing` | FAIL | problem |
| `unknown` | warn | undecided |

rcm reads the file only when it and its `pair-state` folder are owned by the user who reads it,
and the file is a plain file of mode 0600, not a link. A check run with `sudo`, or as any user
other than the worker service's, therefore says `cannot read the worker's state file` and counts
it as unknown, not as a failure. Run it as that user:
`sudo -u <user> rcm worker --check --config <its worker.toml>`.

### Before you upgrade

A coordinator upgrade reaches every machine that follows its version, so look at the other machines
first:

- An unpaired worker with `server = "auto"` (or an empty `server`, what `rcm init worker`
  writes by default) stops with exit 2 before it looks for a server, and its service starts it
  again every 5 to 10 seconds. An unpaired client that holds a token and `server = "auto"` stops
  the same way. Pair them, or write the coordinator's URL in `server`, before you upgrade.
- A worker on an rcm older than pairing that was given a paired token, and a paired token put in
  an unpaired config, get `403 pair_proof_required` on every start, and the service starts them
  again every 5 to 10 seconds, without a state file. Upgrade that machine, or pair it with
  `rcm setup --role worker --pair`.

### Nearby machines: the Nearby tab and knock windows

A new machine can also wait for the coordinator to connect it. While it waits it shows a one-time
code and a six-character mark on its own screen, and it knocks on the coordinator: it announces
itself under its own mDNS service, `_rcm-knock._tcp`, and asks the coordinator directly with
`POST /pair/knock` every two seconds. An admin finds it in the web's Nearby tab, types the code
shown on the machine and connects it. The coordinator then opens a knock window bound to that
machine. The machine picks the window up on its next request, checks that the coordinator knows
the code, and only then sends its proof and receives its token and `pair_secret`. The config it
writes is the same as with `rcm setup --pair`.

What the coordinator does and keeps:

- **Admin only.** The list (`GET /pair/nearby`), the search (`POST /pair/nearby/search`) and
  opening a knock window (`POST /pair` with `knock_id` and `code`) need an admin token sent as
  `Authorization: Bearer`. A Basic login under `read_auth = "basic"` is not enough. Nothing about
  nearby machines appears in `/api/status`, `/api/machines` or the server's own mDNS
  advertisement, which keeps the same bytes.
- **Memory only.** The list, the search state, the "found this server" log and the windows live in
  the server process. A restart empties them; nothing is written to the database.
- **The code never comes back.** The coordinator does not make the code, so the 201 of a knock
  window carries `"code": null`, and no answer, list or log line holds it. The code crosses the
  network once, in the admin's request; on plain HTTP outside loopback and Tailscale the connect
  dialog warns about it. The machine's secret (`knock_secret`) is never stored or logged either:
  the server derives the public `knock_id` from it and drops it.
- **The server never connects to a machine.** The search asks the multicast group for three
  seconds and listens; the machine always pulls. Rows show the source address of what arrived.
- **Limits.** The list keeps 32 machines and at most 4 per source address; a machine not heard from
  for 120 seconds leaves it (after 10 seconds it shows as stale). When a limit is reached, a row
  that only mDNS has seen gives way first. A machine that asks directly keeps its row while it keeps
  asking; once it has been quiet for more than 10 seconds, a new machine asking directly can take
  its place (from the same address, or from any address when the list is full). An mDNS answer
  never pushes out a machine that asked directly. A row with an open window always stays, even
  after 120 quiet seconds; once its window closes, the usual rules apply again. These ages are
  counted on the server's monotonic clock, so setting the system clock neither ages rows nor drops
  them; `first_seen` and `last_seen` still show wall-clock times.
  `devices_truncated` counts what the limits kept out or pushed out since the server started.
- **One window per kind, and one per machine.** A knock window counts as the open `worker` (or
  `client`) window: `rcm pair --worker` answers `a worker pairing window is already open until …`
  while one is open, and `rcm pair --cancel --worker` closes it. A machine that already has an open
  window gets no second one of the other kind: `POST /pair` answers the same `409
  pair_window_open`, `… already open for this machine until …`, so the machine and its row always
  show the same window. `rcm setup --pair` codes do not reach a knock window.
  A machine that reports a different code closes its window as `code_mismatch` (`GET /pair` shows
  the reason); open it again with the right code.
- **Rate limit.** The two anonymous routes, `POST /pair/knock` and `POST /pair/knock/claim`, share
  one budget per 10 seconds: 40 requests per source address and 400 in total. Over it the
  coordinator answers `429 knock_rate_limited` with `Retry-After: 10` before reading the body, and
  closes the connection. Refused requests are not counted, so one flooding address does not use up
  the others' budget. At most one line a minute goes to the server log:

  ```
  pair: knock requests over the rate limit — refused 60 since 2026-12-01T09:00:04Z, most from 192.0.2.30 (60 in the last 10 s)
  ```

  Several addresses flooding together can fill the total and keep a real machine waiting for as
  long as the flood lasts. Find the address in that line and take the machine off the network;
  meanwhile `rcm pair` on the coordinator with `rcm setup --pair` on the machine still works, since
  those routes have no such limit.
- **"Found this server".** When the server advertises, the Nearby tab lists the addresses that
  asked for `_rcm._tcp` (what `rcm discover` and `server = "auto"` do), with a count and the last
  time: 32 addresses, newest kept, a repeat within 2 seconds counted once, the server itself and
  loopback left out. A UDP source address can be forged, so treat the list as a hint, not proof.
  With `advertise = false` nothing is recorded, and the tab says so instead of showing zero.

The log lines name who connected what, without codes, tokens or secrets:

```
pair: worker window opened by macmini-admin for nearby machine mac-mini (001122) until 2026-12-01T09:10:00Z (pool default)
pair: worker 'mac-mini' paired from 192.0.2.10 (host mac-mini, pool default) — knock 001122
pair: worker window for mac-mini (001122) closed — the machine reported a different code
```

### Connected devices: list them and remove one

An admin can ask the coordinator which machines are connected and take one away. Both routes need
an admin token sent as `Authorization: Bearer`; a Basic login under `read_auth = "basic"` is not
enough.

| route | what it does |
|---|---|
| `GET /api/devices` | lists every worker and client token that is not revoked, and revoked workers whose registration is still there |
| `POST /api/devices/remove` | removes one device. The body is `{"name", "connected_at", "jobs"}`, all three required |

Admin tokens are not in the list and cannot be removed here. End one with `rcm token revoke` on the
server.

```sh
curl -s -H "Authorization: Bearer $RCM_TOKEN" http://build-01:8787/api/devices
curl -s -H "Authorization: Bearer $RCM_TOKEN" -H "Content-Type: application/json" \
  -d '{"name": "build-02", "connected_at": "2026-12-01T09:00:00.123456Z", "jobs": [812]}' \
  http://build-01:8787/api/devices/remove
```

Each worker has one `state`, the first of these that fits. A client has `null`.

| `state` | meaning |
|---|---|
| `removing` | a removal was started and waits for the device's jobs to close |
| `revoked` | the token is revoked but the registration is still there |
| `unregistered` | no registration of this token now |
| `down` | registered, but not heard from within `worker_timeout_seconds` |
| `busy` | has at least one job |
| `held` | has no job, and load holds back every lane |
| `idle` | ready for a job |

`unregistered` means that the server has no registration of this token now. It does not mean that
the service was never started: a worker that was quiet for more than 7 days and one whose
registration the server refused look the same. Look on the machine with
`rcm doctor --role worker`.

**What a removal does to a worker.** From the request on, the device gets no new job. Waiting jobs
that name this device (`--machine`) are cancelled, and its running jobs are asked to stop. Other
jobs of its pool keep waiting for another worker. The token is revoked and the registration deleted
only after the last running job has closed, because a worker without a valid token could not hear
the cancel. An idle device is gone in the same request (200 `removed`). Otherwise the answer is 202
`removing` and the server finishes by itself, also after a restart:

- A worker that is heard stops its jobs, and the removal ends within seconds of the last one.
- A worker that is not heard is waited for until the
  [disconnect grace](configuration.md#a-lost-connection-disconnect_grace_seconds) ends (10 minutes
  by default). Then its jobs are closed as `lost`. `closes_in_seconds` in the list says how long
  that takes at most.

**What a removal does to a client.** Its token is revoked at once. Jobs it submitted keep running.

A removal that has started cannot be taken back. To keep the machine, pair it again under the same
name with `--replace`; that also works during a removal, and the new token is not touched. Cancelled
jobs do not come back. The name stays taken after a removal, so a window with that name needs
`--replace` then too. An open [group hold](#when-a-group-is-held-rcm-release-hold) stays open and
only `rcm release-hold` ends it.

`connected_at` and `jobs` say what you saw when you decided. Copy `connected_at` as the list gives
it, with all six digits, and put the numbers of `jobs` and `targeted` of that device in `jobs`.

| answer | when |
|---|---|
| 400 `bad_device_request` | a key is missing or unknown, or a value has another form |
| 404 `no_such_device` | no such name, an admin token, a store driver's token, or a device already removed |
| 409 `device_changed` | the name was paired again, or it has a job you did not list. Nothing was changed; `device` in the answer is the device as it is now. One case differs, and `error` says so: the name was paired again after the removal had begun. Then the new connection is not removed, but jobs of the earlier one may already be cancelled |
| 503 `database_busy` | the server could not write just then. Nothing was changed; send the request again |

**Removing a device or revoking its token?** `rcm token revoke` ends the token at once and does
nothing else. The worker can no longer hear a cancel, so its running jobs go on. The server closes
them as `lost` after the disconnect grace, and the device stays in the list as `revoked` until it is
removed or has been quiet for 7 days. Use it when a token leaked and must stop working now. Remove
the device when you retire the machine.

**After you remove a worker.** A paired worker that hears the coordinator prove the revocation
[stops for good](#a-paired-worker-that-stopped-for-good). A worker with a
hand-made token (`rcm token add --worker`) does not stop: it keeps asking and gets a 401 each
time. It does not come back into the list, but stop the service on that machine too, with
`launchctl bootout gui/<uid>/<label>` or `systemctl --user disable --now <unit>`.

### A worker leaves: `rcm leave`

`rcm leave` is the worker computer's own way out. It tells the coordinator that this worker is
gone, waits until the coordinator has cancelled what this worker was running, and then removes this
computer's worker settings and service. It reads the same `worker.toml` as `rcm worker`
(`--config` picks another one) and never opens the coordinator's database.

```sh
rcm leave            # shows the jobs it cancels and asks [y/N]
rcm leave --yes      # no question; for scripts
rcm leave --yes --json
```

Before it asks it prints what the coordinator would cancel (running jobs with their requester,
waiting jobs that name this computer, open holds with `rcm release-hold`, the jobs of the pool that
stay) and that this computer's settings and service go. Answering no, Ctrl-C at the question, or no
terminal without `--yes` exits 2 and changes nothing. Cancelled jobs do not come back. If the
coordinator says a job appeared since it was shown (409 `device_changed`), a terminal shows the new
list and asks again; with `--yes` the command exits 1 and does not send it again.

| exit | `state` | meaning |
|---|---|---|
| 0 | `removed` · `removed_earlier` | the coordinator confirmed. `removed_earlier`: it had already removed this computer, or `left.json` says so |
| 1 | `refused` · `failed` | the coordinator refused (`code` says why, for example `handing_over` while the coordinator role is being handed over), or `left.json` could not be written. Nothing here changed |
| 2 | `declined` · `usage` | a usage error, no question possible, or "no". Nothing changed |
| 3 | `leaving` | the coordinator could not be reached or did not answer after the request was sent. This computer has stopped its work and a notifier tells the coordinator when it answers |

`--json` prints one line with the keys `v`, `name`, `server`, `state`, `proven`, `why`, `code`,
`cancelled`, `keeps` and `notifier`, in every state. `proven` is `true` when a paired worker checked
the coordinator's signature on its answer; an unpaired worker has none and says so. `keeps` lists
what was left: a service file in a system place, the settings and data folder when a worker is
still running there, the folders that could not be deleted, and this computer's `client.toml`,
which stays, so `rcm run` keeps working. A token is never printed.

**When the coordinator cannot be reached.** The command writes `left.json` in the worker's data
folder (state `leaving`, the sha256 of the token, never the token), stops this computer's work and
starts a notifier: the rcm service of this `worker.toml` when there is one (restarted if it is
quiet), otherwise a background `rcm worker` that logs to `leave-notifier.log`. The notifier asks
the coordinator once a minute and, when it answers, sends the same request and cleans up. It gives
up after 30 days. The command waits up to 15 seconds for two heartbeats of `left.lock` and only
then says that the coordinator will be told; if it sees none it exits 3 with `notifier` `null` and
tells you to run `rcm leave` again. Jobs this computer was running end as `lost` after the
disconnect grace, and an irreversible one leaves its group on hold until `rcm release-hold`. After
a restart without a service, run `rcm leave` again.

**What is removed.** The service of this `worker.toml` (a file in a system place needs an
administrator and stays), the prepared copy of it under `service/` next to the `worker.toml`, then
the data folder's contents the worker wrote (`workspaces`, `jobs`, `artifacts`, `mirrors`,
`worker-sessions`, `pair-state`, `ssh`, `tree-cache`, `server-moved.json`, `leave-notifier.log`
and two `helper-*.lock` files), and last `worker.toml` and `left.json`. Your own files in the data
folder stay, and so do the follow caches under `~/.cache/rcm`.

**Pairing again while it cleans up.** The cleanup moves the old data into a folder
`.rcm-left-<32 hex digits>` inside the data folder under a lock `<worker.toml>.lock` and deletes
only what it moved. A computer that is paired again during that time keeps its new settings: the
cleanup compares the token again before every step and does nothing when it changed. The empty lock
file stays. A folder that could not be deleted (another user's file, an I/O error) stays and is
listed in `keeps`; nothing but pairing this computer again removes it, because the new worker
deletes leftovers when it starts. An interrupted cleanup ends with `rcm left part of this computer's
worker data — run rcm leave again to finish`.

What stays on purpose: the installed program, caches, and whatever sshd files the install made.

**On Windows.** The same command works on a worker computer with Windows itself. It only touches the
worker data folder (`%LOCALAPPDATA%\rcm\worker`, or the older worker folder of a computer set up
before), never the coordinator's `data`. A name that another program holds open (a file inside
`workspaces`, for example) cannot be moved aside. After two seconds of retries rcm does not delete it
in place: it says which name and why, keeps `worker.toml` and `left.json`, and lists the name in
`keeps`. Close the program, then run `rcm leave` again or restart the worker, and the cleanup goes on
from there. A folder named `.rcm-left-<hex>` that is a junction, a symbolic link or belongs to another
account is never touched: it is logged and listed in `keeps`, the summary says to remove it yourself,
and the leave does not end as done until you do. A folder that an earlier elevated run left behind
(owned by the Administrators group) is swept when this account is an administrator, or when rcm
cannot tell (this only ever covers `.rcm-left-<hex>` folders inside the worker data folder); for an
account that is not one it counts as another account's, and the log names the Administrators group. Before it writes anything (the `left.json` marker, the notifier log, the
settings), `rcm leave` compares the worker data folder with the coordinator's `data_dir`: the default
place, `RCM_SERVER_DATA_DIR`, and `data_dir` in this computer's `server.toml` when there is one (a
`server.toml` that cannot be read is named in one log line and not compared). If the
worker data folder is the same folder or lies inside it, is itself a link or junction, or the
installer is moving rcm's files, `rcm leave` refuses with `data_dir_refused` and changes nothing.
When the notifier is needed, it starts in the background without a
window and outlives the command. On an administrator account (or when rcm cannot tell) the SSH key
line in `%ProgramData%\ssh\administrators_authorized_keys` cannot be removed without elevation:
`rcm leave` leaves an empty flag file `%LOCALAPPDATA%\rcm\state\ssh-admin-wanted` and says that the
line is removed at the next elevated run.

**A worker that is running when it leaves.** A running Python `rcm worker` looks at `left.json`
at every heartbeat. When the marker says `leaving` and carries this worker's token, the worker stops
taking jobs, stops the ones it runs the way a cancel does, sends the token only to the two leave
routes, and goes on beating the notifier lock so `rcm leave` can see it. When the coordinator
answers with a verified 401 (or the marker says `left`), the worker removes its own service and
settings from inside, after the last job has ended, and exits 0. It does nothing when the settings
hold another token, because the computer was paired again. `rcm worker --check` and
`rcm doctor --role worker` report the marker (`left` or `leaving`) and send no request.

**Pairing the computer again.** `rcm setup --role worker` and the install line treat a computer
that has left (the `worker.toml` token matches a `left` marker) as free: they replace `worker.toml`
and the prepared service file without `--force`, and the install line takes the old service down
before it registers the new one. A `worker.toml` without a matching `left` marker still needs
`--force`. Writing `worker.toml` (`rcm setup`, `rcm init worker`, the cleanup) takes the lock
`<worker.toml>.lock`, so a new pairing never loses data to a cleanup that is still running. On macOS
the start line of a worker also runs `launchctl enable gui/<uid>/<label>` first, because a service
that removed itself leaves launchd's "disabled" mark on its label.

On the coordinator, `GET /worker/device` returns the device row of the calling worker token and
`POST /worker/leave` with `{"v": 1, "jobs": [...]}` starts the same removal as
`POST /api/devices/remove`. Neither counts as hearing the worker, so a notifier that asks every
minute does not keep a job from being closed by the disconnect grace.

### Opening the web page already signed in: login tickets

A link that opens the coordinator's page in a browser without typing a token needs something the
URL can carry that is not a token. That is a **login ticket**: `lt-` and 43 characters, one use,
10 minutes. These three routes make and swap it. `rcm web` prints a link that carries one, and the
[one-line install](usage.md#one-line-install-macos-and-linux) ends by printing the same link.

| route | token | what it does |
|---|---|---|
| `POST /api/login-tickets` | client or admin | makes a ticket; answers `{"ticket", "expires_in": 600}`. The body is ignored |
| `POST /worker/login-ticket` | worker | the same for a worker; the ticket is a client ticket |
| `POST /api/login` | none | body `{"ticket"}`; swaps the ticket for `{"token", "name"}` |

A ticket is only good from the address that asked (and a ticket the coordinator wrote for itself is
good from this computer, `local`: a loopback address or an address of the machine). It is used up
by the first good exchange. Every refusal is the same answer, 403 `{"code": "ticket_bad"}`: an
unknown, used or old ticket, another address, or a body without a good ticket. A try from the wrong
address does not use the ticket up. The server stores only the SHA-256 of a ticket, so a copy of
the database does not open anything.

The token is named `<asking token>-web` and has the kind of the asking token (an admin token's
ticket gives an admin token; a worker's gives a client token). A computer has **one** browser
token: exchanging a second ticket replaces the first, which then answers 401. If a token of that
name was made by hand (or is another kind), it is left alone and the new one is `<name>-2`. The
browser token lives as long as the token that asked, that very token: `rcm token revoke` of the
asker, or removing that device, ends it, and pairing the same name again (`--replace`) does not
bring it back. A ticket made before that is refused too. A token has at most five live tickets; a
sixth one replaces the oldest. A ticket is tied to the very token that authenticated the request
that asked for it, read at that moment: a request that was authenticated with a token which is
replaced (`--replace`, a browser token issued again) before the ticket is written gets 401 and
no ticket. A token made by pairing is never taken over by an exchange, even if it is named
`<asker>-web`. The browser tokens show in the [list of connected
devices](#connected-devices-list-them-and-remove-one), except one whose parent has died: it
answers 401, so it is not listed, and its own row is left as it was.

`rcm web [--config PATH]` makes one on demand. With a `server.toml` it writes the ticket into that
coordinator's database itself (an admin ticket for this computer, link on `127.0.0.1` unless
`bind` names one address), so like `rcm token` it opens the database; on a worker or client it asks
the coordinator with the config's token (`POST /worker/login-ticket` for a worker,
`POST /api/login-tickets` otherwise). It prints one line,
`open this computer's web page (one use, 10 minutes): <link>`, and never prints a token. A page
that cannot use a link (used, older than 10 minutes, opened from another address, or no answer
within 8 seconds) opens the token box and says to run `rcm web` again.

The address check reads the connection's own source address, never a forwarded header. Behind a
reverse proxy on the coordinator every browser arrives from loopback, so the check proves nothing
there: do not put this route behind a proxy that sits on the coordinator itself.

## SSH to workers

A paired Python worker prepares SSH for the coordinator's account by itself, with no question. Once
it has registered, the worker offers the coordinator a one-line key (`POST /worker/ssh`, signed
with the pairing key). The coordinator makes a key pair for that device and writes its own files;
the worker puts one line into its account's `authorized_keys`. Afterwards, on the coordinator:

```sh
ssh rcm-build-01        # the device name, with rcm- in front; the plain name too when it is free
```

**What the coordinator writes.** Everything is under `<data_dir>/ssh/`: `keys/<device>` (mode 0600),
`config`, `known_hosts` and `state.json`. When `data_dir` is the default
(`~/.local/share/rcm`) and the account's passwd home is this process's home, one marked block of
three lines is put on top of `~/.ssh/config` (`# >>> rcm <data_dir> >>>`, an `Include` line,
`# <<< rcm <data_dir> <<<`). Nothing else in that file changes, and the block goes away with the last
device or when `[server] device_ssh = false`. A `data_dir` that is not the default, or a home that is
not the account's, never touches `~/.ssh`; connect with
`ssh -F <data_dir>/ssh/config rcm-build-01`. `GET /api/devices/ssh` (admin token) shows each device's
state and why it is not prepared, and never a key.

**What the worker writes.** One line in `~/.ssh/authorized_keys`, made by the worker itself (it
never copies the options it is sent):

```
restrict,pty,expiry-time="YYYYMMDDHHMMSSZ" ssh-ed25519 AAAA… rcm-managed pair:<pair_id>
```

`restrict` turns off forwarding, agents, X11 and `~/.ssh/rc`; a shell and commands still work. The
line is valid for 7 days. The worker looks once an hour: when less than 6 days are left and the
coordinator answered a heartbeat within the last two heartbeat periods, it rewrites the line with
7 more days. A coordinator that is gone for 7 days therefore closes the line; it opens again by
itself. Before it offers, the worker proves that its own sshd takes a key: it reads `port` and
`authorizedkeysfile` from `sshd -G`, looks for the sshd banner on `127.0.0.1`, and logs in with a
temporary key (`rcm-selftest`, removed again, pass or fail). It says what it checked and no more:
that this computer's sshd accepts the key, not that the coordinator can reach it.

**It does not turn on or off, and it does not ask when it cannot.** The worker offers
`not_prepared` with a reason instead: `sshd_off` (sshd is not running; run the install line again,
it turns sshd on after one administrator password), `wsl`, `home_mismatch`,
`custom_data_dir` (a worker whose `data_dir` is not `~/.local/share/rcm-worker` and has no
`ssh_authorized_keys`), `unsafe_ssh_path`, `no_ssh_keygen`, `self_test_failed`, and on Windows
`admin_keys_need_elevation` and `keys_file_shared` (below). A 1.0.x worker on Windows sends the
old word `windows`; the coordinator still takes it and shows it as `sshd_off`. `rcm doctor` has an
`ssh` row on both sides and its exit code does not depend on it (a `warn` when the coordinator
cannot add its `Include` block).

**On Windows.** Both sides write the same files as private files: only the account, SYSTEM and
Administrators can open them. The coordinator writes its `Include` block with forward slashes and
quotes, so a path with a space (`C:/Users/First Last/…`) works with Windows' own `ssh`. A worker
without an sshd says `sshd_off`; the Windows installer installs it. Where the key goes depends on
the account:

- An account that is not an administrator: the same line, for the same 7 days, goes into
  `.ssh\authorized_keys` of that account. When another account than the owner, SYSTEM and
  Administrators can write to that file, Windows' sshd ignores it, so the worker does not write
  to it and says `keys_file_shared`.
- An account in the Administrators group, also one that runs without elevation: sshd reads such
  keys only from `%ProgramData%\ssh\administrators_authorized_keys`, a file only an
  elevated process can change. The worker never writes to `administrators_authorized_keys` or to
  the user file. Before the installer elevates, the worker asks the coordinator for its key with
  the usual offer and only keeps the key's fingerprint; the installer puts one rcm line with that
  key into the file (valid 30 days) and records it in `%ProgramData%\rcm\installed.json`.
  While that record holds the key it last received, names this pairing, has not expired and is
  not more than 31 days ahead, the worker sends no offer at all, so the coordinator keeps the
  key; a local problem such as `sshd_off` is then only shown by `rcm doctor`. The record is
  trusted only while other accounts cannot replace it or its folder. For one day after the
  worker received the key it also sends nothing, so the installer has time to put the line in.
  While the record is valid, the worker cannot tell whether the coordinator dropped its key (for
  example after a re-pairing it never saw); run the installer again or wait for the expiry.
  Otherwise it says `admin_keys_need_elevation` and
  leaves an empty mark, `ssh-admin-wanted`, in its state folder; the installer changes or removes
  the line when it runs elevated again, or run `rcm setup --apply-ssh-key` in an administrator
  window. `rcm leave` leaves that line; it closes by itself when it expires. `rcm doctor` says so,
  and from 7 days before the expiry it says to run the installer again.

**What removes the line.** `rcm leave` (and the cleanup a worker does when it ends on a verified 401)
removes exactly the line the worker wrote, and nothing else in the file. A worker that ends for any
other reason leaves it. On the coordinator, the janitor drops a device's key and config when its
token is revoked, replaced or gone (every five seconds), and everything when `device_ssh = false`.

**Settings.** `[server] device_ssh` (default `true`), and the worker keys `ssh_port` (default 22) and
`ssh_authorized_keys` (a path), which only tests and unusual sshd setups need; the worker reads the
real values from `sshd -G`. A paired Rust worker prepares SSH the same way, through its Python
helper. An old coordinator that answers the offer with a 404 and no code is asked again after an
hour, the same as `not_prepared`.

## Two coordinators on one network

A coordinator that advertises on the network looks for other rcm servers there once a minute and
sends each a `POST /pair/hello` with its own first paired token. The answer says whether that
server holds the same identity key (`coordinators_seen` in `/api/status`, a line in the band above
the summary). Three things can follow.

- **A different identity.** The band says another coordinator is on the network and gives an
  admin **Merge this main into <name>**. The merge refuses to start while a scheduled job waits
  here (`409 merge_has_scheduled`, with how many and the latest start time); new jobs are refused
  (`409 handing_over`) while the jobs here finish, then this server knocks on the other one like
  any new machine. When the other main's admin approves, this computer becomes its worker, the
  server service stops and the page of this main says where it went. Cancel in the band, or
  `DELETE /api/handover`, lifts the merge up to the approval. A coordinator with no jobs and no
  paired machine knocks once, by itself, on every other coordinator it sees; if a scheduled job
  appears while that knock waits, it stays a coordinator instead of stranding the job. The worker
  service is taken down again when the merge fails after it started. The door to new jobs is
  closed in the same step as the last check that no job is here, so a job cannot arrive in
  between and be stranded; if the merge then fails, the door is opened again (an automatic merge)
  or the request is cancelled and the door opened (an admin's), and a door left closed by a crash
  is opened again by the next start. On Windows, a failed merge also puts the worker task back as
  it was (running, turned off, or left), and the failure says which command prepares what is
  missing.
- **The same identity** (a copied `data_dir`). A server that sees this at start refuses with exit
  2 (`cannot start server: another server on this network proves this server's identity …`); one
  that is running pauses itself (`paused.reason = identity_conflict`, by `rcm`). A pause an
  operator set is never overwritten. Neither case resumes by itself, not even when the other copy
  goes away: the band says so and gives **Resume** once you decided which copy stays. The old
  coordinator of a handover that is under way is not a conflict.
- **Unknown.** When the search itself is blocked (no Local Network permission on macOS, no
  multicast), the band says so and the status document gives `servers: null` plus the error name.
  Nothing is read as "no other coordinator".

The start step list has one more step, `identity`, between `database` and `app`: `checked`,
`skipped: advertise off`, `skipped: no paired tokens`, `skipped: pending` or `blocked: <errno>`.

### When the coordinator is gone

If the machine that held the identity is lost for good and you started another one from a copy of
its `data_dir`, the copy pauses while both are visible. Once the lost machine is off, resume the
copy from the band. If you would rather give the copy its own identity, follow
[Resetting the server's identity](#resetting-the-servers-identity).

## Moving the coordinator to another machine

The coordinator can move to one of its paired workers: its queue, its history, its tokens, its
identity key and its configuration all go along. This section has two halves: the old
coordinator's, and the new machine's, which is its own worker (see
[What the new machine does](#what-the-new-machine-does)). The buttons in the web page arrive with
a later change, so today the admin routes below and `rcm become-coordinator` are the ways to
start one.

An admin token drives it: `POST /api/handover` with `{"target": "<worker token name>"}` offers the
move to a paired worker, `POST /api/handover/start` starts the copy once that worker has checked
that it can take the job over, `GET /api/handover` shows where it is, and `DELETE /api/handover`
cancels it at any point before the old coordinator retires. `GET /api/handover/targets` lists the
workers that can be chosen and says why one cannot (not paired, not answering, or busy with
another handover). A worker token you made by hand cannot be chosen, because the identity key may
only go to a machine that paired itself.

What the old coordinator does, in order:

1. **Copying.** The queue keeps running. The chosen worker copies the data folder (not the
   workspaces, the git mirrors or the database) while the old coordinator works as usual. A
   worker that stops answering for two minutes cancels the handover.
2. **Draining.** The queue is paused with the reason `handover` (a pause you set yourself stays
   exactly as you set it and is put back if the handover is cancelled). New jobs are refused with
   409 `handing_over`; jobs that are running, cancelling or uploading, and bundles being
   collected, finish first. Cancelling a job and releasing a hold still work.
3. **Sealed.** When nothing is running the coordinator seals: it makes a verified copy of the
   database and a token for its own machine, and from then on it answers workers with 503
   `handing_over`. The new machine takes the database and the sealed key files. Once the database
   has been handed out, the old coordinator does not turn back by itself, whatever the lease
   says, because the new machine may already be the coordinator.
4. **Retired.** The new machine proves it opened the key box and answers from its own address;
   the old coordinator checks that address itself (an unreachable new coordinator answers 409
   `handover_target_unreachable`, and nothing retires). Then it writes
   `<data_dir>/handed-over.json`, becomes a worker of the new coordinator and serves only a
   short page with a link to the new address; the API answers 503 `handed_over` with the new
   address in `to_url`.

While a handover is in progress, `GET /api/status` has a top-level `handover` object (`null`
otherwise) with the state, the target, the progress and whether the target went silent, and
`server.paused` carries a `reason`. `GET /api/health` has a `handover` key too. `rcm token`
refuses (exit 2) while a handover is draining, sealed or pending, and on a machine that has
retired, because it opens the database directly.

If the handover is cancelled, or the old coordinator is killed before it retires, it comes back
as the coordinator it was, with the pause put back. If it is stopped after it retired, it starts
in the retired mode again, so a restart never brings two coordinators up.

If you retired a coordinator by mistake and the new machine never became the coordinator, delete
`<data_dir>/handed-over.json` on the old one and start it again: it removes the handover record
and comes back. This does not remove the worker service it installed for the new coordinator;
stop that yourself. Do this only when the new machine is really gone for good, because nothing
checks that for you.

**Handing over to or from Windows asks for no administrator permission.** Starting or stopping a
registered task needs none, but registering a task and opening a firewall rule do, so the
handover never does either. A Windows computer is prepared once, ahead of time, by a step that
asks for administrator permission and that you run yourself:

| computer | run once | what it registers |
|---|---|---|
| may become the new coordinator | `rcm setup --prepare main` (`--port N` for a port other than 8787) | a standby server task, never started, and the firewall rules for the server port and for mDNS |
| is the coordinator and may retire | `rcm setup --prepare worker` | the worker task the retired coordinator starts |

`rcm setup` for a coordinator also prepares the standby worker task, in the same administrator
step that registers the server task, so a Windows coordinator set up on this version can retire
without more preparation (the second row). A standby task starts the same keeper as the real task
with `--standby`. It still has the boot trigger and the registration trigger of a real task, so
it is started at boot, but then the keeper exits at once, with success, unless an activation mark
in the state folder (`standby-active-<role>`, which names the config file) says to run. The
handover writes that mark right before it starts the task and removes it first when it rolls back,
so a standby task never starts a server or a worker on its own, not even when the config file is
already there. A running keeper looks at the mark again before every restart, so turning the mark
off stops it from starting the server or worker again. A computer that left a role (it became the
new coordinator and its old worker is stopped) keeps a `standby-left-<role>` mark, and a mark that
cannot be read counts as left; setting the worker up again on that computer clears it (with
`rcm setup`, with or without the administrator step, or with the Windows worker installer), but
only when the mark names the config being set up: a mark that was written for another worker
config stays, so the old task of that config still does not start. A keeper that does not start
because of that mark says so in its log, and when the task is also not turned on, the log gives
the left reason.
`--prepare` takes only `--port`, `--config` and `--yes`, and writes no config and no service
file. While `--prepare` waits for the administrator it holds the config lock, so a second setup
for the same config is refused instead of queued.

If the preparation is missing the handover refuses before it changes anything, with the reason and
the command to run. A Windows new machine answers `target_windows_not_prepared` in the check (the
reason and the command are in its `missing` list as an entry of kind `preparation`); a Windows
coordinator that is not prepared to retire answers `handover_not_prepared` when you offer the
handover, and again right before it commits the retirement, in case the task was removed in
between. "Prepared" is read, not assumed: the task is registered under the standard label and is
the one rcm would register (the same account, rcm's Python, the keeper line with the role and the
config file of this installation, the same triggers and settings), and for the main the firewall
rules of the port are read from Windows now and must be as rcm made them; a rule that was removed
or changed since `installed.json` was written does not count, and a rule that cannot be read is not
ready. The rules are read from the policy Windows applies now (the active store), not only the
one stored on disk, so a rule that group policy overrides does not count, and neither does a rule
whose local address is narrowed to one address or a subnet: `--prepare` reports such a rule that is
already there as a conflict and leaves it alone, instead of saying it is in place. Merging two coordinators
into one is refused the same way. Nothing at handover time calls the administrator step. Every
refusal that says what to run gives the command with the port and the config file it needs
(`rcm setup --prepare main --port 9411`, or `--config "<path>"` for a config in another place),
so running it fixes the refusal.

A handover downloads the data into a private folder and keeps its temporary download files in a
`.rcm-part` folder of that private folder, outside the tree it is copying, so a file of the old
coordinator that is itself called `.rcm-part` arrives like any other. A link in the destination
path is refused instead of followed. A leftover from an earlier try is cleaned up, and a file that
someone else made with a temporary name is never deleted or written into.

A Windows new machine looks at the whole list of file names before it downloads anything, and
refuses with `target_file_names` (nothing is sealed and nothing is kept on the new machine) when a
name has a drive letter or a `:` (a drive or a stream), or when two names differ only in the case
of their letters, a trailing dot or space, or one is a file where the other needs a folder:
Windows would store them as one file and the second download would overwrite the first. The list
is not only the copied files: the names under `ssh/`, the release secrets, the repository token
files and the included config files go to the same machine and are checked with them, also
against each other. The names that arrive in the sealed boxes are checked once more right before
anything is placed, and a problem there rolls the handover back. At the last sync a file that was
only renamed in case is not deleted under its old spelling, and only when the old and the new name
are one file on the disk (two files that Windows keeps apart are both settled by what the old
coordinator lists now). Two names count as alike when either their case-folded form or their
letter-by-letter upper-case form is equal, so `ß` and `ss`, or `ᾀ` and `ᾈ`, are refused as a clash
up front; this errs on the side of refusing. If the last sync cannot tell whether an old and a new
name are one file (the disk answers with an error other than "not found"), it keeps the old entry
and file, stops and rolls the handover back after the seal, before the database is fetched or anything is placed. A copied file cannot take the name of a file the handover itself writes in
the data folder (`handover-in.json`, `handed-over.json`, `rcm.sqlite3` and its side files,
`pair.key`, a `.handover-` folder), in any letter case or with a trailing dot or space; such a name
is refused like the other clashes. Rename the files on the old coordinator and offer the handover
again.

If a merge fails and the old worker config cannot be put back (the file is locked), the computer is
marked as having left the worker role before the restore is tried, so the new, unwanted config
does not start at the next boot; the log names the file to move back by hand, and setting the
worker up again clears the mark. A confirmed restore puts the mark back as it was. If the mark itself
cannot be written, the new config is moved aside (`worker.toml.merge-failed-<id>`) before the restore
is tried and deleted again once the old one is back; if it cannot be moved either (or cannot even be
looked at), the log says the new config may start at the next boot, and the rest of the rollback
still runs. A resumed handover
whose incoming marker is gone finishes when the new server recorded this handover as done, even if
the run record never got the proof flag; when that database cannot be read, the handover is not
rolled back and the run record stays.

**When the old coordinator is a Windows computer.** Its server task stays registered and keeps
starting the server in the retired mode, as the service file does on Mac and Linux; a task of its
own is never deleted by a handover, and if the move is rolled back the new machine's prepared
task is only stopped, never deleted. If that computer is ever made the main again, setting up the
server there replaces the retired one. The retired server becomes a worker by starting the
prepared worker task (`/Run`); if that fails the retired server keeps running and the log says to
run `schtasks /Run /TN <label>` when the task was turned on but could not be started (it also
starts at the next boot), or the command it prints (`rcm setup --prepare worker`, with the config
that computer uses) when the task could not be turned on, and it tries again the next time it
starts. When the new coordinator goes live, the old worker task of the new main is stopped
and turned off, never deleted, and it does not come back at the next boot. What rcm did to the firewall and to the network category (the rules and the
Private setting from `rcm setup`) is not undone at retirement, because that needs an
administrator prompt the retiring server cannot ask for. The retirement writes a `revert-wanted`
mark (an empty file in the state folder) before the worker starts, so a crash in between still
leaves it. The server log says that the rules and the category are unchanged and always prints
`rcm setup --revert-network`, which undoes them, and says it again when the confirmation arrives
and after a restart that finds the retirement; if the mark could not be written the log says that
too, and that nothing will remind you. A computer that becomes the main again drops the mark, whichever way
it goes live (the retired proof, the old coordinator's worker token, a restart that finds the
decision, or you deleting `handed-over.json`), and one that has run `rcm setup --revert-network`
is not marked again. `rcm setup --revert-network` records that it finished before it deletes the
mark, and if it cannot record that it keeps the mark and exits 1, so a later retirement does not
bring the mark back. The next `rcm setup` on that computer, and `rcm doctor` on
its `network` row, say it again, and an ordinary `rcm doctor` there reads the computer as a
worker. It never says they were reverted. A retired Windows coordinator has to be able to take
part in the next handover without administrator permission, so `rcm doctor` there adds a
`worker task` row that warns, with the command to run, when the prepared worker task is missing
or differs. An ordinary `rcm doctor` decides which server config it reads before it judges the
server task, so a task for another config is not shown as healthy.

### What the new machine does

Nobody types anything on the new machine. Its `rcm worker` hears from the old coordinator that it
was chosen and runs the whole move itself; the steps are written to `handover-run.json` in the
worker's data folder, so a worker that stops or restarts picks up where it was.

1. **Check.** A Windows computer can be the new machine, and a Windows coordinator can hand over
   to a Mac or Linux worker; the check no longer refuses Windows. A Windows machine that was not
   prepared (above) is refused with `target_windows_not_prepared`. It refuses, and says why, when it
   runs another version
   (`target_version_differs`), has a clock more than an hour off (`target_clock_skew`), has too
   little free disk (`target_disk_short`: the files, twice the database and `min_free_bytes`),
   would overwrite another service on this machine (`target_would_overwrite_service`) or would
   touch the folder a production service runs from (`target_production`). It chooses the port of
   the old coordinator when that is free here, otherwise the first free one from 8787 (on Windows,
   one of the ports it was prepared for), and lists
   the commands and paths the presets need that this machine lacks as `missing`; that does not
   stop the move.
2. **Copy.** While the old coordinator keeps working, the worker stops taking jobs, finishes the
   ones it runs and copies the data folder into `.handover-<id>/` inside its own data folder. A
   file that is already there with the same size and checksum is not fetched again, so a restart
   continues. After the seal only what changed or is new is fetched again and what vanished is
   removed, then the database and the four boxes (identity key, SSH keys, settings, secrets).
3. **Place.** It writes `handover-in.json` first, moves anything it finds of an older server of
   its own aside (`server.toml` to `<config dir>/handover-replaced-<id>/`, the whole data folder
   to `<data_dir>.before-<id>`; nothing is deleted, and a restart in the middle finishes the move),
   puts the database (0600) and the files in place without following a link that is already
   there, writes `pair.key` (0600, never over an existing file) and writes the keys, the secrets,
   the repository token files (`<config dir>/repo-tokens/<repo>.token`, 0600), the included files
   (`<config dir>/included/<n>/<name>`, so two files of the same name both arrive) and a rewritten
   `server.toml`. A `public_url` that points at the old machine is dropped and the run says so.
4. **Start and confirm.** It installs and starts the server service (on Windows it starts the
   prepared standby task, within a time limit, and never registers one), waits up to 60 seconds for
   the server to say it is waiting (`handover.state` is `pending`), then sends the confirmation
   and keeps the proof the old coordinator returns. The server goes live by itself from there. A
   409 `handover_target_unreachable` is not a failure: the old coordinator could not reach this
   machine's new address (a firewall often blocks incoming connections), so the worker asks again
   every five seconds and writes a line about it once a minute. A server error (5xx) is treated
   the same way: the confirmation was sent, the old coordinator may already have retired, and only
   the answer "no handover" undoes the move. When no answer comes for 30 seconds (the old
   coordinator's grace before it deletes its retire secret), or it answers 410, 403 or 400, the
   worker stops asking, writes a line, keeps `handover-run.json` and leaves it to the new server
   to decide by when it last saw the old coordinator.

**When the old coordinator cannot be reached.** Before the seal, two minutes without an answer
undo the move on the new machine. After it, the worker never turns back by itself and asks again
every five seconds, because the old coordinator may already have handed its database over.

**Undoing.** A failed step (a file whose checksum differs, a full disk, a box that does not open,
a server that does not come up, a handover the old coordinator no longer knows) removes the
server service, moves the new data folder to `<data_dir>.failed-<id>`, moves the settings it
wrote to `<config dir>/handover-failed-<id>/`, puts back what it had set aside (the service of an
old coordinator that this machine had retired comes back too), tells the old coordinator, and
restarts the worker. An error the worker did not expect while placing, such as a read-only folder,
undoes the move the same way (`runner_place_failed`). Before anything was set aside, only the
copy in `.handover-<id>/` and `handover-in.json` are removed and the data folder stays where it
was. The old coordinator is still the coordinator. On Windows the undoing turns the task's
activation off first, stops only a task that is rcm's own, waits for a service call that ran out
of time before it stops anything, and keeps `handover-run.json` while something could not be put
back, so the next start finishes it.

**The copy folder.** The folder `.handover-<id>/` is made private to your account every time the
worker enters it again, also on a resume, and a link in its place is refused. A file is downloaded
under a name that is new for every attempt and renamed when its checksum is right, so an old
partial file is never extended or truncated.

**The old machine.** When the old coordinator's own worker has joined the new one, it deletes
what no longer belongs there: `pair.key`, `ssh/`, the database, `handover/`, the copied job
files, blobs, bundles, the shelf and the worker binaries (a folder outside the data folder only
when it carries a `.rcm-shelf` mark) and `<config dir>/secrets/`. It keeps `handed-over.json`.
Nothing is deleted when the new coordinator could not prove who it is.

### `rcm become-coordinator`

The same move from a terminal on the new machine, for when the web page is out of reach:

```
RCM_TOKEN=<admin token of the old coordinator> rcm become-coordinator --server http://old:8787
```

It reads the worker token from `worker.toml`, asks the old coordinator to offer the move to this
machine, prints what the check found, asks `[y/N]` and then follows the progress every two
seconds. `--yes` skips the question and is required without a terminal (exit 2 otherwise).
`--cancel` cancels the move in progress. `--old-main-gone` starts this machine as the coordinator
when the old one is gone for good; run it on the machine that shows `pending`, and only when the
old coordinator will not come back. If this machine's worker is not running the check never
arrives and the command says `the worker on this machine is not running — start it first`
(exit 1). Exit codes: 0 done, 1 refused, cancelled or rolled back, 2 usage, 3 unknown, 130 after
Ctrl-C (one cancel is sent first).

## Security notes

- The client wheel (`/client/…whl`) is the server's own installed code, served under the read
  rule above. With `read_auth = "none"` on a LAN anyone can download it; it is the code of a
  public repository, so that exposes nothing new — tokens, presets and data never enter it.
- A session's `rcm` runs the code in that wheel: it follows the server's version and executes
  what the server hands out, as the user who typed `rcm`. Use a trusted server and, on an
  untrusted network, its Tailscale address; `RCM_CLIENT_VERSION=installed` turns this off
  ([keeping clients on the server's version](#keeping-clients-on-the-servers-version)).
- Discovery answers (`_rcm._tcp`) carry only the server name, port, version, lane count and LAN
  IPs — never tokens, presets or paths. Anyone on the LAN can learn that a build server exists;
  the read API is open on the LAN unless `read_auth = "basic"`.
- Every write (submit, upload, cancel) needs a bearer token. The server stores only a SHA-256 of it.
  Tokens have a kind: `client` (sessions), `admin` (cancel any job, pause, bump) and `worker`
  (remote workers — `/worker/*` only). A worker can report only on jobs it claimed itself; the
  log bytes and host samples it sends are treated as data, never parsed as commands.
- A few writes take no token. `POST /pair/hello` changes nothing: the server proves who it is to a
  paired machine. `POST /pair/exchange` turns a one-time code into a token, and only inside a
  pairing window an admin opened with `rcm pair` (at most 60 minutes, five wrong codes close it).
  The new machine never sends the code, only a proof made from it; the token and `pair_secret` in
  the answer cross the network, in plain text unless the server is behind TLS or Tailscale. The
  code itself crosses it only when `rcm pair` runs on another computer than the coordinator, and
  `rcm pair` warns when that is plain text.
  Opening, listing and closing windows (`POST /pair`, `GET /pair`, `POST /pair/cancel`) need an
  admin token. See [pairing and the server's identity](#pairing-and-the-servers-identity).
- `POST /pair/knock` and `POST /pair/knock/claim` take no token either: a nearby machine asks the
  coordinator directly. They are limited per source address and in total before the body is read,
  and a claim only reaches a window an admin opened for that machine's own secret, with a proof
  made from the code the admin typed; five wrong proofs close the window. See
  [nearby machines](#nearby-machines-the-nearby-tab-and-knock-windows).
- `POST /api/login` takes no token either: a one-use [login ticket](#opening-the-web-page-already-signed-in-login-tickets)
  from the machine it was made for is the proof. The ticket is never a token, is stored only as a
  hash, and every refusal reads the same.
- Every `POST /jobs` also answers with a **cancel token** for that one submission — a secret with
  a single right: cancel that job (the requester's), or leave its join list (a joiner's). The
  server keeps its SHA-256 only; `rcm run` stores it in a 0600 file under `~/.local/state/rcm`.
  It never appears in `/api/status`, job documents, logs, errors or URLs. With
  `cancel_requires_submission_token = true` it is the only non-admin way to cancel
  ([configuration](configuration.md#who-may-cancel-a-job)).
- Only configured presets run. No shell interpolation. Uploads are extracted with Python's
  `tarfile` data filter (no absolute paths, no `..`, no links outside the workspace).
- The server binds to `127.0.0.1` unless you set `bind`. It does not do TLS — put it behind
  Tailscale or a TLS proxy. Reads (`/api/status`) are open by default on the assumption of a
  private network; job logs always need the job's token or an admin token.
- Run the server as a dedicated OS user without sudo. Keep build secrets in files on the build
  machine that your preset scripts read; never send them in a job.
- The web UI keeps your client token in the browser's `localStorage` (never in the URL). Do not
  paste it into a shared or public browser; a cross-site-scripting bug would expose it, which is why
  the page ships with a strict Content-Security-Policy and loads nothing from third parties.
- The shelf (`/shelf/`) is read **without a token**: a kept job's files open in any browser that
  reaches the server, on the LAN and over Tailscale. Keep secrets out of `artifacts` for any job
  that may be kept. `read_auth = "basic"` covers the shelf as well. It answers only a `Host` that
  names this machine (local names, private and Tailscale addresses, `public_url`, the bind
  address, the hostname) and 421 to anything else, so a page elsewhere cannot read it through DNS
  rebinding. A job's files are served sandboxed: only images and plain text open inline, and
  nothing a job wrote can reach the token the web UI keeps. Removing an item takes an admin token
  ([configuration](configuration.md#keeping-a-jobs-files-the-shelf)).

### `read_auth = "basic"` — password-protect reads

By default anyone who can reach the port can read the queue (`/`, `/api/status`, `/events`).
Set `read_auth = "basic"` to require credentials for reads too. There is no separate user
database: the browser prompt takes the **token name as the username and the token as the
password** (`rcm token add alice` → user `alice`). API clients keep sending `Authorization: Bearer`.

- Basic is sent in clear text — use it **only behind TLS** (Tailscale HTTPS, Caddy, nginx).
- Writes (`POST /jobs`, uploads, cancel, pause) accept **Bearer only**. Browsers attach Basic
  credentials automatically, so allowing them on writes would let any page on your intranet submit
  or cancel jobs (CSRF).
- Browsers cannot "log out" of Basic auth: closing the tab is not enough. Quit the browser, use a
  separate profile, or `rcm token revoke` the token.
- `/api/health` stays open (no secrets in it) for monitoring.

### Retention

The server deletes job logs after `retention_days_success` (default 14) /
`retention_days_failure` (30) days, and the job records themselves after
`metadata_retention_days` (180, must be ≥ `estimate.sample_days`). A sweep runs at start and then
every `retention_sweep_interval_seconds` (3600). Running jobs are never touched; `rcm logs N` on a
purged job answers `log expired`. Git mirrors are never pruned. If the sweeper thread dies,
`/api/health` turns 503 — nothing here fails silently.

**Workspaces keep a shorter clock than logs.** A failed job leaves a 50 KB log and a 720 MB
workspace, so they are not worth the same number of days: the workspace and the snapshot it was
unpacked from go after `workspace_retention_days` (1), and two byte rules —
`workspace_storage_max_bytes` (100 GiB) and `min_free_bytes` (10 GiB) — take the oldest finished
jobs' bulk before any date arrives. Evidence is never given up to make room, and nothing is deleted
on a guess: a size that cannot be measured skips the byte rules for that sweep and says so. Bytes a
workspace shares with the git mirror by hard link are charged to it but do not come back when it
is deleted, so `rcm gc --dry-run` says what it would free (the reclaimable estimate) next to what
is charged, and a real `rcm gc` measures the inventory and the free space again after it deleted —
its receipt is what the disk said, not the plan, also when a delete got only half way (the entry
in `failed[]` says what went) or the size of what went was never measured (`freed ≥ …`). The full
table is in
[Configuration](configuration.md#retention-what-is-kept-and-for-how-long).

**Upgrading to a release that adds these:** the first sweep after the restart applies the new
defaults, so look first — from the **new** build, before the running checkout moves
([Upgrade](#upgrade) has the full order):

```sh
<new build>/bin/rcm gc --dry-run --config ~/.config/rcm/server.toml   # what the new rules would remove
```

It plans on a temporary copy of the database and deletes nothing; the live database is opened
read-only and is not migrated. To keep the old behaviour instead, set `workspace_retention_days = 30` (or your
`retention_days_failure`) before restarting. `rcm gc` with an admin token runs the same plan for
real on a running server; `rcm gc --dry-run` there shows it first.

**Job artifacts keep their own clock.** A bundle a session can fetch back
([Configuration](configuration.md#getting-files-back-out-of-a-job)) lives for
`artifact_retention_hours` (24) from the moment it is ready, and the retention days above do not
shorten that — with `retention_days_success = 0` the logs go on the next sweep and the bundle still
has its full day. It goes earlier only when the submitting session says it has written every file
and nobody else joined that job. Deleting is reported only after the files are actually gone: a
failed unlink leaves the bundle counted and tries again on the next sweep, and a download already
in flight finishes even if the bundle expires mid-transfer.

**The shelf keeps its own clock too.** A kept item stays until nobody has used it for
`shelf_stale_days` (182, then *cleanup pending*) and `shelf_delete_days` (365, then deleted) —
the retention days above never touch it, and it outlives the job row. `rcm gc` does not touch the
shelf; `rcm gc --dry-run` adds one line saying what the next sweep would mark and remove. The first
start of v0.7.0 migrates the database to v24 and leaves `backup/rcm.sqlite3.v23.bak`; add
`keep = true` to presets only after that, because an older build refuses the key. Put
`shelf_dir` on another disk if you do not want kept files to count against the free-space floor
that clears workspaces ([configuration](configuration.md#keeping-a-jobs-files-the-shelf)).

`/api/status` carries `server.artifact_storage` — `stored_bytes`, `reserved_bytes` and
`limit_bytes` (`artifact_storage_max_bytes`, 10 GiB). When the server is full it refuses **new**
bundles rather than evicting bundles somebody is still waiting for; the affected jobs say
`storage_full` and still report their own success or failure.

## Why the numbers can be wrong

- ETA source `default`/`preset` means no measurements yet; `measured n=7` is the median of 7 real runs
  (the web badge says `high · n=7` and spells it out on hover).
- A job sharing the machine with another job takes longer than a median measured from runs that
  had it alone, so the confidence badge drops one step while that is true. The estimate itself is
  not padded — a guessed slowdown factor would be a number nobody measured.
- Step counts marked "so far" come from scripts that did not declare `::rcm::steps::N`.
- Step timestamps are **receive** times (`timing: "as_received"`), so buffered output shifts them.
- A `lost` job died with the server; it is left as `lost`, never silently re-queued or deleted.
- Medians are recomputed when a job finishes, not on every request. A status document served
  seconds after a job ends already includes it; nothing else moves a 45-day median.
- A worker the server has not heard from in a week is forgotten, and its lanes stop appearing as
  `down`. A worker with a job still running is never forgotten, however long it has been silent,
  and neither is a worker whose job holds a group
  ([`rcm release-hold`](#when-a-group-is-held-rcm-release-hold)): when it comes back it can still
  confirm the job's processes are gone and release the hold.
- When the queue is paused or every worker lane is down, ETAs are `null` on purpose.
- Host samples are polled (default every 5 s). `stale` means the last sample is older than 3 intervals; `hosts_error` means the sampler itself failed. Memory "used" on macOS is `active + wired + compressed` (what Activity Monitor calls Memory Used), which is smaller than `top`'s PhysMem used. Memory is shown in GiB under the `GB` label, like Activity Monitor and `free -h`, so a 24 GB machine reads `24.0 GB`. GPU numbers come from `ioreg` (Apple Silicon) or `nvidia-smi`; on other machines the GPU shows `unavailable` with the reason. Disk is the filesystem holding the **data directory** — where snapshots, mirrors and workspaces land — not the root partition, and a remote worker reports its own. It is counted in decimal GB, like Finder. The card warns at 85% used **or** under 10 GiB free, whichever comes first: a large disk at 90% still has room, a small one at 80% cannot unpack a snapshot.

## Verify on the real build machine

The loopback e2e test proves the flow on one machine. Checking the M1 goal ("another computer submits over Tailscale and sees position, ETA, steps and GPU") is done by hand:

1. On the build machine: `rcm serve --bind <tailscale-ip>` (or `bind = "0.0.0.0"` in `server.toml`). The server warns when it binds off-loopback with open reads — that is expected inside Tailscale.
2. `rcm token add <laptop-name>` on the build machine; copy the token to the laptop as `RCM_TOKEN`.
3. On the laptop: `RCM_SERVER=http://<tailscale-ip>:8787 rcm check` — server, token, presets and timezone must all say `ok`.
4. `rcm run gate --no-wait` from a project checkout on the laptop, then `rcm top` in another terminal: the job must show its position or `running`, an ETA with a confidence badge, and the current step once the script prints markers.
5. `rcm top` host line: CPU, memory and load must be numbers, `sampled Ns ago` must stay small. GPU shows a percentage on Apple Silicon or NVIDIA machines; elsewhere it must say `unavailable` with a note (that still passes).
6. `rcm wait --job N` from a third terminal must update on the event stream (no 2 s polling gaps) and exit with the job's code.
7. From a second session on the same tree, `rcm run gate` must print `joined job #N`, and `rcm jobs --mine` with that session's token must list the job.
8. Kill the server with the job running, restart it: `rcm wait` must exit 3 with `lost`, and a job that was queued must run afterwards.
9. Web UI: open `http://<tailscale-ip>:8787/` on the phone. The queue, the running job's steps and the host card must be readable in one column; paste the laptop token via the key button and confirm **Your jobs** lists the job and **Log** opens. Stop the server: within ~30 s the **Lost connection** banner must appear at the top; start it again and the banner must go away by itself. Then pause only the sampler's view of the world — `kill -STOP <server pid>` for 20 s and `kill -CONT` — and the host card must show a `stale` badge briefly (the queue keeps working). (`kill -9` cannot signal the job's process group, so the script itself keeps running as an orphan until it ends on its own; a normal stop — SIGTERM or Ctrl-C — terminates it.)

10. M3 items: a `git_ref` preset against your real remote — `rcm run deploy --ref <branch>` must
    print the pinned sha and the job log must show `[rcm] fetching … from <repo>` (ssh keys or a
    credential helper must be set up for the server's OS user). With `read_auth = "basic"` behind
    your TLS proxy, the browser must prompt and accept token name + token. With
    `retention_days_success = 0` a finished job's log must answer `log expired` after the next
    sweep while the job stays in **Recent**.

11. M5b items: on a second computer (or the same one with another data dir) run
    `rcm worker --server http://<build-machine>:8787 --pool mac2 --lanes 1` with a worker token,
    give a preset `pool = "mac2"`, and `rcm run` it — the job must run there, its steps and host
    card must show under **pool mac2** in `rcm top` and the web page, and `rcm logs` must return
    the whole log. `kill -9` the worker while a job runs: within `worker_timeout_seconds` the
    header must show `<token name>/1 down`, after `disconnect_grace_seconds` the job must be
    `lost` with `worker … unreachable`, and a restarted worker must pick up the next job.
