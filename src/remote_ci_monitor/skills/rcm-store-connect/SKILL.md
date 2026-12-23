---
name: rcm-store-connect
description: Connect a project to the rcm Store tab at the required tier — the release profile block for server.toml, the secrets list, the presets (plan / upload / review, plus version for «new version» from the web, status for both stores' review state and golive for going live when a person asks) and six script skeletons that honour the artifact contract, each with a --selftest. Use it inside the project that ships to the stores, once per repository, before /rcm-gate-connect, /rcm-qa-connect or /rcm-release-driver; re-run it to verify (it never overwrites an owner-edited file without --force).
---

# rcm-store-connect

The Store tab draws files and runs presets; it does not know this project. This skill gives it the
four things `docs/release-contract.md` asks for (profile, presets, artifact files, markers) as
**skeletons with a working contract**: the scripts already parse rcm's inputs, print the markers,
write the JSON files with the required fields, exit with the documented codes, and refuse to write
a document that would lie. The store calls themselves are `# TODO(project):` blocks the owner fills.

Everything below runs from the project root. `SKILL_DIR` is the folder holding this file
(`<project>/.claude/skills/rcm-store-connect`); the templates are in `$SKILL_DIR/templates/`.

## When to use

- The project should appear in the Store tab and has no `[repos.<name>.release]` profile yet.
- The project already has release scripts, but no `plan.json` / `upload.json` / `review-plan.json`
  / `review.json` writers, no `::rcm::step::` markers, or no presets for the three roles.
- A re-run to check the state or resume: files the skill wrote earlier are rewritten, owner-edited
  files are reported, the selftests and `rcm check` run again, and a fresh section is appended.

Not for: the CI gate (`/rcm-gate-connect`), device QA (`/rcm-qa-connect`), the S0–S8 driver
(`/rcm-release-driver`), or dev distribution. Those are optional tiers; the tab opens without them.

## Inputs it asks for

If `docs/rcm-connect.md` already exists with the header `# rcm connect — <repo>` and its answer
lines (`/rcm-connect` writes them), take the answers from there and ask nothing. Otherwise ask
only what detection (Step 1) could not answer, and state the default with each question.

| # | Question | Default (from detection) |
|---|---|---|
| 1 | Repository name — the `name` of the `[[repos]]` entry in the rcm server's `server.toml` | the `repo = "…"` value of an existing rcm presets file in the project; else the project folder name |
| 2 | Platforms shipped: `ios,android`, `ios` or `android` | `ios,android` when `ios/` and `android/` (or `*.xcodeproj` and `build.gradle*`) both exist; else the one that exists |
| 3 | Name of the environment variable the jobs receive the secrets folder in (`^[A-Z][A-Z0-9_]*$`) | `<REPO>_SECRETS`, repo upper-cased, `-` → `_` |
| 4 | Path of the rcm server's `server.toml` to verify against, or `skip` | `~/.config/rcm/server.toml` when it exists; else `skip` (the two TOML files are handed to the server owner) |

`--force` in the request ("/rcm-store-connect --force") overwrites every file that differs;
`FORCE_FILES="path1 path2"` overwrites only those. Files the skill itself wrote earlier are
rewritten without either (see Step 3). Nothing else is asked: the build number, the tag and the
store credentials are never inputs of this skill.

## What it creates

| Path (relative to the project) | Why |
|---|---|
| `scripts/release/rcm_contract.py` | stdlib-only helper: `write <kind>` builds + validates + atomically writes each artifact; `validate <kind> --file` exits 1 on a missing / ill-typed field; `--selftest` proves poisoned documents are rejected |
| `scripts/release/release_plan.sh` | role `plan`: read-only store snapshot → `plan.json` (n = store max + 1, or null with blockers) plus the two **live version names** — `store.asc_live` (App Store) and `store.play.production_name` (Play) — and the optional `next_version_hint: {ios, android}` |
| `scripts/release/release_upload.sh` | role `upload`: rehearsal by default; real upload only with the N a human typed; `platform_build_name` gives each store its own version name when `RCM_INPUT_BUILD_NAME_ANDROID` differs |
| `scripts/release/release_review.sh` | role `review`: review plan by default; submit only with the typed N; Android only with the per-submission managed-publishing statement; `RCM_INPUT_LISTING_JSON` (the copy edited in the web UI) → `listing.json`, handed to the hook, echoed in the preview; `platform_build_name` gives each store its own version name |
| `scripts/release/release_version.sh` | role `version` (optional, «new version» from the web): `mode=prefill` by default reads the live listing into `prefill.json` (falls back to the `store/` files); `create` makes the App Store version and records the Android name → `version.json`; `delete` drops an editable version (submitted → exit 4) |
| `scripts/release/release_status.sh` | role `status` (optional): reads both stores' review state into `status.json` (eight `state` words, the store's own word in `raw_state`); read-only, any client token may run it from any machine |
| `scripts/release/release_golive.sh` | role `golive` (optional): `mode=plan` by default reads approval and the approved build into `golive-plan.json` and exits 0 whatever the answer; `mode=release` — sent only by rcm's go-live route, for the build a person typed — asks App Store Connect to release and publishes on Play through the project's browser automation → `golive.json`. Not approved → 2 (never 75); a lost Play sign-in → `::rcm::action::login::` and 75 at once |
| `scripts/rcm/presets.release.toml` | the presets `release-plan`, `release-upload`, `release-review`, `release-version`, `release-status`, `release-golive` with exactly the inputs rcm sends (`listing_json` and `build_name_android` on upload / review, `build_name_android` on golive), `source_modes = ["git_ref"]`, `repo`, `artifacts`, `artifacts_on = "always"`; `release-golive` also `priority = "high"`, `start_deadline_seconds = 3600`, `concurrency_group = "store-browser-<repo>"` and `[presets.retry]` (exit 75 again every 600 s, 12 attempts) |
| `scripts/rcm/profile.release.toml` | the `[repos.<repo>.release]` block: roles → presets (`version`, `status` and `golive` included), `version_ttl_hours`, `secrets_dir_env`, the secrets list (names and kinds only) |
| `scripts/rcm/rcm_candidate.py` | stdlib-only merger: writes a candidate `server.toml` (profile block after the right `[[repos]]` entry, presets appended, same-name presets replaced) and, with `--check`, runs `rcm check` on it; when the server's `server.toml` has `include = [...]` and an included file has the presets file's name (or `--into` names one), the presets go into a copy of that file and the candidate is a folder (`server.toml` + that file); reads its defaults from the `docs/rcm-connect.md` header; `--selftest` |
| `docs/rcm-connect.md` (created or section appended) | the answers in its header and, per skill, what was created / still to fill in / verified — `/rcm-connect` and the other skills read it |
| `.gitignore` (two lines, if missing) | `build/.rcm-release/` and `__pycache__/` — artifacts, store snapshots and bytecode never enter git |

