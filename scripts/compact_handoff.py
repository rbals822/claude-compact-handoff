#!/usr/bin/env python3
"""
Role: Claude Code 압축(compact) 전후에 대화의 사람 발언과 작업 상태를 지키는 훅.
Key Features: PreCompact(요약 지시 출력 + 대화 원문을 docs/handoffs/precompact-<시각>.md 로 저장),
              SessionStart compact(사람이 쓴 글과 고른 답의 원문을 다시 넣음, `--board` 면 주제 현황판을 넣음),
              SessionStart startup|clear|resume(`--start`: 현황판 작성 규칙을 넣고, 건수와 가장 급한 것을 사람 화면에 알림),
              Stop(`--stop`: 답을 기다리는 질문이 새로 생기거나 바뀌었을 때만 사람 화면에 알림)
Dependencies: python3.9+ 표준 라이브러리, git(있으면). 결정 자동 추출을 켰을 때만 claude CLI
Notes:
  - PreCompact 의 stdout 은 exit 0 일 때 요약 지시로 쓰이고, SessionStart 의 stdout 은 컨텍스트에 붙는다. 상한은 각각 10,000자다.
    그래서 발언 복원과 현황판을 훅 둘로 나눠 등록한다.
  - 요약 규칙은 사용자의 CLAUDE.md 「# Compact instructions」 절이 먼저고, 없으면 rules/compact-instructions.md 를 쓴다.
  - 결정 자동 추출은 기본으로 꺼져 있다. COMPACT_HANDOFF_DECISIONS=1 이면 대화 원문을 `claude -p` 로 보내므로 사용량이 든다.
  - 저장 폴더 docs/handoffs/ 가 git 무시 대상이 아니면 .gitignore 에 추가한다. 대화 원문이 커밋되는 것을 막기 위해서다.
  - 홈 디렉터리에서 연 세션에는 아무것도 쓰지 않는다. 어떤 실패도 압축을 막지 않는다(항상 exit 0).
"""
from __future__ import annotations  # 시스템 python 3.9 — `X | None` 문법 호환

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

MAX_MSG_CHARS = int(os.environ.get("COMPACT_HANDOFF_MAX_MSG_CHARS", "2000"))  # 메시지 1개 상한
MAX_TOTAL_CHARS = int(os.environ.get("COMPACT_HANDOFF_MAX_TOTAL_CHARS", "60000"))  # 파일 상한 — 넘치면 앞을 버린다
DECISIONS_MODEL = os.environ.get("COMPACT_HANDOFF_DECISIONS_MODEL", "haiku")  # 추출용 — 싸고 빠른 모델이면 충분
DECISIONS_TIMEOUT = int(os.environ.get("COMPACT_HANDOFF_DECISIONS_TIMEOUT", "90"))  # 훅 timeout(120s) 안에 끝나야 한다
DECISIONS_ENABLED = os.environ.get("COMPACT_HANDOFF_DECISIONS") == "1"  # 대화를 모델에 보내고 사용량이 드므로 사용자가 켤 때만
_PATH_KEYS = ("file_path", "notebook_path", "path")  # tool_use 에서 덤프에 남길 경로 인자 (앞쪽 우선)
RESTORE_MAX_CHARS = 9500  # SessionStart stdout 상한은 10,000자. 넘으면 앞 2,000자만 보이므로 여유를 둔다
BOARD_MAX_CHARS = 8500  # 답 대기에 딸린 줄(권함·선택·배경)이 붙어 길어졌다. 넘치면 뒤쪽 표부터 잘리므로 상한 10,000자 가까이 둔다
RESTORE_CAPS = (600, 300, 150)  # 한 건의 글자 상한. 다 안 들어가면 오래된 것을 버리기 전에 먼저 줄인다
_DUE = re.compile(r"기한\s*(?:은|는|이)?\s*[:：]?\s*(?:(\d{4})-)?(\d{1,2})-(\d{1,2})(?!\d)(?:\s*\([일월화수목금토]\))?(?:\s+(\d{1,2}):(\d{2})(?!\d))?")  # 「기한은 01-05 18:00」
SHORT_REPLY_CHARS = 25  # 이보다 짧은 글(「응 진행해」)은 무엇에 대한 답인지 직전 글 끝을 붙인다
# origin 이 human 으로 찍혀도 사람이 친 글이 아닌 것들(알림·워커 메시지·명령 출력)
_NESTED_ENV = {"CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_CHILD_SESSION", "CLAUDE_CODE_PLUGIN_DIRS"}
_NOT_HUMAN = re.compile(r"<(?:task-notification|local-command|agent-message|bash-)|\[Request interrupted|\[Image: source|\[SYSTEM NOTIFICATION|Another Claude session|──── From:"
                        r"|You have \d+ orchestration message|Agent [0-9a-f]{8}-|This session is being continued")

