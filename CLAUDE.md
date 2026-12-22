# remote_ci_monitor

PLAN.md 가 정본이다. 세션을 시작하면 먼저 끝까지 읽는다.

## 브랜치 정책 (GitHub 룰셋으로 강제됨 — 자세한 건 PLAN.md 「브랜치 정책」)

- `main`·`dev` 에는 직접 커밋·push 할 수 없다. 관리자도 예외 없다. 시도하면 push 가 거부된다.
- 작업은 `dev` 에서 feature 브랜치를 파서 하고 `dev` 로 PR 을 보낸다.
- `main` 은 `dev` 에서 보낸 PR 로만 받는다. 필수 체크는 커밋 상태 `rcm/ci` 와 `main-from-dev-only`(main 만)다.
  둘이 통과해야 머지된다. `rcm/ci` 는 맥미니가 올린다. `rcm-ci` 잡이 맥미니에서 돌았으면 그 잡이,
  Linux 워커에서 돌았으면 맥미니의 감시기가 올린다.
- **브랜치 하나에 워크트리 하나.** 이 레포는 형제 워크트리(`remote_ci_monitor-<topic>`)를 여러 개
  동시에 체크아웃해 두고 쓴다. **이미 있는 워크트리에서 `git switch` 로 브랜치를 갈아타지 마라** —
  다른 세션이 그 폴더에서 작업 중일 수 있고, 그 세션의 발밑을 빼는 짓이다. `remote_ci_monitor-dev`
  는 `dev` 를 두는 자리다. 새 작업은 새 워크트리다. 금지되는 건 브랜치를 **바꾸는** 것이지,
  그 워크트리를 자기 브랜치 그대로 `git fetch`·`git pull` 로 최신화하는 건 언제든 괜찮다.
- 세션 시작 절차 — 워크트리를 만들고 그 안에 자기 `.venv` 를 깐다:

  ```sh
  git fetch origin
  git worktree add -b <type>/<topic> ../remote_ci_monitor-<topic> origin/dev
  cd ../remote_ci_monitor-<topic>
  python3.11 -m venv .venv && ./.venv/bin/python -m pip install -e '.[dev]'
  # 작업 → gh pr create --base dev → 머지
  git worktree remove ../remote_ci_monitor-<topic>   # 머지된 뒤에 치운다
  ```
- **이름은 일의 일부다.** 브랜치를 만들기 전에 `branch` 스킬, 커밋하기 전에 `commit` 스킬, PR 을 열거나
  머지하기 전에 `pr` 스킬을 부른다(`/branch` `/commit` `/pr`). 브랜치는 `<type>/<scope>-<what-it-does>`
  (`fix/cli-ux` 처럼 어디인지만 말하는 이름은 안 된다), 커밋·PR 제목은 `<type>(<scope>): 한국어 요약`.
  `tools/guard_naming.py` 훅이 안 맞는 이름을 거부한다 — 정본은 `CONTRIBUTING.md` 「Names」.
- 커밋 요약·본문과 PR 요약·본문의 한국어는 `korean-writing` 스킬(`.claude/skills/korean-writing/SKILL.md`)을
  로드한 뒤 그 규칙으로 쓴다. commit·pr 스킬이 그 단계를 부른다. 긴 글은 `korean-writer` 에이전트에 맡긴다.
- **머지는 `python3 tools/merge_pr.py <N>` 로만 한다.** head sha 를 고정하고 그 sha 에서 base 브랜치
  룰셋이 요구하는 체크(룰셋 API 에서 읽는다 — dev 는 `rcm/ci`, main 은 `main-from-dev-only` +
  `rcm/ci`)가 통과했고(`--wait` 는 기다린다. 필수가 아닌 체크는 보지 않는다) PR 댓글에 `verified: <head sha>` 표식(격리 검증을 마친 쪽이
  단다)이 있어야 머지한다. `gh pr merge` · REST `PUT …/pulls/N/merge` 는 `tools/guard_merge.py` 훅이
  막는다. 문서만 · 시험만 PR 은 `--no-verify "<이유>"`. PR 본문 파일은 `pr-body-<브랜치>.md` 로.
