"""잡이 실제로 보게 될 환경 — **서버가 자기 환경으로** 미리 재는 자리.

`rcm check` 의 `local preset tools` 는 그 줄이 스스로 밝히듯 **세션의 셸**에서 잰다. 그래서
launchd·systemd 서비스에서 「셸에선 되는데 잡에선 안 되는」 차이를 못 본다. 그 차이는 두
모양으로 온다.

  ① `env_passthrough` 에 적은 이름이 **서비스 환경에 없어서** 잡에 아예 안 들어간다.
     실측(2026-11-11): 프리셋이 `JAVA_HOME` 을 넘기도록 적어 두었는데 launchd 유닛에 그 변수가
     없어, 셸에서 `rcm check` 는 초록인데 잡은 빈 값을 받는다. 사람이 추론으로 찾아냈다.
  ② PATH 가 달라 `requires` 의 도구를 잡이 못 찾는다(이미 `missing_tools` 가 잰다).

둘 다 **서버의 `os.environ`** 으로 재야 답이 맞는다. 이 모듈은 그 계산만 한다 — 파일도 시계도
안 본다. 환경은 인자고, 도구 찾기(`shutil.which`)는 `runner.missing_tools` 가 그대로 맡는다.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping, Sequence

from . import winrules

#: 이 프로세스가 재는 잡이 Windows 잡인가. `winapi.IS_WINDOWS` 와 같은 값이다 — 시험은 둘 다 바꾼다
IS_WINDOWS = sys.platform == "win32"


def missing_passthrough(
    env_passthrough: Sequence[str], environ: Mapping[str, str], *, preset_env: Mapping[str, str]
) -> tuple[str, ...]:
    """`env_passthrough` 중 잡이 **끝내 못 받는** 이름 — 선언 순서대로.

    `environ` 에 없어도 프리셋의 `[presets.env]` 가 같은 이름을 주면 잡은 받는다(`job_env` 가
    그 위에 덮는다). 그건 빠진 게 아니다 — 서비스 환경에 없는 `JAVA_HOME` 을 프리셋이 직접 주는
    것이 바로 이 줄이 권하던 해결이었는데, 해결한 뒤에도 `unset` 이라 FAIL 로 남았다
    (운영 ipf-verify, 2026-11-18). `preset_env` 를 키워드로만 받는 것은 부르는 쪽이 빠뜨리면
    같은 거짓 FAIL 이 다시 나기 때문이다.

    빈 문자열은 「있다」로 본다. 유닛이 일부러 빈 값을 주는 일이 있고, 그건 설정한 사람의
    뜻이지 빠진 게 아니다. 판정은 **키의 유무**다. Windows 는 이름의 대소문자를 가리지 않고,
    `HOME` 은 `USERPROFILE` 이 있으면 받는다(결정 457).
    """
    if IS_WINDOWS:
        got = {name.upper() for name in windows_job_env(env_passthrough, preset_env, environ)}
        return tuple(name for name in env_passthrough if name.upper() not in got)
    return tuple(name for name in env_passthrough if name not in environ and name not in preset_env)


def job_env(
    env_passthrough: Sequence[str], preset_env: Mapping[str, str], environ: Mapping[str, str]
) -> dict[str, str]:
    """잡이 받을 환경 중 **프리셋이 정하는 부분**. `runner.build_env` 의 앞 두 단계와 같다.

    `RCM_*` 와 입력(`RCM_INPUT_*`)은 잡마다 달라서 여기서 만들지 않는다 — 도구를 찾는 데 쓰는
    것은 PATH 이고, PATH 를 정하는 것은 이 두 단계다.
    """
    if IS_WINDOWS:
        return windows_job_env(env_passthrough, preset_env, environ)
    env = {key: environ[key] for key in env_passthrough if key in environ}
    env.update(preset_env)
    return env


def windows_job_env(
    env_passthrough: Sequence[str], preset_env: Mapping[str, str], environ: Mapping[str, str]
) -> dict[str, str]:
    """Windows 의 `job_env`(결정 457): 늘 주는 기본 이름 → `env_passthrough` → 프리셋 env.

    기본 이름이 없으면 자식이 소켓도 못 연다(M4). Windows 에는 `HOME` 이 없는 것이 보통이라 달라고
    했으면 `USERPROFILE` 값을 준다. 이름은 대소문자를 가리지 않으므로 뒤 단계가 앞 단계의 `Path` 를
    `PATH` 로도 덮는다 — 결과에 겹치는 이름이 없고, 이름의 글자는 마지막에 적은 대로다.
    """
    passed = {}
    for name in env_passthrough:
        value = winrules.env_get(environ, name)
        if value is None and name.upper() == "HOME":
            value = winrules.env_get(environ, "USERPROFILE")
        if value is not None:
            passed[name] = value
    chosen: dict[str, tuple[str, str]] = {}
    for layer in (winrules.base_env(environ), passed, preset_env):
        for name, value in layer.items():
            chosen[name.upper()] = (name, value)
    return dict(chosen.values())