DECISIONS_PROMPT = """아래는 Claude Code 세션의 컨텍스트 요약 직전 대화 원본이다. 여기서 **결정사항만** 추출하라.

추출 기준:
- 결정 = 이후 세션이 알아야 할 선택. 근거(왜 다른 후보를 버렸는지)가 있으면 반드시 붙인다.
- 배제 = 다시 쓸 수 있는 접근(방법·도구·설정·설계)이 "이 접근은 안 된다"고 실패로 확인된 것. 왜 안 되는지
  원인이 대화에 있어야 한다(원인 모르는 1회 실패는 배제가 아니다). 유보 조건이 있으면 같이 적는다.
- 특정 주제·산출물·실행 1회에만 해당하는 사건("이번 주제는 중복이라 멈춤", "초안 전제가 틀렸음")은 배제가 아니다 —
  이후 세션이 알아야 하면 결정으로 적는다.
- 단순 진행 상황·성공한 도구 출력·탐색 과정은 결정이 아니다. 애매하면 뺀다. 0건이 정상이다.
- 주체 태그 필수: 사람이 정했으면 [사람], 모델이 정했으면 [모델], 같이면 [사람+모델].

출력 형식 (이 형식 외 아무것도 쓰지 마라. 설명·인사 금지):
<<EXCLUDE>>
- **[주체] [시도한 접근]**: [왜 안 되는지]
<<DECISIONS>>
- **[주체] [결정]**: [근거]
<<END>>

해당 항목이 없으면 그 마커 아래를 비워 둔다. 둘 다 없으면 마커만 출력한다.

---
"""


def _git(root: Path, *args: str) -> str:
    # git 이 없거나 느려도 LLM 단계(최대 90s)와 합쳐 훅 timeout(120s) 안에 끝나야 하므로 짧게 자른다
    try:
        out = subprocess.run(
            ["git", *args], cwd=root, capture_output=True, encoding="utf-8", errors="replace", timeout=3
        )
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _ensure_ignored(root: Path) -> None:
    # 덤프는 대화 원문이다 — 무시 규칙 없이 쌓이면 기능 커밋의 `git add -A` 에 딸려 들어간다
    # pause-work 스텝3과 같은 점검·같은 문구.
    # 이미 추적 중인 파일의 해제는 하지 않는다 — 인덱스 삭제라 사람 결정이다
    try:
        if not _git(root, "rev-parse", "--is-inside-work-tree"):
            return
        r = subprocess.run(
            ["git", "check-ignore", "-q", "--no-index", "docs/handoffs/x.md"],
            cwd=root, capture_output=True, timeout=3,
        )
        if r.returncode == 1:  # 0 = 이미 무시됨, 128 = git 오류 — 둘 다 건드리지 않는다
            with (root / ".gitignore").open("a", encoding="utf-8", newline="\n") as fh:
                fh.write("\n# pause-work 핸드오프 아카이브·precompact 원문 덤프 — 커밋 대상 아님\ndocs/handoffs/\n")
    except (OSError, subprocess.SubprocessError):
        pass


def _project_root(cwd: Path) -> Path | None:
    # git 루트 우선(pause-work 와 같은 기준). 홈에서 시작한 세션은 프로젝트가 아니므로 건너뛴다
    top = _git(cwd, "rev-parse", "--show-toplevel")
    root = Path(top) if top else cwd
    # 연결된 워크트리(.claude/worktrees/agent-* 등) 안이면 본 저장소 루트로 올린다 — 워크트리에 쓰면
    # 워크트리 제거 때 덤프·결정 추출이 함께 사라진다(실측 2026-10-29). 공용 git 디렉터리가 `<본 루트>/.git`
    # 일 때만 올린다 — 서브모듈(.git/modules/…)·bare 저장소는 그 부모가 작업 루트가 아니라 기존 기준을 유지한다
    common = _git(cwd, "rev-parse", "--path-format=absolute", "--git-common-dir")
    if top and common and Path(common).name == ".git" and Path(common).parent != root:
        root = Path(common).parent
    if root == Path.home():
        return None
    return root


