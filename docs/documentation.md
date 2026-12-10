# Documentation rules

Who reads what, where it goes, and what a pull request has to update. The layout follows what
widely used CLI projects converged on (ripgrep, bat, ruff, uv, httpie: a short front door plus
deeper files) and the changelog follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## The map

| file | audience | rule |
|---|---|---|
| `README.md` | someone deciding whether to use this, then using it for the first time | the front door: what it is, how it works, install, the shortest first run, the daily commands, where to go next. The step-by-step first setup lives in `docs/usage.md` «Getting started», not here |
| `README.ko.md` | the same, in Korean | a **mirror** of `README.md`: same sections in the same order, with the headings in Korean |
| `docs/commands.md` · `docs/commands.ko.md` | someone looking up a command, an option or an exit code | every command with all its options, and the exact exit code rules. The README keeps only the short tables |
| `docs/usage.md` · `docs/usage.ko.md` | a new user doing it for the first time | «Getting started» first (pick a role, set up one machine, add machines, a test install next to one that runs, undo), then the numbered walkthrough with annotated screenshots |
| `docs/configuration.md` | someone writing `server.toml` | every key and preset feature, with examples |
| `docs/operating.md` | whoever runs the build machine | service files, Docker, upgrades, security, the manual check |
| `CHANGELOG.md` | someone upgrading | every user-visible change, newest first |
| `CONTRIBUTING.md` | someone sending a patch | development, house rules, branches, releasing |
| `PLAN.md` (Korean) | the maintainers | scope and decisions. Not a user document |

English is canonical. Korean exists for `README.ko.md`, `docs/usage.ko.md` and
`docs/commands.ko.md` only, and they are updated **in the same pull request** as their English original — a stale translation is worse than
none. Everything else stays English, per the house rule in `CONTRIBUTING.md`.

## README

- Header first: name, one-line claim, badges, a nav line, the language switcher, then one
  screenshot. Somebody who reads only the first screen should know what this is and whether it
  fits.
- One picture and four steps say how it works; install and the first commands follow at once. Every
  longer explanation is a link.
- The blocks between `<!-- smoke:begin -->` and `<!-- smoke:end -->` are executed by
  `scripts/smoke_install.sh` in CI. Change a command there and change the script with it.
- Link to the deeper document instead of inlining it. If a section grows past a screen, it belongs
  in `docs/`.
- It is written for someone who has never seen rcm, in the order they need it: why, how it works,
  install, «Quick start» on one computer, «Set it up for your team», the everyday commands, a first
  preset. No milestone codes, no option lists, no rules about rare cases.
- «Quick start» warns a machine that already runs rcm as a service before its first command and
  links the test install. «Set it up for your team» keeps the role table, the shortest path and the
  link to the usage guide's «Getting started». The steps themselves live there, in both languages.
- Example output is copied from a real run, never made up.
- Keep it under 400 lines. The 30 widely used projects surveyed in December 2026 had a median of
  225 lines.
- Images live in `docs/images/ui/` and are referenced from the READMEs by their full
  `raw.githubusercontent.com` URL, so they also render on PyPI. Documents under `docs/` use
  relative paths. Every image gets alt text that says what it shows.

## CHANGELOG

- One `## [Unreleased]` section on top, and every user-visible pull request adds its entry there,
  in that pull request — never assembled from git log at release time.
- Versions are `## [0.2.2] - 2026-09-08` (ISO date), newest first, with a compare link at the
  bottom of the file. The project follows SemVer.
- Group entries under `### Added` · `### Changed` · `### Deprecated` · `### Removed` ·
  `### Fixed` · `### Security`. When a release breaks something, `### Breaking changes` goes first
  and says what to do about it.
- Every entry ends with its pull request link: `([#40](https://github.com/monocsp/remote_ci_monitor/pull/40))`.
- Write what a user sees, not what the diff did. "Discovery failures now say why" beats "refactor
  `_send`".
- The status document has its own `schema_version`: adding a key is free, removing or redefining
  one bumps it and is stated in the entry.
- The GitHub release body is the changelog section, verbatim. `release.yml` does this — do not
  maintain a second text.

## Screenshots

Both usage guides share one set of annotated images in `docs/images/ui/`, so a number in a
screenshot means the same thing in Korean and in English.

```sh
pip install -e ".[docs]"                          # Pillow; Chrome must be installed
python tools/screenshots/capture.py all           # throwaway server + jobs → raw screenshots
python tools/screenshots/build.py                 # red boxes and numbers → docs/images/ui/
```

- `capture.py` fixes the host name to `macmini` and rewrites paths, ports, LAN addresses and
  tokens, so no machine of yours ends up in a public image. Check the result before committing it
  anyway.
- `RCM_SHOT_ADVERTISE=1` makes the throwaway server advertise itself so `rcm discover` can be
  captured for real. Only use it on a network where no other rcm server is running.
- The numbers in `build.py` are the ①②③ of the usage guides. Change a number and change both
  guides.
- Keep each image under 400 KB; `build.py` fails if one is bigger.

## Diagrams

The architecture pictures in both READMEs live in `docs/images/architecture/` and are drawn from
code by `tools/diagrams/architecture.py`, with [Diagrams](https://github.com/mingrammer/diagrams)
(diagram as code; Graphviz renders the PNG). It is not a dependency of rcm, so use a throwaway
virtual environment:

```sh
brew install graphviz                             # Linux: apt install graphviz
python3.11 -m venv /tmp/diagvenv && /tmp/diagvenv/bin/pip install diagrams
/tmp/diagvenv/bin/python tools/diagrams/architecture.py   # → docs/images/architecture/*.png
```

- Change the picture by changing the code, and commit the script and the PNGs together.
- Labels are English and use generic names (`build-01`, the main computer); never a real host
  name, address or user name.
- Attach an image with the standard Markdown syntax and alt text that says what it shows. The
  READMEs use the full URL, as for screenshots:
  `![The life of a job](https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/docs/images/architecture/job-life.png)`.
  A document under `docs/` uses a relative path: `![The life of a job](images/architecture/job-life.png)`.

## What a pull request updates

1. The changelog entry under `[Unreleased]`, with the pull request link.
2. The document that owns the subject (the map above), and its Korean mirror if it has one.
3. The screenshots, when the UI in them changed.
4. `examples/server.toml` when a config key was added — the doc-lock tests check that it is there,
   commented or live.

`pytest tests/test_docs_m5*.py tests/test_examples.py` locks this wording: it fails when a feature
exists but the documentation does not mention it. Those tests read a **set** of documents, not just
the README, so moving text between them is fine as long as it still exists.