Every file the skill writes carries `# generated by rcm-store-connect` in its first five lines;
that marker is how a re-run tells its own output from an owner's file.

Two project-side files are shared by every `rcm-*-connect` skill and exist once:
`scripts/rcm/presets.release.toml` holds **all** rcm presets of the project in one file (this skill
adds the store roles; gate / qa / driver skills append theirs), and
`scripts/rcm/profile.release.toml` holds the **whole** `[repos.<repo>.release]` block, including the
optional roles other skills add later. If the project already keeps rcm presets in another TOML file
(Step 1 finds it), that file plays the presets role — its path goes into the header's
`presets_file:` line and the three presets are appended to it — and `scripts/release` becomes
whatever folder already holds the release scripts.

`docs/rcm-connect.md` starts with exactly this header, which the other skills read instead of
re-asking (kept as-is when the file already has it; `tiers:` lists the optional tiers connected so
far, `none` at first):

```markdown
# rcm connect — <repo>

repo: <name>
platforms: <ios,android|ios|android>
server_toml: <path or skip>
secrets_env: <VAR>
presets_file: <scripts/rcm/presets.release.toml or the existing presets file>
tiers: <comma list or none>
```

## What the human still fills in

Explicit, never silently stubbed — the untouched skeletons run and produce an honest **blocked**
result (`B-TODO`, `not_implemented`), never a fake number or a fake `ready`:

1. `release_plan.sh` → `store_snapshot()`: print one JSON object `{max_build, first_release, store,
   blockers, warnings}` read from App Store Connect / Google Play with the credentials in
   `$<secrets_env>`. Read-only. Put **both live version names** in `store` while you are reading
   the stores anyway — `asc_live` (the live `appStoreVersion.versionString`) and
   `play.production_name` (the `versionName` of the release on the production track, not the
   `versionCode`). rcm has no other source for them: without `play.production_name` it never
   learns the Android live name, so the «new version» dialog's Android hint and the version
   list's Play column stay empty. The optional `next_version_hint: {ios, android}` overrides
   rcm's «bump the last number» guess where the project numbers its releases differently.
2. `release_upload.sh` → `store_max_build()` (the same number, read-only) and `store_upload PLATFORM
   N BUILD_NAME TRACK` (build + upload one platform; must not release, promote or roll out).
3. `release_review.sh` → `store_review_observe BUILD_NAME` (`{n, ios{verdict,state},
   android{verdict,state}, auto_release}`), `listing_lines preview|diff` (optional), and
   `store_submit PLATFORM N BUILD_NAME LISTING PHASED LISTING_FILE` (submit for review; manual
   release always). `LISTING_FILE`, when not empty, is the web-edited copy (`listing.json`) and
   wins over `store/`; `store_upload … LISTING_FILE` gets the same file.