def _text_of(content) -> str:
    # user 는 str 또는 블록 리스트, assistant 는 블록 리스트. thinking·tool_result 는 버린다 —
    # 원본 보존이 목적이지 컨텍스트를 그대로 복제하는 게 아니다(크기 통제)
    if isinstance(content, str):
        return content
    parts = []
    for b in content or []:
        if not isinstance(b, dict):
            continue
        t = b.get("type")
        if t == "text":
            parts.append(b.get("text", ""))
        elif t == "tool_use":
            # 경로 인자만 붙인다. 읽기만 한 파일·git 밖 경로는 git status 에 안 잡혀 이름만으론 사라진다
            # (2026-12-09). 나머지 인자(Edit 본문·Bash 명령 등)는 크기 때문에 버린다
            inp = b.get("input") if isinstance(b.get("input"), dict) else {}
            path = next((inp[k] for k in _PATH_KEYS if isinstance(inp.get(k), str) and inp[k]), "")
            parts.append(f"[tool_use: {b.get('name', '?')}{' ' + path if path else ''}]")
    return "\n".join(p for p in parts if p)


def _human_text(content) -> str:
    # 하네스가 사람 글 앞뒤에 끼운 안내 블록만 걷어 낸다. 붙여넣은 글(<pasted_content …>)은 사람이 준 자료라 둔다
    text = re.sub(r"<system-reminder[^>]*>.*?</system-reminder[^>]*>", "", _text_of(content), flags=re.S).strip()
    return "" if _NOT_HUMAN.match(text) else text


def _answers_of(d: dict) -> list[str]:
    # 질문 답변은 tool_result 로 와서 _text_of 가 버린다. 승인 범위·선택이 여기서 정해지므로 질문과 함께 한 건씩 남긴다
    res = d.get("toolUseResult")
    answers = res.get("answers") if isinstance(res, dict) else None
    if not isinstance(answers, dict):
        return []
    notes = res.get("annotations") if isinstance(res.get("annotations"), dict) else {}
    out = []
    for q, a in answers.items():
        a = ", ".join(map(str, a)) if isinstance(a, list) else str(a)
        note = (notes.get(q) or {}).get("notes") if isinstance(notes.get(q), dict) else ""
        out.append(f"[질문] {q}\n[답] {a}" + (f" (메모: {note})" if note else ""))
    return out


def _queued_text(d: dict) -> str:
    # 모델이 일하는 중에 사람이 넣은 글은 user 가 아니라 attachment 로만 남는다
    att = d.get("attachment")
    if d.get("type") != "attachment" or not isinstance(att, dict) or att.get("type") != "queued_command":
        return ""
    if isinstance(att.get("origin"), dict) and att["origin"].get("kind") != "human":
        return ""
    return _human_text(att.get("prompt"))


def _collect(transcript: Path) -> list[tuple[str, str, str]]:
    # 마지막 compact_boundary 이후만 — 그 전은 이미 요약에 들어가 있다
    rows: list[tuple[str, str, str]] = []
    with transcript.open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("type") == "system" and d.get("subtype") == "compact_boundary":
                rows.clear()
                continue
            if d.get("isSidechain"):
                continue
            queued = _queued_text(d)
            if not queued and d.get("type") not in ("user", "assistant"):
                continue
            msg = d.get("message") or {}
            texts = [queued] if queued else _answers_of(d) or [_text_of(msg.get("content")).strip()]
            for text in texts:
                if not text:
                    continue
                if len(text) > MAX_MSG_CHARS:
                    text = text[:MAX_MSG_CHARS] + f"\n…(+{len(text) - MAX_MSG_CHARS}자 생략)"
                rows.append((d.get("timestamp", ""), "user" if queued else d["type"], text))
    return rows


