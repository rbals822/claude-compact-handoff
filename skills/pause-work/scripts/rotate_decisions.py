#!/usr/bin/env python3
"""
Role: DECISIONS.md 가 줄 상한을 넘으면 오래된 날짜 절부터 docs/decisions/YYYY-MM.md 로 원문 그대로 옮기고,
      배제 절에서 보존 기간(기본 90일)이 지난 항목을 docs/decisions/exclusions-YYYY-MM.md 로 옮긴다.
Key Features: 배제 절·날짜 없는 절은 루트에 남김, 최근 날짜 절 N개는 항상 루트에 남김,
              코드 펜스 안의 '## ' 는 절 경계로 보지 않음, 배제 항목 날짜 = `- (YYYY-MM-DD)` 접두 또는 git blame,
              --dry-run
Dependencies: 표준 라이브러리만 (시스템 python 3.9)
Notes: 보관 파일을 먼저 쓰고 루트를 나중에 쓴다 — 중간에 죽으면 중복이 남지 유실되지 않는다.
       resume-work 는 루트의 배제 절 + 마지막 날짜 절 2개만 읽는다. --keep 을 2 미만으로 내리면 재개 컨텍스트가 빈다.
       배제 파일을 따로 둔 저장소(docs/decisions/exclusions.md 가 있다, 2026-12-15): 배제 절은 그 파일에 있다. 만료는 그 파일에서 하고,
       루트 DECISIONS.md 에 배제 절이 다시 생겨 있으면 그 항목을 먼저 그 파일로 옮긴다(resume-work 가 그 파일만 읽어 루트의 절은 안 읽힌다).
       그 파일이 없는 저장소는 전과 같이 루트의 배제 절을 쓴다.
"""
from __future__ import annotations  # 시스템 python 3.9 — `X | None` 문법 호환

import argparse
import re
import sys
from pathlib import Path

import datetime
import subprocess

DATE_RE = re.compile(r"^## (\d{4})-(\d{2})-\d{2}")
EXCL_RE = re.compile(r"^## 배제")
ITEM_DATE_RE = re.compile(r"^- \((\d{4}-\d{2}-\d{2})\)")
EXCL_POINTER = (
    "> 보존 기간이 지난 배제 항목은 `docs/decisions/exclusions-YYYY-MM.md` 로 옮겨져 있다. "
    "같은 접근을 다시 시도하기 전에 `grep -rn <키워드> docs/decisions/exclusions-*.md`\n"
)
EXCL_FILE_REL = Path("docs") / "decisions" / "exclusions.md"  # 있으면 배제 절은 이 파일에 있다
POINTER = (
    "> 오래된 날짜 절은 `docs/decisions/YYYY-MM.md` 로 옮겨져 있다(pause-work 보관 규칙). "
    "찾을 때: `grep -rn <키워드> DECISIONS.md docs/decisions/`\n"
)


def split_sections(lines: list[str]) -> tuple[list[str], list[list[str]]]:
    # '## ' 로 시작하는 줄마다 절을 끊는다 — 펜스 안의 '## ' 는 본문이라 끊지 않는다
    preamble: list[str] = []
    sections: list[list[str]] = []
    cur: list[str] | None = None
    fence = False
    for line in lines:
        if line.lstrip().startswith("```"):
            fence = not fence
        if not fence and line.startswith("## "):
            cur = [line]
            sections.append(cur)
            continue
        (cur if cur is not None else preamble).append(line)
    return preamble, sections


def _ensure_nl(chunk: list[str]) -> list[str]:
    # 마지막 줄에 개행이 없으면 다음 절과 붙어 버린다
    if chunk and not chunk[-1].endswith("\n"):
        chunk = chunk[:-1] + [chunk[-1] + "\n"]
    return chunk


def with_pointer(preamble: list[str]) -> list[str]:
    # 루트에서 보관 위치를 찾을 수 있게 헤더 아래에 안내 1줄 — 이미 있으면 그대로
    if any("docs/decisions/" in line for line in preamble):
        return preamble
    if not preamble:
        return ["# Decisions Log\n", "\n", POINTER, "\n"]
    return _ensure_nl(preamble[:1]) + ["\n", POINTER] + preamble[1:]


