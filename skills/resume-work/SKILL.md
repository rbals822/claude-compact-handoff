---
name: resume-work
description: 이전 세션이 남긴 HANDOFF.md에서 작업 컨텍스트를 복원한다. 트리거 — "재개", "이어서 하자", "어디까지 했지", "어제 하다 만 게 뭐였지", "저번 세션에서 끊긴 거 복원해줘", "그거부터 다시 시작하자", /resume-work, 새 세션에서 HANDOFF.md가 있을 때. 스킬 이름을 안 대고 **하다 만 작업을 이어서 하겠다는 뜻만 비쳐도 발동하라** — HANDOFF를 그냥 읽는 것으로는 부족하다. 작업트리 정합성 대조, 잘못된 자리에 떨어진 DECISIONS 탐지, 미해결 제약 게이트, 아카이브가 이 스킬에만 있고 그냥 읽으면 전부 건너뛴다. 응답할 사람이 없는 비대화 세션에서는 확인 게이트를 건너뛴다.
---

# Resume Work — 핸드오프 복원

## 경계

응답할 사람이 없는 비대화 세션(훅·cron)에서 호출되면 스텝4의 확인을 건너뛰고 곧바로 Next Action
을 실행한다. 물어봐야 답할 사람이 없어 영구 대기하기 때문이다. 나머지 절차는 동일하다.

## 절차

> 아래 셸 명령은 bash 기준이다. PowerShell 만 있으면(윈도우에 Git Bash 가 없을 때) 같은 일을 하는 PowerShell 명령으로 바꿔 실행한다.

### 1. 컨텍스트 로드

```bash
ROOT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
# 연결된 워크트리 안에서 재개해도 HANDOFF 는 본 저장소 루트에 있다(pause-work 스텝0 과 같은 기준, 2026-10-29)
COMMON=$(git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)
[ -n "$COMMON" ] && [ "$(basename "$COMMON")" = .git ] && ROOT=$(dirname "$COMMON")
cat "$ROOT/HANDOFF.md"
# 주제 현황판 — 여러 주제를 지휘하던 저장소에만 있다(규칙은 pause-work 「주제 현황판」)
B="$ROOT/docs/handoffs/BOARD.md"; [ -f "$B" ] && echo "=== 현황판 (마지막 고침 $(date -r "$B" '+%m-%d %H:%M'))" && cat "$B"
D="$ROOT/DECISIONS.md"
if [ -f "$D" ]; then
  X="$ROOT/docs/decisions/exclusions.md"
  if [ -f "$X" ]; then
    # 배제 파일을 따로 둔 저장소(pause-work 스텝4) — 수백 항목을 통째로 읽으면 출력이 잘린다. 건수와 끝 20항목만 보고 나머지는 grep
    echo "배제 목록 $(grep -c '^- ' "$X")항목: $X (아래는 끝 20항목)"
    grep '^- ' "$X" | tail -20
  else
    # 배제 절 전체 — pause-work 가 상단에 고정하는 절이라 tail 로는 영영 안 읽힌다
    awk '/^## 배제/{p=1; print; next} p && /^## /{exit} p' "$D"
  fi
  # 마지막 날짜 절 2개
  START=$(grep -n '^## [0-9]\{4\}-[0-9]\{2\}-[0-9]\{2\}' "$D" | tail -2 | head -1 | cut -d: -f1)
  [ -n "$START" ] && tail -n +"$START" "$D"
fi
git log --oneline -5
git status --short
# precompact 자동 추출 검토 대기 — pause-work 기본 모드가 검토한다. 여기선 건수만 본다
P="$ROOT/docs/decisions/precompact-pending.md"
if [ -f "$P" ]; then
  N=$(grep -c '^- ' "$P")
  echo "precompact 검토 대기: ${N}항목 ($P)"
  if [ "$N" -gt 30 ]; then echo "⚠️ 검토 대기 ${N}항목 적체. pause-work 로 검토하면 비워진다"; fi
fi
```