def _extract_decisions(dump_body: str) -> tuple[list[str], list[str]]:
    # 헤드리스 claude 호출. 실패하면 빈 결과 — 덤프는 이미 써졌으므로 여기서 죽어도 손실 없음
    # 중첩 실행 표시만 벗긴다. CLAUDE_CONFIG_DIR·CLAUDE_CODE_USE_BEDROCK 같은 인증·설정 변수는 있어야 자식이 로그인된다
    env = {k: v for k, v in os.environ.items() if k not in _NESTED_ENV}
    env["COMPACT_HANDOFF_NESTED"] = "1"  # 자식 세션에서 이 훅이 다시 돌지 않게 표시한다
    try:
        out = subprocess.run(
            [shutil.which("claude") or "claude", "-p", "--model", DECISIONS_MODEL, "--no-session-persistence",
             "--tools", "", "--output-format", "text"],
            input=DECISIONS_PROMPT + dump_body,
            capture_output=True, encoding="utf-8", errors="replace", timeout=DECISIONS_TIMEOUT, env=env,
        )
    except (OSError, subprocess.SubprocessError):
        return [], []
    if out.returncode != 0:
        return [], []
    excl: list[str] = []
    decs: list[str] = []
    bucket: list[str] | None = None
    for line in out.stdout.splitlines():
        t = line.strip()
        if t == "<<EXCLUDE>>":
            bucket = excl
        elif t == "<<DECISIONS>>":
            bucket = decs
        elif t == "<<END>>":
            break
        elif bucket is not None and t.startswith("- "):
            bucket.append(t)
    return excl, decs


def _append_decisions(root: Path, excl: list[str], decs: list[str], label: str) -> None:
    # 자동 추출은 루트 DECISIONS.md 가 아니라 검토 대기 파일에 쓴다 — 싼 모델의 추출물이 재개 때마다 읽히는
    # 배제 절을 불렸다(2026-10-29 실측: 배제 297줄). 다음 pause-work(기본 모드)가 검토해 루트로 옮긴다
    path = root / "docs" / "decisions" / "precompact-pending.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    text = path.read_text(encoding="utf-8") if path.is_file() else (
        "# precompact 자동 추출 — 검토 대기\n\n"
        "> pause-work 기본 모드가 항목을 검토해 루트 DECISIONS.md 로 승격하거나 버린 뒤 이 파일을 비운다.\n"
    )
    if not text.endswith("\n"):
        text += "\n"
    today = time.strftime("%Y-%m-%d")
    # 배제 항목에 날짜를 붙인다 — 루트로 승격된 뒤 보존 기간 만료(rotate_decisions.py)의 기준이 된다
    dated = [f"- ({today}) {e[2:]}" if e.startswith("- ") and not e.startswith("- (") else e for e in excl]
    text += f"\n## {today} — {label}\n"
    if dated:
        text += "### 배제 후보\n" + "\n".join(dated) + "\n"
    if decs:
        text += "### 결정\n" + "\n".join(decs) + "\n"
    path.write_text(text, encoding="utf-8")


def _human_items(transcript: Path) -> list[tuple[str, str, str]]:
    # 세션 전체에서 사람이 쓴 글과 고른 답만 (시각, 종류, 글)로 모은다. 요약의 요약에서 닳는 것을 막으려고 압축 경계와 무관하게 처음부터 본다
    items: list[tuple[str, str, str]] = []
    last_reply = ""
    with transcript.open(encoding="utf-8", errors="ignore") as fh:
        for line in fh:
            try:
                d = json.loads(line)
            except ValueError:
                continue
            if d.get("isSidechain") or d.get("isMeta") or d.get("isCompactSummary"):
                continue
            ts = d.get("timestamp", "")
            if d.get("type") == "assistant":
                blocks = (d.get("message") or {}).get("content") or []
                said = "\n".join(b.get("text", "") for b in blocks if isinstance(b, dict) and b.get("type") == "text").strip()
                last_reply = said or last_reply
                continue
            answers = _answers_of(d) if d.get("type") == "user" else []
            if answers:
                items += [(ts, "answer", a) for a in answers]
                continue
            text = _queued_text(d)
            if not text and d.get("type") == "user":
                origin = d.get("origin")
                if isinstance(origin, dict) and origin.get("kind") != "human":
                    continue
                text = _human_text((d.get("message") or {}).get("content"))
                if text.startswith("<command-"):  # 슬래시 명령은 사람이 붙인 인자가 있을 때만
                    name = re.search(r"<command-name>(.*?)</command-name>", text, re.S)
                    args = re.search(r"<command-args>(.*?)</command-args>", text, re.S)
                    keep = name and args and args.group(1).strip() and name.group(1) not in ("/model", "/effort", "/fast", "/config")
                    text = f"{name.group(1)} {args.group(1).strip()}" if keep else ""
            if not text or any(text == t for _, _, t in items[-3:]):  # 대기 중 글이 뒤에 한 번 더 전달되는 경우
                continue
            if len(text) <= SHORT_REPLY_CHARS and last_reply:
                text += f"\n(직전 답변 끝: …{' '.join(last_reply[-200:].split())})"
            items.append((ts, "text", text))
    return items