def blame_dates(root: Path, path: Path) -> dict[int, str]:
    # 날짜 없는 옛 배제 항목의 나이 — 그 줄을 마지막으로 쓴 커밋의 작성일. git 이 아니거나 미추적이면 빈 dict(만료 안 함)
    try:
        rel = path.relative_to(root).as_posix()
    except ValueError:
        rel = path.name
    # 배제 파일은 루트에서 옮겨 온 줄이 많다 — -C 로 같은 커밋에서 다른 파일이 잃은 줄의 원래 날짜를 따라간다(없으면 옮긴 날부터 다시 센다)
    follow = ["-C"] if path.name != "DECISIONS.md" else []
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "blame", *follow, "--line-porcelain", "--", rel],
            capture_output=True, encoding="utf-8", errors="replace", timeout=60,
        )
    except (OSError, subprocess.SubprocessError):
        return {}
    if out.returncode != 0:
        return {}
    dates: dict[int, str] = {}
    line_no = 0
    ts = None
    for row in out.stdout.splitlines():
        head = row.split(" ")
        if len(head) >= 3 and len(head[0]) == 40 and head[1].isdigit() and head[2].isdigit():
            line_no = int(head[2])
        elif row.startswith("author-time "):
            ts = int(row.split(" ", 1)[1])
        elif row.startswith("\t") and ts is not None:
            dates[line_no] = datetime.date.fromtimestamp(ts).isoformat()
    return dates


def expire_exclusions(root: Path, path: Path, days: int, dry: bool) -> int:
    # 배제 절 항목 중 보존 기간이 지난 것을 월별 보관 파일로 옮긴다 — 재개 때마다 읽히는 절이 무한히 크지 않게
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    start = next((i for i, l in enumerate(lines) if EXCL_RE.match(l)), None)
    if start is None:
        print("배제 만료 생략 — 배제 절 없음")
        return 0
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    blame = blame_dates(root, path)
    cutoff = (datetime.date.today() - datetime.timedelta(days=days)).isoformat()

    # 항목 = '- ' 로 시작하는 줄 + 들여쓴 이어지는 줄. 그 밖의 줄(빈 줄·안내문)은 그대로 둔다
    body: list[tuple[str | None, list[str]]] = []  # (항목 날짜 또는 None=항목 아님, 줄들)
    for i in range(start + 1, end):
        l = lines[i]
        if l.startswith("- "):
            m = ITEM_DATE_RE.match(l)
            body.append((m.group(1) if m else blame.get(i + 1, ""), [l]))
        elif body and body[-1][0] is not None and l.strip() and l[:1] in (" ", "\t"):
            body[-1][1].append(l)
        else:
            body.append((None, [l]))

    keep: list[str] = []
    by_month: dict[str, list[str]] = {}
    for date, chunk in body:
        if date and date < cutoff:
            by_month.setdefault(date[:7], []).extend(_ensure_nl(chunk))
        else:
            keep.extend(chunk)
    n = sum(1 for d, _ in body if d and d < cutoff)
    if not n:
        print(f"배제 만료 불필요 — {days}일 지난 항목 없음")
        return 0
    if not any("exclusions-" in l for l in keep):
        keep = [EXCL_POINTER] + keep
    for month, chunk in sorted(by_month.items()):
        print(f"{'[dry-run] ' if dry else ''}배제 {sum(1 for x in chunk if x.startswith('- '))}항목 → docs/decisions/exclusions-{month}.md")
    if dry:
        return 0
    out_dir = root / "docs" / "decisions"
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        for month, chunk in sorted(by_month.items()):
            dest = out_dir / f"exclusions-{month}.md"
            prev = dest.read_text(encoding="utf-8") if dest.is_file() else f"# 배제 보관 — {month}\n\n## 배제 (보존 기간 경과)\n"
            if not prev.endswith("\n"):
                prev += "\n"
            dest.write_text(prev + "".join(chunk), encoding="utf-8")
        path.write_text("".join(lines[: start + 1] + keep + lines[end:]), encoding="utf-8")
    except OSError as e:
        print(f"배제 만료 실패 — {e}. 보관 파일이 먼저 쓰였다면 루트와 중복된 항목이 있을 수 있다", file=sys.stderr)
        return 1
    return 0