DECISIONS 는 **배제 절 + 마지막 날짜 절 2개**만 읽는다. pause-work 가 배제 절을 파일 상단에 고정하므로
끝부분만 읽으면 배제가 빠진다. `docs/decisions/exclusions.md` 가 있는 저장소는 배제가 그 파일에 있고 끝 20항목만 읽는다.
그 저장소에서는 Next Action 을 시작하기 전에 그 작업의 키워드로 `grep -n <키워드> "$ROOT/docs/decisions/exclusions.md"` 를 돌린다. 더 오래된 결정이 필요하면 통째로 읽지 말고
`grep -rn <키워드> "$ROOT/DECISIONS.md" "$ROOT/docs/decisions/"` 로 찾는다(보존 기간이 지난 배제는
`docs/decisions/exclusions-*.md`, 검토 전 자동 추출은 `precompact-pending.md` 에 있다) — 오래된 날짜 절은 pause-work
보관 규칙이 `docs/decisions/YYYY-MM.md` 로 옮긴다.

`$ROOT/HANDOFF.md` 가 없으면 **바로 끝내지 말고** 아카이브를 확인한다:

```bash
ls -t "$ROOT/docs/handoffs/" 2>/dev/null | grep '^[0-9]' | head -3
```

날짜로 시작하는 파일만 HANDOFF 아카이브다. 같은 폴더의 `BOARD.md`(현황판)와 `human-*.md`(압축 훅이 남긴 사람 발언 전문)는 핸드오프가 아니다.
`precompact-*.md` 도 제외한다. PreCompact 훅이 같은 디렉터리에 쓰는 **대화 원문 덤프**라 HANDOFF 템플릿
(position·Next Action·Uncommitted)이 없다. 컴팩션이 pause 보다 나중이면 `ls -t` 최신이 덤프가 돼,
그걸 HANDOFF 로 읽으면 정합성 대조·제약 게이트가 전부 헛돈다. 덤프는 요약이 뭘 버렸는지 의심될
때만 따로 연다.

- **현황판이 있으면** 아카이브를 바로 고르지 않는다. 사용자가 주제를 말했으면 그 줄의 「문서」를 읽고, 말하지 않았으면 아래 워커 확인을 한 뒤
  열린 주제와 답 대기를 보이고 어느 주제를 이을지 묻는다. 가장 최근 아카이브의 주제가 현황판에 없으면 그것도 함께 보인다. 담당 워커가 없어진
  주제는 고르면 이 세션이 이어받는다고 적는다. 고른 답은 스텝4의 확인을 겸하되, 스텝2에서 새로 어긋난 것이 나오면 다시 확인받는다. 「문서」가 플랜 파일이면 그 파일의 「지금」·「진행」을
  Next Action 으로 보고 스텝5의 옮기기는 건너뛴다. 답할 사람이 없는 세션이면 가장 최근 아카이브로 이어 간다
- 현황판이 없고 아카이브가 있으면 가장 최근 것을 읽고 "활성 HANDOFF 없음 — `[파일명]`(아카이브) 기준으로
  복원합니다" 라고 밝힌 뒤 진행한다. 재개 직후 세션이 끊기면 정확히 이 상태가 된다
  (스텝5가 이미 옮겼으므로). **아카이브 HANDOFF 는 한 번 소비된 것이다** — Next Action 이
  `git log`·`git status` 상 이미 수행됐는지 대조하고 시작한다
- 아카이브도 현황판도 없으면 "핸드오프 없음 — 새 작업으로 시작" 보고 후 종료

### 2. 정합성 대조 — 목록뿐 아니라 항목의 정체까지

- HANDOFF의 "Uncommitted" 목록 ↔ 실제 `git status --short` 비교. 목록 첫 줄이 `워크트리: <경로> …` 면
  `git -C <경로> status --short` 와 대조한다(미커밋 변경은 그 워크트리에 있다). 그 경로가 없으면 "워크트리가 제거됨 —
  미커밋 변경 유실 가능" 으로 플래그한다.
