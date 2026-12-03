"""Windows 의 순수 규칙 (docs/m5y-workplan.md §4.4 ~ §4.6) — 서명만 있는 뼈대."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

BASE_ENV_NAMES: tuple[str, ...] = ()


@dataclass(frozen=True)
class Acl:
    owner: str = ""
    protected: bool = False
    allowed: tuple[str, ...] = ()


def name_problem(name: str) -> str | None:
    return None


def path_problem(path: str) -> str | None:
    return None


def first_collision(paths: Iterable[str]) -> tuple[str, str] | None:
    return None


def too_long(path: str, *, folder: bool = False) -> bool:
    return False


def env_get(env: Mapping[str, str], name: str) -> str | None:
    return env.get(name)


def base_env(env: Mapping[str, str]) -> dict[str, str]:
    return {}


def pathext_order(pathext: str | None) -> tuple[str, ...]:
    return ()


def tool_candidates(name: str, path: str, pathext: str | None) -> tuple[str, ...]:
    return (name,)


def private_sddl(sid: str, *, folder: bool = False) -> str:
    return ""


def parse_sddl(text: str) -> Acl:
    return Acl()


def strangers(acl: Acl, me: str) -> tuple[str, ...]:
    return ("?",)
