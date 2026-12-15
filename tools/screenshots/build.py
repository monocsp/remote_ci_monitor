"""캡처한 원본 → 주석(빨간 사각형 + 번호) 이미지. 결과는 `docs/images/ui/`.

    python tools/screenshots/capture.py all     # 원본을 먼저 만든다
    python tools/screenshots/build.py           # 주석을 그려 docs/images/ui/ 에 넣는다

번호는 사용법 가이드(`docs/usage.md` · `docs/usage.ko.md`)의 ①②③ 과 짝을 이룬다. 번호를
바꾸면 두 언어의 문서도 같이 고쳐야 한다. 이미지 하나는 400 KB 를 넘지 않는다.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import textwrap
from pathlib import Path

CAP = Path(__file__).resolve().parent
ROOT = CAP.parents[1]
WORK = Path(os.environ.get("RCM_SHOT_WORK") or Path(tempfile.gettempdir()) / "rcm-screenshots")
RAW = WORK / "raw"
OUT = ROOT / "docs" / "images" / "ui"

sys.path.insert(0, str(CAP))
from annotate import annotate_file, save_png  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from term import render  # noqa: E402

Rect = tuple[float, float, float, float]
sizes: dict[str, int] = {}


# ── 원본 좌표 도우미 ─────────────────────────────────────────────────────────


def rects(shot: str) -> dict:
    return json.loads((RAW / f"{shot}.json").read_text())


def pick(
    d: dict, sel: str, *, idx: int = 0, job: str | None = None, text: str | None = None
) -> Rect:
    items = [e for e in (d.get(sel) or []) if e["w"] > 0 and e["h"] > 0]
    if job is not None:
        items = [e for e in items if e["job"] == job]
    if text is not None:
        items = [e for e in items if text in (e["text"] or "")]
    assert items, f"{sel} (job={job}, text={text}) not found"
    return (items[idx]["x"], items[idx]["y"], items[idx]["w"], items[idx]["h"])


def union(*rs: Rect) -> Rect:
    x0 = min(r[0] for r in rs)
    y0 = min(r[1] for r in rs)
    x1 = max(r[0] + r[2] for r in rs)
    y1 = max(r[1] + r[3] for r in rs)
    return (x0, y0, x1 - x0, y1 - y0)


def sub(r: Rect, *, h: float | None = None, w: float | None = None) -> Rect:
    return (r[0], r[1], w if w is not None else r[2], h if h is not None else r[3])


def on_row(d: dict, sel: str, r: Rect) -> Rect:
    """`r` 과 세로로 겹치는 `sel` 중 가장 왼쪽 것. 같은 줄의 이웃(예: 결과 필 옆의 잡 번호)을
    고를 때 쓴다 — 문서 순서로 idx 를 세면 위아래 줄을 잘못 집는다."""
    items = [
        e
        for e in (d.get(sel) or [])
        if e["w"] > 0 and e["h"] > 0 and e["y"] < r[1] + r[3] and e["y"] + e["h"] > r[1]
    ]
    assert items, f"{sel} on the row at y={r[1]} not found"
    e = min(items, key=lambda e: e["x"])
    return (e["x"], e["y"], e["w"], e["h"])


def stitch(src: str, bands: list[tuple[int, int]], *, gap: int = 18):
    """한 원본에서 세로 띠 여럿을 잘라 위아래로 잇는다 — 사이의 긴 본문을 건너뛴다.

    띠 사이에는 점선 한 줄을 그어 「여기 무엇이 빠졌다」를 숨기지 않는다. 결과는 `RAW` 에
    `<src>-stitched.png` 로 쓰고, 원본 좌표의 상자를 잇은 그림의 좌표로 옮기는 함수를 돌려준다.
    """
    img = Image.open(RAW / f"{src}.png").convert("RGB")
    h = sum(b - a for a, b in bands) + gap * (len(bands) - 1)
    bg = img.getpixel((5, bands[0][0]))
    canvas = Image.new("RGB", (img.width, h), bg)
    draw = ImageDraw.Draw(canvas)
    offsets: list[tuple[int, int, int]] = []  # (원본 위, 원본 아래, 잇은 그림의 위)
    y = 0
    for i, (a, b) in enumerate(bands):
        canvas.paste(img.crop((0, a, img.width, b)), (0, y))
        offsets.append((a, b, y))
        y += b - a
        if i < len(bands) - 1:
            mid = y + gap // 2
            for x in range(40, img.width - 40, 14):
                draw.line((x, mid, x + 7, mid), fill=(120, 128, 140), width=2)
            y += gap
    name = f"{src}-stitched"
    canvas.save(RAW / f"{name}.png")

    def move(r: Rect) -> Rect:
        for a, b, top in offsets:
            if a <= r[1] < b:
                return (r[0], r[1] - a + top, r[2], r[3])
        raise AssertionError(f"box at y={r[1]} is outside every band {bands}")

    return name, move


def out(name: str, src: str, boxes, crop=None, **kw) -> None:
    sizes[name] = annotate_file(RAW / f"{src}.png", OUT / name, boxes, crop=crop, **kw)


# ── 터미널 도우미 ────────────────────────────────────────────────────────────


def lines(name: str, *, wrap: int | None = None) -> list[str]:
    raw = (RAW / f"{name}.txt").read_text().rstrip("\n").split("\n")
    if wrap is None:
        return raw
    out_lines: list[str] = []
    for ln in raw:
        if len(ln) > wrap:
            out_lines.extend(
                textwrap.wrap(ln, width=wrap, break_long_words=True, break_on_hyphens=False)
            )
        else:
            out_lines.append(ln)
    return out_lines


def at(ls: list[str], start: str, *, after: int = 0) -> int:
    """`start` 로 시작하는 첫 줄의 번호(0 기반). 없으면 KeyError — 캡처가 달라졌다는 뜻이다."""
    for i, ln in enumerate(ls):
        if i >= after and ln.lstrip().startswith(start):
            return i
    raise KeyError(f"{start!r} not in capture")


def term(name: str, ls: list[str], boxes, *, title: str) -> None:
    sizes[name] = render(ls, OUT / name, boxes=boxes, title=title)


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)

    # ── 웹 ──────────────────────────────────────────────────────────────────
    d = rects("queue")
    # 3 은 행 자체, 4 는 그 행의 「진행 시간」 칸 안 막대, 5 는 펼친 스텝 목록 — 겹쳐 그리지 않는다.
    # 막대는 더 이상 자기 행(`tr.qbar`)이 아니다 — `td.elapsed` 안의 84px 짜리다.
    # 막대가 행 안으로 들어왔으니 3 은 행의 **왼쪽 절반**(누가 · 무엇을 · 지금 뭘 하나)만 두른다 —
    # 행 전체를 두르면 4 의 상자가 3 의 상자 안에 들어가 어느 쪽을 가리키는지 알 수 없다.
    row_a = union(*(pick(d, f"td.{c}", job="4") for c in ("job", "key", "requester", "reason")))
    bar_a = pick(d, "td.elapsed .pwrap", job="4")
    steps_a = union(
        pick(d, ".prog .head", idx=0), pick(d, ".minibar", idx=0), pick(d, ".steps", idx=0)
    )
    # 풀 절: 머리 줄부터 그 아래 잡 행까지. 막대가 행 안으로 들어와 행 상자가 막대까지 담는다.
    pool = union(pick(d, ".pool-h", job="mac2"), pick(d, "tr[data-job]", job="6", idx=0))
    # 히어로: 주석 없는 큐 화면(README 맨 위)
    hero = Image.open(RAW / "queue.png").crop((0, 0, 1280, 745))
    sizes["hero-queue.png"] = save_png(hero, OUT / "hero-queue.png")

    out(
        "web-queue.png",
        "queue",
        [
            (1, pick(d, "#summary")),
            (2, pick(d, "tr.qgroup.running"), "l"),
            (3, row_a),
            # 막대는 이제 「진행 시간」 칸 안이다 — 번호를 오른쪽에 두면 옆 칸의 확신도 배지를
            # 덮는다. 왼쪽(상태 칸의 빈자리)에 둔다.
            (4, bar_a, "l"),
            (5, steps_a, "l"),
            (6, union(pick(d, "tr.qgroup.waiting"), pick(d, "tr[data-job]", job="5")), "l"),
            (7, pick(d, "td.eta", idx=1)),
            (8, pool),
        ],
        crop=(0, 0, 1280, 745),
    )
    bd = rects("board")
    worker_card = pick(bd, ".board-card", text="mac2")
    # 워커 절 머리부터 바닥 줄까지(M12 PR3). 번호는 사용 안내의 「Workers」 와 짝이다
    out(
        "web-board.png",
        "board",
        [
            (1, worker_card, "l"),
            (2, pick(bd, ".board-state", idx=1), "l"),
            (3, pick(bd, "[data-board-lane]", idx=1), "l"),
            (4, pick(bd, "[data-board-assigned]", idx=1), "l"),
            (5, pick(bd, ".board-foot"), "l"),
        ],
        crop=(
            0,
            int(pick(bd, "#board")[1]) - 12,
            1280,
            int(sum(pick(bd, "#board")[1::2])) + 12,
        ),
    )
    out(
        "web-header.png",
        "queue",
        [
            (1, pick(d, ".wk", idx=0)),
            (2, pick(d, ".wk", idx=1)),
            (3, pick(d, "#live-btn")),
            (4, pick(d, "#tok-btn")),
        ],
        crop=(0, 0, 1280, 150),
    )

    y = rects("yours")
    out(
        "web-your-jobs.png",
        "yours",
        [
            (1, pick(y, "#tok-btn")),
            (2, pick(y, ".sum-yours"), "l"),
            (3, pick(y, ".you", idx=0), "tr"),
            (4, pick(y, ".tail", idx=0), "l"),
            (5, union(pick(y, ".actions .log", job="4"), pick(y, ".actions .cancel", idx=0)), "l"),
        ],
        crop=(0, 0, 1280, 600),
    )

    lg = rects("log")
    out(
        "web-log.png",
        "log",
        [
            (1, pick(lg, "[data-drawer-title]"), "l"),
            (2, sub(pick(lg, "[data-drawer-log]"), h=130), "l"),
            (3, pick(lg, "[data-drawer-close]"), "l"),
        ],
        crop=(0, 0, 1280, 520),
    )

    r = rects("recent")
    failed_pill = pick(r, ".pill", text="failed")
    out(
        "web-recent.png",
        "recent",
        [
            (1, union(on_row(r, ".rrow .id", failed_pill), failed_pill), "l"),
            (2, pick(r, ".rdetail"), "l"),
            (3, pick(r, ".rerun"), "tr"),
            (4, pick(r, ".chip", text="pool"), "tr"),
            (5, union(pick(r, "[data-more-recent]"), pick(r, "#estimates")), "l"),
        ],
        # 절 머리(「Recent · last 5 of 6」)부터 추정 근거 줄까지 — 위가 잘려 첫 행이 반만 보이던
        # 자리를 절 머리에 맞춘다. 고정 좌표(255)는 위 절들의 높이가 바뀌자 머리를 잘랐다 —
        # 원본의 절 머리 · 추정 근거 줄 좌표에서 잰다
        crop=(
            0,
            int(pick(r, "#recent .s-h")[1]) - 12,
            1280,
            int(sum(pick(r, "#estimates")[1::2])) + 10,
        ),
    )

    h = rects("host")
    out(
        "web-host.png",
        "host",
        [
            (1, pick(h, ".hostcard .hn", idx=0), "l"),
            # 카드 **위**의 12px 짜리 틈에는 26px 번호 원이 안 들어간다 — `t` 로 두면 바로 위의
            # 「sampled 5s ago · darwin · 10 cores · load 11.2」 를 덮어 `pled 5s ago` · `10 c…es`
            # 로 읽힌다(2026-09-15 실측). 그 줄의 글자는 x≈323 에서 끝나므로 ④⑤ 는 `t` 로 두어도
            # 빈자리를 짚지만, ② 는 왼쪽 여백으로 ③ 은 자기 카드 안쪽 아래로 내린다.
            (2, pick(h, '[data-metric="cpu"]', idx=0), "l"),
            (3, pick(h, '[data-metric="mem"]', idx=0), "b"),
            (4, pick(h, '[data-metric="disk"]', idx=0), "t"),
            (5, pick(h, '[data-metric="gpu"]', idx=0), "t"),
            (6, pick(h, ".hostcard .top", idx=0), "l"),
            (7, pick(h, ".hostcard", idx=1), "l"),
        ],
        # 카드가 디스크 미터만큼 자랐다(M5d-2) — `#host` 절 전체를 담게 잘라 낸다
        crop=(0, 55, 1280, 486),
    )

    dn = rects("down")
    out(
        "web-worker-down.png",
        "down",
        [
            (1, pick(dn, "#banner-note")),
            (2, pick(dn, ".wk", text="down")),
            (3, pick(dn, ".pool-h", job="mac2"), "l"),
        ],
        # 요약이 카드 격자가 되며 큐가 아래로 밀렸다 — 풀 머리와 그 잡 행까지 담게 늘린다
        crop=(0, 0, 1280, 500),
    )

    p = rects("phone")
    out(
        "web-phone.png",
        "phone",
        [
            (1, union(pick(p, ".wk", idx=0), pick(p, ".wk", idx=1)), "l"),
            (2, pick(p, "#summary"), "tr"),
            (3, pick(p, "tr[data-job]", job="4", idx=0), "tr"),
            (4, pick(p, ".steps", idx=0), "l"),
            (5, pick(p, ".actions", idx=0), "tr"),
        ],
    )

    # ── M5s: 예약 · 사람이 할 일 · 알림 실패 ────────────────────────────────
    sc = rects("schedule")
    g_row = pick(sc, "[data-scheduled]", idx=0)
    out(
        "web-scheduled.png",
        "schedule",
        [
            (1, pick(sc, "[data-notify-failures]"), "l"),
            (2, pick(sc, ".sum-stuck"), "tr"),
            (3, sub(pick(sc, "[data-scheduled-section] .pool-h"), w=110), "l"),
            (4, on_row(sc, "[data-scheduled] .reason", g_row), "t"),
            # 시각 칸 하나 · 취소 버튼 하나만 두른다. 세 행을 한 상자로 묶으면 옆 칸(요청자 ·
            # 이유)의 글자까지 덮는다. 시각은 셋째 행 것 — 그 오른쪽만 비어 번호가 들어간다
            (5, pick(sc, "[data-scheduled] .when", idx=2), "r"),
            (6, pick(sc, "[data-scheduled] .cancel", idx=1), "r"),
        ],
        crop=(0, 0, 1280, int(sum(pick(sc, "[data-scheduled-section]")[1::2])) + 12),
    )

    # ── M5s: Store 탭 — 검토 패널의 심사 상태 · 버전 페이지의 출시 예약 ─────────
    ss = rects("store-status")
    panel = pick(ss, "#review-panel > summary")
    check = pick(ss, "[data-store-check]")
    pol = [e for e in ss[".policy"] if e["w"] > 0]
    pol_r = [(e["x"], e["y"], e["w"], e["h"]) for e in pol]
    name, move = stitch(
        "store-status",
        [
            (int(panel[1]) - 14, int(check[1] + check[3]) + 14),
            (int(pol_r[0][1]) - 14, int(pol_r[-1][1] + pol_r[-1][3]) + 14),
        ],
    )
    rows = union(*[pick(ss, "[data-store-check-platform]", idx=i) for i in range(2)])
    out(
        "store-review-status.png",
        name,
        [
            (1, move(rows), "l"),
            (2, move(pick(ss, "[data-store-check-refresh]")), "r"),
            (3, move(pol_r[0]), "l"),
            (4, move(pol_r[-1]), "l"),
        ],
    )

    gl = rects("store-golive")
    sheet = pick(gl, "[data-golive-sheet]")
    labels = [pick(gl, ".golive-body label", idx=i) for i in range(6)]
    left = pick(gl, "[data-golive-plan]")[0]

    def wide(r: Rect) -> Rect:
        return (left, r[1], r[0] + r[2] - left, r[3])

    g_pol = next((e["x"], e["y"], e["w"], e["h"]) for e in gl[".policy"] if e["w"] > 0)
    out(
        "store-golive.png",
        "store-golive",
        [
            (1, pick(gl, "[data-golive-sheet] .s-h"), "l"),
            (2, pick(gl, "[data-golive-plan]"), "l"),
            # 번호는 상자 왼쪽에 — 오른쪽에는 칸마다 안내 문장이 붙어 있다. 줄 머리(Platform ·
            # When)까지 상자에 넣어 번호가 그 글자를 덮지 않게 한다
            (3, wide(union(*labels[0:3])), "l"),
            (4, wide(union(labels[3], labels[4], pick(gl, "[data-golive-at]"))), "l"),
            (5, union(labels[5], pick(gl, "[data-golive-n]")), "l"),
            (6, pick(gl, '[data-golive="go"]'), "l"),
            (7, pick(gl, "[data-golive-live]"), "l"),
            (8, g_pol, "l"),
        ],
        crop=(0, int(sheet[1]) - 14, 1280, int(g_pol[1] + g_pol[3]) + 14),
    )

    # ── 터미널 ──────────────────────────────────────────────────────────────
    ls = lines("x-setup")
    i_init, i_add, i_list = (
        at(ls, "$ rcm init server"),
        at(ls, "$ rcm token add"),
        at(ls, "$ rcm token list"),
    )
    term(
        "cli-setup.png",
        ls,
        [(1, i_init, i_add - 1), (2, i_add + 1, i_add + 2), (3, i_list + 1, len(ls) - 1)],
        title="rcm init server · rcm token add",
    )

    if (RAW / "x-discover.txt").is_file():
        ls = lines("x-discover")
        term(
            "cli-discover.png",
            ls,
            [(1, at(ls, "name"), at(ls, "name")), (2, at(ls, "name") + 1, len(ls) - 1)],
            title="rcm discover",
        )

    ls = lines("x-check")
    boxes = [
        (1, at(ls, "ok   server"), at(ls, "ok   server")),
        (2, at(ls, "ok   token"), at(ls, "ok   token")),
    ]
    boxes.append((3, at(ls, "ok   presets"), at(ls, "ok   pools")))
    if ls[1].startswith("server: found"):
        boxes = [(1, 1, 1), *[(n + 1, a, b) for n, a, b in boxes]]
    term("cli-check.png", ls, boxes, title="rcm check")

    ls = lines("x-run", wrap=96)
    i_snap, i_sub = at(ls, "snapshot:"), at(ls, "submitted job")
    i_run, i_done = at(ls, "#", after=i_sub + 1), at(ls, "$ echo")
    i_json = at(ls, "{")
    term(
        "cli-run.png",
        ls,
        [
            (1, i_snap, i_sub - 1),
            (2, i_sub, i_sub),
            (3, i_run, i_json - 2),
            (4, i_json - 1, i_json - 1),
            (5, i_json, i_done - 1),
            (6, i_done + 1, i_done + 1),
        ],
        title="rcm run demo -f speed=fast",
    )

    ls = lines("x-nowait", wrap=96)
    i_sub, i_jobs = at(ls, "submitted job"), at(ls, "$ rcm jobs")
    i_wait, i_rc = at(ls, "$ rcm wait"), at(ls, "$ echo")
    term(
        "cli-nowait.png",
        ls,
        [
            # 제출 줄에 순번·ETA·URL 이 붙어 접힐 수 있다 — 다음 명령 앞까지가 ①(제출이 준 것)
            (1, i_sub, i_jobs - 1),
            (2, i_jobs + 1, i_jobs + 2),
            (3, i_wait + 1, i_wait + 1),
            (4, i_rc + 1, i_rc + 1),
        ],
        title="rcm run --no-wait · rcm jobs · rcm wait",
    )

    ls = lines("x-fail", wrap=96)
    # 판정 줄은 「로그로 가는 길」 바로 위다 — 진행 줄이 몇 개 오는지는 실행마다 다르다
    i_log = at(ls, "rcm: log: ")
    i_fail = i_log - 1
    i_json, i_rc = at(ls, "{"), at(ls, "$ echo")
    assert ls[i_fail].lstrip().startswith("#"), ls[i_fail]
    assert i_log < i_json, "로그·이름 줄이 JSON 앞에 있어야 한다"
    term(
        "cli-fail.png",
        ls,
        # ① 판정 줄 ② 로그로 가는 길과 이름별 이력 ③ JSON ④ 종료 코드 (M5h)
        [
            (1, i_fail, i_fail),
            (2, i_log, i_json - 1),
            (3, i_json, i_rc - 1),
            (4, i_rc + 1, i_rc + 1),
        ],
        title="rcm run fail-demo",
    )
    assert i_fail < i_json

    ls = lines("x-join", wrap=96)
    i_second = at(ls, "$ rcm run demo --no-wait -f speed=fast   #")
    # 합류 줄도 순번·ETA·URL 이 붙어 접힌다 — 그 다음 안내 줄 앞까지가 ②
    i_joined = at(ls, "joined job")
    term(
        "cli-join.png",
        ls,
        [(1, 0, i_second - 1), (2, i_joined, at(ls, "fetch its artifacts", after=i_joined) - 1)],
        # 터미널 글꼴에 한글이 없다 — 제목과 주석은 영어로 둔다(한글은 네모로 그려졌다)
        title="two sessions, one tree",
    )

    ls = lines("x-top")
    i_head = at(ls, "━")
    i_q = at(ls, "queue —")
    i_recent, i_med = at(ls, "recent"), at(ls, "medians")
    i_host = at(ls, "host ")
    i_pool = at(ls, "queue —", after=i_host)
    term(
        "cli-top.png",
        ls,
        [
            (1, i_head, i_head),
            (2, i_q + 1, i_recent - 1),
            (3, i_recent, i_med),
            (4, i_host, i_pool - 1),
            (5, i_pool, len(ls) - 1),
        ],
        title="rcm top",
    )

    for k, v in sorted(sizes.items()):
        print(f"{k:24s} {v / 1024:7.1f} KB")
    too_big = {k: v for k, v in sizes.items() if v > 400 * 1024}
    assert not too_big, too_big
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