def merge_root_exclusions(path: Path, excl_path: Path, dry: bool) -> int:
    # 배제 파일을 따로 둔 저장소인데 루트에 배제 절이 다시 생겼으면 그 줄을 배제 파일의 절 끝으로 옮긴다 — 재개는 배제 파일만 읽는다
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    preamble, sections = split_sections(lines)
    stray = [i for i, s in enumerate(sections) if EXCL_RE.match(s[0])]
    if not stray:
        return 0
    moved: list[str] = []
    for i in stray:
        moved.extend(l for l in _ensure_nl(sections[i][1:]) if l.strip() and "exclusions-" not in l)
    print(f"{'[dry-run] ' if dry else ''}루트 배제 절 {len(stray)}개({sum(1 for l in moved if l.startswith('- '))}항목) → {EXCL_FILE_REL.as_posix()}")
    if dry:
        return 0
    try:
        if moved:
            xl = excl_path.read_text(encoding="utf-8").splitlines(keepends=True)
            xl = _ensure_nl(xl) if xl else []
            start = next((i for i, l in enumerate(xl) if EXCL_RE.match(l)), None)
            if start is None:
                xl += ["\n", "## 배제 (재시도 금지)\n"]
                end = len(xl)
            else:
                end = next((i for i in range(start + 1, len(xl)) if xl[i].startswith("## ")), len(xl))
            while end > 0 and not xl[end - 1].strip():
                end -= 1
            excl_path.write_text("".join(xl[:end] + moved + xl[end:]), encoding="utf-8")
        gone = set(stray)
        kept: list[str] = []
        for i, s in enumerate(sections):
            if i not in gone:
                kept.extend(_ensure_nl(s))
        path.write_text("".join(preamble + kept), encoding="utf-8")
    except OSError as e:
        print(f"루트 배제 절 옮기기 실패 — {e}. 배제 파일이 먼저 쓰였다면 루트와 중복된 항목이 있을 수 있다", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    # 윈도우의 기본 인코딩(cp949 등)으로 내보내면 한글이 깨진다
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="DECISIONS.md 오래된 날짜 절을 월별 보관 파일로 옮긴다")
    ap.add_argument("--root", required=True, help="저장소 루트 (DECISIONS.md 가 있는 곳)")
    ap.add_argument("--max-lines", type=int, default=400, help="루트 DECISIONS.md 줄 상한")
    ap.add_argument("--keep", type=int, default=5, help="항상 루트에 남길 최근 날짜 절 수")
    ap.add_argument("--exclusion-days", type=int, default=90, help="배제 항목 보존 기간(일). 0 이면 만료하지 않는다")
    ap.add_argument("--dry-run", action="store_true", help="옮길 계획만 출력하고 쓰지 않는다")
    a = ap.parse_args()

    root = Path(a.root)
    path = root / "DECISIONS.md"
    if not path.is_file():
        print("보관 생략 — DECISIONS.md 없음")
        return 0
    excl_path = root / EXCL_FILE_REL
    if excl_path.is_file():
        if merge_root_exclusions(path, excl_path, a.dry_run) != 0:
            return 1
    else:
        excl_path = path
    if a.exclusion_days > 0 and expire_exclusions(root, excl_path, a.exclusion_days, a.dry_run) != 0:
        return 1
    lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
    if len(lines) <= a.max_lines:
        print(f"보관 불필요 — {len(lines)}줄 ≤ 상한 {a.max_lines}")
        return 0

    preamble, sections = split_sections(lines)
    dated = [i for i, s in enumerate(sections) if DATE_RE.match(s[0])]
    movable = dated[: max(len(dated) - a.keep, 0)]

    # 가장 오래된 날짜 절부터 상한 안에 들어올 때까지만 옮긴다 — 필요 이상으로 루트를 비우지 않는다
    total = len(lines) + (0 if any("docs/decisions/" in x for x in preamble) else 2)
    move: list[int] = []
    for i in movable:
        if total <= a.max_lines:
            break
        move.append(i)
        total -= len(sections[i])
    if not move:
        print(f"보관 불가 — {len(lines)}줄이지만 옮길 수 있는 날짜 절이 없다(최근 {a.keep}개·배제·날짜 없는 절은 루트 고정)")
        return 0

    by_month: dict[str, list[str]] = {}
    count: dict[str, int] = {}  # 절 수 — 펜스 안 '## ' 줄까지 세지 않도록 절 단위로 센다
    for i in move:
        m = DATE_RE.match(sections[i][0])
        key = f"{m.group(1)}-{m.group(2)}"
        by_month.setdefault(key, []).extend(_ensure_nl(sections[i]))
        count[key] = count.get(key, 0) + 1

    moved = set(move)
    kept: list[str] = []
    for i, s in enumerate(sections):
        if i not in moved:
            kept.extend(_ensure_nl(s))
    new_root = with_pointer(preamble) + kept

    out_dir = root / "docs" / "decisions"
    for month, chunk in sorted(by_month.items()):
        print(f"{'[dry-run] ' if a.dry_run else ''}{count[month]}절 {len(chunk)}줄 → docs/decisions/{month}.md")
    print(f"{'[dry-run] ' if a.dry_run else ''}루트 {len(lines)}줄 → {len(new_root)}줄")
    if a.dry_run:
        return 0

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        for month, chunk in sorted(by_month.items()):
            dest = out_dir / f"{month}.md"
            prev = dest.read_text(encoding="utf-8") if dest.is_file() else f"# Decisions Log — {month}\n"
            if not prev.endswith("\n"):
                prev += "\n"
            dest.write_text(prev + "\n" + "".join(chunk), encoding="utf-8")
        path.write_text("".join(new_root), encoding="utf-8")
    except OSError as e:
        print(f"보관 실패 — {e}. 보관 파일이 먼저 쓰였다면 루트와 중복된 절이 있을 수 있다", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
