"""README 의 구조 그림 세 장을 그린다.

mingrammer/diagrams(코드로 그리는 그림, Graphviz 로 PNG 를 만든다)를 쓴다. rcm 의 의존성이 아니므로
따로 만든 venv 에 깔아서 돌린다.

    brew install graphviz            # Linux 는 apt install graphviz
    python3.11 -m venv /tmp/diagvenv && /tmp/diagvenv/bin/pip install diagrams
    /tmp/diagvenv/bin/python tools/diagrams/architecture.py

결과는 docs/images/architecture/ 의 PNG 세 장이다. 이 레포는 공개 레포이므로 이름표에
실제 호스트 이름·주소·사용자 이름을 쓰지 않는다(build-01 · the main computer 처럼 쓴다).
"""

from __future__ import annotations

from pathlib import Path

from diagrams import Cluster, Diagram, Edge, Node
from diagrams.generic.compute import Rack
from diagrams.generic.database import SQL
from diagrams.generic.network import Router
from diagrams.generic.os import LinuxGeneral, Windows
from diagrams.generic.storage import Storage
from diagrams.onprem.client import Client, User
from diagrams.onprem.vcs import Github
from diagrams.programming.language import Python, Rust

OUT = Path(__file__).resolve().parents[2] / "docs" / "images" / "architecture"

GRAPH = {"fontsize": "20", "pad": "0.4", "nodesep": "0.6", "ranksep": "0.9"}
NODE = {"fontsize": "13"}


def _box(label: str, shape: str, fill: str) -> Node:
    """글자가 도형 안에 들어가는 흐름도 칸. 아이콘 노드는 글자를 아래에 달아 읽기 어렵다."""
    return Node(
        label,
        shape=shape,
        style="rounded,filled",
        fillcolor=fill,
        labelloc="c",
        width="2.2",
        height="1.1",
        fixedsize="false",
        margin="0.15",
    )


def Action(label: str) -> Node:  # noqa: N802 - 도형 이름처럼 읽히게 한다
    return _box(label, "box", "#dff3fb")


def Decision(label: str) -> Node:  # noqa: N802
    return _box(label, "diamond", "#fdebc8")


def StartEnd(label: str) -> Node:  # noqa: N802
    return _box(label, "box", "#e6f5d0")


def overview() -> None:
    """(a) 전체 구조 — 메인 컴퓨터 하나, 작업을 보내는 쪽, 작업을 집는 워커."""
    with Diagram(
        "rcm: one main computer, many workers",
        filename=str(OUT / "overview"),
        show=False,
        direction="LR",
        graph_attr=GRAPH,
        node_attr=NODE,
    ):
        with Cluster("your computers"):
            laptop = Client("laptop\nrcm run / rcm wait")
            browser = User("browser\nweb page")

        with Cluster("the main computer: rcm serve (coordinator)"):
            api = Python("HTTP API\n+ web UI")
            store = SQL("SQLite store\njobs, events, devices")
            files = Storage("uploaded files\nlogs, artifacts")
            mdns = Router("mDNS advertise\n_rcm._tcp")
            lane = Rack("local lanes\n@local")
            api >> Edge(style="dashed") >> store
            api >> Edge(style="dashed") >> files
            api >> Edge(label="claim") << lane

        with Cluster("paired workers (subs)"):
            mac = Python("build-01 (macOS)\nrcm worker")
            linux = Rust("build-02 (Linux)\nrcmw")
            wsl = Windows("build-03 (WSL)\nLinux worker")

        laptop >> Edge(label="submit job\n(tree or git_ref)", color="darkblue") >> api
        api >> Edge(label="exit code\n0 / 1 / 3", color="darkblue", style="dashed") >> laptop
        browser >> Edge(label="watch, pair, hand over") >> api

        for worker in (mac, linux, wsl):
            worker >> Edge(label="claim + heartbeat", color="darkgreen") >> api
        mdns >> Edge(label="find the main", style="dotted") >> mac
        api >> Edge(label="SSH (prepared at pairing)", style="dotted", color="gray") >> linux

        github = Github("GitHub\ncommit status rcm/ci")
        lane >> Edge(label="rcm-ci job posts", style="dashed", color="gray") >> github


def job_life() -> None:
    """(b) 작업 하나의 일생 — 제출, 재사용 판정, 큐, 배치, 집기, 실행, 결과."""
    with Diagram(
        "The life of a job",
        filename=str(OUT / "job-life"),
        show=False,
        direction="LR",
        graph_attr=GRAPH,
        node_attr=NODE,
    ):
        start = StartEnd("rcm run <preset>")
        upload = Action(
            "send the job\ntree: only files the\nserver lacks\ngit_ref: a branch or sha"
        )
        reuse = Decision("same preset +\nsame source\nalready passed?")
        reused = StartEnd("answer with the\npassed job (reused)")
        queue = Action("queued")
        place = Decision("placement:\nwhich computer\nfinishes first?")
        claim = Action("a free lane or\npaired worker\nclaims it")
        run = Action("run the preset\nsteps, log, artifacts")
        result = StartEnd("result\n0 passed / 1 failed\n3 unknown")

        start >> upload >> reuse
        reuse >> Edge(label="yes") >> reused
        reuse >> Edge(label="no") >> queue >> place
        place >> Edge(label="others yield") >> claim >> run >> result
        watch = Client("rcm wait / web /\nnotify hook")
        result >> Edge(style="dashed") >> watch


def handover() -> None:
    """(c) 메인이 바뀌는 길 — 짝짓기, 메인 바꾸기, 옛 메인은 서브가 된다."""
    with Diagram(
        "Joining, and moving the main to another computer",
        filename=str(OUT / "handover"),
        show=False,
        direction="LR",
        graph_attr=GRAPH,
        node_attr=NODE,
    ):
        with Cluster("1. join"):
            install = Action("new computer:\none-line install\n+ rcm setup")
            find = Action("finds the main\non the LAN (mDNS)")
            code = Action("admin types the code\nin Nearby tab")
            paired = LinuxGeneral("build-02\npaired worker")
            install >> find >> code >> paired

        with Cluster("2. hand over"):
            press = Action("main web: Connected\ndevices > Make main")
            told = Action("the sub learns it\nby heartbeat,\nchecks itself")
            copy = Action("copy big data while\nthe main still works")
            drain = Action("jobs pause, only what\nchanged moves\n(keys in a sealed box)")
            press >> told >> copy >> drain

        with Cluster("3. after"):
            new_main = Rack("build-02\nis the new main")
            old_main = Rack("old main\nbecomes a sub")
            follow = Client("workers, clients,\nbrowsers follow\nthe new address")
            new_main >> Edge(label="old main reaches it,\nthen steps down") << old_main
            old_main >> Edge(label="retired mode\nredirects", style="dashed") >> follow

        paired >> press
        drain >> new_main


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    overview()
    job_life()
    handover()


if __name__ == "__main__":
    main()