def _local(ts: str) -> str:
    # 기록은 UTC 다. 대화에서 사람이 말하는 시각과 맞춘다
    try:
        return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone().strftime("%m-%d %H:%M")
    except ValueError:
        return "?"


def _clip(text: str, cap: int) -> str:
    # 질문은 길고 답은 짧다. 앞에서만 자르면 답이 사라지므로 답을 먼저 지킨다
    if len(text) <= cap:
        return text
    if text.startswith("[질문] ") and "\n[답] " in text:
        q, a = text.rsplit("\n[답] ", 1)
        a = a if len(a) <= cap else a[:cap] + "…"
        return f"{q[:max(80, cap - len(a))]}…\n[답] {a}"
    return text[:cap] + "…"


def _restore_text(root: Path, transcript: Path, session: str) -> str:
    items = _human_items(transcript)
    if not items:
        return ""
    known = [n for n in ("HANDOFF.md", "DECISIONS.md", "docs/decisions/exclusions.md") if (root / n).is_file()]
    head = (
        "# 압축 전 사람 발언 기록\n\n"
        "훅이 이 세션의 대화 기록에서 사람이 쓴 글과 고른 답만 시간순으로 옮긴 원문이다. 새 메시지가 아니다.\n"
        "- 요약과 다르면 이 원문이 맞다. 앞뒤가 다르면 뒤의 말이 맞다. 앞의 금지가 뒤에서 풀렸을 수 있다.\n"
        "- 여기 적힌 「예」·「진행해」는 그때 그 건에만 해당하고 새 실행의 승인이 아니다.\n"
        "- 「어디까지 했나」는 기억이 아니라 git status 와 테스트 같은 실제 상태로 확인한다.\n"
        + (f"- 이 저장소의 결정 기록: {', '.join(known)}\n" if known else "")
    )
    full = [f"[{_local(ts)}] {text}" for ts, _, text in items]
    room = RESTORE_MAX_CHARS - len(head) - 300  # 300 은 생략 안내 줄 몫
    size = lambda xs: sum(len(x.encode("utf-16-le")) // 2 + 2 for x in xs)  # noqa: E731  상한이 UTF-16 단위다
    for cap in RESTORE_CAPS:
        lines = [f"[{_local(ts)}] {_clip(text, cap)}" for ts, _, text in items]
        if size(lines) <= room:
            keep = set(range(len(items)))
            break
    else:  # 가장 짧게 줄여도 넘친다. 질문 답변을 먼저, 그다음 최근 글부터 담는다
        keep, used = set(), 0
        for i in sorted(range(len(items)), key=lambda i: (items[i][1] != "answer", -i)):
            if used + size([lines[i]]) > room:
                continue
            keep.add(i)
            used += size([lines[i]])
    shown = [lines[i] for i in sorted(keep)]
    tail = ""
    if shown != full:
        path = root / "docs" / "handoffs" / f"human-{session[:8] or 'unknown'}.md"
        try:
            _ensure_ignored(root)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("# 사람 발언 전문\n\n" + "\n\n".join(full) + "\n", encoding="utf-8")
            tail = f"\n\n(…는 줄인 곳이다. 뺀 글 {len(items) - len(keep)}건. 전문: {path.relative_to(root).as_posix()})"
        except OSError:
            tail = f"\n\n(…는 줄인 곳이다. 뺀 글 {len(items) - len(keep)}건)"
    return head + "\n" + "\n\n".join(shown) + tail


def _board_text(root: Path) -> str:
    # 열린 주제와 답을 못 받은 질문은 사람 발언 원문에 없다. 모델이 적어 둔 현황판이 유일한 자리다
    path = root / "docs" / "handoffs" / "BOARD.md"
    try:
        body = path.read_text(encoding="utf-8").strip()
        edited = datetime.fromtimestamp(path.stat().st_mtime).strftime("%m-%d %H:%M")
    except OSError:
        return ""
    if len(body) > BOARD_MAX_CHARS:
        body = body[:BOARD_MAX_CHARS] + "\n\n(…뒤를 줄였다. 전문: docs/handoffs/BOARD.md)"
    return (f"훅이 docs/handoffs/BOARD.md 를 그대로 옮긴 것이다. 마지막 고침은 {edited} 이고 그 뒤의 변화는 없다. "
            f"다른 세션이 맡은 주제도 있을 수 있다.\n\n{body}")


def _nearest(now: datetime, year, month: str, day: str, hour="23", minute="59") -> datetime | None:
    # 연도를 안 적으므로 오늘과 가장 가까운 해로 본다. 연말에 적은 01-05 가 열두 달 지난 것으로 보이지 않게
    found = []
    for y in ([int(year)] if year else [now.year - 1, now.year, now.year + 1]):
        try:
            found.append(datetime(y, int(month), int(day), int(hour), int(minute)))
        except ValueError:
            continue
    return min(found, key=lambda d: abs(d - now)) if found else None


def _board_notice(root: Path, now: datetime) -> str:
    # 새 대화는 현황판을 모른 채 시작한다. 전문을 넣으면 상관없는 주제까지 읽게 되므로 건수와 가장 급한 것만 알린다
    try:
        text = (root / "docs" / "handoffs" / "BOARD.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return ""
    section, waiting, topics = "", [], 0
    for line in text.splitlines():
        if line.startswith("## "):
            section = line[3:].strip()
        elif section.startswith("답 대기") and re.match(r"[-*+] (?!<|\[<|없음)", line):
            waiting.append(line[2:].strip())
        elif section.startswith("열린 주제") and re.match(r"\|(?!\s*(?:주제\s*\||:?-+|<))", line):
            topics += 1
    if not waiting and not topics:
        return ""
    dated, old = [], []
    for item in waiting:
        m = re.match(r"(?:\[([^\]]+)\]\s*)?(?:(\d\d)-(\d\d)\s+)?(.*)", item)
        name = f"「{m[1] or (m[4][:24] + ('…' if len(m[4]) > 24 else ''))}」"
        due = _DUE.search(item)
        at = _nearest(now, due[1], due[2], due[3], due[4] or "23", due[5] or "59") if due else None
        if at:
            shown = at.strftime("%m-%d %H:%M") if due[4] else at.strftime("%m-%d")
            dated.append((at, f"{name} 기한({shown})이 지났습니다." if at < now else f"가장 급한 것은 {name}, 기한 {shown}입니다."))
        asked = _nearest(now, None, m[2], m[3]) if m[2] else None
        if asked:
            old.append((asked, f"가장 오래된 것은 {name}, {m[2]}-{m[3]}에 올렸습니다."))
    first = min(dated or old, key=lambda x: x[0])[1] if dated or old else ""
    return f"현황판: 답 대기 {len(waiting)}건, 열린 주제 {topics}건. {first}".strip()


def _is_unattended(entrypoint: str) -> bool:
    # claude -p 와 Agent SDK 는 "sdk-…" 로 남는다. 그 user 글은 사람 말이 아니라서 다시 넣지 않는다
    return entrypoint.startswith("sdk")


def _board_rule() -> str:
    # 무엇이 답을 못 받은 질문인지는 훅이 가릴 수 없다. 모델이 그때그때 적게 하려고 대화마다 짧게 알린다
    # 양식 파일을 읽게 하면 플러그인 폴더가 프로젝트 밖이라 권한 확인이 뜬다. 그래서 짧은 양식을 함께 넣는다(정본은 pause-work 의 references/board.md)
    return ("현황판 규칙(compact-handoff 플러그인): 사용자가 정할 것을 물을 때는 글로 묻지 말고 AskUserQuestion 으로 선택지를 준다. 묻거나 권했는데 사용자가 답하지 않고 다른 일로 넘어가면, 그 턴에 저장소 루트의 "
            "docs/handoffs/BOARD.md 「답 대기」에 적는다. 방금 물어 답을 기다리는 중인 질문은 적지 않는다. 답을 받거나 철회하면 그 항목을 지운다. "
            "항목 양식은 `- [주제] MM-DD 묻는 것 한 줄. 기한은 MM-DD`(기한은 있을 때만)이고, 그 아래 두 칸 들여 `- 권함: 답`, `- 이유: 한 문장`, "
            "`- 선택: 답1 / 답2`, `- 배경: 사실` 가운데 필요한 줄만 단다. 파일이 없으면 `# 주제 현황판` 아래에 `## 답 대기`, `## 안 하기로 한 것`, "
            "`## 열린 주제`(표: 주제, 상태, 지금·다음, 담당, 문서)를 두어 만든다. 현황판을 보거나 답하려는 요청은 compact-handoff:board 스킬로 한다.")


def _session_output(notice: str, context: str) -> str:
    # systemMessage 는 사람 화면에, additionalContext 는 모델에 간다
    out: dict = {"hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": context}}
    if notice:
        out["systemMessage"] = f"{notice} 선택해서 답하기: /compact-handoff:board"
    return json.dumps(out, ensure_ascii=False)


def _waiting_items(root: Path) -> list[dict]:
    # 「답 대기」의 항목과 딸린 줄. 터미널에 그대로 내보내므로 제어 문자는 뺀다
    try:
        text = (root / "docs" / "handoffs" / "BOARD.md").read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return []
    items: list[dict] = []
    on = False
    for line in text.splitlines():
        line = re.sub(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]", "", line)
        if line.startswith("## "):
            on = line[3:].strip().startswith("답 대기")
        elif on and re.match(r"[-*+] (?!<|\[<|없음)", line):
            items.append({"text": line[2:].strip(), "advice": "", "raw": line})
        elif on and items and re.match(r"\s+[-*+] ", line):
            items[-1]["raw"] += "\n" + line
            m = re.match(r"\s+[-*+] 권함\s*[:：]\s*(.+)", line)
            if m and not m[1].startswith("<"):
                items[-1]["advice"] = m[1].strip()
    return items


def _seen_path(session: str) -> Path | None:
    # 대화마다 따로 둔다. 프로젝트 폴더에 두면 저장소에 쓸데없는 파일이 생긴다
    if not re.fullmatch(r"[0-9A-Za-z_-]{1,80}", session):
        return None
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    return Path(os.environ.get("CLAUDE_PLUGIN_DATA") or config / "compact-handoff-data") / "board-seen" / f"{session}.json"


def _mark_seen(session: str, items: list[dict]) -> list[dict]:
    # 이 대화에서 아직 알리지 않은 항목을 돌려주고, 지금 상태를 알린 것으로 적는다. 기록하지 못하면 매 턴 되풀이되므로 알리지 않는다
    path = _seen_path(session)
    if path is None:
        return []
    now = {hashlib.sha256(i["raw"].encode("utf-8")).hexdigest()[:16]: i for i in items}
    try:
        old = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else []
        if sorted(old) == sorted(now):
            return []
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sorted(now)), encoding="utf-8")
        for p in path.parent.glob("*.json"):  # 오래된 대화의 기록은 스스로 치운다
            if time.time() - p.stat().st_mtime > 30 * 86400:
                p.unlink()
    except (OSError, ValueError):
        return []
    return [i for k, i in now.items() if k not in old]