4. `release_version.sh` → `store_prefill` (the live listing as the `prefill.json` object; until
   then the `store/<platform>/<locale>/<key>.txt` fallback is used), `store_version_create
   IOS_VERSION ANDROID_VERSION` (create the App Store version; exit 3 when an editable one of that
   name exists; Android is a name only) and `store_version_delete ASC_VERSION_ID` (editable
   versions only; submitted → exit 4). Skip the file when the header says `version: no`.
5. `release_status.sh` → `store_status BUILD_NAME`: both stores' review state as one JSON object,
   the store's own word mapped onto the eight `state` words (`approved` once review approved it).
   Read-only.
6. `release_golive.sh` → `store_approval PLATFORM VERSION_NAME` (read-only: approved, the approved
   build, `stage` waiting / in_progress / live), `store_ios_release VERSION_NAME BUILD` (App Store
   Connect release request) and `store_android_publish VERSION_NAME VERSION_CODE` (Play has no API
   for a held release: open the dedicated Chrome profile kept next to the secrets, check the
   sign-in — answer `needs_login` at once when it is gone, never wait — press publish, and record
   the press only after the screen confirms publishing started). Whether it went live is read back
   through the store API. The project also needs a **sign-in preset** that opens that Chrome
   profile on the build machine for a person (screen sharing) and uses the same
   `concurrency_group` as `release-golive` (`store-browser-<repo>`), so two Chromes never open one
   profile.
7. `profile.release.toml` → the secrets list: keep the names the scripts really read; delete the
   group of a platform the project does not ship; add `GH_TOKEN` / `review_information` only if used.
8. `server.toml` on the rcm server → put the profile block directly under the project's
   `[[repos]]` entry and the presets among `[[presets]]` (`rcm_candidate.py --out` produces the
   exact file); restart the server; open the Store tab Settings and enter the secrets there (they
   never go into git or the profile). When `server.toml` brings the presets in with `include`
   (rcm 0.6.0+), the presets belong in that included file instead: `rcm_candidate.py --out
   <folder>` writes both files, and copying them into place then `rcm reload --dry-run` →
   `rcm reload` applies them without a restart.
9. The `[[repos]]` entry itself, if the server does not have one yet (`name`, `url`).

Where an existing lane or script already does a store read or upload (Step 1 lists them), the
TODO body is usually one call to it.

## Steps

Each step names the file it touches and the check that proves it. Stop and report at the first
failed check; do not paper over it. Run the snippets in **bash** (zsh aborts on unmatched globs).

1. **Detect what exists** (read-only). Run and keep the output for the report:
   ```sh
   X="--exclude-dir=.claude --exclude-dir=.git --exclude-dir=node_modules --exclude-dir=build"
   ls -d ios android *.xcodeproj 2>/dev/null; ls build.gradle build.gradle.kts android/build.gradle* 2>/dev/null
   grep -rl $X --include='*.toml' '^\[\[presets\]\]' .                          # existing rcm presets file → reuse its repo = and its path
   ls scripts/release/*.sh scripts/*.sh 2>/dev/null | grep -Ev '/[^/]*ci[^/]*\.sh$'   # existing release scripts (the CI gate script is not one)
   grep -n 'lane :' fastlane/Fastfile 2>/dev/null | grep -Ei 'upload|beta|deliver|supply|submit|release|build'   # lanes that already talk to the store
   grep -rn $X '::rcm::step::' --include='*.sh' --include='*.py' . | head        # scripts that already speak rcm markers
   grep -rlE $X 'plan\.json|upload\.json|review(-plan)?\.json' --include='*.sh' --include='*.py' .   # existing artifact writers
   grep -rhoE $X 'ASC_[A-Z_]+|APP_STORE_CONNECT_[A-Z_]+|PLAY_[A-Z_]+|[A-Z_]*KEYSTORE[A-Z_]*|[A-Z_]*SERVICE_ACCOUNT[A-Z_]*|[A-Z_]*KEY_ALIAS[A-Z_]*' fastlane scripts android 2>/dev/null | sort -u   # credential names already in use
   grep -rl $X '^# generated by rcm-store-connect' scripts docs 2>/dev/null       # files this skill wrote before (resume)
   grep -A30 '^## rcm-store-connect' docs/rcm-connect.md 2>/dev/null | grep '^Created:'   # what a previous run says it created
   git check-ignore -q build/.rcm-release/plan.json && echo ignored || echo not-ignored
   ```
   Decide: `scripts_dir` (prefer the folder holding a skill-owned file, else the folder with the
   most release-script hits, else `scripts/release`),
   `presets_file` (an existing rcm presets file or `scripts/rcm/presets.release.toml`), the
   platform default, and `OWNED` = the files the last two greps name (skill-owned: rewritten in
   Step 3 even without `--force`). Check: a findings table is printed before anything is written;
   every existing script that already writes an artifact or lane that touches a store is named in
   it; nothing under `.claude/` appears in it.
