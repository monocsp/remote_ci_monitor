<h1 align="center">remote_ci_monitor</h1>

<p align="center">
  <b>Turn the build machine your team already owns into a CI queue.</b><br>
  Send your working tree from your laptop, watch the queue, get an exit code back.
</p>

<p align="center">
  <a href="https://github.com/monocsp/remote_ci_monitor/releases/latest"><img alt="Latest release" src="https://img.shields.io/github/v/release/monocsp/remote_ci_monitor?sort=semver"></a>
  <img alt="Python 3.11.4+" src="https://img.shields.io/badge/python-3.11.4%2B-blue">
  <img alt="Runtime dependencies: none" src="https://img.shields.io/badge/runtime%20deps-0-success">
  <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/github/license/monocsp/remote_ci_monitor"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#quick-start">Quick start</a> ·
  <a href="#set-it-up-for-your-team">Team setup</a> ·
  <a href="#everyday-commands">Commands</a> ·
  <a href="#troubleshooting">Troubleshooting</a> ·
  <a href="#documentation">Docs</a><br>
  <b>English</b> · <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <img src="https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/docs/images/ui/hero-queue.png" alt="The web queue: one job running with its steps, one waiting with an ETA, and the build machine's load above them" width="820">
</p>

## Why rcm

When several people share one build machine, they queue by hand: who is running what, is it stuck
or just slow, did it pass? `rcm` answers that with one command and one web page.

- **Tests what is on your disk.** `rcm run` sends your working tree, uncommitted changes included.
  No commit, no push.
- **One exit code.** Your script gets 0 for passed and 1 for failed. When rcm cannot know, it says
  *unknown* (3) instead of guessing.
- **A queue with finish times.** Everyone sees what is running, what waits, and when it should end.
- **Nothing else to run.** One Python package with no dependencies is both the server and the
  client. No GitHub, no Docker, no database server.
- **Grows with you.** Add a second machine and it takes jobs from the same queue.