def _stop_notice(root: Path, session: str) -> str:
    fresh = _mark_seen(session, _waiting_items(root))
    if not fresh:
        return ""
    _ensure_ignored(root)
    lines = [f"현황판에 답을 기다리는 질문이 {len(fresh)}건 추가되거나 바뀌었습니다."]
    for i in fresh[:3]:
        text = i["text"] if len(i["text"]) <= 160 else i["text"][:160] + "…"
        advice = i["advice"] if len(i["advice"]) <= 60 else i["advice"][:60] + "…"
        lines.append(f"- {text}" + (f" (권함: {advice})" if advice else ""))
    if len(fresh) > 3:
        lines.append(f"- 그 밖에 {len(fresh) - 3}건")
    lines.append("선택해서 답하기: /compact-handoff:board")
    return "\n".join(lines)


def _compact_rules() -> str:
    # 사용자가 자기 규칙을 두었으면 그것이 먼저다. 없을 때만 플러그인 기본 규칙을 쓴다
    config = Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    try:
        m = re.search(r"^# Compact instructions[ \t]*\n(.*?)(?=^# |\Z)", (config / "CLAUDE.md").read_text(encoding="utf-8"), re.S | re.M)
        if m and m.group(1).strip():
            return m.group(1).strip()[:9000]
    except (OSError, UnicodeDecodeError):
        pass
    try:
        return (Path(__file__).resolve().parent.parent / "rules" / "compact-instructions.md").read_text(encoding="utf-8").strip()[:9000]
    except OSError:
        return ""


