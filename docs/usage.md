# Usage guide

Your first job on rcm, from an empty machine to a green exit code. Every screenshot is numbered;
the numbers in the text point at the boxes in the picture above them.

The same guide in Korean: [사용법 가이드](usage.ko.md).

**Contents** — [Getting started](#getting-started-pick-a-role-and-set-it-up) ·
[1. What you need](#1-what-you-need) · [2. The build machine](#2-the-build-machine) ·
[3. Your machine](#3-your-machine) · [4. Your first job](#4-your-first-job) ·
[5. Not waiting](#5-not-waiting) · [6. When it fails](#6-when-it-fails) ·
[7. Two sessions, one tree](#7-two-sessions-one-tree) ·
[8. Getting the files back](#8-getting-the-files-back) ·
[9. The whole queue](#9-the-whole-queue-in-one-screen) · [10. The web page](#10-the-web-page) ·
[11. A second machine](#11-a-second-machine) · [12. What to do next](#12-what-to-do-next)

## Getting started: pick a role and set it up

The shortest way to a working install: `rcm setup` writes the files, you run the lines it prints,
and one machine runs your first job as a service. Sections 1 to 12 below take the same path by
hand, without a service, with a screenshot for each step.

Every machine that uses rcm has a role. `rcm setup` writes the files for one:

| role | the machine | what `rcm setup` writes |
|---|---|---|
| `client` | sends jobs and reads the results — your laptop | `client.toml` |
| `worker` | a sub — runs the jobs the main hands it | `worker.toml` and a worker service file |
| `coordinator` | keeps the queue and hands jobs to workers; runs none itself (`lanes = 0`) | `server.toml` and a server service file |
| `coordinator-worker` | the main — hands out the work and also runs jobs on this machine | `server.toml` (`lanes = 1`) and a server service file |

The first machine you set up on a network needs no choice: a plain `rcm setup` searches for a main,
and when nobody answers it makes this machine the main. Start with `coordinator-worker` on the
machine that builds (or let `rcm setup` do it), and make the same machine a `client`
so you can send it a job. Add a `worker` for each further computer that should build, and a
`client` for each one that only sends work. A machine may have several roles; rcm reads them back
from the config files that exist, and writes no role anywhere.

### On one machine

1. **Write the config.** In a terminal on a machine with no rcm config yet, `rcm` with no
   arguments asks `No rcm config on this machine yet. Set it up now? (y/n) [y]` and runs
   `rcm setup` (which searches the network first, see below). Or give every answer at once:

   ```sh
   rcm setup --role coordinator-worker --bind 127.0.0.1 --yes
   ```

   `--bind` is the address the server listens on. `127.0.0.1` keeps it on this machine; for other
   computers give this machine's Tailscale or LAN address, or `0.0.0.0`, and read the warning
   setup prints about who can then read the queue. setup writes `~/.config/rcm/server.toml` and a
   service file under `~/.config/rcm/service/`, then prints the lines to run next. It registers
   nothing, starts nothing, makes no token and opens no database. A file that is already there is
   kept (exit 1) unless you pass `--force`. On a machine where rcm already runs as a service,
   follow [a test install next to one that runs](#a-test-install-next-to-one-that-runs)
   instead.
2. **Install and start the service.** Run the lines setup printed under `next —`, exactly as
   printed: on macOS a `mkdir -p`, a `cp -n` into `~/Library/LaunchAgents/` and a
   `cmp -s … && launchctl bootstrap gui/501 …` (with your own user id in place of `501`); on
   Linux `sudo loginctl enable-linger $USER` (so the service outlives your login) and
   `systemctl --user … enable --now`. Then
   `curl http://127.0.0.1:8787/api/health` answers. The log is
   `~/Library/Logs/rcm/server.log` on macOS and `~/.local/state/rcm/server.log` on Linux.
3. **Make a token.** Run the first line setup printed under `tokens —`,
   `<rcm> token --config ~/.config/rcm/server.toml add CLIENT_NAME`, with a name of your choice
   in place of `CLIENT_NAME`. It prints the token once. Use that line's `rcm`, the one the service
   runs: another build of rcm would open the database and migrate it.
4. **Make this machine a client too.**

   ```sh
   rcm setup --role client --server http://127.0.0.1:8787 --yes
   export RCM_TOKEN=<the token>     # or token = "…" in ~/.config/rcm/client.toml (mode 600)
   ```

5. **Check it.** `rcm doctor --role coordinator-worker` says what this machine can build and test
   the way the service will run it, and what to install first: exit 0 ready, 1 something is
   missing (with the install line), 3 it could not decide (no token, the server is down). Name the
   role: this machine now has two, and `rcm doctor` without `--role` stops with exit 2. Then
   `rcm check`: every row says `ok` (a `warn` row still exits 0).
6. **Send the first job.** `rcm run ok` uploads the directory you are in, so run it from a small
   folder rather than your home folder. It runs the harmless `ok` preset the template ships and
   exits 0. While it waits, `rcm run` prints a status line on stderr that starts `#1 succeeded`
   once the job is done, then one JSON line on stdout. To leave it running and come back later:

   ```sh
   rcm run ok --no-wait             # prints the job number and returns
   rcm wait --job N --notify        # follows job N; a desktop notification when it ends
   ```

   `rcm wait` ends with one line that says where the job ran and how it went,
   `#1 succeeded on macmini · 1s` (your machine's name), plus the artifact state for a preset that
   declares artifacts, and a warning line when collecting them failed; `rcm run` does not print
   that line. The JSON carries the same machine as `ran_on`. The exit code is the job's: 0
   succeeded, 1 failed, 2 cancelled or timed out, 3 unknown, which is never a failure
   ([Exit codes](commands.md#exit-codes)). `--notify` prints nothing when it works: only the OS
   notification appears, and when it cannot send one it prints one warning line. The `ok` job ends
   within a second, so to see the notification, wait for a job that starts later:
   `rcm run ok --in 30s --no-wait`, then `rcm wait --job N --notify`.
7. **Make it yours.** Replace the example presets in `server.toml` with the commands your team runs
   ([Configuration](configuration.md)); `rcm reload` applies preset changes without a restart.
   The file ends with a commented toolchain catalog: probes and
   [install hints](configuration.md#install-hints-tools) for Flutter, Xcode, Android, Node
   and Python. Mark a release or deploy preset that must never run on another computer
   [`local_only = true`](configuration.md#keeping-a-preset-on-the-server-local_only).

Everything `rcm setup` writes, refuses and prints is in
[Set a machine up](operating.md#set-a-machine-up-rcm-setup); every row of the report and its
exit codes are in [rcm doctor](operating.md#check-a-machine-before-you-use-it-rcm-doctor).

### More machines

- **A worker.** Pair it. On the coordinator, with an admin token in `RCM_TOKEN`
  (`rcm token add ops --admin` makes one), `rcm pair --worker --pool default` prints a one-time
  code and the URL to use, then waits. On the new computer,
  `rcm setup --role worker --pair --server <URL rcm pair printed>` asks for the code and writes
  `worker.toml` with the token in it and a service file. Then run the start lines it printed and
  `rcm doctor --role worker`, which exits 1 when no preset would come to this machine.

  Without pairing, make a worker token on the coordinator with the second line setup printed,
  `<rcm> token --config ~/.config/rcm/server.toml add mbp --worker`, and on the new computer:

  ```sh
  rcm setup --role worker --server http://macmini.local:8787 --pool default --lanes 1 --yes
  ```

  Put the worker token into the `worker.toml` it wrote as `token = "…"` before you start the
  service: a service does not see the `RCM_WORKER_TOKEN` of your shell. `--pool default` takes
  the coordinator's default-pool presets; another pool takes only presets for that pool and
  `placement = "any-capable"` ones. A `local_only` preset never goes to a worker.
  `rcm machines` lists every machine. [11. A second machine](#11-a-second-machine) has
  the rest.
- **Another client.** `rcm pair --client` on the coordinator, then
  `rcm setup --role client --pair --server <URL it printed>` there. Without pairing,
  `rcm setup --role client --server http://macmini.local:8787 --yes` there, with its own client
  token.
- **A coordinator that runs nothing.** `rcm setup --role coordinator --bind <address> --yes`
  writes [`lanes = 0`](configuration.md#a-server-that-only-hands-out-jobs-lanes--0): jobs
  wait with no ETA until a worker joins, and a `local_only` preset is refused at submit.

### A test install next to one that runs

On a machine that already runs rcm as a service, `rcm setup` refuses to write that service's
config file, service file or label, and anything inside its `data_dir`, venv or checkout. It stops
with exit 1 (`this is <label>'s config — refusing`), and no flag overrides that. A test or
throwaway install gets its own port, label, config and data folder, does not advertise itself on
the network, and runs in a terminal instead of as a service. Do not run the lines setup prints under
`next —` (the service install): the test server runs in a terminal with `rcm serve`, and a service
loaded into launchd or enabled in systemd starts again at every login.

Clear `RCM_*` from your shell first, so nothing points at the running install: `unset` the names
rcm reads, then `env | grep '^RCM_'` must print nothing (unset any name it still shows, such as an
`RCM_SERVER_PORT` override). Do the same in the terminal that runs `rcm serve`. The token goes into
a file of mode 600 and from there into the shell, so it never stands on a command line or in the
shell history:

```sh
unset RCM_CONFIG RCM_SERVER RCM_TOKEN RCM_LABEL RCM_WORKER_TOKEN RCM_CLIENT_VERSION RCM_SERVER_DATA_DIR RCM_WORKER_DATA_DIR RCM_WORKER_IMPLEMENTATION RCM_WORKER_RUST_BINARY RCM_INSTALL_STANDALONE RCM_INSTALL_PY_VERSION RCM_INSTALL_PY_TARGET
env | grep '^RCM_'                             # prints nothing
rcm setup --role coordinator-worker --bind 127.0.0.1 --port 8790 --no-advertise --label com.example.rcm-test --config ~/rcm-test/server.toml --data-dir ~/rcm-test/data --yes
rcm serve --config ~/rcm-test/server.toml      # in a terminal of its own; Ctrl-C stops it
(umask 077 && rcm token --config ~/rcm-test/server.toml add test > ~/rcm-test/token) && chmod 600 ~/rcm-test/token
export RCM_TOKEN="$(cat ~/rcm-test/token)"
RCM_SERVER=http://127.0.0.1:8790 rcm check --config ~/rcm-test/server.toml
mkdir -p ~/rcm-test/job && cd ~/rcm-test/job   # an empty folder: rcm run uploads the one you are in
RCM_SERVER=http://127.0.0.1:8790 rcm run ok
unset RCM_TOKEN                                # the test token does not stay exported
```

The `umask 077` runs in a subshell, so the token file is created readable by you alone from the
first byte instead of by whatever the shell's umask allows until `chmod` runs. `rcm run` uploads the
current folder, so the block makes a small empty one and runs the job from there (or give
`--dir <folder>`); run from your home folder, it would upload all of it. `export RCM_TOKEN` and
`unset RCM_TOKEN` last only in the shell that runs them, so type the block's lines one after
another in the same terminal; only `rcm serve` gets a terminal of its own.

`rcm check --config ~/rcm-test/server.toml` checks the test server even without `RCM_SERVER`: with
no address given it uses the `bind` and `port` of that file and does not look on the network, where
it could find the running install. If `RCM_SERVER` points at another port, a `warn  server config`
row names both ports.

In a test install, `rcm version`, `rcm doctor` and `rcm setup` can still show the running
install's default config, service or cache: they look in the default places too. `rcm doctor
--config ~/rcm-test/server.toml` measures the service file setup put in `~/rcm-test/service/`, or
its installed copy once you installed it; only when that folder has none (or several) does it fall
back to the running install's service, and then it says that service starts rcm with another
install's config. `rcm setup` names the running install's
`worker.toml` as separate from this config. What ties a test client to the test
server is `RCM_SERVER` and `RCM_TOKEN` (or `--server`), as in the block above.

Never give a test build the running install's `--config` or `--data-dir`: any rcm that opens a
database migrates it to its own version.

### Undo and uninstall

setup prints a `to remove: …` line with its own paths, just before its last line. Keep it. Run as
it is, it unloads the service and deletes the installed service file (only when it is the one
setup wrote), then deletes the config and service files setup wrote. The `data_dir` with the
database, job logs and workspaces stays until you delete it. `rcm token revoke NAME` ends one token.
`pipx uninstall remote-ci-monitor` removes rcm itself.

## One-line install (macOS and Linux)

`examples/install/rcm-install.sh` installs rcm for one user and sets it up in one go. It is pinned to
one release: it downloads that release's wheel, checks it against the digest GitHub reports for the
asset, and only then hands it to the Python code inside. It never runs as root and never asks for a
password itself. A step that needs administrator rights comes later and is asked once (see
[Administrator steps](#administrator-steps-and-the-coordinators-tools)). Run it as the user who
will use rcm:

```sh
curl --proto '=https' --tlsv1.2 -fsSL <the release's rcm-install.sh> | sh
```

What it does, in order: finds Python 3.11.4 or newer (the macOS Command Line Tools stub is never
run; when there is none it downloads a standalone Python for this computer from
python-build-standalone, checks it against the SHA-256 the release stamped into the script, and
keeps its own copy under `~/.local/share/rcm-install/python/` — no password is involved),
downloads and checks the wheel, builds a virtual environment under
`~/.local/share/rcm-install/`, runs `rcm setup` with no role (so a coordinator on the network is
found, and when nobody answers this computer becomes the main), registers the service,
waits until the worker has registered, prints a sign-in link and puts `~/.local/bin` on your PATH in
your shell's startup file (one line marked `# added by rcm-install`).

- It does not take over a service it did not install: a coordinator service, a service that runs
  from a source checkout, or several services stop it (exit 1 or 2) before anything is written. One
  worker service installed with `pipx` under the standard label is taken over; its file is kept in
  `~/.local/share/rcm-install/adopted-services/` and its config is reused as it is.
- Running the line again is safe: it continues what stopped, and on a worker that is already
  installed it leaves the service alone (the worker follows the coordinator's version by itself).
  Only one install runs at a time; the lock is `~/.local/share/rcm-install.lock`.
- The flags are `--role`, `--server`, `--pair`, `--pool`, `--lanes`, `--bind` and `--remove`;
  the script itself also takes `--wheel FILE` for tests and offline installs (it skips the digest
  check and says so). There is no flag for a code, a password or a token.
- `--remove` stops and deletes the service, the `~/.local/bin/rcm` link, the PATH line and the
  install folder. Configs and data stay. A coordinator with running jobs refuses; pause it first.
  A file the installer replaced as administrator is not put back by `--remove`; it names the
  kept copy (`the earlier file … is kept at …`) and leaves it for you.

### Administrator steps and the coordinator's tools

After pairing, the installer shows **one screen** and asks **one question**. The screen lists what
rcm itself will do as administrator (for example `loginctl enable-linger` on Linux so the worker
starts at boot, or letting the service's own Python through the macOS firewall when the firewall is
on), then the install commands the coordinator sent for the tools this computer lacks or has in
another version (`this machine needs, for the coordinator's presets:`), and the tools that do not
apply here. The question is `Run the coordinator's commands above? [y/N]`; it is `[Y/n]` only when
no command needs administrator rights.

- You type your password once, to `sudo` itself, in that terminal. rcm never reads, passes or
  stores it. Every administrator step after it runs as `sudo -n -- <absolute program> …` on the
  same sudo ticket, never through a shell. rcm drops the ticket (`sudo -k`) before it runs any
  command as you and when the install ends, however it ends. A computer whose sudo asks for the
  password every time says so and asks at each step.
- If you decline, or there is no terminal, nothing needing administrator rights runs. The worker is
  still registered, and the summary says `not done (administrator rights declined): … — run this
  line again to do them`. Commands for tools only run after you say yes; the text hint the
  coordinator shows for a tool with no method is never run.
- The coordinator only sends commands; the installer checks each one again here (no `sudo`, shell,
  `env` or interpreter, no stray characters) and shows a refused one as refused.
- A step stops at its first failure and undoes what it had done in that step, newest first
  (`undone: …`). A step that failed does not change the exit code. Ctrl-C (or `SIGTERM` / `SIGHUP`)
  during an administrator step lets the running action finish, undoes the step, drops the ticket
  and exits with 128 plus the signal number.
- When a step replaces a file that was already there, the earlier file is copied first to
  `.<name>.rcm-install-before` next to it and kept (the line says where). A copy left by a run that
  died stops the write instead of guessing; move it away and run the line again.
- Tools that need no administrator rights run as you, in a new session without a terminal, after
  the ticket is dropped. Folders such as `~/fvm/default/bin` go to the front of the worker
  service's `PATH`, the worker is restarted once, and the installer measures again and prints
  `same as coordinator`, `differs from coordinator: here X, coordinator Y` or `still missing` for
  each tool. Versions the coordinator could not compare are listed with the reason; `nothing to
  install for the coordinator's presets` appears only when nothing is missing and nothing is
  unknown.

The sign-in link looks like `http://<coordinator>:<port>/#/token/lt-…`. It carries a one-time ticket
that works for 10 minutes from this computer only, never a token. Run `rcm web` on the computer
whose browser you want signed in to print a new one. On a worker or client the browser gets a client
token named `<this computer>-web`; it stops working when this computer's own token is revoked.

## 1. What you need

- A **build machine** that stays on: a Mac or a Linux box, with Python 3.11.4 or newer.
- Any number of **session machines** — the laptops and desktops that will send work. Same Python
  requirement, and a route to the build machine (the same Wi-Fi is enough).
- Five minutes.

Install the same package on both. It has no runtime dependencies:

```sh
pipx install git+https://github.com/monocsp/remote_ci_monitor
```

## 2. The build machine

**If this machine already runs rcm as a service, do not run these commands.** They use the default
`~/.config/rcm/server.toml` and data folder, and an rcm other than the service's migrates the
database it opens. Follow
[a test install next to one that runs](#a-test-install-next-to-one-that-runs) instead.

Three commands: write a config, make a token, start the server.

![rcm init server writes the config, rcm token add prints a token once, rcm token list shows names only](images/ui/cli-setup.png)

1. **`rcm init server`** writes `~/.config/rcm/server.toml` and prints where it went. Open it and
   replace the example preset with the command your team actually runs, then set
   `bind = "0.0.0.0"` if sessions come from other computers.
2. **`rcm token add laptop`** prints a token **once**. Copy it now: the server keeps only a hash of
   it and cannot show it again. One token per machine, so you can revoke one without disturbing
   the rest.
3. **`rcm token list`** shows names, kinds and dates, never secrets. `rcm token add ops --admin`
   makes an admin token; `rcm token revoke laptop` kills one.

Then start it:

```sh
rcm serve      # http://127.0.0.1:8787 · Ctrl-C stops it cleanly
```

Leave that terminal alone for now. To keep it running after you log out, use the service files in
[Operating the build machine](operating.md#run-as-a-service).

**Or let `rcm setup` write it, with a service.**
`rcm setup --role coordinator-worker --bind 127.0.0.1 --yes` writes the same `server.toml` from the
same template, plus a launchd or systemd file under `~/.config/rcm/service/`, and prints the lines
that install and start that service and make the tokens; it runs none of them itself. Once the
service runs and this machine has a client token, `rcm doctor --role coordinator-worker` says
what the machine can build and test, and what to install first.
[Getting started](#getting-started-pick-a-role-and-set-it-up) walks through it.

### Opening it to other computers

A new server listens on `127.0.0.1`, so only this machine can use it. To let others in, set `bind`
in `server.toml` to this machine's Tailscale or LAN address, or to `0.0.0.0` for every address it
has, and start the server again. On macOS, allow Python through the firewall prompt. Then, from the
other computer:

```sh
curl http://<build-machine>:8787/api/health
```

- **Finding it.** A server bound off loopback also advertises itself on the network (`_rcm._tcp`,
  mDNS/DNS-SD). `advertise = false` turns that off and `advertise_name` renames it. The answer
  carries only the server's name, port, version, lane count and LAN addresses: no token, preset or
  path.
- **Links.** Set `public_url` when you bind to `0.0.0.0`, so the job URLs that `rcm run` prints
  open from other computers.
- **Port.** `rcm serve --port 8790`, or `port = …` in the config.
- **Admin token.** `rcm token add ops --admin` makes a token that can pause and resume the queue,
  cancel any job, read any log and open a pairing window.
- **What works without a token.** Reading the queue and the shelf, while `read_auth` is `"none"`.
  A few writes take no token either, for example `POST /pair/hello`, where the server proves who it
  is and changes nothing, and `POST /pair/exchange`, which turns a one-time code into a token only
  inside a window an admin opened with `rcm pair`. More of them are in the
  [security notes](operating.md#security-notes).

## 3. Your machine

The session needs to know two things: **where** the server is, and **who you are**. Only the first
one can be automatic, and the difference is worth knowing before you start.

On the same network you do not have to answer the first one. Ask what is out there:

![rcm discover lists the servers on this network with their address, version and lane count](images/ui/cli-discover.png)

1. The header names the columns: server name, address, version, lanes.
2. One line per server. If exactly one shows up, a client without a token, or a paired one, can
   leave `server` out of its config and rcm will use it. A client that holds a token without
   pairing needs the address (below). Nothing found? The server is on another network, or its
   `advertise` is off — put its address in the file by hand.
3. Several servers on the computer you ask from all show up: rcm also asks over the loopback
   interface, and each server answers there. A server on another computer has to hear the
   question on the network. If one is missing on macOS, check that the process running its
   `rcm serve` has Local Network permission (System Settings > Privacy & Security > Local
   Network).

Leaving `server` out needs rcm **0.2.2 or newer on both machines**, and pairing for a client that
holds a token. An older client has no
discovery at all: it stops with `no server configured` and, unlike `rcm worker`, it never compares
its version with the server's, so nothing points at the real cause. When in doubt, write the
address (`http://<build-machine>.local:8787`) — it costs nothing and always works.

**Several servers on the network.** When discovery finds more than one rcm server, a client does
not pick one. It stops with `several rcm servers on this network: … — pick one with --server or
client.toml`, which lists each server's name and address. Write one down: `--server
http://192.0.2.10:8787` for one command, or `server = "http://192.0.2.10:8787"` in `client.toml`.
A worker with `server = "auto"` must be paired, and then uses the one server that proves it is the
coordinator it paired with; `server_name` does not choose. `rcm setup --role client` does not
search the network at all: it needs `--server`. A client without a token, or a paired one, can use
discovery later by removing the `server` line from `client.toml` or setting `server = "auto"`
there. The name a server answers with is its short host name, or `advertise_name` in its
`server.toml`; `rcm setup` has no flag for it.

**The token is not discovered.** There are two ways to get one. **Pairing**: `rcm pair --client`
on the build machine (with an admin token) prints a one-time code and the URL to use; here,
`rcm setup --role client --pair --server <URL it printed>` asks for the code and writes
`client.toml` (mode 600) with the server, a client token and a pairing secret. From then on this
machine checks that the server is the coordinator it paired with before it sends the token, and it
may leave `server` as `"auto"`. **By hand**: `rcm token add` on the build machine writes straight to
the server's database and prints the token once, and somebody carries it over. A client that holds
a token without pairing needs the server's URL in `client.toml`: with an empty or `"auto"`
`server` it stops with exit 2 before it sends anything, so a machine on the network cannot collect
the token by answering first. So on a fresh machine this is the normal, correct state:

```
ok    server    v0.2.3 (found on this network)
FAIL  token     no token
ok    presets   gate, gate-smoke, ...
ok    pools     default (1 lane)
```

Three green rows and one red one. The server is open enough to show you its queue without a token
(`read_auth = "none"`), which makes it look finished. It is not: every write needs the token, and
pairing, or copying it over, is the one step left.

By hand, write `~/.config/rcm/client.toml`. It holds a token, so it must not be readable by
others:

```sh
mkdir -p ~/.config/rcm && cat > ~/.config/rcm/client.toml <<'EOF'
server = "http://macmini.local:8787"   # a token without pairing needs the URL
token = "<the token from step 2>"
label = "alice@laptop"                 # who the queue will show as the requester
EOF
chmod 600 ~/.config/rcm/client.toml
```

`rcm setup --role client --server http://macmini.local:8787 --yes` writes the same file without
the token; add the token line yourself, or export `RCM_TOKEN`. The pairing way writes the token
for you; leave `RCM_TOKEN` unset there, since it would replace that token.

Now prove the whole path before you trust it with real work:

![rcm check prints one row per thing it verified: server, client, token, presets, pools, timezone, storage](images/ui/cli-check.png)

1. **server** — the address it used and the version it answered with. A version far from yours is
   worth fixing; `rcm worker` refuses a mismatch outright. Your `rcm` follows the server by
   itself: when the server runs another version, the next command downloads the server's own
   wheel (`/client/remote_ci_monitor-<version>-py3-none-any.whl`), prints
   `rcm: following server v…` once and runs that code. The `client` row below says so
   (`following (installed v…)`), or says why it did not follow and prints the one command that
   installs the server's wheel by hand. `RCM_CLIENT_VERSION=installed` (or `--no-follow` for one
   command) keeps the installed rcm, and `--help` always shows the installed rcm's help. See
   [keeping clients on the server's version](operating.md#keeping-clients-on-the-servers-version).
2. **token** — the name your token belongs to, and whether it is an admin token. `FAIL` here means
   the token is wrong or revoked, and nothing else will work.
3. **presets and pools** — what this server offers, and whether anything can actually run. A pool
   with no live worker is the reason jobs would sit still forever.

Every row must say `ok`. A `warn` row is a heads-up, not a failure: `rcm check` still exits 0.

### Windows

rcm runs on Windows 11 itself: it can send jobs, it can run them as a worker, and it can be the
coordinator, the machine that keeps the queue. The coordinator's commands work there: `rcm init
server`, `rcm serve`, `rcm token`, `rcm gc --dry-run --config`, `rcm check --config` and `rcm doctor`
with a coordinator role. You can start the coordinator in a terminal, or let `rcm setup` set it up:

```
rcm setup --role coordinator --bind 192.0.2.10 --yes
rcm setup --revert-network
```

**Setting up a coordinator.** `rcm setup --role coordinator` (or `coordinator-worker`, which also runs
jobs on this computer: one `server.toml` with lanes, and one task) writes the `server.toml`, writes
the Task Scheduler file, and then asks Windows for **one administrator prompt**. That one step does
three things, and stops at the first that fails:

- It registers a boot task, `com.remote-ci-monitor.server`, that runs for your account without a
  password and without administrator rights. The task runs the keeper that starts `rcm serve` again
  when it dies, and writes `server.log` in rcm's logs folder. If a task of that name is already
  registered and is not the one setup writes (another program, another account, another config), setup
  does not overwrite it: it stops with exit 1 and prints the two lines that end and delete that task,
  `schtasks /End /TN <name>` and `schtasks /Delete /TN <name>`, for you to type in an administrator's
  PowerShell if you do not need it.
- It opens the Windows firewall for the coordinator: an inbound rule for its TCP port and one for
  mDNS discovery, on Private and Domain networks only. The rules are bound to the port, not to a
  program, so an upgrade that moves Python does not break them. Setup removes only a rule it made or
  adopted, and only by the name it recorded. If a rule of that name and that exact shape is already
  there, setup adopts it and records it as adopted; a rule of that name that differs is never touched
  (setup stops). A record that only says "about to make this rule" never deletes anything: setup reads
  the rule first, and records it as made only if it is the one rcm makes. If the setup is run again
  with another port, setup restarts the running task so that it listens on the new port, and removes the
  old port's rule only after it saw the task running again (the new server task, also when it was not
  registered before). If it cannot confirm the restart, it says `restart required` and keeps both
  rules, and the next run with the same config restarts the task again (the administrator step
  writes that note into the record before its first change, so a failure in an earlier step does
  not lose it). Setup reads the `[server]`
  table of an existing config to decide whether the port or the address changed; a config it cannot
  read counts as changed.
- If the network that carries the server is **Public**, setup asks whether to change it to Private
  (the answer is no by default; with `--yes` it does not ask and changes nothing, and says so). The
  network that carries the server is the one on the adapter that holds the `--bind` address, or, when
  you bind to every address, on the adapter the default route uses. If that adapter is virtual or a tunnel
  (Tailscale, for example) it does not count: setup then takes the one counted adapter that sits on a
  Public network, if there is exactly one, and otherwise cannot tell. A Public network blocks the other
  computers whatever the rules say. It changes that one network and nothing else: any other Public network is
  named in one line and left alone, and if setup cannot tell which network carries the server it asks
  nothing and changes nothing.
- If you left the coordinator role earlier and a revert is waiting, and undoing it would make the
  network that carries the server Public again, setup asks once whether to keep that network Private.
  Yes: the revert skips that network and keeps its record. No: the revert runs, and setup warns that
  the server cannot be reached from other computers. With `--yes` the network stays Private and setup
  says so. If setup cannot tell which network carries the server, it asks the same question for every
  recorded network the revert would make Public again (Enter keeps them Private; `--yes` keeps them
  Private and says so), because a revert must never cut the server off without asking.

If you press "No" at the prompt, nothing is changed and setup exits 1. If the administrator step ends
without leaving a result for this run, setup prints `result unknown`, keeps the files it wrote (the task
and the rules may already exist) and exits 1: run `rcm doctor`, or run setup again. The same happens
for one step that cannot tell what it did (for example a time-out, or a change it could not read back):
setup prints `result unknown: <the step>` with the reason, keeps every file and every record, and
exits 1. Only when every step was seen not to change anything does setup put its files back, and
then it says `nothing was changed`; if a file cannot be put back, setup names it instead. Setup says
the server runs now only when it read the task's state back as running; otherwise it says that the
task was asked to start, or that it starts at the next boot. If another administrator step is running
(a second setup, or a revert), this one waits a short time, then stops with a line naming the lock and
changes nothing. A setup that starts while another one waits at the prompt does not wait for it: it
stops with `another setup is running` before it writes anything, because the first one holds the config
lock from its first write until it knows whether to put its files back. `--config` and `--service-file` must be two different files; setup refuses before it
writes anything if they are the same file, on every platform. A task of the same name counts as the one
setup writes only when its program, arguments (letter for letter), working folder, account, rights,
actions, triggers (and their properties) and settings (priority and restart on failure too) all match
(a task whose triggers are switched off is not the same). If the administrator step cannot write its
result, or finds a malformed entry in `installed.json`, setup exits 1 and leaves the record as it is.
If a step fails after another one changed something, setup keeps its files and says what it left. When
setup puts its files back after the prompt it leaves a file that was changed, deleted or cannot be read
since it wrote it, and says which of the three it is. The administrator step's own lines say `the
administrator step changed nothing`; `nothing was changed` is setup's word, after it saw that no step
changed anything. A task state the administrator step did not report is shown as `unreported`. Before it does anything, the
administrator step checks every Python file of rcm against what you saw at the prompt. The check is
part of the command line the prompt shows. rcm runs only the bytes it checked: it loads its Python
files from the copy it checked and holds in memory, and the administrator step checks the package once
more before it starts, so a file placed next to rcm cannot take their place. A compiled file inside the package makes it refuse with
`rcm cannot run its administrator step with compiled files inside the package` and exit 2. If anything changed it prints `the rcm files changed between the prompt and the run; nothing
was done` and exits 2, and setup then says nothing was done instead of `result unknown`. The check does
not cover the Python installation itself (the interpreter and its standard library). What setup did is written to
`%ProgramData%\rcm\installed.json`, a folder only administrators can write, and **that file is the only
thing the administrator step trusts**. `rcm setup --revert-network` undoes the firewall rules and the
network change from that record, with one more prompt. It works only from the account that runs the
worker; from another administrator it says so and changes nothing. It takes no other option. A
recorded network that is not connected now, or whose adapter is on another network now, is not
reverted: its record stays, the line says `not reverted`, and the command exits 1; connect to that
network and run it again. A record that only says "about to set this network to Private" is not
reverted either when the network reads Private: the user may have set it, so the revert leaves the
network as it is, keeps the record and exits 1; set the network back to Public in the Windows network
settings yourself if rcm set it, then run the revert again to drop the record. An ordinary setup
does the same: it keeps such a record when the network reads Private, says so, and does not record
the network as changed. If setup cannot read `installed.json` while a revert is waiting, it does
not set any network back in that run, keeps the revert mark and says to run `rcm setup
--revert-network` later; if the mark cannot be deleted after a revert, setup says so and exits 1.
The removal lines setup prints end with `rcm setup --revert-network`, not with firewall commands. To
remove a stuck network entry by hand, an administrator opens
`%ProgramData%\rcm\installed.json` and deletes that entry from the list under the key `network.profiles`
(`network`, then `profiles`). `rcm init worker --service-file`
writes a Task Scheduler file too and prints the `schtasks /Create … /XML` line that registers it.

**On Windows itself, or inside WSL?** Decide by what the jobs need:

| | on Windows itself | [inside WSL](#windows-wsl) |
|---|---|---|
| sending jobs | yes | yes |
| jobs it can run | Windows programs: `.exe`, `.cmd`, PowerShell, Python | Linux programs, and scripts for `sh` or `bash` |
| installing a worker | [one run](#make-it-a-worker-in-one-run), or [by hand](#by-hand) | a script does it |

You can have both on one computer. rcm sees two machines then, so a
[`concurrency_scope = "host"`](configuration.md#concurrency-groups-across-machines-concurrency_scope)
group lets each of them run a job at the same time.

Windows itself needs a release after v0.15.1, here and on the coordinator. That one and older ones do
not run a worker on Windows and do not have the installer.

#### Make it a worker in one run

You run one file on the Windows computer. You answer a question, connect the computer on the
coordinator's web page and approve one administrator prompt.

1. **Download and double-click.** Save
   [`rcm-install-windows.cmd`](../examples/windows/rcm-install-windows.cmd) ("Download raw file" on that
   page) and double-click it, signed in as the account the worker should belong to. It fetches
   [`rcm-install-windows.ps1`](../examples/windows/rcm-install-windows.ps1) of its own release and runs it.
   That download has not been run against a real release yet.

   Do not start it as administrator. It stops then with exit 2 and
   `run this in an ordinary window, not as administrator; it asks for the rights it needs`. An account
   whose programs always have administrator rights, such as the built-in Administrator or one with User
   Account Control turned off, gets that exit 2 every time. Use an ordinary account there.
2. **Python, rcm and Git.** The script installs rcm for this account only, and Python 3.12 and Git the
   same way when they are missing. For those two it calls winget, which has not been run for real yet.
   If winget fails, install Python 3.12 (64-bit) from python.org and Git from git-scm.com, then run the
   file again. Without Git the script goes on, but a job that gets its files from git cannot run here.
3. **Which coordinator?** It looks on this network. When one coordinator answers, it shows the name and
   the address and asks `Is this your coordinator? [y/N]`. Anything on the network can answer, so
   compare the address before you type `y`. Any other answer stops it with exit 2 and changes no
   connection; start it again with `-Server` as below. When none or several
   answer, this computer shows up on the Nearby page of every coordinator on the network.

   You can give the address instead, and on a network you do not trust you should. In PowerShell, in
   the folder of the file:

   ```powershell
   .\rcm-install-windows.cmd -Server http://192.0.2.10:8787
   ```

4. **Connect it on the Nearby page.** The window shows a pairing code and waits for at most 60 minutes.
   In a browser, open your coordinator's page and its **Nearby** tab
   (`http://192.0.2.10:8787/#/nearby`). Press **Connect** next to this computer's name and mark. The
   Pool box in the window that opens holds `default`: clear it and type `windows` (or the pool you gave with `-Pool`). Then type the code.
   With another pool nothing is connected: press **Cancel** on the page, and use the new code that the
   script shows.

   The page needs an admin token. A browser that has one already does not ask. Otherwise make one on
   the coordinator, once, with `rcm token add <name> --admin`.
5. **Approve the administrator prompt.** Windows asks once. The rights are used only to register the
   task that starts the worker with Windows. The worker and its jobs run without them, and no password
   is stored. If you refuse, the script ends with exit 1 and prints the line to type in an
   administrator PowerShell window. The administrator prompt and the real task have not been run yet,
   only stand-ins for them.
6. **The end.** Exit 0 means that the script saw the worker registered with the coordinator. From
   then on `rcm machines` lists it. A start with Windows has not been run yet either. To see it for
   yourself, restart, wait five minutes without signing in and run `rcm machines` on another computer.

   No job comes before the coordinator has a preset for the pool `windows`. Step 6 of
   [By hand](#by-hand) has one.

**Run it again at any time**, after any failure too. It keeps what is there and goes on where it
stopped. It never ends a running worker, and while one runs it changes neither rcm nor its folder. When
the task is there but the worker does not run, it starts the task, and Windows may ask for
administrator rights again. A worker paired with another coordinator and a task of the same name that
differs from its own are left as they are, and the script says what to do.

| option | what it does |
|---|---|
| `-Role NAME` | `worker`, `coordinator-worker` or `coordinator`; by default the network decides |
| `-Uninstall` | take back what rcm changed for the firewall, the network and the key; asks before it removes an OpenSSH server |
| `-Server URL` | the coordinator's address, without looking for it |
| `-Pair` | type a code here that `rcm pair --worker --pool windows` printed on the coordinator, instead of using the Nearby page; needs `-Server` |
| `-Pool NAME` | the worker's pool, `windows` by default; with `-Pair` the coordinator decides |
| `-Lanes N` | how many jobs may run at once, 1 to 64, one by default; an existing `worker.toml` is kept |
| `-Wheel FILE` | install this file instead of the release, without comparing a checksum; for tests |

Exit codes: 0 the worker was seen registered, 1 a step failed and running it again goes on from there,
2 wrong options or not possible in this window or on this computer.

**More than a worker.** The file is the Windows installer of rcm, not only of the worker. `-Role`
picks what this computer becomes: `worker`, `coordinator-worker` (a coordinator that also runs jobs)
or `coordinator`. Without it the installer looks on the network: with no coordinator it makes this
computer a coordinator with a worker, with one it asks as in step 3 and makes a worker. It asks
for administrator rights once for everything: the tasks that start rcm with Windows, the firewall rule
and the network category of a coordinator (a worker install also registers the stand-by server task
and opens the server port for Private and Domain networks, so it can be promoted later), and, only if you say yes, the OpenSSH server. On an
administrator account the same prompt also puts the coordinator's key into
`%ProgramData%\ssh\administrators_authorized_keys` (one line, expiring in 30 days); an account
without administrator rights needs no prompt for the key. When Windows or you say no, nothing was
changed, the script ends with exit 1, and running it again starts from the top. None of this has been
run against a real administrator prompt, a real OpenSSH server or a real task yet, only stand-ins.

**Upgrading.** Each version of rcm lives in its own folder, `%LOCALAPPDATA%\Programs\rcm\versions\<version>\venv`.
Run the file of a newer release on a coordinator and it waits until the jobs that run have ended
(the coordinator is paused for that), stops the server task, switches to the new version in the same
administrator step and asks the coordinator for its version. If the new version does not answer or the
database does not open, it puts the old version and the old database copy back after asking you. A
worker needs none of that: it follows the coordinator's version by itself. The old version folders stay
until you delete them.

**Moving the files.** A computer set up before rcm 1.1.0 keeps its files under `%USERPROFILE%`. The
installer moves them to `%LOCALAPPDATA%\rcm` in the same administrator step. It ends the worker first,
and only when the coordinator and the process tree both say that no job is left that cannot be run
again; it waits up to 30 minutes and moves nothing when they do not say so. If it is stopped half way,
run it again: it goes on with the names that are left, the pairing and the token stay, and until then
the other rcm commands print the line `rcm did not finish moving its files to %LOCALAPPDATA%\rcm;
run the Windows installer again to finish` when the task is still off. It does not move when
`%USERPROFILE%` and `%LOCALAPPDATA%` are on different volumes (one line says so), nor while a handover
of the coordinator left a `.before-<id>` folder beside the data folder.

**`rcm setup --apply-ssh-key`.** On an administrator account the key that the coordinator offers can be
changed only from an elevated window. `rcm setup --apply-ssh-key` asks for one administrator prompt, takes
the coordinator's current key, shows its fingerprint, the coordinator and the account, asks, and replaces
only the rcm line. Then it deletes the mark `ssh-admin-wanted` that said a change was waiting. Run it from
the account that runs the worker; from another account it changes nothing and says so, and it says
`run the Windows installer first` when nothing records which account that is.

**`-Uninstall`** takes the firewall rules and the network category that rcm changed back, and the
rcm key line out of the administrators' key file. An OpenSSH server that rcm installed is removed only
when you answer yes; the answer is no by default.

The old names `rcm-native-worker.cmd` and `rcm-native-worker.ps1` stay as files of one line that
pass every option on. They need `rcm-install-windows.cmd` or `.ps1` beside them: the old `.cmd`
alone downloads nothing, it says where to get the new file and does nothing.

**Where rcm keeps its files on Windows.** Under `%LOCALAPPDATA%\rcm`: `config` (`worker.toml` and `client.toml`,
which hold the token), `data`, `worker` (the log and job folders), `state` (what you submitted, so that
`rcm cancel` can find it), `cache` (the copies of the server's rcm) and `logs`. A computer set up before
rcm 1.1.0 has them under `%USERPROFILE%\.config\rcm`, `%USERPROFILE%\.local\share\rcm-worker`, `%USERPROFILE%\.local\state\rcm` and
`%USERPROFILE%\.cache\rcm`. rcm keeps using those, prints one line that says so, and moves nothing: moving is
the installer's job and only the installer does it. When both places hold the same file, rcm uses the new place and
prints one warning that names the old path it does not read. A place you name yourself (`--config`,
`data_dir`, `XDG_CONFIG_HOME`, `XDG_STATE_HOME`, `XDG_CACHE_HOME`, an `RCM_*` variable) always wins. While the installer is moving the
files, the other rcm commands print `rcm is moving its files to %LOCALAPPDATA%\rcm; run the Windows installer again to finish`
and exit 1 without writing anything. `rcm doctor` prints the same line and goes on.

**Take it out again.** In an administrator PowerShell window. The first line ends the worker and its
jobs. These two lines have not been run against a real task yet.

```powershell
schtasks /End /TN 'com.remote-ci-monitor.worker'
schtasks /Delete /TN 'com.remote-ci-monitor.worker'
```

Then delete `%LOCALAPPDATA%\Programs\rcm` (the program) and `%LOCALAPPDATA%\rcm` (the log and job folders, the copies of the
server's rcm, and `config\worker.toml`, which holds the token). A worker set up before 1.1.0 keeps these elsewhere: delete
`%USERPROFILE%\.local\share\rcm-worker` (the log and job folders) and `worker.toml` in `%USERPROFILE%\.config\rcm`, which holds the token.
`%USERPROFILE%\.cache\rcm` holds copies of the server's rcm and can go too, unless you still send jobs from here. Take
`%LOCALAPPDATA%\Programs\rcm\bin` out of the account's `Path`. The token stays valid until you run
`rcm token revoke <name>` on the coordinator. Python and Git stay.

#### By hand

This is the second way for a worker, and the way for a computer that only sends jobs.

1. **Python and git.** In PowerShell. The Python from the Microsoft Store does not work for a worker,
   and setup refuses it.

   ```powershell
   winget install --id Python.Python.3.12
   winget install --id Git.Git
   ```

2. **rcm.** Open a new PowerShell window first, and another one after `ensurepath`:

   ```powershell
   py -m pip install --user pipx
   py -m pipx ensurepath
   pipx install git+https://github.com/monocsp/remote_ci_monitor
   ```

3. **To send jobs.** Run `rcm pair --client` on the coordinator. It prints a one-time code. Then here:

   ```powershell
   rcm setup --role client --pair --server http://192.0.2.10:8787
   rcm check
   ```

4. **To run jobs.** Run `rcm pair --worker --pool windows` on the coordinator, then the lines below.
   A pool of its own keeps the jobs of the other machines' pools away from this computer. A preset with
   `placement = "any-capable"` can still come when its tools are here.

   ```powershell
   rcm setup --role worker --pair --lanes 1 --server http://192.0.2.10:8787
   rcm worker --check
   ```

   To try it first, run `rcm worker` in this window. Ctrl-C stops it.
5. **Start it with Windows.** setup wrote a task file and printed a line like this one. Copy the line
   it printed into an administrator PowerShell window, once:

   ```powershell
   schtasks /Create /TN 'com.remote-ci-monitor.worker' /XML '<the file setup wrote>'
   ```

   The task is written to start the worker at once and each time Windows starts, as your account,
   without a stored password and without administrator rights. The task has not been tried for real yet
   (see "Not verified" below). setup also printed the lines that show, stop, start and
   remove it. Stopping the task kills the running jobs. The log is
   `%LOCALAPPDATA%\rcm\logs\worker.log` (`%USERPROFILE%\.local\share\rcm-worker\worker.log` for a worker set up before 1.1.0).
6. **A first job.** Add a preset to `server.toml` on the coordinator and run `rcm reload` there:

   ```toml
   [[presets]]
   name = "windows-test"
   pool = "windows"
   argv = ["python", "-m", "unittest"]
   requires = ["python"]
   timeout_seconds = 1200
   ```

   Then `rcm run windows-test` in your project folder, from any computer. `rcm doctor --role worker`
   on the worker says which presets would come to it and which tools are missing.

#### Following the server's version

rcm on Windows follows the server's version by itself, as a worker and as a client, like rcm on macOS
and Linux. After an upgrade of the server there is nothing to install here. A worker finishes the jobs
it has, then starts the new version.

- **Two processes.** A worker that follows is the installed rcm, which waits, and the worker it started.
  The installed rcm and the program that the task starts stay on the installed version until you
  install again, with the worker ended.
- **Two changes in a row.** The worker follows the next change of version no earlier than 300 seconds
  after the last one. Until then it goes on with the version it runs.
- **An older server.** v0.15.1 and older cannot be followed on Windows. rcm says
  `not supported on this platform` and runs the installed version. A client can still send jobs. A
  worker is refused, and the task tries again until the server is upgraded.
- **A cache folder that others can change** is not used, and neither is one that is a link. What each
  line means and what to do is in [Following on Windows](operating.md#following-on-windows).

#### Windows main: install, upgrade and firewall

A Windows 11 computer can be the main (the coordinator), the same as a Mac or a Linux machine. The
files are under `%LOCALAPPDATA%\rcm` (`config\server.toml`, `data`, `worker`, `state`, `cache`,
`logs`); a place you name yourself with `--config` or `data_dir` always wins.

- **Install.** `rcm setup --role coordinator` (or `coordinator-worker`) asks for one UAC prompt and
  registers the boot task, opens the firewall and, if you agree, changes the Public network that
  carries the server to Private (all described above). When the search finds nobody on the network,
  a Windows computer becomes the first main only if the search could have been answered: every
  network it counts is Private or Domain and the firewall lets the answers in. Otherwise setup says
  why and asks, with `coordinator-worker` as the default; with no terminal it stops with exit 2.
- **Prepare to become the main.** `rcm setup --prepare main` registers a standby server task that
  never starts on its own, and the firewall rules for the server port and for mDNS, in one UAC
  prompt. `rcm setup` for a coordinator also prepares the standby worker task, so that a Windows main
  can retire without more preparation. A handover to or from the computer then asks for no UAC prompt.
  A worker installed on Windows is prepared the same way in the single prompt of its install, so any
  Windows worker can take the main over later.
- **Retire.** A Windows main that hands the main over keeps its server task, in the retired mode, and
  starts its worker. It prints `rcm setup --revert-network` for the firewall rules and the network
  change; nothing is undone behind your back.
- **Upgrade.** A Windows main upgrades when you run the installer of the new version again, with
  one administrator prompt. The installer pauses the queue, waits for running jobs to finish, stops
  the task, registers it for the new version in its own `versions\<version>env`, waits for
  `/health` to report the new version and resumes the queue. If it stops half-way, run the same line
  again and it goes on. The firewall rules are bound to the port, not to a program, so an upgrade that moves Python
  keeps them.
- **Firewall.** The rules are an inbound TCP rule for the server port and one for mDNS, on Private and
  Domain networks only, never Public. They carry no remote address range: the Mac has to reach the
  port over Tailscale, so anyone on a Private network can reach the port. The token authentication is
  what guards it.
- **Network credentials.** The tasks run for your account without a password (S4U), so a job has no
  network credentials: a preset that needs an SMB share or the Windows credential store fails, the
  same limit as on a Windows worker.

#### How jobs run on Windows

- **`sh` and `bash` must exist.** A preset that starts with `sh` or `bash`, such as `ok` in the
  starter config, needs that program on the worker's `PATH`. rcm does not take the `bash.exe` that
  opens WSL for it. Windows cannot start a `.sh` file by itself either. Give such jobs to a worker
  inside WSL.
- **`.cmd` and `.bat` tools read their arguments twice.** `cmd.exe` reads `& | < > ^ %` in the
  preset's `argv` again, so leave those characters out when the program is a `.cmd` or `.bat` file.
  Job inputs are not affected: they arrive as environment variables.
- **A job ends as a whole.** When its command ends, everything it started ends too, a build daemon
  included. The same happens when the worker stops or dies. A cancelled job gets Ctrl-Break and the
  worker's `grace_seconds` before it is killed.
- **Names Windows cannot hold.** `aux.txt`, `a:b`, a name that ends with a dot, or `Readme.md` next to
  `readme.md`: a job with such a file fails before its command runs, and its log names the file. The
  same goes for a path that is too long while Windows has long paths turned off, and for a symbolic
  link when the account may not create one (Developer Mode allows it).
- **Artifacts have mode 0644.** A script or program you fetch on macOS or Linux needs `chmod +x`.
- **Line ends.** A `git_ref` job gets the files as they are in git. `rcm run` sends them as they are on
  your disk, with CRLF if your git made it so. `*.sh text eol=lf` in `.gitattributes` keeps shell
  scripts working.
- **A new tool needs a restart of the task.** A program you installed later is found only after the
  stop and start lines.
- **A worker started by the task has no screen.** A test that opens a window may fail there. Run
  `rcm worker` in a window of your own for those. It may also be without network drives and the git
  password Windows keeps for you; a private repository needs a `token_file` in its `[[repos]]`.

#### Other differences on Windows

- **The host card** shows `—` for the load, because Windows has no load average, and lists no top
  processes. The first sample after a start has no CPU value. The next one does.
- **Files with a token** can be opened by you, SYSTEM and administrators only. When another account can
  open one, rcm does not read it and prints the `icacls` line that repairs it.
- **Garbled text in Windows PowerShell 5.1.** rcm writes UTF-8 into a pipe, and that PowerShell reads it
  in another encoding. Run `[Console]::OutputEncoding = [Text.Encoding]::UTF8` first. Text printed
  straight to the window is fine.
- **`--notify`** shows nothing on Windows. It prints one warning line.

**Not verified.** A worker and a client were run from a terminal on one Windows 11 computer (x64)
against a test coordinator: pairing, jobs, artifacts, cancelling, and following the server to another
version and back. The installer was run only with stand-ins for winget, the download from GitHub, the
administrator prompt and the task. The task has not been registered for real yet, so starting without
a sign-in is written but not verified over a real restart of Windows, and neither are sign-out, sleep
and a battery. The same holds for the coordinator's boot task, its firewall rules and the network
change: they are checked with stand-ins for the administrator prompt, the scheduler and the
firewall, not yet by a real run. Windows 10, Windows Server and ARM were not tried.

### Windows (WSL)

This is the other way to use a Windows computer, next to [rcm on Windows itself](#windows): rcm runs
inside WSL as an ordinary Linux program, as a client of a build machine on the network. The same
computer can also run jobs, as [a worker inside WSL](#a-windows-computer-as-a-worker-in-one-run).
Choose it when your jobs are scripts for `sh` or `bash`.

1. **Ubuntu in WSL2, on Windows 11.** rcm needs Python 3.11.4 or newer inside WSL. Ubuntu 24.04
   ships Python 3.12 and works. Ubuntu 22.04 ships Python 3.10 and does not.
2. **pipx from apt.** Ubuntu 24.04 follows PEP 668, so `python3 -m pip install --user pipx` is
   refused with `externally-managed-environment`. Install pipx with apt, then open a new shell:

   ```sh
   sudo apt install pipx && pipx ensurepath
   pipx install git+https://github.com/monocsp/remote_ci_monitor
   ```

3. **Give the build machine's address.** Use its IP address rather than its `.local` name: the
   name is answered over mDNS, which WSL does not see by default. The token comes from
   `rcm token add` on the build machine, as in [step 2](#2-the-build-machine):

   ```sh
   rcm setup --role client --server http://192.0.2.10:8787 --yes
   export RCM_TOKEN=<the token>
   rcm check
   ```

4. **Discovery and the network mode.** WSL2's default network is NAT, and it does not pass
   multicast. So `server = "auto"` and `rcm discover` find nothing there, and rcm says so:

   ```
   rcm: no rcm server found on this network (is the server's advertise on? same Wi-Fi?) — give its address with --server http://<address>:8787 — under WSL2 the default NAT network does not pass multicast, so use --server or WSL's mirrored networking
   ```

   Mirrored networking (Windows 11 22H2 or newer: `networkingMode=mirrored` under `[wsl2]` in
   `%UserProfile%\.wslconfig`, then `wsl --shutdown`) gives WSL the Windows network interfaces
   and may let discovery work. This has not been confirmed with rcm; `--server` always works. See
   Microsoft's [WSL networking](https://learn.microsoft.com/en-us/windows/wsl/networking) page.

   The same holds for letting the coordinator connect this machine from its web page
   ([A second machine](#11-a-second-machine)). Under WSL2 pass `--knock --server <URL>`: the
   machine then asks that coordinator directly and does not announce itself over multicast.

   ```sh
   rcm setup --role client --knock --server http://192.0.2.10:8787
   ```
5. **Tailscale.** Install Tailscale on Windows, not inside WSL. WSL reaches the tailnet through
   Windows. Give the build machine's Tailscale address to `--server`.
6. **Keep the repository in WSL's file system.** Clone it under `~/` inside WSL, not under
   `/mnt/c`. There, the execute bit of a script is not kept reliably and file access is slow.
   A checkout made by Git for Windows with `core.autocrlf` turned on has CRLF line ends, and a
   shell script with CRLF fails on the build machine. Clone with the git inside WSL, or add
   `*.sh text eol=lf` to the repository's `.gitattributes`.
7. **`--notify` may show nothing.** On Linux `--notify` runs `notify-send`. WSL usually has none
   installed, and then `rcm wait --notify` prints one warning line instead. The JSON and the exit
   code do not change. Whether an installed `notify-send` shows anything depends on WSLg (not
   verified).

#### A Windows computer as a worker, in one run

[`examples/windows/install-rcm-worker.ps1`](../examples/windows/install-rcm-worker.ps1) does
everything in [the next part](#a-windows-computer-as-a-worker) by itself: WSL2 and Ubuntu 24.04 when
they are missing, the packages, rcm in the coordinator's version, the pairing, the service and the
tasks on Windows. Paste this line in PowerShell, as the user the worker should belong to:

```powershell
iwr -UseBasicParsing https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/examples/windows/install-rcm-worker.ps1 -OutFile "$env:TEMP\install-rcm-worker.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\install-rcm-worker.ps1"
```

Or save [`install-rcm-worker.cmd`](../examples/windows/install-rcm-worker.cmd) and double-click it.
The coordinator must run rcm 0.15.0 or newer.

1. **Administrator rights, once.** Windows asks for them to install WSL and to register the task that
   starts with Windows. A computer without WSL also needs a restart. The script asks before it
   restarts, and goes on by itself after you sign in again.
2. **The coordinator.** The script looks for it on the network from Windows, where multicast works.
   When none or several answer, it asks. You can also give the address with
   `-Server http://192.0.2.10:8787`.
3. **Connect the computer.** The script shows a pairing code and waits. Open the coordinator's page
   `http://192.0.2.10:8787/#/nearby`. The page needs an admin token, which you make on the
   coordinator with `rcm token add <name> --admin`. Press **Connect** next to this computer and type
   the code in the window that opens. The code is not a token: the page's token box does not take it.
4. **The pool.** The Pool box in that window holds `default`. Clear it and type `linux`. The token is
   bound to the pool you leave there, and in `default` this computer could get the jobs of other
   projects, deployments included. When the pool is another one, the script does not start the worker
   and shows a new code. Choose another pool with `-Pool NAME`. A token that was already given for the
   other pool stays valid until you replace it in that window or run `rcm token revoke <name>` on the
   coordinator.
5. **The end.** The script reads everything back and lists what it saw. Then `rcm machines` shows the
   computer.

You can run it again at any time. It keeps what is there and goes on where it stopped. It never
resets an existing Ubuntu-24.04, never touches another distribution and never restarts a running
worker. It neither asks for nor stores a Windows password. When the worker is already paired with
another coordinator, the script stops, changes nothing and says how to keep it or change it. When it
cannot tell whether two addresses are the same coordinator, it goes on and says so.

**It remembers your answers.** `-Server`, `-Pool`, `-LinuxChecks` and `-SignInOnly` stay in force on
later runs, and each run prints the ones it remembers. Give `-Pool NAME` or `-Server URL` again to
change them. Turn a switch off in PowerShell like this:

```powershell
powershell -ExecutionPolicy Bypass -Command '& (Join-Path $env:LOCALAPPDATA rcm-wsl-worker\install-rcm-worker.ps1) -SignInOnly:$false'
```

| option | what it does |
|---|---|
| `-Server URL` | the coordinator, without looking for it |
| `-Pool NAME` | the worker's pool, `linux` by default |
| `-LinuxChecks` | also installs what this repository's own Linux check job needs: Node.js 22, gitleaks, Rust, Chrome, jq and a C compiler |
| `-SignInOnly` | no task that starts with Windows; the worker starts when you sign in |
| `-Uninstall` | stops the worker and removes the service and the tasks; Ubuntu and the settings stay |

**What it changes in an existing Ubuntu.** It adds missing packages, installs rcm with pipx for the
default user, turns on linger and turns off `systemd-timesyncd`, because Windows already sets the
clock there. Undo the last one with `sudo systemctl enable --now systemd-timesyncd`.

**To start before anybody signs in.** A second task, `rcm-wsl-startup-Ubuntu-24.04`, starts the
distribution with Windows, as your user and without a stored password. When Ubuntu is already there,
the script checks that the new task can start it; if not, it removes the task and says so, and the
task that starts at sign-in stays. On a computer where Ubuntu does not exist yet, there is nothing to
check at that moment, so the task stays. The last step looks again and says what it saw. Either way
you are signed in then, so it does not show a start with nobody signed in. To test that, restart
Windows, wait five minutes without signing in and run `rcm machines` on another computer. Afterwards
this says how long after Windows it started:

```powershell
powershell -ExecutionPolicy Bypass -File "$env:LOCALAPPDATA\rcm-wsl-worker\rcm-wsl-worker.ps1" status -AtStartup -Distribution Ubuntu-24.04
```

**Not verified.** The steps inside Ubuntu, the pairing, both ways the pool can be wrong,
`-LinuxChecks` and `-Uninstall` were run in a fresh Ubuntu 24.04 on Windows 11 against a test
coordinator. Ctrl-C during the pairing was tried with a stand-in for `wsl.exe`. Run only with
stand-ins so far: installing WSL on a computer without it, the administrator prompt, going on after
the restart, and the task that starts with Windows.

#### A Windows computer as a worker

These are the steps by hand. [The script above](#a-windows-computer-as-a-worker-in-one-run) does them
in one run.

The worker inside WSL is the ordinary Linux one. What Windows adds is keeping WSL up: WSL does not
start with Windows, and [systemd services do not keep a WSL instance
alive](https://learn.microsoft.com/en-us/windows/wsl/systemd). By default an idle distribution is
shut down after 15 seconds ([`instanceIdleTimeout`](https://learn.microsoft.com/en-us/windows/wsl/wsl-config)),
and a running job would go with it. The script
[`examples/windows/rcm-wsl-worker.ps1`](../examples/windows/rcm-wsl-worker.ps1) registers a Task
Scheduler task that starts the distribution when you sign in and holds it open.

1. **Ubuntu 24.04 with systemd.** In PowerShell on Windows (installing WSL itself needs an
   administrator's PowerShell and a restart):

   ```powershell
   wsl --install -d Ubuntu-24.04
   ```

   Inside it, `systemctl is-system-running` should say `running` or `degraded`. If it says
   `offline`, put these lines in `/etc/wsl.conf` and run `wsl --shutdown` on Windows once. That
   stops every distribution.

   ```ini
   [boot]
   systemd=true
   ```

   Then turn off Ubuntu's own clock service. Windows already sets the clock of WSL. With both, the
   clock stepped back about 2.5 seconds three times in 100 seconds on one computer, and without
   `systemd-timesyncd` not once in the same time. Undo it with
   `sudo systemctl enable --now systemd-timesyncd`.

   ```sh
   sudo systemctl disable --now systemd-timesyncd
   ```

2. **rcm, inside WSL.** As for a client, then open a new shell:

   ```sh
   sudo apt update && sudo apt install pipx && pipx ensurepath
   pipx install git+https://github.com/monocsp/remote_ci_monitor
   ```

3. **Pair it, with `--server`.** The default NAT network passes no multicast, so the worker cannot
   find the coordinator by itself. Run `rcm pair --worker --pool linux` on the build machine, as in
   [A second machine](#11-a-second-machine), then inside WSL:

   ```sh
   rcm setup --role worker --pair --server http://192.0.2.10:8787
   rcm worker --check
   ```

   The token goes into `worker.toml` inside WSL and nowhere on Windows.
4. **Start the service.** Run the lines setup printed. One of them is linger, which starts your
   services when the distribution starts, with nobody logged in to it:

   ```sh
   sudo loginctl enable-linger $USER
   systemctl --user status rcm-worker
   ```

5. **Hold WSL open from Windows.** In PowerShell on Windows, as the user who installed the
   distribution. It asks for no administrator rights. Copy the script out of a clone, or fetch it:

   ```powershell
   Invoke-WebRequest https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/examples/windows/rcm-wsl-worker.ps1 -OutFile rcm-wsl-worker.ps1
   powershell -ExecutionPolicy Bypass -File rcm-wsl-worker.ps1 register -Distribution Ubuntu-24.04
   ```

   It checks that the distribution exists and runs systemd, registers the task, reads it back and
   looks for the process that holds the distribution. When something is missing it says so in one
   line and exits 1. Running it again updates the task and does not disturb a running job. You can
   delete the file afterwards; the task does not need it.
6. **Check it.** On Windows, now and again after a restart and sign-in:

   ```powershell
   powershell -ExecutionPolicy Bypass -File rcm-wsl-worker.ps1 status -Distribution Ubuntu-24.04
   wsl -d Ubuntu-24.04 -- systemctl --user status rcm-worker
   ```

   `status` exits 0 only when the task runs, the distribution is held open and systemd runs in it.
   It does not look at the worker; the second line does, and so does `rcm machines` on any session.
7. **Remove it.** This lets WSL shut down, so wait until the worker has no job:

   ```powershell
   powershell -ExecutionPolicy Bypass -File rcm-wsl-worker.ps1 unregister -Distribution Ubuntu-24.04
   ```

**What the task survives.** It has no time limit (Task Scheduler stops a task after 72 hours by
default) and it starts and goes on while a laptop is on battery. When the process that holds the
distribution dies, it is started again after 5 seconds; when the whole task stops, within about a
minute.

**What still stops a job.** Sleep and hibernation pause everything, and the coordinator gives a
job up once its [disconnect grace](configuration.md#a-lost-connection-disconnect_grace_seconds) is
over, so set the computer not to sleep. Signing out, shutting down and restarting end the task, and
nothing runs until you sign in again: the task runs only while you are signed in. The script above
can also register [a task that starts with Windows](#a-windows-computer-as-a-worker-in-one-run).
`wsl --shutdown` and `wsl --terminate` kill the job at once; the task then starts the distribution
again within seconds, so `unregister` first when you want it to stay down.

**Not verified.** The task and its restarts were run on Windows 11 with a stand-in for `wsl.exe`.
With a real distribution the task was registered, stopped and started again, and the distribution
stayed up on the same process. After `wsl --terminate` of a test distribution the task started it
again in 6 seconds, and linger started the worker. Not verified yet: a distribution held open over a
long job or brought back after `wsl --shutdown`, a restart of Windows, a locked screen, sleep, a
battery, an account that is not in the Administrators group, and whether a console window shows for
a moment at sign-in.

## 4. Your first job

`rcm run` sends the directory you are standing in, waits, and gives you the answer.

![rcm run demo prints the snapshot size, the job number and URL, one line per step, the result and a JSON summary](images/ui/cli-run.png)

1. **The snapshot.** Everything git tracks plus untracked files that are not ignored, minus your
   `.rcmignore` patterns. It says how many files and how big, and how much it actually had to
   upload — the server keeps what it has already seen, so the second run of a barely-changed tree
   sends almost nothing.
2. **The job number and its URL.** Open that link and you are looking at this job in the web page.
3. **Progress**, one line per step, with the elapsed time and the estimated finish. The step names
   are whatever your script prints with `::rcm::step::…`.
4. **The verdict**, with the one-line summary your script printed.
5. **One JSON line on stdout** — everything about the job: state, timings, steps, the failed step
   if any. Everything above this was on stderr, so `rcm run … | jq` gets just this.
6. **The exit code**, which is what a script should branch on. 0 means it passed.

### A gate from start to finish

A **gate** is the preset your build machine runs before a merge — analysis, tests and lint in one
script, usually with a `scope` input for a full or a quick pass. This one has no picture: it is
the whole loop from a project directory on your machine, and every command works the same from a
terminal, a CI wrapper or an agent session.

1. **Check once.** `rcm check` — `python`, `server`, `token`, `presets`, `timezone`, `client` and
   `cancel` must all say `ok`. If `presets` does not list `gate`, the server owner has not defined
   it yet ([Configuration](configuration.md)); `rcm presets` shows every preset with its
   inputs.
2. **Look before you queue.** `rcm eta gate -f scope=full` prints your position, the jobs ahead,
   the wait, the expected duration, the finish time and the `confidence` of that estimate —
   without submitting anything.
3. **Submit from the repository root.** `rcm run gate -f scope=full --by "$(whoami)@$(hostname -s)"`
   snapshots the current directory (tracked files plus untracked files that are not ignored, minus
   `.rcmignore`), joins an identical job that is already queued or running, uploads only the files
   the server has not seen, and waits. Progress — one line per `::rcm::step::` — goes to stderr;
   the result is one JSON line on stdout. Inputs are `-f name=value`; `--by` is the name the queue
   shows (default `user@host`). A gate that needs git history runs from a pushed ref instead:
   `rcm run gate --source git_ref --ref my-branch` uploads nothing, so push first.
4. **Branch on the exit code.** 0 succeeded · 1 failed · 2 cancelled or timed out · 3 unknown,
   which is never a failure ([Exit codes](commands.md#exit-codes)). The JSON carries `job_id`,
   `url`, `state`, `exit_code`, `summary`, `failed_step` (only when the script declared it),
   `last_step`, `failures` (each name the script reported, with how often it was red in the recent
   runs of this preset) and `step_timeline`. `examples/session/ci-gate.sh` is a complete wrapper
   (needs `jq`).
5. **When it is red.** `rcm logs N` shows the log (`--follow` while it runs); the verdict line
   names the failed step when your script declared one and `last step …` otherwise;
   `rcm artifacts N --fetch` brings back the reports the preset published. Exit 3 means rcm does
   not know — the server restarted or you lost the route — so look at `rcm jobs` before you retry.
6. **Detach and come back.** `--no-wait` prints the job number, its position and its ETA and
   returns; `rcm wait --job N` follows it later. Ctrl-C during `rcm run` detaches too — the job
   keeps running.
7. **Cancel.** `rcm cancel N` stops your own job (`rcm run` saved the submission's cancel token in
   `~/.local/state/rcm/submissions.json`); if you only joined someone else's job it removes you
   from the list and the job goes on. Admin tokens cancel anything. Sessions that share one
   token can tell themselves apart with `RCM_LABEL`: with it set, `rcm jobs --mine` and
   `rcm cancel N` act only on this session's jobs (`--any-requester` overrides the check).
8. **Two sessions, one commit.** A second `rcm run` with the same preset, inputs and tree joins
   the first job and gets the same result; `--no-join` forces a separate run.
9. **Faster passes.** If the preset defines a lighter scope (`-f scope=fast` · `commit`), use it
   while iterating and keep `full` for the merge; `rcm eta` says what each costs right now.
10. **Keep the client current.** From 0.8.0 the installed `rcm` follows the server; see
    [3. Your machine](#3-your-machine) and
    [keeping clients on the server's version](operating.md#keeping-clients-on-the-servers-version).

#### Checking for one preset, as JSON

On a shared server a gate does not need every preset to be healthy, only its own. `rcm check
--preset gate` checks what `gate` needs: its pool, its tools, its `checks` and the release
profile of its repository. A `FAIL` row that belongs only to other presets or other repositories
is printed as `warn`, with its text unchanged and ` · not needed by --preset gate` at the end, and
it no longer makes the exit code 1. Rows that every preset needs (`python`, `server`, `token`,
`presets`, `storage` and the like) and rows whose cause rcm cannot tell stay `FAIL`. A name the
server does not have adds a `preset` row that is `FAIL`. Repeat `--preset` for more than one
preset.

`rcm check --json` prints the same rows, in the same order, as one JSON document on stdout; notes
such as `server moved` stay on stderr. The exit code is the same as without `--json`: `0` when no
row is `fail`, `1` when one is, `2` for a usage error. If the check stops on an unexpected error,
`--json` still prints a document whose last row is `check` with state `fail`, and exits 1.

| key | what it holds |
|---|---|
| `check_version` | `1`; a later version only adds keys |
| `ok` | `true` exactly when `exit` is `0` |
| `exit` | the process exit code: `0` no `fail` row, `1` any `fail` row |
| `presets` | the `--preset` names after folding duplicates, or `null` without `--preset` |
| `rows` | the rows in the plain output's order, each an object with `name`, `state`, `detail`, `downgraded` |
| `rows[].name` | the row name as printed (names repeat, e.g. `irreversible hold`) |
| `rows[].state` | `ok`, `warn` or `fail` |
| `rows[].detail` | the row text as printed, with ` · not needed by --preset <names>` on a downgraded row |
| `rows[].downgraded` | `true` only for a `fail` row that `--preset` turned into `warn` |

Both flags need a server that runs this release. The installed `rcm` follows the server's
version, and an older client refuses both flags with exit code 2 (a usage error, never 0). To use
them earlier, pin the client with `--no-follow` or `RCM_CLIENT_VERSION=installed`.

## 5. Not waiting

`--no-wait` submits and returns immediately. Come back to it whenever you like.

![rcm run --no-wait prints the job number, its position in line and its ETA; rcm jobs lists the queue by pool; rcm wait follows the job to its end](images/ui/cli-nowait.png)

1. **Submit and go.** The line names the job, its state, where it is in line and when it should
   finish; the JSON repeats that as `position`, `reason` and `estimate`. A job that is
   already running has no position, so that part is absent rather than guessed, and a queue that
   cannot start at all — paused, or a pool with no live worker — gets no finish time either,
   because there is none to give. If the queue cannot be read the position is missing and
   the exit code is still 0: `--no-wait` exits 0 because the job was submitted,
   not because it was looked up.
2. **On a machine that is short on memory**, make this the default: `rcm run --no-wait` prints
   the job number and returns, and `rcm wait --job N` attaches whenever you like. A waiting client
   is small — tens of megabytes, and it no longer grows with the size of the tree while it waits —
   and idle, but it is still a process sitting there for the length of a
   build, and if the operating system kills it the shell sees 137 — which is *not* the job
   failing. The job keeps running on the build machine; attach again and you get the real answer.
3. **`rcm jobs`** lists what is queued, running and recently finished, grouped by pool, with who
   asked for it and how long it took.
4. **`rcm wait --job N`** attaches to a job you already have, follows it over the event stream and
   ends when the job does. Ctrl-C detaches again without stopping anything.
5. The exit code is the job's, exactly as if you had waited from the start.
6. Its end line says where the job ran and how long it took:
   `#381 succeeded on build-02 · 6m 31s · artifacts ready`. Warning, log and shelf lines may
   follow it. A failed job adds the step that failed (`· step test`); the artifact state is left
   out when the preset declares no artifacts, and a job that never started says nothing about
   artifacts.
   Artifacts that `failed`, were `dropped`, are `unavailable` or `unknown` add a warning line,
   and artifacts still `collecting` or `uploading` add
   `#381 artifacts still collecting (uploading) — see them later with rcm artifacts 381`. Neither
   changes the exit code. The JSON carries the same machine as `ran_on` (`worker` stays `null`
   for the build machine's own lanes, as before). For those lanes `ran_on` is the server's host
   name as it is now, not as it was when the job ran.
7. **`rcm wait --job N --notify`** also shows a desktop notification on the computer that waits
   when the wait ends, after the JSON line — `osascript` on macOS, `notify-send` on Linux.
   Without the tool, or on Ctrl-C while it runs, it prints one warning line and exits as it
   would have. It is off unless you pass it, and `rcm run` does not take it: run with
   `--no-wait`, then wait with `--notify`.

**Later instead of now.** `rcm run deploy --ref main --at 15:00` (or `--in 90m`) hands the server
a time. The job waits as `scheduled` and enters the queue at that time: `rcm jobs` lists it as
`at 15:00`, and `rcm wait --job N` prints `scheduled for 15:00 · start by 15:15` and keeps
waiting. If no lane picks it up within its start deadline (15 minutes unless the preset sets
another) it ends `expired`, exit 2 — it did not run. The rules are in
[running a job later](configuration.md#running-a-job-later---at-and---in).

**Again later.** A preset with a `[presets.retry]` table runs its script again when it exits 75
("not yet"), every `interval_seconds`, up to `max_attempts`. Each attempt is a job of its own:
`rcm wait --job N` prints `#57 exit 75 · attempt 1 of 12 · retrying as #58 — waiting for it` and
follows the chain to its end; the last attempt's `exhausted` is exit 1. `rcm cancel` with any id
of the chain stops it. The rules are in
[trying again later](configuration.md#trying-again-later-presetsretry).

`rcm logs N` prints the log, `rcm logs N --follow` keeps printing until the job ends, and
`rcm cancel N` stops it.

**When the job needs a person.** A script that cannot go on by itself — a sign-in expired —
prints `::rcm::action::<code>::<note>`. `rcm wait` then prints
`#412 needs action · login · Sign in on the build machine` on stderr, and the job's row says
`needs action`. `rcm wait --job N --return-on-action` returns at that moment with exit 4 and the
JSON, `action` included, while the job keeps running — a session that waits for the result gets
its turn back and can ask the person. Once the person has acted, wait again **without** the flag:
the action stays on the job, so the flag would return at once
([details](configuration.md#when-a-person-has-to-act)).

`rcm cancel N` sends the cancel token that came back with the submission — `rcm run` saved it in
`~/.local/state/rcm/submissions.json` (`$XDG_STATE_HOME/rcm/submissions.json` if set, mode
0600), so the session that submitted can cancel and a session in another state directory — a
different user, or a different machine — cannot, even with the same client token. Two sessions of
the same user share that file: `rcm cancel N` then sends the token of the **newest** submission
of that job made with this client token — never one another token saved — so a session that
joined only leaves the join list and never cancels the job. With `RCM_LABEL` set it is this
session's newest entry first, then an entry an older rcm wrote (no `session_label`); never
another session's. Pass
`--submission-id` (the `submission.id` from the `--no-wait` JSON) to pick a specific one. From
another machine, or from a wrapper that kept the `--no-wait` JSON (it carries
`submission.cancel_token`), pass it with `--cancel-token`: `rcm cancel N --cancel-token …`. Without either, the
command says so and still sends the cancel: a server on the default settings accepts it as before,
a server with `cancel_requires_submission_token = true`
([configuration](configuration.md#who-may-cancel-a-job)) answers 403 unless the token is an
admin token. A token that worked is removed from the file; the file keeps the newest 200 entries
and, above that, drops only jobs the server says are finished. If the file cannot be written,
`rcm run` says so in one line and the job runs anyway — cancel it with `--cancel-token`. The cancel
token is never printed anywhere else, and neither is the path of the state file.

## 6. When it fails

A failed job is not an error in the tool, so the output stays calm and specific.

![rcm run on a failing preset prints the failed step, then the log command and the names it reported with their recent history, then the JSON with failed_step, last_step and failures, and exits 1](images/ui/cli-fail.png)

1. **The verdict line** names the step that failed — but only when your script said so, with
   `::rcm::step-end::fail` or `::rcm::fail::<name>`. Without a declaration rcm does not guess: it
   shows `last step <name>`, which says where the job was when it ended and claims nothing about
   the cause. A script that runs several things in parallel and replays their logs afterwards
   would otherwise have the last replayed heading blamed for a failure that happened earlier.
   When your script printed no summary of its own, the summary names the first thing it reported
   instead of a bare exit code: `test: x_test.dart +1 more (exit 1)`, or `analyze failed (exit 1)`
   when it only declared the step. The same line reaches the queue, `rcm wait` and the
   notification hooks ([Saying what failed](configuration.md#saying-what-failed)).
2. **Where to look next.** Every non-zero exit prints `log: rcm logs <N>` and the job URL —
   including exit 3, where you know least. Under it, one line per name your script reported with
   `::rcm::fail::<name>`, saying how often each was red in the recent runs of the same preset:
   `2 of the last 8 gate runs · intermittent?` for something that comes and goes,
   `first time in the last 8 gate runs` for something new, `every one of the last 8 gate runs`
   for something that is simply broken. The question mark is deliberate — it is a suggestion, not
   a verdict, and the counts are next to it.
3. **The JSON** carries `failed_step`, `last_step`, `failures`, `exit_code` and the per-step
   timings, so a wrapper script can report which stage broke without scraping the log. The
   timings are `step_timeline`: one entry per `::rcm::step::` your script printed, with
   `started_at`, `ended_at`, `seconds` and `ok` — the same numbers the queue showed while the
   job ran, kept after it finished. `steps: []` means the script printed no step markers;
   `step_timeline: null` with `step_timeline_error_code` means the server could not read them.
   `concurrent_at_start` is how many jobs were running when this one started, itself included
   — a job that ran alone reads `1`, and `null` means the server does not know — the number to
   look at when you try two lanes.
   The same document is `GET /jobs/<N>`, so `rcm wait --job N` prints it too.
4. **Exit 1 means the job failed.** Exit 2 is cancelled or timed out. Exit 3 is *unknown* — the
   server restarted, or you could not reach it — and it is never reported as a failure. If your CI
   treats 3 as red, it will be red for the wrong reason. Exit 5 is a **delivery** failure and only
   appears with `--fetch-artifacts`: the job's own result is in `wait_exit_code`, and the files
   are what did not arrive ([Getting the files back](#8-getting-the-files-back)). Exit 4 only
   appears with `rcm wait --return-on-action`: the job asked a person to act and is still running
   ([Not waiting](#5-not-waiting)).

5. **A job that never started says so.** Some failures happen before your script runs, and the
   summary names which: the workspace could not be built (`snapshot_missing`,
   `snapshot_rejected`, `blob_missing`, `repo_missing`, `commit_missing`, `git_failed`,
   `snapshot_download_failed`), the process could not be launched
   (`launch_executable_missing`, `launch_permission_denied`, `launch_failed`,
   `log_unavailable`), the preset left the config while the job waited (`preset_missing`), or a
   `requires` entry was not there (`tool_missing`). All of them carry a `summary_code` and have
   `exit_code: null`, so a script can tell "my tests failed" from "the job never ran" without
   reading the sentence. These summaries carry no free text at all: the arguments are a code, a
   name already in the job, or a number. The original text — including the command that could
   not be started — is in the job log, which needs a token; the one case with nothing to read
   there is `log_unavailable`, where the log file is what could not be opened.

A cancelled job has no failed step and no last step: you stopped it, it did not break.

### Jobs that run at the same time

Jobs run at the same time on one computer, including two of one preset: when `lanes` is above 1,
or when the server and a worker share one Mac. rcm does not hand out ports, so a script that binds a fixed
port works alone and breaks when two jobs meet. The one that binds second fails with
`Address already in use`. That job is `failed` and carries the script's own exit code; it is not
`lost`, because nothing went wrong with rcm.

There are two ways out:

- Bind `port 0` and let the operating system pick a free port, then pass the number it picked to
  whatever needs it (a test client, a second process).
- Put the presets that need the same port in one `concurrency_group` and set
  `concurrency_scope = "host"`, so only one of them runs on a computer at a time
  ([concurrency groups across machines](configuration.md#concurrency-groups-across-machines-concurrency_scope)).

## 7. Two sessions, one tree

Two people testing the same commit should not queue twice.

![the second rcm run prints "joined job #10" instead of submitting a new job](images/ui/cli-join.png)

1. The first submission creates the job.
2. The second one, with the same preset, the same inputs and the same tree, **joins** it: no second
   run, no second wait, the same result for both. `--no-join` opts out, and cancelling a joined job
   only removes you from the list.

### When you push again

If the preset sets `supersede` ([configuration](configuration.md#superseding-older-jobs-of-the-same-branch)),
a new job for the same branch, preset and inputs clears your older one when it enters the queue —
no need to find it and cancel it yourself. The old job ends `cancelled` with the summary
`superseded by #57`, and a session still waiting on it gets exit code 2 and one line saying where
to look next:

```
$ rcm wait --job 41
#41 superseded by #57 — rcm wait --job 57
```

Only your own jobs are cleared, and only when nobody else has joined them. `rcm run --no-supersede`
keeps the older job for this one submission (to run a flaky test twice side by side).

## 8. Getting the files back

A job that regenerates files leaves them on the build machine. `--fetch-artifacts` brings them
home, into the same paths in the tree you submitted.

```sh
rcm run goldens --fetch-artifacts
```

```
artifacts: 64 files · 12.4 MB
artifacts: new 0 · changed 12 · unchanged 51 · conflicted 1
artifacts: wrote 12, unchanged 51, conflicted 1
```

1. The preset has to declare what to collect (`artifacts = ["test/**/goldens/*.png"]` — see
   [Configuration](configuration.md#getting-files-back-out-of-a-job)). Without it nothing is
   collected and nothing is fetched; that is not an error.
2. **A file you edited while waiting is never overwritten.** It is counted `conflicted` and left
   as it is. `--force` overwrites those too. `--dry-run` prints the table and writes nothing.
3. The last line separates what was compared from what was written. For a golden update, `wrote`
   is the answer you came for.
4. Once every file is written, your session tells the server. If nobody joined the job, the bundle
   is deleted right then; otherwise it waits 24 hours so the others can fetch it too.
5. A `git_ref` preset has no submitted tree, so `--output DIR` says where to write, and the
   baseline is empty: a file already sitting there with different bytes is `conflicted` and only
   `--force` overwrites it.
6. **The exit code says whether you got the files.** 0 means you have them — or that there were
   never any to have, because the preset declares no `artifacts` globs (`disabled`) or they
   matched nothing (`empty`). Everything else is **5**: the job has not finished yet (`pending`),
   the bundle was dropped, failed, expired or already purged, or a file on disk would have been
   overwritten and you did not pass `--force`. A job that failed still reports its own exit code
   first — a broken test matters more than a missing file.
7. `--dry-run` answers "would this apply cleanly?" with the code it would have used: 0 for a clean
   plan, 5 if anything is `conflicted`. It writes nothing either way.

Submitted with `--no-wait`, or want them somewhere else?

```sh
rcm artifacts 412                          # what is there
rcm artifacts 412 --fetch --output ./out   # write it into a directory you name
```

### Keeping them: the shelf

A bundle lives a day at most. When you want to look at the files again next week, or open them
on your phone, keep the job on the server's shelf:

```sh
rcm run golden-update --keep
```

```
#412 succeeded · 12 goldens updated
shelf: http://macmini.local:8787/shelf/412/
```

1. Open the link in any browser on the same network (or over Tailscale). The page shows the
   job, its images and a file table, and *Download as zip* takes everything. No token.
2. A preset with `keep = true` is always kept; `--keep` keeps one job of any preset that declares
   `artifacts`.
3. `rcm keep 412` keeps a job that already finished, as long as its bundle still exists. A job
   fetched with `--fetch-artifacts` loses its bundle right then, so use --keep from the start
   (both flags together work).
4. `/shelf/latest/golden-update?branch=dev` always opens the newest kept golden-update of `dev`.
   Bookmark it.
5. Nothing to clean up by hand: an item nobody opened for six months moves to *cleanup pending*,
   and after a year without use it is deleted. Opening it, downloading from it or pressing
   *Restore* starts its clock again. `rcm shelf` lists what is there; `rcm shelf rm 412` (admin)
   removes one now.

Anyone who can reach the server can open the shelf, so do not put secrets in `artifacts`
([who can open it](configuration.md#keeping-a-jobs-files-the-shelf)).

From a script, submit with `--keep --no-wait` and read the link from the output, then fetch the
files again on any computer, without a token:

```sh
rcm run app-map-shots --keep --no-wait
# submitted job #412 queued · …
# fetch its artifacts later with `rcm artifacts 412 --fetch --output DIR`
# shelf: http://macmini.local:8787/shelf/412/ (after the job finishes)
rcm wait --job 412
rcm shelf get http://macmini.local:8787/shelf/412/ --output .
rcm shelf get --latest app-map-shots --branch dev --output .
curl "http://macmini.local:8787/api/shelf/latest/app-map-shots?branch=dev"   # the same, as JSON
```

The paths stay as they were kept, so `--output .` in the project folder puts the files back
where the job made them. `rcm shelf get` checks every file's sha256 and writes nothing unless they all match. Add
`keep = true` to a preset only once the server runs v0.7.0; an older server refuses the key
([scripts](configuration.md#using-the-shelf-from-a-script)).

## 9. The whole queue in one screen

`rcm top` is the one command to leave open in a terminal.

![rcm top shows a header, the queue with steps, recent results with medians, the host card and other pools](images/ui/cli-top.png)

1. **The header**: which server, what time it is there, what the workers are doing, how big the
   snapshot cache is.
2. **The queue**: what is running with its current step, and what is waiting with its position and
   ETA. The reason a job is not moving is stated, never guessed.
3. **Recent results and medians** — how long this preset usually takes, from real runs, which is
   where the ETAs come from.
4. **The host**: load, CPU, memory, disk, GPU and the top processes. This is how you tell "not
   responding" from "the machine is busy".
5. **Other pools** get their own section, so a second build machine is visible from the same
   screen.

A pool with scheduled jobs adds one line, `scheduled — 2 · next 15:00 golive`.

`rcm top --watch 5` refreshes every five seconds; `rcm top --json` is for scripts.

## 10. The web page

Open `http://<build-machine>:8787/` — nothing to install, and it works on a phone.

### The header

![the header shows the local worker, the remote worker, the connection state and the token button](images/ui/web-header.png)

1. The **local worker** lane and what it is running.
2. Each **remote worker**, with its pool and job. A worker that stopped answering shows `down`.
3. The **connection state**. `live` means the event stream is open; `polling` means it fell back,
   with the age of the last successful update.
4. The **key button** takes your token. It is kept in this browser only, never in the URL.

Updates arrive over the event stream. If it drops, the page polls every 10 s, and after 30 s
without a successful response a **Lost connection** banner appears while the ages keep counting:
the page never pretends to be current. `#/jobs/N` links straight to one job.

### Which computer is this?

When the build machine has remote workers, the three answers above the queue follow the computer you
opened the page on, and you do not have to say which. The page finds it in this order: the computer
you picked with **Change**, the computer of your token (a token paired on a computer, or a worker's
own), the page address when it is `localhost`, and last the address your browser connects from. A
computer found only from that connection address is marked **(guess)**, and so is the computer of a
token that the connection address does not confirm (a token pasted into a phone, say). When nothing
matches, the line says so, and the numbers are the server's own, labelled with the server's name.

1. The line at the top of the summary says whose answers these are: `This computer: build-01`, or
   `This computer: build-01 (guess)`, or `Finding this computer`, or `This computer is unknown`.
2. **Change** lists the computers, **Whole server** and **Automatic (recommended)**. The choice stays
   in this browser only, never in the address. Pick **Automatic** to go back to what the page finds.
3. With no token the page still finds the computer from the connection address. **Your jobs** then
   lists what runs on that computer, and a line says that a token adds the jobs you submitted.
4. **Host pressure** always names its owner (`Host pressure · build-01 · sampled 3s ago`). A computer
   with no sample yet, or one that is disconnected, says so; it never borrows the server's numbers.
5. A `#/token/…` login link (a link for opening the page on this computer; nothing prints one yet) is
   wiped from the address bar the moment the page opens. The page is ready to swap its one-use ticket
   for this computer's token; a link printed later will use that.

A server with no remote workers looks exactly as before.

### Disconnecting this computer

On the computer of a paired worker, the end of that line has a button, **Disconnect this computer
(build-01)**. It is there only when your token names the computer (a token paired on that computer,
or a worker's own) and that computer has a worker. The computer found from the connection address,
one you picked with **Change**, an admin token, and a computer with clients only get no button.
When the connection address does not confirm the token's computer, the button reads **Disconnect
build-01** and does not say "this computer".

1. The button opens a dialog that reads the list from the server first; until it has, the
   confirmation is off. The dialog says what happens, then lists the jobs of that computer's workers
   that would be cancelled (the ones they run and the waiting ones only they may run), and the
   confirmation reads **Cancel them all and disconnect**. Nothing is sent when you close it.
2. The server decides whether the page is on that computer, not the page: the token and the
   connection address must name the same worker. If they do not (a VPN, say), or the token does not
   tell which computer this is, the dialog says so, keeps the confirmation off and points to
   **Connected machines** on the coordinator's page and to `rcm leave` on this computer. A worker made
   by hand (`rcm token add`) cannot clean up after itself, so the dialog names
   `rcm leave` and keeps the confirmation off. While the coordinator is being replaced the server
   refuses, and the dialog says to press again after it.
3. If the machine changed meanwhile, the dialog shows the new row and asks again; it never sends by
   itself. When the answer is lost, the page reads the list and says what it sees: still connected
   (press again), being disconnected, or gone.
4. When the server accepts, the computer is removed as in **Connected machines**: its jobs are
   cancelled and it leaves the list when they have closed. The rcm worker on that computer then
   erases its settings and service by itself (within 5 seconds, once its running jobs have ended).
   The browser token of that computer dies with the worker's, so the page reports **This browser's
   login ended too** — that is the normal end, not an error.

### Workers

When the build machine has remote workers, a **Workers** section sits between the summary and the
queue. It answers one question for each worker: what is it running, and what is waiting for it. A
server with no remote workers does not show it.

![the Workers section: a card for the main computer and one for a remote worker, the jobs waiting for that worker, and the line that counts the jobs no worker is assigned to](images/ui/web-board.png)

1. There is one card per worker. The main computer's own lanes are one card, marked **main**. A
   card names its state in words: **working**, **idle**, **waiting (busy)** (the machine is too
   loaded to take a job) or **disconnected** (with how long ago). Chips mark the card of
   **this computer** (with **(guess)** when it was found only from the address you connect from),
   a worker that runs on the same computer as the main one (`same computer: main-01`), and a
   **paused** server.
2. The state word is the first thing to read. A disconnected card says that the worker resumes by
   itself when it is back; nothing needs doing. A waiting (busy) card shows the peak CPU that holds
   it back. Both sentences sit in a line the card always keeps, so a card does not change height
   when a worker drops or gets busy. When the queue cannot be read, a disconnected card does not
   say it has no job: the jobs waiting out a disconnection are known only from the queue.
3. Under it, a **load** line (`CPU 90% · Mem 40% · GPU —`) for that worker's own computer, or the
   reason it has none (`Not measured yet`, `Measurement unreadable`), then one line per lane: the job
   running there (`#812 gate · 1m 05s`, the number opens the job in the queue) or what the lane does
   next (`idle — starts on next job`). A job whose worker dropped carries an `offline, waiting`
   tag in front. A worker with several lanes labels them `lane 1`, `lane 2`.
4. **N queued here** lists the jobs that were sent to that worker only, with the first two numbers.
   When none were, the line says nothing is assigned here.
5. Above the cards, a line per pool counts the **shared** jobs, the ones the first free worker takes.
   A pool with waiting jobs and no worker able to take them (none, only a computer that runs no
   jobs, or every worker disconnected) says that no worker is connected to it and that they start
   once one connects; it does not promise that the first free worker will take them.
6. Below the cards, one line per kind counts what no card owns. The line for jobs **for any worker**
   says how many workers can run them. The lines for jobs that no worker can run yet, and for jobs
   waiting for a worker that is not in the list, add up to three job numbers, because someone has
   to look. Jobs **running on an unknown worker** are only counted. Every waiting job is counted
   exactly once, so the numbers add up to the queue's own count.

An open card has one more line under the queued-here line: **expected here**. It names the jobs
for any worker that the server expects this worker to take (`expected here: 2 · expected #812
expected #815 +1`, or `nothing expected here`). It is a forecast. A job for any worker is still
counted once, in the line below the cards, and **N queued here** keeps counting only the jobs sent
to this worker, so adding the forecast never changes a number you already read. A job that has
yielded to another machine (see [Where jobs go](#where-jobs-go)) appears on that machine's card. A
folded card on a phone has no such line.

When the queue cannot be read, the cards stay and say that the counts are unknown; nothing is shown as
zero. With an admin token, one **Manage in connected devices** link in the section head opens the
Nearby tab. On a phone the cards fold; see [On a phone](#on-a-phone).

### The queue

![the queue: the three-answer summary, the running job with its progress bar and steps, the waiting job with an ETA, and the other pool](images/ui/web-queue.png)

1. **Three answers at a glance**: your jobs, anything that needs a look, and how hard the machine
   is working.
2. **Running now, and waiting**, each with a count. An empty group says so rather than vanishing,
   so "nothing is running" never looks the same as "the page did not load".
3. **The running job**, with who asked for it and what tree it is testing. Rows arrive folded; the
   current step stays in the status column as `step 2/4 build 2s`, so a folded row still says what
   is happening.
4. **How far along it is**, on a short bar inside the **Elapsed** column, and — always — what the
   bar measured. `50% · 4/8 steps` when the job declares how many steps it has; `70% · by measured
   time` or `by preset estimate` when it does not, so you can see how much the number is worth.
   A job that finished every declared step but has not exited reads `4/4 steps`, and a job nothing
   can be said about — no samples at all, preparing its workspace, past its estimate, or not
   responding — reads `progress —`. The label stops there: whether the job is past its estimate,
   not responding or merely quiet is told by the bar's colour and hatching and by the status
   column, which already says it in words. Point at the bar, or read it with a screen reader, and
   the condition is spelled out in full (`50% · 4/8 steps · not responding`). A running job never
   fills the bar: a full bar means finished, and this one is still going.
5. **Its steps**, opened with **▸**, in order, with the finished ones ticked and the current one
   timed. The seconds count up as you watch; they do not sit still and then jump when the page
   refreshes. The log tail and the **Log** button are in the same block. **Cancel** does not hide
   there: it stays in the row while the row is folded, so stopping a runaway job is one tap.
6. **A waiting job**, with its position in the queue.
7. **The ETA and its confidence.** `high` is a median of five or more real runs, and `n=12` says
   how many (hover the badge for the whole sentence); `low` is a guess from the preset; `—` means
   it will not pretend to know.
8. **Another pool**, with its own workers and queue. The **Source** column shows the commit only;
   the repository it came from is in the expanded block, since every row usually repeats it.

A waiting job for any machine says where the server expects it to go, and why, in a line under its
reason: `going to linux-01 — done in ~8m, build-01 ~41m`. When the rule that sends a job to the
machine finishing first is not switched on, the line says `would go to linux-01 (not applied)`
instead, because nothing is moved yet. Open the row to see one line per machine with its expected
time and CPU. A trial run, a job the server starts on another computer to prove that it gets the
same result there, carries a `trial · compared with #812` tag; the number opens the job it is
compared with. A server that does not send these fields draws the queue exactly as before.

A name longer than its column is cut in the middle (`android-integration-test-s… name-that-goes`),
so names that start the same still differ at the end. Tap or click a cut name — or Tab to it and
press Enter — to read it in full, with a **Copy** button. Tap again, tap elsewhere or press Escape
to close it. It needs no hover, so it works on a phone too.

### Where jobs go

The **Machines** section ends with a block named **Where jobs go**. There is one line per preset
that any machine may take. Each line says the current mode, why it is in that mode, and the numbers
behind it:

- `recording — 31 of 50 runs, 8 of 20 moves`: the server only writes down where each job would have
  gone. It turns the rule on by itself once 50 runs have finished, 20 of them would have moved, and
  moving them would have saved time.
- `sending to the fastest machine — turned on by itself on Dec 20: 21 of 52 runs would have saved
  ~37m`: the server turned the rule on.
- `first free machine — turned off by itself on Dec 24: 20 runs took ~9m longer`: the server turned
  it off again because the runs got slower. When the gain cannot be measured it says `could not tell
  over 20 runs whether it helped`.
- `… — set by hand in the config`: `machine_choice` was written in the preset, so the server leaves
  it alone.

"Would have saved" is an estimate: how long a moved run really takes on the other machine is not
known until it runs there. A number the server does not know is shown as `—`, never as 0. The block
has no button; nothing in it can be changed from the page.

Under a machine that is still being proven, a line per preset shows the progress and the last
difference: `trial 4/10 · last difference: #821 succeeded → #904 failed at pytest`. A preset that
cannot be proven is taken as written and says so (`taken without proof (irreversible work)`). A
server without `GET /api/routing` has no block.

### Scheduled jobs, and a job that needs a person

![the header's notify failures badge, Needs a look naming a job that needs a person, and the Scheduled section: a retry attempt waiting for a sign-in, two jobs booked for later, and Cancel on your own](images/ui/web-scheduled.png)

1. **`notify failures N`** in the header: a notification hook has failed since the server started.
   The count lives in the server's memory, so a restart sets it back to 0; the server log keeps
   each failure.
2. **Needs a look** names a job that said it needs a person:
   `needs action · login · Sign in on the build machine`. It comes before anything rcm inferred
   ([details](configuration.md#when-a-person-has-to-act)).
3. **Scheduled (N)**: jobs started with `rcm run --at` or `--in`, below the queue, in time order.
   If the server could not read them, this section is a red band, never an empty list.
4. **A retry attempt** waiting for its turn, `attempt 2/12`, still carrying the action the last
   attempt printed, so the chain keeps asking for the person between attempts
   ([trying again later](configuration.md#trying-again-later-presetsretry)).
5. **When it starts, and its start deadline.** A scheduled job has no ETA until it enters the
   queue; if no lane picks it up by the deadline it ends `expired`. A retry attempt has no deadline
   (`start by —`) ([details](configuration.md#running-a-job-later---at-and---in)).
6. **Cancel** on your own schedules.

### Your jobs

![after pasting a token: the token button shows your name, your jobs are marked, the log tail and buttons appear](images/ui/web-your-jobs.png)

1. Paste the token behind the **key button**. The button then shows the token's name.
2. **Your jobs** in the summary counts what you asked for, including jobs you joined. When the
   server has remote workers it also lists the jobs running on or assigned to this computer, each
   with a tag (`yours`, `joined`, `running here`, `assigned here`).
3. Your rows are marked **you**.
4. The last lines of the log appear under your running job, updating as it goes.
5. **Log** opens the whole thing; **Cancel** stops the job. You only ever see these on your own
   jobs, unless your token is an admin one.

### The log drawer

![the log drawer with the job title, the log body and the close button](images/ui/web-log.png)

1. Which job you are reading.
2. The log itself, following the job while it runs.
3. Close, or press Escape.

### Recent results

![a failed job expanded in Recent, with its steps, the command to run it again, its pool, and the estimates block](images/ui/web-recent.png)

1. The **job number** and the **result** of every recent job. It is the same `#412` the queue
   showed, so a finished job is still the one you fetch the log or the artifacts for.
2. Click a failed one to see the step it declared as failed — or, when it declared none, **where
   it was when it ended** — plus every name it reported and how often each was red recently.
3. **The command that reproduces it**, ready to copy.
4. Which **pool** it ran in.
5. **Estimates** explains where the ETAs come from — how many samples, how old.

A job that did not run because an earlier pass answered for it (see [answering from a job that
already passed](configuration.md#answering-from-a-job-that-already-passed)) carries a **reused ·
#409** badge. The badge is a link: it takes you to job #409, the one that really ran. Next to it,
the person who submitted the reused job (and any admin) sees **Run again**. One click sends the
same job again with reuse off, so it runs for real; the button stays disabled until the server
answers, then a toast names the new job and the queue highlights it. If the files of the old job
are no longer on the server, the page says so and shows the command to submit again from your work
folder with `--no-reuse`. The log drawer of a reused job has no log of its own: it says which job's
result it used and offers **Open job #409's log**. That log can be read by whoever submitted #409
and by admins, so the way to see one of your own is **Run again**.

### The host card

![the host card with the sample age, CPU, memory and GPU meters, the top processes and the remote worker card](images/ui/web-host.png)

The section is folded by default, and the one-line summary beside the heading always says which
machines are reporting and how they are doing — including `busy`. It opens itself only for
something you have to act on: a sample that has gone stale, a host that cannot be read, or a disk
with less than 10 GiB left. A busy machine is a build machine doing its job, so load alone never
opens it, and the page never folds the section back up while you are reading — closing it is
yours to do. Open or close it yourself and that choice is remembered.

1. The machine and **how old the sample is**. Anything stale is labelled, never quietly shown as
   current.
2. **CPU**, 3. **memory**, 4. **disk** and 5. **GPU**. CPU, memory and GPU carry five minutes of
   history; a machine without a readable GPU says so instead of showing zero. Disk is the
   filesystem the jobs write to, and how much is left is spelled out beside the bar — a build
   fails on a full disk long before it fails on a busy one.
6. **The heaviest processes**, which is usually enough to see what else is competing for it.
7. Each **remote worker** gets its own card under its pool.

### SSH to a paired worker

A worker you paired with a code prepares SSH for the main computer's account by itself, with no
question and no command. On the main computer:

```sh
ssh rcm-build-01       # rcm- plus the worker's name; the plain name works too when no other host uses it
```

If it does not work, the worker says why in `rcm doctor` (`ssh` row, on both computers). The usual
reason is `sshd_off`: sshd is not turned on there, and running the install line again turns it on
(it asks for the administrator password once). `rcm leave` on the worker removes the one line it
added to `~/.ssh/authorized_keys`. Turn the whole thing off with `device_ssh = false` in
`server.toml`. Details: [SSH to workers](operating.md#ssh-to-workers).

### When a worker stops

![the banner, the down pill and the pool header when a worker stops answering](images/ui/web-worker-down.png)

1. A **banner** says what happened, without a number for the grace:
   `Worker mac2-worker unreachable — its jobs go on if back within the grace period, else end as lost`.
2. The worker's pill turns **down**.
3. Its pool is marked as having no worker, and jobs there wait with that reason and **no ETA** —
   nothing pretends they are about to start. A job that was running on that worker keeps running
   for the [disconnect grace](configuration.md#a-lost-connection-disconnect_grace_seconds). Its
   reason says so in words, `lost contact with mac2-worker — the job goes on if the worker is back
   within the grace period`, and its ETA is `—`. If the worker comes back in time, the job goes on
   as if nothing happened. If the grace runs out first, the job ends `lost` with the reason in
   words: submit it again once the worker is back.

`rcm wait` and `rcm run` keep waiting through the grace and say what happened, one line each
time:

```text
#11 lost contact with worker mac2-worker — the job goes on if the worker is back within the grace period
#11 worker mac2-worker is back — the job goes on
```

What every screen shows, and why a job ends `lost`, is in
[When a worker cannot be reached](operating.md#when-a-worker-cannot-be-reached).

### On a phone

![the phone layout: one column with the workers, the summary, the job card, its steps and the buttons](images/ui/web-phone.png)

1. Workers, 2. the summary, 3. a job as a card, 4. its steps and 5. the buttons — one column, same
   information, no horizontal scrolling.

At 720 px and narrower, each worker card in the Workers section folds into two lines (a third only
when a chip such as this computer applies): the name with its state and a button, then the job it
is running with how many wait for it (`gate · 1m 05s · 5 queued`); a disconnected card says it
reconnects by itself and still shows how many jobs wait for that worker. The button unfolds the card, and
the cards you unfolded stay unfolded in this browser. Buttons and links are at least 44 px high on a
phone.

### The Store tab: secrets, versions and drafts

When a repository in `server.toml` has a `[repos.<name>.release]` profile, the header gains a
**Queue | Store** switch and `#/store/<name>` opens the Store tab; without a profile there is no
tab. The Store is behind a **settings gate**: until every required secret is present and verified
you land on the Settings screen — a red banner with `n of m secrets set · k verified`, one row per
secret from the profile (drop a file, or type a value once in a password box), **Verify all**, and
a disabled **Enter Store** — and the browser never sees a value, only `present`, a fingerprint and
the verification time.

Past the gate the tab is a **list of versions**. A one-line status strip answers «can this app go
up at all» — credentials, source, store, blockers — and turns red as soon as one of them is;
clicking it opens `#/store/<name>/status`, which still carries the four collapsible rows (Setup,
Source, Build · upload, Store) and the review panel, now read-only apart from **Validate listing**
and **Plan review**. With a `status` preset the panel also shows each store's review state — one
of eight words, `unknown` for anything else, the store's own word beside it, how long ago it was
checked and whether that is older than `plan_max_age_minutes` — and **Check again** runs the
preset once more. Under the strip: **+ New version**, then every open draft with its state, its
age, how many fields you changed, whether a build exists and whether it has expired, then the live
version and the last 20 submitted ones.

**+ New version** asks for nothing but the names. Each store gets a checkbox and a field prefilled
with the next name — the plan's `next_version_hint`, or the live name with its last number bumped;
unticking a store leaves it out of the request, **Create** stays shut with the reason under the
field until a name looks like `major.minor.patch` and beats the live one, and a name an open draft
already carries comes back as a link to that draft. The two stores may take **different** names
(App Store 1.1.1 · Google Play 1.0.1) and rcm carries both to the end.

A draft has its own page, `#/store/<name>/v/<id>`: the two stores side by side, in the review
panel's group order, with every copy field **editable and prefilled from the previous version**. A
field says where its value came from — «same as the previous version», «your edit», «from the
file» — counts characters against the store's limit, gets a «changed» chip and a **Revert** as soon
as it differs, and saves itself 800 ms after you stop typing, sending only the keys that changed.
The badge reads «autosaved · 12s ago», or why the save failed with a **Save again** that resends
it; the text you typed stays on screen either way. A value over the limit is saved anyway and the
counter turns red — the store has the last word. Screenshots, the build, the release settings and
the review information are shown, not edited; rcm never touches screenshot files. Without an admin
token, or on a submitted or discarded draft, the page is read-only and one sentence says why.

That page ends in a **sheet**, the only one in the product, carrying the progress, what is still
missing, and the only **Submit for review** button there is. Collapsed it is one line: «3 left
before review · No build yet», «S5 scenario QA · stage 7 of 10 · 66% · elapsed 38m · finishes
21:40», «ready to submit · review plan 4m ago · build 181», «submitted 21:52 · waiting for review».
Expanded it adds the bar, the stage chips (`V S0…S8` when the profile names a driver, this round's
jobs when it does not), the basis in words, and two columns — **Left before review** and
**Different from the previous version** — where every line in the first names the place that fixes
it and goes there when clicked. The submit conditions live here too: the store checkboxes, the
managed-publishing box ticked for this submission and never remembered, and the build number,
**Auto** (the plan's own) or typed to match it exactly. A percentage appears only against a
denominator declared in advance; otherwise the bar is hatched and says so. Nothing goes live on
approval by itself: a release runs only when a person asks for it with the version, the build
number and a time — the version page's «Schedule go-live», open only once that store says
approved. An `unsafe_release_type` verdict raises a red banner that cannot be dismissed.

Drafts neither pile up nor vanish under you. One nobody edited is discarded after
`version_ttl_hours` (default 24) — through the store when the profile has a `version` preset,
inside rcm when it does not — while one you *did* edit is marked expired and waits for a person.
And a draft cannot be discarded while a review job, an upload job or a driver round is alive for
it; its row says which one holds it.

On the status screen, when the profile names a driver, the Build · upload row carries the round's
stepper S0–S8 read from the driver's own status lines (a Start form with version · Android track ·
dry-run when nothing runs, **Abort** while it runs, **Retry same version** after exit 1, «result
unknown — do not resubmit» after exit 3, store drift after exit 4); the S2 dialog asks for the
build number typed again before `confirm` goes out — or, with **Build number: Auto**, the server
confirms the plan's number by itself and the round does not stop — a **Rehearsal (no upload)**
button runs the upload preset in rehearsal mode (the real upload is the driver's S7, and there is
no upload button), and the Source row shows the mirror's last five commits, its tags and
«PR list: next».

### The Store tab: connecting a project

Beyond the queue, a repository can get a **Store tab**: fetch, store snapshot, gate, QA, upload,
submit for review, each a button over the project's *own* release scripts. rcm draws the JSON
those scripts write and runs the presets they declare; it never computes a build number or judges
QA. What a project must provide is written down in
[docs/release-contract.md](release-contract.md); the fastest way to provide it is the skills
rcm ships for a Claude Code session in that project:

```sh
rcm skills list                                   # the skills packaged with this rcm
rcm skills install --into ~/src/app               # copies them to ~/src/app/.claude/skills/
# in that project, in Claude Code:
/rcm-connect                                      # asks project · repo name · platforms · optional tiers
```

The skills write only into the project and never touch the live server file, secrets or the
stores. The same install brings **`rcm-ci-connect`**, which runs a repository's CI on the build
machine and posts a `rcm/ci` commit status ([Configuration](configuration.md#release-profile)).

### The Store tab: review state and going live

How a project connects to the Store tab is in
[connecting a project](#the-store-tab-connecting-a-project) above and in the
[release contract](release-contract.md). Two places in it matter once a build is in review.
The pictures below are drawn from sample data (an app called `app`, version 1.0.x).

![the review panel: each store's review state with the version, the build and the store's own word, the Check again button, and the go-live rule below](images/ui/store-review-status.png)

1. **Store review state**, read-only: each store's state in one of eight words (`unknown` for
   anything else), the version and build, and the store's own word beside it. The line above says
   how long ago it was read; once that is older than `plan_max_age_minutes` it asks you to check
   again before you act on it.
2. **Check again** runs the project's `status` preset once more.
3. **The rule**, in the panel: nothing goes live on approval by itself. A release runs only when a
   person asks for it with the version, the build number and a time. Google Play has no API to
   publish a held release, so the project's go-live script publishes through a browser or asks a
   person.
4. The same rule closes every Store screen.

![the version page's Schedule go-live area: both stores' state, the plan, the platform, the time, the typed build number, the Book go-live button, the booked list, and the rule below](images/ui/store-golive.png)

1. **Schedule go-live**, on the version page, opens only once a store says this version is approved,
   and only with an admin token. Its head repeats both stores' state.
2. Opening it runs a read-only **plan** first: which store approved which build. Nothing goes live
   from a plan.
3. **Platform**: only an approved store can be chosen, and **Both** only when both are.
4. **Now, or at a time** read in the server's timezone. A booked time waits for a lane up to its
   start deadline, then expires.
5. **The approved build number, typed by you.** It is never filled in, and it has to match the plan.
6. **Book go-live** (**Go live now** for Now) sends the request. The server checks the plan, its age
   and the number again ([going live](configuration.md#going-live-golive)).
7. **Booked and running** lists what is booked for this version, with **Cancel**.
8. The rule again, under the area.

### Making another machine the main

With an admin token, the **Connected machines** list of the Nearby tab can hand the coordinator
over to a worker that was connected with a pairing code. Each worker row has one of two things.
**Make this the main** starts the handover. A row without it says why: *this device cannot become
the main* because it was not paired with a code (it uses a hand-made token, so it cannot receive
the server's identity key), because its connection is down (you can pick it
once it is back), or because another handover or merge is already under way. A read-only token
sees none of this and the page asks the server nothing about it.

- **The dialog** asks the machine whether it can take over (*waiting for … to check*), then shows
  what it found: the size to move, the free space there, and — before the start button appears —
  everything that cannot run on the new main (presets, notifications, probes with their paths,
  and `public_url`). It says that the old main becomes a sub of the new one, that this main works
  as usual while it copies, and that new work waits while the running jobs finish and the last
  difference is moved. When scheduled jobs start within the hour it says they expire if the wait
  passes their start deadline of 15 minutes. **Start the handover** is sent once, however often it
  is pressed. **Close** before the start withdraws the offer. After the start the dialog shows
  the step (copying, waiting for running jobs, sealed) and a progress bar read every two seconds.
- **The band** above the summary is for everyone. While the main is being moved it says *Moving the
  main to …*; on the new main it says *Becoming the new main* until the old main confirms. When
  the old main cannot be reached, an admin also gets **Start without the old main**; it asks you to
  confirm that the old computer is off or gone, because the old main becomes a sub by itself when it
  sees this one running.
- **Cancel the handover** shows once the old main has sealed its database and the new one has not
  answered for over 120 seconds, or cannot be reached (often its firewall; press *Allow* on its
  screen or open the port). It asks first: if the new main already started as the main, there are
  two.
- **After the move** the old address answers with a short page that links to the new one. A page
  that was open on the old address says *The main moved to … — moving there* and goes there. The
  admin token travels in the address after `#/moved/`, which the browser does not send to any
  server, and the new page removes it from the address bar at once. It keeps the token this
  browser already uses on the new main when that one still works, and takes the moved one only when
  the browser has none or the new main refuses it.

### Another coordinator on the network

When the band above the summary says *Another coordinator, build-02, is on this network*, an admin
can press **Merge this main into build-02**. The dialog explains that this main finishes its own
queue first and joins the other one as a worker afterwards; new jobs are refused meanwhile, and
a scheduled job stops the merge (wait until it ran or remove it). Press **Cancel merge** in the
band to stop before the other main's admin approves. A red line means a server with this server's
own identity is on the network (a copied folder): this server paused itself, and **Resume**
appears once that server is gone. See [Two coordinators on one
network](operating.md#two-coordinators-on-one-network).

### The Nearby tab

With an admin token the header gains **Nearby** (`#/nearby`), even on a server with no Store and
no shelf. It finds machines on the same network that wait to be connected — a new machine where
someone ran `rcm setup --role worker --knock` (or `--role client`) — and connects one from the
browser. Above that it lists the machines that are already connected, and removes one when you ask.
Without an admin token the tab says why and shows the token button; it asks the server
nothing. If the server refuses the token on any of the tab's calls (401 or 403), the page drops it
as the other tabs do: the tab goes back to that reason, an open dialog closes and the tab stops
asking. A call that gets no answer ends after 10 seconds (list and window reads) or 30 seconds
(search, connect, cancel, remove); after three failed reads in a row the page waits twice as long
before each next read, up to a minute for a list and 30 seconds for a window.

- **Connected machines** is the first part of the tab: every worker and client that has a token,
  paired or made with `rcm token add`, read again every five seconds. A row has the name, the role,
  the pool (and the pool its token is for, when that is another one), the state, the numbers of
  the jobs it runs, when it was connected and when the server last heard from it. The states are
  the words of the queue page (idle, busy, down, held) and three more. *no registered service*
  means the server has no worker from this machine now: its service was never started, it has been
  silent for more than seven days, or it runs and the server refused to register it. The server
  cannot tell the three apart, so look at the service on that machine. *token revoked* and
  *removing* say what they are. The server keeps no state and no last contact of a client, so those
  are `—`, and its row shows the jobs it asked for. Admin tokens are not in the list; revoke one on
  the server with `rcm token revoke <name>`. When the list cannot be read there is one line that
  says so, with no old rows and no buttons; the search below goes on.
- A worker row has one **SSH** line, read from the coordinator separately from the list, so a failed
  read leaves the list as it is. It shows `ssh rcm-build-01` and says the key was checked on that
  computer (whether the coordinator can reach it is known at the first connection), or why SSH is
  not prepared there: the SSH server is off, it does not accept rcm's key (rcm does not change the
  settings of an SSH server a person turned on), WSL, an administrator account on Windows (its key
  can only be changed from an elevated window), a key file on Windows that other accounts can
  write, a data folder that is not the default, an unconfirmed home folder, an unusable key path, no ssh tools, or an alias name that was
  taken (then `ssh -F <data_dir>/ssh/config rcm-build-01`). A worker that was not paired has none.
  When the state cannot be read the line says **Could not read the SSH state**, never "not prepared".
- **Remove** opens a dialog that reads the list again first; until it has, it cannot be confirmed.
  It shows every job that would be cancelled — the ones the machine runs and the waiting ones that
  only this machine may run — and **Cancel them all and remove** cancels them, waits until they
  have closed, then revokes the token. The row says *removing* and what it waits for; the machine
  gets no new job meanwhile, and it cannot be undone. The dialog also says when
    - a job is out of reach of the cancel (the machine is silent, its token is already revoked, or
      an earlier process of that machine holds the job): the job closes as *lost* when its grace
      period ends, ten minutes unless the server is set otherwise, and only then the machine goes.
      A process may be left on that machine;
    - a group hold of that machine stays: check the machine, then `rcm release-hold <job>`;
    - it is the last worker of its pool: the jobs waiting there are not cancelled and wait until the
      pool has a worker again;
    - it is a client with unfinished jobs: they go on.

  To connect a machine under the same name again, turn on *Replace the token with this name* in
  the connect dialog. If the machine was connected again or got another job while the dialog was
  open, the machine that is there now is not removed: the dialog shows it and asks again. If it
  was connected again after the removal had begun, the jobs of the earlier connection may already
  be cancelled, and the dialog says so. When the answer is lost, the page reads the list and says
  what it sees there (removed, removing, not removed yet) or, when it cannot read that either,
  that it does not know.
- **Search** asks the network for about three seconds. While it runs the button is disabled and the
  status reads *Searching…*; then it shows how many machines are listed. A search that could not
  send (for example macOS refused Local Network access) says *Search failed* with the reason and a
  hint — it is never drawn as 0 machines, and an empty list under a failed search gets no
  *no machine* line or empty-list hints. When the server's list limits left answers out, a short
  line beside the status says how many (a count of answers, not of machines).
- **Each machine** shows its name (cut to one line; the whole name is in the tooltip), a short tag,
  its address, OS, rcm version, the role it asks for, how it was seen (*mDNS only (not confirmed)*
  until the machine itself asks this server), when it was first and last seen, and — if its name,
  OS, version, role or address changed since its first request — a *changed since its first
  request* badge. A missing value is `—`. **Hide here** hides a row in this browser only.
- **An empty list** says what to check: the same network, `--knock` running on the machine, and
  that WSL2's default NAT network does not pass multicast, so there the machine needs
  `--server <this server's URL>`. When this server does not advertise, that line comes first.
- **Connect** opens a dialog: role, pool (worker only), token name, *replace* when a token with
  that name exists, and the **code shown on the machine's screen** (`ABCDE-FGHJK`). A code of the
  wrong shape is not sent. The code leaves the input box the moment it is sent and is kept nowhere
  — not in the page, the address or the browser's storage. If the page was opened over plain HTTP
  on a LAN address, the dialog warns that the code and the admin token cross the network in plain
  text; open it on the coordinator or through its Tailscale address. If the row changed since its
  first request, the dialog warns at the top: check the name and the tag on the machine's screen.
  Nothing is refused for it. While the dialog is open it follows that row when the list is read
  again: the warning updates, and if the machine left the list the dialog says so. Leaving the tab
  (Back, another tab) closes the dialog and clears the code.
- **The window** you opened shows under the search line: waiting for the machine, then *Connected*
  or why it closed (cancelled, expired, too many wrong codes, the machine reported a different code).
  **Cancel** closes it. The page does not show *waiting* for what it cannot vouch for: when the
  server no longer lists the window (it restarted), or the page's clock is past the window's expiry,
  it says so and stops asking; when the window cannot be read, it says the state is unknown and
  reads again. A state the page does not know is shown as unknown and read again, not as closed.
  Once a window is used, closed or gone, a late answer never turns it back into waiting. **Cancel**
  is there only while the window is open. A code that the server refused (the dialog stays open) is
  gone from the box too; type it again to resend. A connect that gets no answer (the 30-second
  limit, a network error), a server error without a reason or a success answer without a window id
  (a proxy's page) may still have opened the window, so the page reads the server's windows once
  before it says anything. Only a window of that machine and kind opened after this request counts
  (by the server's clock, a few seconds of slack); an older window of the same machine does not.
  When such a window is there, the page follows it and its line says the answer came late; when
  there is none, the dialog says the server lists no such window yet and names
  `rcm pair --cancel --<kind>` in case it opens late; when the windows cannot be read, or the
  page cannot tell new from old (its clock offset to the server is unknown), it says it does not
  know and names `rcm pair --cancel --<kind>`, in the dialog or, when you closed the dialog
  meanwhile, as a line under the windows. An answer that comes after you closed the dialog or
  opened another machine's leaves the open dialog alone. When the page loses its admin token it
  forgets the windows it followed, so a new token does not bring their lines back. A worker window
  and a client window can be open at once (one per kind); each has its own line and its own
  **Cancel**. The page reads its windows every two seconds while the tab is shown, not while the
  browser tab is hidden or updates are paused, and not from another tab of the page; coming back
  resumes it.
- **Computers that looked for this server** lists the addresses that asked the network for this
  server (`rcm discover`, `server = "auto"`), how often and when last. It is kept in memory and
  cleared on restart, and a source address can be forged. When nothing is recorded it says *Not
  recorded* — advertising is off or the responder is not running.

## 11. A second machine

One build machine is a queue of one. A second computer — a MacBook in the office, a Linux box —
joins as a **worker**: it takes jobs from the same queue, and nothing changes for the sessions.

Pair it, so no token is copied by hand. On the build machine, with an admin token in `RCM_TOKEN`
(`rcm token add ops --admin` makes one), open a pairing window. It prints a one-time code, the URL
to use and when the code expires (10 minutes), then waits until the code is used. On the new
machine, install rcm (0.8.0 or newer follows the server's version by itself, as a session does; an
older one must be the same release as the server), then type the code when setup asks for it:

```sh
rcm pair --worker --pool default                                 # on the build machine
rcm setup --role worker --pair --server <URL rcm pair printed>   # on the new machine
rcm worker --check               # server identity · server · token · how many presets it can run
```

`rcm pair` finds the server through this machine's `client.toml`. If the build machine has none, it
stops with exit 2; add `--server http://127.0.0.1:8787`.

setup writes `worker.toml` (mode 600) with the token, a pairing secret and the window's pool, and
a service file next to it, then prints the lines that install and start the service. Both sides
say when it worked: `rcm pair` prints who paired from where, and setup prints
`paired with <URL> as '<name>' · pool default · N presets can come here · …`. From then on the
worker checks that the server is the coordinator it paired with before it sends its token
([pairing and the server's identity](operating.md#pairing-and-the-servers-identity)).

Or turn it around and let the coordinator connect the new machine from its web page. On the new
machine:

```sh
rcm setup --role worker --knock                                   # on the same network
rcm setup --role worker --knock --server http://macmini.local:8787  # elsewhere, or under WSL2
```

The machine prints a one-time code and a six-character tag, then waits. On the coordinator's web
page, with an admin token, open the **Nearby** tab and find the row with that name and tag
(press **Search** if it is not listed yet). Press **Connect**, choose the role, pool and name, and
type the code. The code never crosses the network between the machine and the coordinator: the
machine sends only proofs made from it, and it saves `worker.toml` only when the coordinator's
answer proves the code again. The machine then prints the same `paired with …` line as above.
Without `--server` the machine announces itself on the local network and asks the coordinators it
finds there, so on a network you do not trust pass `--server`. Details are in
[Letting the coordinator connect this machine](configuration.md#letting-the-coordinator-connect-this-machine---knock)
and [The Nearby tab](#the-nearby-tab).

**Leave out the role and the server, and the machine looks for the coordinator first.** With
neither `--role` nor `--server` (`rcm setup`, `rcm setup --knock` or `--pair`), setup searches the
network before it asks anything:

- **One coordinator answers.** The machine uses it without asking. Its screen gets one more line
  above the code: `coordinator: <name> <address> (the only one that answered)`. The request goes to
  that coordinator and to no other. The machine asks to be a worker; the Nearby tab still lets
  you choose worker or client. There are no other questions: the machine asks for one lane
  (`--lanes` still works) and the service gets its default name. A plain `rcm setup` in a
  terminal takes the same path as `--knock`. Without a terminal (or with `--yes`) it takes that
  path too: the code goes to stdout and the coordinator's web page connects the machine.
  `--pair` has no code to show, so without a terminal it reads the code the coordinator printed
  (`rcm pair`) from stdin.
- **Several answer.** Setup lists them, one line each (`1) <name>  <address>  rcm <version>`), and
  asks `number, r to search again, or an address`. Nothing is sent to any of them until you answer.
  Two machines that share a name and port but not a host name are two lines. `r` searches again,
  and an address you type is used like `--server`. If more than 64 answered, a last line says how
  many are not listed. Without a terminal, or with `--yes`, there is no one to choose, so setup
  stops with exit 2 and sends nothing.
- **Nobody answers.** When the search ran cleanly and nobody answered, this machine becomes the
  main without a question, with or without a terminal. Setup writes what
  `--role coordinator-worker --bind 0.0.0.0 --advertise` writes and says, once the files are
  written, that a coordinator which is switched off, has `advertise = false`, listens only on
  Tailscale, is on another subnet or is behind a VPN does not answer, and how to undo it. Setup
  searches once more right before it writes; a coordinator that has shown up by then is used
  instead and nothing is written.
- **The search is blocked** (on macOS, Local Network permission is missing, or a coordinator
  answered earlier and then did not). That is never read as nobody. Setup waits 10 seconds and
  searches again, twice; if it is still blocked it says why and asks for the role, with no
  default answer (with no terminal it stops with exit 2). A machine that already has settings,
  inside WSL, on Windows and on any system but macOS and Linux also asks. A run with `--knock`
  or `--pair` searches the same way but never becomes the main.

A config file that is already there, or a Python without `hashlib.scrypt`, stops setup before it
asks you to choose. Setup does not search at all when this machine is already a coordinator (a
`server.toml` is in the default config folder, even one that cannot be read; `--config` does not
change that) or when you gave a flag only a coordinator
uses (`--port`, `--bind`, `--data-dir`, `--advertise`). It never makes a machine the main on its
own when the machine already has a worker or client config (also one that `--config` names, a
broken link, or `RCM_TOKEN` and the like), has an rcm service installed, has port 8787 in use, or
when you gave `--pool`, `--lanes` or `--by`. A name or address that a computer on the
network sends is shown with control and invisible characters removed. An address that nobody can
be reached at (`0.0.0.0`, a multicast or broadcast address, `localhost`, a loopback address from
another computer) is ignored, whether it comes as an address record or as the server's host name.
With `--role` or `--server`, setup does not search.

Without pairing, make a worker token on the build machine. It is printed once, followed by the line
to type on the new machine:

```sh
rcm token add mbp --worker
```

`rcm setup --role worker --server http://macmini.local:8787 --pool default --lanes 1 --yes` then
writes `worker.toml` with that URL and the service file, and prints the lines that install and
start it. Put the token into that `worker.toml` as `token = "…"` before you start it, since a
service does not see the `RCM_WORKER_TOKEN` of your shell. `rcm init worker` on its own writes an
unfinished template (`server = "auto"` and no pairing secret, which `rcm worker` refuses): pair
the machine, or write the URL into it.

`rcm doctor --role worker` lists each preset that would come to this machine as `ready`,
`needs check` or `missing`, with the install line from the coordinator's `[[tools]]`, and exits 1
when no preset would come here at all. Mind the pool: `rcm pair --worker` without `--pool` binds
the token to `default`, `rcm init worker` without `--pool` names the pool after the host, and a
worker outside a preset's pool gets only `placement = "any-capable"` presets.

Once its service runs, the worker measures its own environment and reports it. When the server
is upgraded, a running worker sees the new version in its next heartbeat, finishes the jobs it
has without taking new ones, and starts the server's version in the same process. A worker that
starts asks the server first and, if the versions differ, starts the server's version the same
way. If the server refuses its registration for the version, it follows then too, or stops with
exit 2 and says why, and the service starts it again. `RCM_CLIENT_VERSION=installed` (or `rcm worker --no-follow`)
keeps the installed version
([remote workers](operating.md#remote-workers)). Back on any
session, `rcm machines` shows every machine, the tool versions it found and how many presets it
can run — and for the rest, why not (`18 fvm missing`).

A worker can also run on `rcmw`, an experimental worker written in Rust
(`implementation = "rust"` in `worker.toml`):
[the Rust worker](operating.md#the-rust-worker-experimental).

Which jobs it takes depends on the preset. A preset tied to a pool runs only there; a preset with
`placement = "any-capable"` runs on any machine that has its tools
([Which machine runs a job](configuration.md#which-machine-runs-a-job)). A preset with
no placement written stays at home until you switch its repository on in the machines section
("Send to other machines too"); then proven machines take it
([details](configuration.md#presets-with-no-placement-written)). Two waiting reasons are
new, and both are about a machine, not your code:

- **`no capable machine — mbp: fvm missing · mac2-worker: down`** — no machine can run this preset
  right now; each one says why. `rcm run` printed the same line when you submitted. The job stays
  queued with no ETA and starts by itself once a machine is fixed: install the tool and the worker
  reports again within `probe_interval_seconds` (10 minutes), or restart the worker to report at
  once.
- **`check failed — mbp: sim-check failed #3620`** — the preset needs a check (a project script
  that proves the machine works) and it failed on that machine after its environment changed.
  `rcm machines --machine mbp` shows what changed (`xcode 26.5 → 27.2`) and `rcm logs 3620` why
  the check failed. Fix the machine, then `rcm recheck mbp sim-check` (admin), or press
  **Recheck** in the web page's machines table. A machine is named by its worker token name; the
  build machine's own lanes are `@local`. `check pending` means the check
  is running right now, or about to; wait for it. A check that was cut off — the worker
  restarted in the middle — is not run again by itself: the row says `sim-check #3621 did not
  finish — recheck` under `check failed`, and `rcm recheck` is the way out.

**Is a tool at the coordinator's version?** The web page's machines table puts a small tag next to
a tool's value when a preset that machine can take needs that tool: `same as coordinator`,
`differs from coordinator` (hover over it for both values), or `not compared` (hover for the
reason: the coordinator has no value of its own, or the tool failed on that machine). A tool that
is not there keeps the word `missing` and gets no tag, and a tool no preset of that machine needs
gets none either. On the machine itself, `rcm doctor --role worker --json` lists what differs in
`to_install` and what could not be compared in `versions_unknown`; neither changes the exit code.
[Matching the coordinator's versions](configuration.md#matching-the-coordinators-versions) has the
rules.

## 12. What to do next

- Write the preset your team actually needs: [Configuration](configuration.md). A project's presets
  can live in their own file that `server.toml` brings in with `include`
  ([presets in their own file](configuration.md#presets-in-their-own-file-include)).
- Change a preset without a restart: edit the file, run `rcm reload --dry-run` to see which presets
  and which keys would change (names only, never values), then `rcm reload` to apply it
  ([change a preset without a restart](operating.md#change-a-preset-without-a-restart)).
- Run two jobs at once. Set `[server] lanes = 2` — lane 2 only picks up work while the machine has
  CPU to spare, so it is safe to try. If the queue says `held by load`, that is the machine telling
  you it is full: [Parallel lanes](configuration.md#parallel-lanes-without-overloading-the-machine).
- Make your script print step markers, so the queue shows progress instead of a spinner. Inside a
  long step, `::rcm::progress::<done>/<total>::<unit>::<state>` draws a bar
  ([progress inside a step](configuration.md#progress-inside-a-step)).
- Wrap `rcm run` in your CI script and branch on the exit code. `examples/session/ci-gate.sh` is a
  working example.
- Keep the server alive across reboots, and read the security notes before you open it to a
  network: [Operating the build machine](operating.md).