- **`rcm/ci` 는 이미 검사한 파일을 다시 검사하지 않는다.** 이 동작은 오너가 빌드 머신에 스크립트와 프리셋 입력을 설치한
  뒤부터 적용된다(`CONTRIBUTING.md` 「What `rcm/ci` runs」). 초록이던 조상과 파일이 같으면
  gitleaks 만 돌리고, 문서만 바뀌었으면 문서를 읽는 시험까지만 도는 짧은 검사를 한다. 그 밖의 변경이거나 하나라도 읽지
  못했으면 모든 단계를 돌린다. 7일 제한은 모든 단계를 마지막으로 돌린 때부터 센다. 무엇을 돌릴지는 `origin/dev` 에 있는
  `tools/ci_plan.py` 가 정하므로 PR 이 자기를 판정하지 못한다. 전부 돌리려면
  `cd ~ && rcm run rcm-ci --source git_ref --ref <브랜치> -f plan=full --no-wait`
  를 쓴다.
- **문서를 읽는 시험은 `tests/test_docs_*.py` 에 두거나 `tests/doc_readers.txt` 에 적는다.** 짧은 검사는
  그 둘만 돌린다. 적지 않은 시험이 문서를 읽으면 `tests/conftest.py` 가 그 시험을 실패시키고 적을 줄을
  알려 준다. 빌드 머신에 스크립트를 설치하는 일은 오너가 한다(`CONTRIBUTING.md` 「What `rcm/ci` runs」).
- 필수 체크는 커밋 상태 `rcm/ci` 와 `main-from-dev-only`(main 만, pr-policy.yml 의 잡 이름)다.
  `rcm/ci` 는 맥미니가 올린다. `rcm-ci` 잡이 맥미니에서 돌았으면 그 잡이, Linux 워커에서 돌았으면
  맥미니의 감시기가 올린다. 그 context 나 잡 이름을 바꾸면 룰셋도 같이 바꾼다. GitHub Actions 의
  `ci.yml` 은 머지 조건이 아니다(`workflow_dispatch` 만).

## 운영 설치 — 이 머신이 빌드 머신이면 (AGENTS.md 「The build machine's own install」)

운영 서비스의 venv 가 이 레포의 체크아웃 하나를 editable 로 가리킬 수 있다. 그 폴더가 곧 운영이다.

- 그 폴더는 `main` 에 두고 안의 파일을 고치지 않는다. `git pull --ff-only` + 서비스 재시작으로만 바꾼다.
- 개발은 워크트리와 그 안의 `.venv` 에서 한다. 시험용 서버는 자기 설정 파일 · `port` · `data_dir` 을 쓴다.
- `tools/guard_production.py` 훅(`.claude/settings.json`)이 막아 준다 — 운영 체크아웃·설정·데이터를
  고치거나 **서비스 venv 밖의 빌드로 운영 DB 를 열면**(`rcm token`·`serve`·`worker` — 운영 설정,
  그 **사본**, `RCM_SERVER_DATA_DIR` 어느 쪽으로든 유효 `data_dir` 이 운영이면; 다른 빌드는 열면서
  마이그레이션한다) 거부되고, 배포(서비스 venv 설치 · 재시작)는 물어본다. 서비스 venv 는 PATH 의
  `rcm` 이 아니라 editable 설치가 본 체크아웃을 가리키는 venv 다(워크트리 `.venv` 를 활성화한
  셸에서도 같다). `rcm gc --dry-run --config` 는 사본 위에서 돌아 허용이다.
- 절차: `docs/operating.md` 「From a git checkout」.

## 에이전트 안내

`AGENTS.md` 를 읽는다 — 브랜치 정책 · 집안 규칙 · 검사 명령 · 이미 값을 치른 함정이 거기 있다.
문서를 건드리는 작업은 `docs` 스킬(`.claude/skills/docs/SKILL.md`)의 체크리스트를 따른다.