def _entrypoint(transcript: Path) -> str:
    # 대화형 터미널은 "cli", claude -p 는 "sdk-cli" 다. 앞쪽 몇 줄이면 나온다
    try:
        with transcript.open(encoding="utf-8", errors="ignore") as fh:
            for i, line in enumerate(fh):
                if i > 200:
                    break
                try:
                    ep = json.loads(line).get("entrypoint")
                except (ValueError, AttributeError):
                    continue
                if ep:
                    return str(ep)
    except OSError:
        pass
    return ""


def main() -> int:
    # 윈도우의 기본 인코딩(cp949 등)으로 내보내면 한글이 깨지거나 훅이 죽는다
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", newline="\n")
    if os.environ.get("COMPACT_HANDOFF_NESTED"):  # 결정 추출용으로 띄운 자식 세션
        return 0
    try:
        payload = json.loads(sys.stdin.buffer.read().decode("utf-8"))
    except (json.JSONDecodeError, ValueError):
        return 0

    event = payload.get("hook_event_name")
    if event == "PreCompact":
        print(_compact_rules())
    cwd = Path(payload.get("cwd") or os.getcwd())
    root = _project_root(cwd)
    transcript = Path(payload.get("transcript_path") or "")
    if "--start" in sys.argv[1:]:
        if root and not _is_unattended(os.environ.get("CLAUDE_CODE_ENTRYPOINT") or ""):
            notice = _board_notice(root, datetime.now())
            _mark_seen(str(payload.get("session_id") or ""), _waiting_items(root))  # 여기서 알렸으니 첫 답변 뒤에 되풀이하지 않는다
            context = _board_rule()
            if notice:
                context += (f"\n\n현황판 안내: {notice}\n사용자가 꺼낸 일이 거기 있는 주제면 그 파일을 읽고 시작한다. "
                            "꺼내지 않은 주제는 시작하지 않는다.")
            print(_session_output(notice, context))
        return 0
    if "--stop" in sys.argv[1:]:
        if root and not _is_unattended(os.environ.get("CLAUDE_CODE_ENTRYPOINT") or ""):
            notice = _stop_notice(root, str(payload.get("session_id") or ""))
            if notice:
                print(json.dumps({"systemMessage": notice}, ensure_ascii=False))
        return 0
    if root is None or not transcript.is_file():
        return 0
    if event == "SessionStart":  # 압축 직후
        if payload.get("source") == "compact" and not _is_unattended(_entrypoint(transcript)):
            if "--board" in sys.argv[1:]:
                context = "\n\n".join(x for x in (_board_rule(), _board_text(root)) if x)
                print(_session_output(_board_notice(root, datetime.now()), context))
            else:
                print(_restore_text(root, transcript, str(payload.get("session_id") or "")))
        return 0

    rows = _collect(transcript)
    if not rows:
        return 0
    trigger = payload.get("trigger") or "auto"

    # 파일 상한 — 최근 것이 더 중요하므로 앞에서부터 버린다
    body_parts = [f"### {ts} {role}\n\n{text}\n" for ts, role, text in rows]
    dropped = 0
    while body_parts and sum(len(p) for p in body_parts) > MAX_TOTAL_CHARS:
        body_parts.pop(0)
        dropped += 1

    now = time.strftime("%Y-%m-%d-%H%M%S")
    header = [
        f"# precompact snapshot {now}",
        "",
        f"- trigger: {trigger}",
        f"- session: {payload.get('session_id', '')}",
        f"- cwd: {cwd}",
        f"- branch: {_git(root, 'rev-parse', '--abbrev-ref', 'HEAD') or '(no git)'}",
        f"- messages: {len(rows)} (앞 {dropped}개 크기 초과로 생략)" if dropped else f"- messages: {len(rows)}",
        "",
        "> 요약 직전 컨텍스트 창의 원본 덤프(모델 정리 없음). 정리된 상태는 HANDOFF.md / DECISIONS.md.",
        "",
        "## git status --short",
        "",
        "```",
        _git(root, "status", "--short") or "(clean 또는 git 없음)",
        "```",
        "",
        "## git diff --stat",
        "",
        "```",
        _git(root, "diff", "--stat") or "(없음)",
        "```",
        "",
        "## messages",
        "",
    ]

    out_dir = root / "docs" / "handoffs"
    _ensure_ignored(root)
    try:
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / f"precompact-{now}.md").write_text(
            "\n".join(header) + "\n" + "\n".join(body_parts), encoding="utf-8"
        )
    except OSError:
        return 0

    if not DECISIONS_ENABLED:
        return 0
    try:
        excl, decs = _extract_decisions("\n".join(body_parts))
        if excl or decs:
            _append_decisions(root, excl, decs, f"precompact 자동 추출 ({now})")
    except Exception:  # LLM 단계는 부가 기능 — 어떤 실패도 덤프·compact 에 영향 없음
        pass
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:  # 어떤 예외도 compact 를 막지 않는다
        sys.exit(0)