2. **Ask** the questions of the table above (or read the header). Check: the answers are echoed
   back as `REPO`, `PLATFORMS`, `SECRETS_ENV`, `SERVER_TOML`; `SECRETS_ENV` matches
   `^[A-Z][A-Z0-9_]*$`; `REPO` has no spaces; `PLATFORMS` is one of `ios,android` / `ios` /
   `android`.
3. **Install the scripts** into `$scripts_dir` from `$SKILL_DIR/templates/`, filling placeholders.
   **Adopt before installing**: a destination that exists, is not skill-owned, and already meets
   the role's contract — its `--selftest` exits 0 with a `selftest (PASS|ok)` last line, *or* a
   read-only run writes the contract file and `rcm_candidate.py`/`validate` accepts it — is the
   project's real implementation. Record it as `kept — real implementation` in the report and
   skip the template for that role; it is never `differs`, never a stop, never replaced. When
   every role is adopted, `rcm_contract.py` is not installed either (nothing would call it).
   **Adopt-existing rule for `listing_json`**: an adopted `review` / `upload` script gets only the
   `listing_json` handling added, in place — read `RCM_INPUT_LISTING_JSON`, when not empty write
   it to `$WORK/listing.json` and hand that path to the store call (its fields win over `store/`),
   and in `mode=plan` echo its fields into `review-plan.json.listing.preview` as
   `<platform>.<key>: <value>` lines (the template's `listing_file_lines` / `read_listing_json`
   are the reference). Nothing else in the adopted script changes; without the handling the
   preset's `listing_json` input is still declared (so `rcm check` is quiet) but the edited copy
   never reaches the store — say so in the report.
   **Adopt-existing rule for `build_name_android`**: the same, for the two store version names —
   read `RCM_INPUT_BUILD_NAME_ANDROID` (default empty, refuse anything but `X.Y.Z` or empty) and
   give the Android store call that name instead of `RCM_INPUT_BUILD_NAME` when it is not empty
   (the template's `platform_build_name` is the reference). Without the handling, a round with two
   different names would go up under one — say so in the report.
   Run every python snippet in this skill with `python3 -B` so no `__pycache__` is left behind.
   ```sh
   case "$PLATFORMS" in ios,android) PLATFORM_DEFAULT=both;; ios|android) PLATFORM_DEFAULT=$PLATFORMS;; esac
   fill() { sed -e "s|{{repo}}|$REPO|g" -e "s|{{secrets_env}}|$SECRETS_ENV|g" \
                -e "s|{{scripts_dir}}|$scripts_dir|g" -e "s|{{platform_default}}|$PLATFORM_DEFAULT|g" "$1"; }
   owned() {  # skill-owned: carries the marker, or was listed under Created: of an earlier section, or named in OWNED
     head -5 "$1" 2>/dev/null | grep -q '^# generated by rcm-store-connect' && return 0
     case " ${OWNED:-} " in *" $1 "*) return 0;; esac; return 1
   }
   install_file() {  # $1 template · $2 destination — kept / written / rewritten / differs
     if [ -e "$2" ] && fill "$1" | cmp -s - "$2"; then echo "kept      $2"; return; fi
     if [ -e "$2" ]; then
       case " ${FORCE_FILES:-} " in *" $2 "*) FORCE=1;; esac
       if ! owned "$2" && [ "${FORCE:-0}" != 1 ]; then echo "differs   $2 — owner-edited; re-run with --force or FORCE_FILES=\"$2\" (a .bak is kept)"; return; fi
       cp "$2" "$2.bak"; fill "$1" > "$2"; echo "rewritten $2 (was skill-owned or forced; .bak kept)"; return
     fi
     mkdir -p "$(dirname "$2")"; fill "$1" > "$2"; echo "written   $2"
   }
   VERSION_ROLE="$(grep -m1 '^version: ' docs/rcm-connect.md 2>/dev/null | cut -d' ' -f2)"; VERSION_ROLE="${VERSION_ROLE:-yes}"   # header line; missing = yes
   for f in rcm_contract.py release_plan.sh release_upload.sh release_review.sh release_status.sh release_golive.sh; do install_file "$SKILL_DIR/templates/$f" "$scripts_dir/$f"; done
   [ "$VERSION_ROLE" = no ] || install_file "$SKILL_DIR/templates/release_version.sh" "$scripts_dir/release_version.sh"
   install_file "$SKILL_DIR/templates/rcm_candidate.py" scripts/rcm/rcm_candidate.py
   chmod +x "$scripts_dir"/release_*.sh "$scripts_dir/rcm_contract.py" scripts/rcm/rcm_candidate.py
   ```
   Placeholders: `{{repo}}` = answer 1 · `{{secrets_env}}` = answer 3 · `{{scripts_dir}}` = the
   folder chosen in Step 1 · `{{platform_default}}` = answer 2 mapped as above (`ios,android` →
   `both`, the preset's `platform` choice). Check: `grep -l '{{' "$scripts_dir"/release_*.sh
   "$scripts_dir"/*.py scripts/rcm/rcm_candidate.py` prints nothing; `bash -n` passes on the six
   scripts (five with `version: no`); `python3 -m py_compile` passes on `rcm_contract.py` and `scripts/rcm/rcm_candidate.py`;
   no line says `differs` (or the owner has decided about each one).
4. **Run the selftests** — they need no store, no secrets and no network. A stub that merely exits
   0 must not pass, so test the exit code **and** the PASS line:
   ```sh
   fails=0
   for cmd in "python3 $scripts_dir/rcm_contract.py" "python3 scripts/rcm/rcm_candidate.py" \
              "bash $scripts_dir/release_plan.sh" "bash $scripts_dir/release_upload.sh" "bash $scripts_dir/release_review.sh" \
              "bash $scripts_dir/release_status.sh" "bash $scripts_dir/release_golive.sh" \
              $([ "$VERSION_ROLE" = no ] || echo "bash $scripts_dir/release_version.sh"); do
     out="$($cmd --selftest 2>&1)"; rc=$?
     if [ "$rc" = 0 ] && printf '%s\n' "$out" | tail -1 | grep -Eq 'selftest (PASS|ok)'; then echo "PASS  $cmd"; else echo "FAIL  $cmd (rc=$rc)"; printf '%s\n' "$out" | tail -5; fails=$((fails+1)); fi
   done; echo "selftests failed: $fails"
   ```
   Check: `selftests failed: 0` and eight `PASS` lines (seven with `version: no`). They prove: a
   poisoned store answer ends red with `n = null` (never a fake number), the default modes call no
   store, `mode=upload` / `mode=submit` without a typed N exit 2 before any store call, a mismatch
   exits 3, drift 4, an unconfirmed Android submission is skipped and the run is partial (6), an
   observed `auto_release` blocks everything, `listing_json` becomes `listing.json` and reaches the
   hook (and the preview), `release_version.sh` prefills from `store/` files when the store is not
   readable, creates only by name, exits 3 on an existing version and 4 on a submitted one,
   `release_status.sh` writes nothing when a store cannot be read, `release_golive.sh` plan exits 0
   with Android not approved (the answer is in the file), release exits 2 — never 75 — for a build
   that is not approved and 3 for a wrong number without calling a release hook, and a lost sign-in
   prints the action marker and exits 75 at once without a sleep, and the merger shows `FAIL
   server config` rows.
5. **Write the presets** from `$SKILL_DIR/templates/presets.release.toml` through `fill` into
   `$presets_file`:
   - new file → `install_file`;
   - existing presets file → for each of the six `[[presets]]` groups (five with `version: no` —
     drop the `release-version` group from the filled template first): append it when no preset
     of that name exists; when one exists and **passes the invariants below** (the inputs rcm
     sends are declared, the irreversible `mode` is not the default, no input that goes live on
     approval by itself) it is the project's real preset — record `kept — real implementation` and
     continue.
     A kept `release-review` / `release-upload` preset that lacks the `listing_json` or the
     `build_name_android` input gets that `[[presets.inputs]]` entry appended (string, default
     `""`) — `rcm check` warns until it is there;
     when one exists, differs and fails an invariant, print `differs   <name> in $presets_file`
     with the old block and **stop** unless `--force` / `FORCE_FILES` names the file — then back
     the file up to `.bak` and replace the group with the merger's semantics:
     ```sh
     fill "$SKILL_DIR/templates/presets.release.toml" > /tmp/rcm-store-presets.toml
     cp "$presets_file" "$presets_file.bak"
     python3 -c 'import sys; sys.path.insert(0, "scripts/rcm"); import rcm_candidate as c
     old = open(sys.argv[1]).read(); new = open(sys.argv[2]).read()
     open(sys.argv[1], "w").write(c.merge(old, "-", None, new, None))' "$presets_file" /tmp/rcm-store-presets.toml
     ```
     Leaving a required-tier preset stale is never an option: the run ends red until it is
     resolved.
   Check:
   ```sh
   python3 - "$presets_file" <<'PY'
   import sys, tomllib
   d = tomllib.load(open(sys.argv[1], "rb"))
   names = [p["name"] for p in d["presets"]]
   assert len(names) == len(set(names)), f"duplicate preset names: {names}"
   for want in ("release-plan", "release-upload", "release-review"):
       assert want in names, f"{want} missing"
   for p in d["presets"]:
       inputs = {i["name"]: i for i in p.get("inputs", [])}
       for i in inputs.values():
           if i.get("type") == "choice" and "default" in i:
               assert i["default"] in i["choices"], f"{p['name']}.{i['name']}: default {i['default']!r} not in {i['choices']}"
       if p["name"] == "release-upload": assert inputs["mode"]["default"] == "rehearsal", inputs["mode"]
       if p["name"] == "release-review": assert inputs["mode"]["default"] == "plan", inputs["mode"]
       if p["name"] in ("release-upload", "release-review"):
           for want in ("listing_json", "build_name_android"):
               assert want in inputs, f"{p['name']} lacks {want}"
       if p["name"] == "release-version":
           assert inputs["mode"]["default"] == "prefill", inputs["mode"]
           assert {"ios_version", "android_version", "asc_version_id"} <= set(inputs), inputs.keys()
       if p["name"] == "release-status":
           assert "build_name" in inputs, inputs.keys()
       if p["name"] == "release-golive":
           assert inputs["mode"]["default"] == "plan", inputs["mode"]
           assert {"build_name", "build_name_android", "confirm_build_number", "platform"} <= set(inputs), inputs.keys()
           assert p.get("concurrency_group"), "release-golive needs the browser concurrency_group"
   print("presets ok:", names)
   PY
   grep -nEi 'automatic_release|rollout|auto_release|promote' "$presets_file" && echo "FAIL: an input that goes live on approval" || echo ok
   ```
   The first prints `presets ok` (every `platform` default is inside its choices, irreversible
   modes are not defaults, `listing_json` and `build_name_android` are declared, `release-version`
   defaults to `prefill`, `release-golive` defaults to `plan` and has its group); the second prints
   `ok`.
6. **Write the profile** from `$SKILL_DIR/templates/profile.toml` through `fill` into
   `scripts/rcm/profile.release.toml` (`install_file`). Then edit the secrets list: delete the iOS
   group when `PLATFORMS = android`, the Android group when `PLATFORMS = ios`; rename entries to
   the credential names Step 1 found the project already uses (one entry per file the scripts will
   read from the secrets folder). With `version: no`, delete the `version = "release-version"`
   line (the role is optional; without it «new version» in the web UI starts from the `store/`
   files and never touches the store). `version_ttl_hours` stays at 24 unless the owner says
   otherwise. Check:
   ```sh
   python3 - "$REPO" scripts/rcm/profile.release.toml <<'PY'
   import sys, tomllib
   repo, path = sys.argv[1:3]
   d = tomllib.load(open(path, "rb"))["repos"][repo]["release"]
   names = [s["name"] for s in d.get("secrets", [])]
   assert len(names) == len(set(names)), f"duplicate secret names: {names}"
   for role, want in (("plan", "release-plan"), ("upload", "release-upload"), ("review", "release-review")):
       assert d["presets"].get(role) == want, (role, d["presets"])
   assert d["presets"].get("version") in (None, "release-version"), d["presets"]
   assert d["presets"].get("status") in (None, "release-status"), d["presets"]
   assert d["presets"].get("golive") in (None, "release-golive"), d["presets"]
   assert isinstance(d.get("version_ttl_hours", 24), int) and d.get("version_ttl_hours", 24) >= 1, d.get("version_ttl_hours")
   assert names and d.get("secrets_dir_env"), "secrets listed but secrets_dir_env empty (or no secrets at all)"
   print("profile ok:", len(names), "secrets, secrets_dir_env =", d["secrets_dir_env"], "version =", d["presets"].get("version"))
   PY
   ```
7. **Ignore the artifacts folder** (`.gitignore`), guarded so a re-run adds nothing twice. The
   folder is the one the `plan` preset's first `artifacts` glob points at (`build/.rcm-release/`
   for the skeleton; a project's real preset may say otherwise), and nothing is added when git
   already ignores it:
   ```sh
   art_dir="$(python3 -B - "$presets_file" <<'PY'
   import sys, tomllib
   for p in tomllib.load(open(sys.argv[1], "rb")).get("presets", []):
       if p.get("name") == "release-plan" and p.get("artifacts"):
           print(p["artifacts"][0].split("*")[0].rsplit("/", 1)[0] + "/"); break
   PY
   )"; art_dir="${art_dir:-build/.rcm-release/}"
   for line in "$art_dir" '__pycache__/'; do git check-ignore -q "${line}x" 2>/dev/null || grep -qxF "$line" .gitignore 2>/dev/null || echo "$line" >> .gitignore; done
   git check-ignore -q "${art_dir}plan.json" && echo ignored
   ```
   Check: prints `ignored`; the folder line appears at most once in `.gitignore`.
8. **`rcm check`** on a candidate copy of the server config, through the installed merger (the
   live `server.toml` is only read; the candidate lands in a temp dir unless `--out` is given).
   Use the **same `rcm` the server runs** — `RCM=<path>` when it is not the first on PATH; the
   merger prints the binary and version it calls:
   ```sh
   python3 scripts/rcm/rcm_candidate.py --server "$SERVER_TOML" --repo "$REPO" \
       --presets "$presets_file" --profile scripts/rcm/profile.release.toml --check
   ```
   It inserts the profile block right after the `[[repos]]` entry named `$REPO` (creating the entry
   with `url` from `git remote get-url origin` when the server file has none), appends the presets
   (replacing any same-name `[[presets]]`), prints the candidate path, then runs
   `rcm check --config <candidate> --server http://127.0.0.1:9 --token none` and prints the rows.
   **When `server.toml` starts with `include = [...]`** and one included file has the same file
   name as `$presets_file` (or `--into <entry>` names one), the presets are merged into a copy of
   that included file instead (its comments and other presets kept), `server.toml` only gets the
   profile, and the candidate is a folder holding both (`--out` names a new or empty folder — it
   never overwrites a file; the other include entries become absolute paths so the check reads
   the same files). Reading `include` needs Python 3.11+; an older `python3` stops and says so. A preset name that
   is also in `server.toml` or in another included file stops it with both file names — move or
   rename one. stdout is still the candidate `server.toml` path; stderr lists the two `cp` lines
   and `rcm reload --dry-run` → `rcm reload`. `--check` refuses an `rcm` older than 0.6.0 there,
   because it does not know `include`. When no included file has the presets file's name the
   presets are pasted into `server.toml` as before; if that collides with an included file the
   error ends with a `--into <entry>` hint.
   Rows that fail only because of the dummy server (`server`, `client`, `token`, a `presets` row
   that cannot reach it) are hidden; `server config` is always shown. Exit is 1 when any shown row
   is `FAIL` **or no `release <repo>` row appears**. Check: exit 0 and the `release <repo>` row is
   `ok` or `warn` with every warning one of `secrets dir … does not exist yet` / `<role> not
   configured` — the secrets-dir warning always fires on a candidate, because the folder lives next
   to the real config. A `has no listing_json input` or `has no build_name_android input` warning
   means Step 5 left an adopted preset without that input — add it. A `FAIL` names the rule broken (duplicate preset, default outside
   choices, missing input, irreversible default, a `version` preset whose `mode` does not default
   to `prefill`) — fix the file it names and repeat. When
   `SERVER_TOML = skip`, record "not verified — server.toml not reachable from here" instead and
   hand `scripts/rcm/profile.release.toml` + `$presets_file` to the server owner with the
   instructions from «What the human still fills in» 7 (they run the same command on the server
   with `--out` to produce the file to move into place).
9. **Read-only plan run**, twice. Skip the run (and say so in the report) when the script's own
   preflight needs a network identity before it reads the secrets folder — a `gh api` or store
   call at the top; its `--selftest` is the evidence then. Otherwise:
   - locally, on the untouched skeleton, to prove the contract end to end without a store:
     ```sh
     d="$(mktemp -d)"; env "$SECRETS_ENV=$d" RCM_INPUT_BUILD_NAME=0.0.1 RELEASE_WORK="$d/work" bash "$scripts_dir/release_plan.sh"; echo "exit $?"
     python3 "$scripts_dir/rcm_contract.py" validate plan --file "$d/work/plan.json"
     ```
     Check: markers `::rcm::steps::3`, three `::rcm::step::` lines and a final `::rcm::summary::`
     appear; exit is 1; `validate` prints `plan: ok`; the file has `n: null` and a `B-TODO` blocker.
   - through rcm, once the profile is on the server and `store_snapshot()` is filled (this may be
     later — say so): `rcm run release-plan --ref <default_branch> -f build_name=<X.Y.Z> --fetch-artifacts`
     and then `validate plan --file build/.rcm-release/plan.json`. Check: exit 0 with an integer
     `n`, or exit 1 with blockers that name a real store condition. Also check the two live
     version **names** are there, because nothing else fails when they are missing:
     ```sh
     python3 -c 'import json,sys; d=json.load(open(sys.argv[1])); s=d.get("store") or {}; print("asc_live:", s.get("asc_live"), "· play.production_name:", (s.get("play") or {}).get("production_name"), "· hint:", d.get("next_version_hint"))' build/.rcm-release/plan.json
     ```
     Both names must be the version names the stores really show (`1.1.0`, not a build number,
     not `None`). A missing `play.production_name` is the whole Android side of the version page
     going blank — go back to Step «What the human still fills in» 1. `next_version_hint` may be
     `None`: rcm then bumps the last number of each name itself. Never run `release-upload`
     with `mode=upload`, `release-review` with `mode=submit` or `release-golive` with
     `mode=release` from this skill (rcm refuses the last one outside its go-live route anyway).
10. **Record** in `docs/rcm-connect.md`. If the file is missing, create it with the header shown
    under «What it creates» — all six lines, `tiers: none` — filled from Step 2 and Step 1
    (`presets_file`). If it exists with that header, keep every line but fix the presets line:
    replace `presets_file: pending` with the real `$presets_file`, and when an older header lacks
    `presets_file:` / `tiers:` insert `presets_file: <path>` and `tiers: none` right after the
    `secrets_env:` line:
    ```sh
    f=docs/rcm-connect.md
    grep -q '^presets_file: ' "$f" || sed -i.bak "/^secrets_env: /a\\
    presets_file: $presets_file" "$f"
    grep -q '^tiers: ' "$f" || sed -i.bak "/^presets_file: /a\\
    tiers: none" "$f"
    sed -i.bak "s|^presets_file: pending$|presets_file: $presets_file|" "$f"; rm -f "$f.bak"
    ```
    Then append:
    ```markdown
    ## rcm-store-connect — <YYYY-MM-DD>
    Created: <one line per file: written / rewritten / kept / differs>
    You must fill in: <the numbered items of «What the human still fills in» that still apply>
    Verified: <selftests PASS ×8 (×7 with version: no)> · <rcm check release <repo>: ok|warn (<warnings>)|not verified> · <local plan run: exit 1, B-TODO> · <rcm plan run: n=<N>, live names <asc_live>/<play.production_name> | pending>
    ```
    Check: `head -1 docs/rcm-connect.md` is `# rcm connect — <repo>`; the six `repo:` /
    `platforms:` / `server_toml:` / `secrets_env:` / `presets_file:` / `tiers:` lines are present;
    `presets_file:` is not `pending`; the section is the last one in the file and each of its
    three lists is non-empty.
    Do not commit; tell the owner which files to commit (never the secrets folder or `build/`).

## Going live from a project skill

This skill never goes live, but the project's own release skill may ask for a release later. Going
live takes an admin token or a client token the owner granted release for that repository
(`rcm token grant <name> release --repo <repo>` on the server). A project skill finds out first,
before it asks anyone for a build number, by reading `can_release` from the plan:

```sh
rcm release golive <repo> --build-name <x> --platform both --plan --json
```

- `true` — this token can go live for the repository. Show the plan, ask a person for the approved
  build number and send the release.
- `false` — say "this computer cannot go live for <repo>" before asking for any number, and show
  why from `can_release_why`: `release_grant_required` means the owner grants it on the server,
  `role_not_configured` means the server's release profile must be fixed first.
- `null` — an older rcm server that does not say. Ask and send as before, and show the server's
  refusal as it is.

## Done means

- `rcm_candidate.py … --check` exits 0 and shows `release <repo>` as `ok` or `warn` with only the
  "secrets dir does not exist yet" / "not configured" warnings (or the report says exactly why it
  could not be run here).
- `rcm_contract.py --selftest`, `rcm_candidate.py --selftest` and the six script `--selftest`
  runs (five with `version: no`) all exit 0 **and** print their PASS line in this project.
- The local read-only plan run left a `plan.json` that `validate plan` accepts, with `n: null`
  and a `B-TODO` blocker (or, after the owner filled the TODO, an integer `n` via `rcm run`).
- `docs/rcm-connect.md` has the `# rcm connect — <repo>` header with the six answer lines and
  the `## rcm-store-connect — <date>` section with all three lists.
- No owner-edited file was overwritten without `--force` / `FORCE_FILES`; every `differs` line was
  reported; every skill-owned file was rewritten with a `.bak`.

## Never

- **Nothing goes live on approval by itself. A release runs only when a person asks for it with
  the version, the build number and a time.** The presets have no `automatic_release`, `rollout`,
  `promote` or `auto_release` input; the only go-live path is `release-golive` with
  `mode=release`, which rcm sends from its go-live route after a person typed the approved build
  number. No script watches for an approval in order to go live — `release_golive.sh` exits 2,
  never 75, for a build that is not approved. The skill does not add another path even when asked
  "to save a step". `review.json.auto_release` is always `false` from these scripts.
- **The irreversible mode is never the default**: `release-upload` `mode` defaults to
  `rehearsal`, `release-review` `mode` defaults to `plan`, `release-version` `mode` defaults to
  `prefill` (`create` makes a store draft, `delete` cannot be undone). `rcm check` fails
  otherwise; do not change the default to make a run "easier".
- **The build number is typed by a human**, again, in every irreversible submission
  (`confirm_build_number`). The skill never sets it, never reads it from a file into a flag, and
  never suggests a preset default for it. The scripts compare it with the store as it is now.
- **Secrets live only in the secrets folder** the server passes as `$<secrets_env>`. They never go
  into the profile, the presets, `.env` files, git, the log or this skill's report; the skill
  never asks for a value, only for names.
- **Nothing project-specific goes into rcm.** App names, script paths, key names and verdict words
  stay in this project's profile and scripts; the skill templates carry only placeholders.
- **The skill runs no irreversible path**: never `mode=upload`, never `mode=submit`, never
  `mode=release`, never `mode=create` or `mode=delete` (a real App Store draft is the owner's call,
  made from the web UI), never `--force` on a file the owner has edited without saying so. Verification is
  `rcm check`, `--selftest` and read-only runs only.