The build machine runs macOS, Linux or Windows 11. A Windows 11 computer can send jobs, run them as a
worker, and be the main itself ([on Windows itself](docs/usage.md#windows)), or join as a worker
[inside WSL](docs/usage.md#windows-wsl).

Status: **v1.0.1**. What changed is in the [changelog](CHANGELOG.md).

## How it works

```mermaid
flowchart LR
  subgraph M["build machine: rcm serve"]
    Q["queue"] --> L["lane: runs the preset"]
  end
  A["your laptop: rcm run test"] -- working tree --> Q
  B["a teammate: rcm run test"] -- working tree --> Q
  P["browser"] -. watches .-> Q
  W["more machines: rcm worker"] -- takes jobs --> Q
```

1. The build machine runs `rcm serve`. Its config lists **presets**: the named commands it may run.
2. You run `rcm run <preset>` in a project folder. rcm uploads the files the server does not have
   yet and puts a **job** in the queue.
3. A free **lane** (one job at a time) runs the preset on your files, in a folder of its own.
4. You see the steps as they happen, then the result as an exit code.

### The pieces, in three pictures

One computer runs `rcm serve` and is the **main**: it keeps the queue in SQLite, serves the web
page and announces itself on the LAN. Laptops send jobs to it, and paired workers on macOS, Linux,
WSL or Windows (Python `rcm worker` or the Rust `rcmw`) take jobs from it.

![The main computer runs rcm serve with its HTTP API, web page, SQLite store and mDNS. Laptops and browsers talk to it, and paired workers claim jobs from it](https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/docs/images/architecture/overview.png)

A job skips the queue when the same preset already passed on the same source. Otherwise the main
decides which computer should finish it first, and that computer claims and runs it.

![A job goes from rcm run to upload, a reuse check, the queue, placement, a claim by a lane or worker, the run and an exit code of 0, 1 or 3](https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/docs/images/architecture/job-life.png)

A new computer joins with a one-line install and a code typed on the main's web page. Later, any
paired worker can become the main from the same page; the old main becomes a worker.

![A new computer installs, finds the main on the LAN and is paired by a code. Then Make main moves the data to it, and the old main becomes a worker while everyone follows the new address](https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/docs/images/architecture/handover.png)

The pictures are generated from code: see [Diagrams](docs/documentation.md#diagrams).

## Install

Install the same package on the build machine and on every computer that sends jobs. It needs
Python **3.11.4 or newer** and git.

```sh
pipx install git+https://github.com/monocsp/remote_ci_monitor
rcm version
```

The [one-line installer](docs/usage.md#one-line-install-macos-and-linux) for a computer that joins a main computer asks for the administrator password once, and with it also turns on that computer's SSH server (keys only) when it is off, so the main computer can reach it with `ssh rcm-<name>`.

<details>
<summary>No <code>pipx</code> yet, or <code>rcm: command not found</code>?</summary>

- macOS: `brew install pipx && pipx ensurepath`
- Ubuntu 24.04 or newer, also in WSL: `sudo apt install pipx && pipx ensurepath`
- Windows 11: follow [Windows](docs/usage.md#windows). The quick start below uses macOS and Linux
  commands; on Windows the installer sets the computer up as the main or as a worker.

Then open a new shell. `rcm: command not found` right after installing has the same fix: run
`pipx ensurepath` and open a new shell.

If your system's Python is older than 3.11.4 (Debian 12, Ubuntu 22.04), install
[uv](https://docs.astral.sh/uv/), which brings its own Python:
`uv tool install --python 3.12 git+https://github.com/monocsp/remote_ci_monitor`.

</details>

## Quick start

Try it on one computer first. It takes five minutes and two terminals, and nothing keeps running
after you press Ctrl-C.

> [!WARNING]
> **If this machine already runs rcm as a service, do not run these commands.** They use the same
> config file and database. Follow
> [a test install next to one that runs](docs/usage.md#a-test-install-next-to-one-that-runs)
> instead.

**Terminal 1: the server**

<!-- every `rcm …` line between smoke:begin and smoke:end is executed by scripts/smoke_install.sh — keep them in sync -->
<!-- smoke:begin -->
```sh
rcm init server            # writes ~/.config/rcm/server.toml
rcm token add laptop       # prints a token once — copy it
rcm serve                  # http://127.0.0.1:8787 · Ctrl-C stops it
```
<!-- smoke:end -->

**Terminal 2: send a job**

<!-- smoke:begin -->
```sh
mkdir -p ~/rcm-try && cd ~/rcm-try                # rcm run uploads the folder you are in
rcm init client --server http://127.0.0.1:8787    # writes ~/.config/rcm/client.toml
export RCM_TOKEN=<the token from terminal 1>
rcm check                                         # no row may say FAIL (warn is fine)
rcm run ok                                        # your first job
rcm top                                           # the queue, in the terminal
```
<!-- smoke:end -->

`ok` is a harmless preset the config ships with. `rcm run` shows progress and then the result, and
exits 0:

```text
submitted job #1 · http://127.0.0.1:8787/#/jobs/1
#1 succeeded
```

After that it prints the whole result as one line of JSON, for scripts. Now open
<http://127.0.0.1:8787> to see the same job in the browser. The page starts in Korean; press **EN**
at the top for English. Next:
[write your own preset](#write-your-own-preset), or [set it up for your team](#set-it-up-for-your-team).

## Set it up for your team

`rcm setup` writes the config for each machine's role, and a service file for every role except
`client`. It starts nothing by itself; it prints the lines for you to run.

> [!NOTE]
> On a computer where you did the quick start, stop that `rcm serve`, open a new terminal, and add
> `--force config` to the `rcm setup` line. It replaces the config file of the trial, so copy your
> own presets out first. On the build machine also add `--reuse-data-dir`.

**1. The build machine.** It keeps the queue and runs the jobs.

```sh
rcm setup --role coordinator-worker --bind 0.0.0.0 --yes
```

Run the lines it prints under `next —`; they install and start the service. `--bind 0.0.0.0` lets
other computers connect, and also lets anyone on that network read the queue. If you use Tailscale,
give the machine's Tailscale address instead, and use that address in place of `127.0.0.1` below.

**2. Each laptop.** Pairing hands over the token, so nobody copies it.

```sh
# on the build machine: an admin token, then a one-time code
export RCM_TOKEN=$(rcm token add ops --admin)
rcm pair --client --server http://127.0.0.1:8787

# on the laptop: run the line it printed, and type the code when asked
rcm setup --role client --pair --server <the URL it printed>
rcm check
```

**3. Another build machine, when one is not enough.** It joins the same queue.

```sh
# on the build machine, in the terminal that has the admin token
rcm pair --worker --server http://127.0.0.1:8787

# on the new machine: type the code, then run the lines under `next —`
rcm setup --role worker --pair --lanes 1 --server <the URL it printed>
```

| role | what that machine does |
|---|---|
| `client` | sends jobs and reads the results |
| `worker` | runs jobs from another machine's queue |
| `coordinator-worker` | keeps the queue and runs jobs |
| `coordinator` | keeps the queue and runs nothing itself |

Every step with its explanation, and how to undo it, is in
[Getting started](docs/usage.md#getting-started-pick-a-role-and-set-it-up). `rcm doctor` tells you
what a machine can build and what is missing.

## Everyday commands

Run them in your project folder. `test` stands for one of your presets and `12` for a job number.

| you want to | command |
|---|---|
| see what you can run | `rcm presets` |
| know how long it would take, without sending it | `rcm eta test` |
| run it and wait for the result | `rcm run test` |
| give it an input | `rcm run test -f scope=fast` |
| send it and leave | `rcm run test --no-wait` |
| come back to it | `rcm wait --job 12` |
| watch the whole queue | `rcm top --watch 5` |
| list your jobs | `rcm jobs --mine` |
| read a log | `rcm logs 12` (`--follow` while it runs) |
| stop a job | `rcm cancel 12` |
| get the files it made | `rcm run test --fetch-artifacts` (the preset must list them in [`artifacts`](docs/configuration.md#getting-files-back-out-of-a-job)) |
| run it later today | `rcm run test --at 23:00` or `--in 90m` |

- **Ctrl-C does not stop the job.** It only stops waiting. `rcm wait --job 12` picks it up again.
- **What is uploaded:** files git tracks and new files that are not ignored. Add patterns to
  `.rcmignore` to leave more out. The copy on the build machine has no `.git`.
- **Two people, same files, same preset and inputs:** while the first job waits or runs, the second
  person joins it instead of running it twice.

Every command and option: [Command reference](docs/commands.md).

## Write your own preset

A preset is a command the server is allowed to run. Add one to `~/.config/rcm/server.toml` on the
build machine:

```toml
[[presets]]
name = "test"
argv = ["bash", "scripts/ci.sh"]   # runs in the root of the uploaded folder
timeout_seconds = 1200             # stopped after 20 minutes
expected_seconds = 300             # the first ETA; real runs replace it

[[presets.inputs]]                 # optional: rcm run test -f scope=fast
name = "scope"
type = "choice"
choices = ["full", "fast"]
default = "full"
```

Then stop `rcm serve` and start it again. If jobs are running, use `rcm reload` instead, because a
restart loses the jobs running on that machine. `rcm reload` needs an admin token
(`rcm token add ops --admin` on the build machine).

Save the script in your project, here as `scripts/ci.sh`. It is an ordinary script. It reads inputs
from the environment, and can print markers so that people see steps instead of a spinner:

```sh
#!/usr/bin/env bash
set -e
echo "::rcm::steps::2"             # how many steps there are
echo "::rcm::step::lint"           # a step starts
make lint
echo "::rcm::step::unit tests"
make test SCOPE="$RCM_INPUT_SCOPE" # the input named scope
echo "::rcm::summary::all green"   # one line shown next to the result
```

While it runs, `rcm run test` shows those steps:

```text
#2 running · step 2/2 unit tests · elapsed 2s · eta 07:42
#2 succeeded · all green
```

Deploys from a pushed branch, files to bring back, priorities, notifications and everything else a
preset can do: [Configuration](docs/configuration.md).

## The web page

Open `http://<build-machine>:8787` in any browser, phone included. There is nothing to install.
The page starts in Korean; press **EN** at the top for English, and the browser remembers it.

- **Queue**: what is running and waiting, its steps and finish time, and why a job is not moving.
- **Your jobs**: press **add token** and paste yours to see your logs and cancel your jobs.
- **Needs a look**: only what someone has to act on, worst first.
- **Host**: CPU, memory, disk and GPU of each machine.
- **Nearby**: lists the connected machines, removes one, and connects a new one from the browser.
  It appears once you add an admin token.

If it loses the server, the page says so and marks the numbers as old. If it does not open from
another computer, see [Troubleshooting](#troubleshooting). Each screen, explained with pictures:
[The web page](docs/usage.md#10-the-web-page). A project can also run its app store releases from a
[Store tab](docs/usage.md#the-store-tab-connecting-a-project).

## Exit codes

`rcm run` and `rcm wait` end with the job's result, so a script can branch on it:

| code | meaning | what to do |
|---|---|---|
| 0 | passed | — |
| 1 | failed | `rcm logs 12` |
| 2 | cancelled, over its time limit, or never accepted | read the message |
| 3 | **unknown**: rcm lost contact or stopped waiting | not a failure — look with `rcm jobs` |

```sh
rcm run test
case $? in
  0) echo "safe to merge" ;;
  1) echo "tests failed"; exit 1 ;;
  *) echo "no verdict — look before you retry"; exit 1 ;;
esac
```

Two more codes appear only if you ask for them. `rcm run --fetch-artifacts` ends with 5 when the job
passed but its files did not all arrive, and `rcm wait --return-on-action` ends with 4 when the job
needs a person. The exact rules are in [Exit codes](docs/commands.md#exit-codes), and
[`ci-gate.sh`](examples/session/ci-gate.sh) is a complete wrapper script.

## Troubleshooting

Start with `rcm check`. It tests each link in turn and names the one that is broken.

| what you see | why, and what to do |
|---|---|
| `FAIL  token` in `rcm check` | This computer has no valid token. Pair it ([step 2](#set-it-up-for-your-team)) or set `RCM_TOKEN`. |
| `cannot reach http://…` | The server is off, or listens only on its own machine. Set `bind = "0.0.0.0"` in `server.toml` and restart it. On macOS, allow Python through the firewall. |
| `this server listens on 127.0.0.1 only` from `rcm pair` | Same cause: other computers cannot reach it yet. Set `bind` first. |
| `FAIL  storage` in `rcm check` | The build machine is short of disk space, and rcm cannot free enough by itself. The row says why. |
| `several rcm servers on this network` | Pick one: put its address in `~/.config/rcm/client.toml` as `server = "http://…"`. |
| A job waits with `no capable machine` | No machine can run that preset: a tool is missing, or a check failed. `rcm machines` says which. |
| A tool is missing only when rcm runs the script | A service starts with a short `PATH`. Set `PATH` in the preset's [`[presets.env]`](docs/configuration.md#required-tools). |
| Exit code 3 | rcm lost contact; the job may still be running. Look with `rcm jobs`, then `rcm wait --job 12`. |

## Security

- **Treat a token like a login to the build machine.** The server runs only its presets, but a preset
  usually runs a script from the folder that was sent, so whoever holds a token can run code there.
  Give tokens only to people you trust with that machine, and run rcm as a separate OS user without
  sudo.
- **End a token** with `rcm token revoke laptop` on the build machine. The server stores only a hash
  of each token.
- **Reading is open by default.** Anyone who can reach the port sees the queue (names, branches,
  inputs, one-line summaries) and the files of jobs sent with `--keep`. A job's log needs the token
  of someone who sent or joined it, or an admin token.
- **There is no TLS.** The server listens on `127.0.0.1` until you change it. Between machines, use
  Tailscale or a TLS proxy, and do not put it on the public internet. Behind TLS,
  `read_auth = "basic"` makes reading need a token too.
- **Keep secrets in files on the build machine**, never in the folder you send.

The full list: [Security notes](docs/operating.md#security-notes).

## Documentation

| I want to… | read |
|---|---|
| follow every step with screenshots | [Usage guide](docs/usage.md) |
| look up a command, an option or an exit code | [Command reference](docs/commands.md) |
| write presets and change settings | [Configuration](docs/configuration.md) |
| run it as a service, upgrade it, back it up, use Docker | [Operating the build machine](docs/operating.md) |
| connect an app's store releases | [Release contract](docs/release-contract.md) |
| see what changed | [Changelog](CHANGELOG.md) |

## Contributing

Bug reports and pull requests are welcome. Branch from `dev` and open the pull request against
`dev`. The checks and house rules are in [CONTRIBUTING.md](CONTRIBUTING.md).

## License

[MIT](LICENSE)