- 어긋나면 **플래그**: "HANDOFF 작성 후 작업 트리가 변했습니다: [차이]. 확인 필요." — 조용히 넘어가지 말 것.
- 비대화 세션에서도 조용히 넘기지 않는다. 차이를 다음 HANDOFF 에 기록하고 진행한다.
- **잘못된 자리에 떨어진 결정 기록을 찾는다:**
  ```bash
  git status --short --untracked-files=all \
    | awk '$1=="??" && $2 ~ /\/(HANDOFF|DECISIONS)\.md$/ && $2 !~ /^docs\/handoffs\//{print $2}'
  ```
  결과가 있으면 열어 보고, 결정 기록이면 `$ROOT/DECISIONS.md` 에 이어 붙인 뒤 사용자에게 보고한다.
  실측 사례: 결정 11건이 `outputs/<slug>/DECISIONS.md` 에 갇혀 다음 트랙이 못 봤다. **목록 대조만
  하면 `??` 한 줄로 지나간다** — 목록에는 있었지만 그게 잘못된 자리의 결정 기록이라는 신호가 없었다.

- **현황판이 있으면** 이번 주제 줄이 문서와 맞는지 본다. 다른 주제는 파고들지 않되, 워커가 맡았다고 적힌 주제는 그 세션이 있는지만 본다
  (워커를 띄운 도구에 세션 목록이 있을 때만. 없으면 이 확인을 건너뛰고 그렇게 적는다). 없으면 플래그하고, 누가 이을지 사용자가 정한 뒤에 줄을 고친다.

### 3. Blocking Constraints 게이트

HANDOFF에 미체크 `- [ ] CONSTRAINT:` 항목이 있으면, 각 제약을 읽고 이해한 내용을 자기 말로
1줄씩 표명한 후 진행한다. 표명 없이 작업 시작 금지 — 한 번 관측된 추론이 사실로 굳어 세션마다
이월되는 것을 막는 게이트다.

`carried:` 카운터 증가와 `carried >= 3` 재검증 강제는 **`pause-work` 스텝2 가 담당한다.** 여기서
또 +1 하면 한 사이클에 2씩 올라 재검증이 실제 이월 횟수보다 일찍 터진다.

### 4. 상태 요약 제시
```
재개: [position] ([status])
완료: [N]건 / 잔여: [M]건
Next Action: [HANDOFF의 Next Action]
Blockers: [있으면 즉시 표시]
제약: [미체크 CONSTRAINT N건 — 이해 표명 완료]
플래그: [스텝2에서 어긋난 것. 없으면 생략]
안 하기로 한 것: [현황판에서 이번 주제의 것. 없으면 생략]
다른 주제: [현황판의 열린 주제 이름과 상태, 한 줄씩. 현황판이 없으면 이 줄 생략]
답 대기: [현황판 「답 대기」의 첫 줄 전부. 권함이 있으면 괄호로 붙이고 나머지 딸린 줄은 뺀다. 없으면 생략]
```

사용자 확인 후 Next Action 부터 시작한다. 비대화 세션이면 확인 없이 곧바로 실행한다(위 "경계").

### 5. HANDOFF 아카이브 (one-shot + 이력 보존)

Next Action 을 **실제로 착수한 뒤** 옮긴다:
```bash
mkdir -p "$ROOT/docs/handoffs" && mv "$ROOT/HANDOFF.md" "$ROOT/docs/handoffs/$(date +%Y-%m-%d-%H%M%S).md"
```

현황판에 이 주제 줄이 있으면 상태를 「진행」으로, 「지금·다음」을 지금 하는 일로, 문서를 옮긴 아카이브 경로로 고친다(옮긴 것이 없으면 문서는 그대로 둔다). `HANDOFF.md` 를 가리킨 채
두면 없는 파일을 가리킨다. 그 뒤 고치는 때와 규칙은 `pause-work` 「주제 현황판」을 따른다.

> 남겨두면 다음 pause 가 새 HANDOFF 를 쓸 때까지 낡은 `status`/`position` 이 읽힌다.
> 아카이브는 지우지 않는다 — 스텝1이 활성 HANDOFF 부재 시 여기서 복원한다.

### 6. 완료 판정

**검증하지 않은 완료는 완료가 아니다.** 테스트·타입체크·빌드 중 이 저장소에 있는 것을 실제로
돌려 통과를 확인한 경우에만 완료로 보고한다. 확인하지 못했으면 그대로 말하고, 다음 `pause-work`
의 "검증 상태" 섹션에 무엇을 못 봤는지 적는다.

사람 개입 없이 진행 불가한 상태가 되면 즉시 멈추고 `pause-work` 로 `status: blocked` 를 남긴다.
