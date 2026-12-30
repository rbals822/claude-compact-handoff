# compact-handoff

Claude Code 대화가 길어져 압축될 때 사람이 한 말과 결정이 사라지지 않게 하고, 하던 일을 다른 세션으로 넘기게 해 주는 플러그인입니다. 훅과 스킬이 함께 들어 있습니다.

![짧은 답과 승인한 범위는 요약에서 빠질 수 있지만, compact-handoff를 쓰면 사람이 한 말의 원문이 압축 뒤에도 다시 들어간다는 예시 그림](docs/images/why.png)

Claude Code에 아래 한 줄을 붙여 넣으면 알아서 설치합니다.

```text
https://github.com/rbals822/claude-compact-handoff 설치해줘
```

직접 설치하려면 터미널에서 실행하세요.

```bash
npx github:rbals822/claude-compact-handoff
```

설치하기 전에 [알아 둘 것](#설치-전에-알아-둘-것)을 먼저 읽어 주세요. 대화 원문이 프로젝트 폴더에 저장됩니다.

## 왜 필요한가

### 자동 압축이 예전보다 일찍 일어납니다

Claude Code 2.1.334부터 100만 토큰을 쓰는 모델 대부분의 자동 압축 기준이 **약 40만 토큰**으로 바뀌었습니다([변경 기록](https://github.com/anthropics/claude-code/blob/main/CHANGELOG.md), 순차 적용). 실제 압축은 약 36만 7천 토큰에서 시작합니다([공식 문서](https://code.claude.com/docs/en/model-config)). 한도인 100만 토큰 가까이까지 기다리지 않으므로, 긴 작업에서는 압축을 더 자주 만납니다. 오래 자리를 비운 대화는 그 전에 압축되기도 합니다.

Anthropic은 비용과 성능을 함께 고려해 정한 값이라고 설명합니다. 그래서 이 플러그인은 압축을 막지 않고, 압축될 때 빠지기 쉬운 것을 채웁니다.

### 요약에서는 짧은 답과 답을 못 받은 질문이 빠지기 쉽습니다

공식 문서도 요약이 요청과 핵심 코드는 남기지만 [대화 초반의 자세한 지시는 사라질 수 있다](https://code.claude.com/docs/en/how-claude-code-works)고 설명합니다. 만든 사람의 실제 대화 8개에서 압축 44번을 살펴본 결과는 이렇습니다(2026년 12월, 원문을 다시 넣는 기능을 만들기 전).

| 살펴본 지시·결정·질문 | 요약에서 빠진 것 |
|---|---|
| 전체 222건 | **15건** |
| 그중 답을 못 받은 질문과 권고 | 11건 |
| 그중 질문 창에서 고른 짧은 답 | 3건 |
| 그 밖 | 1건 |
| 그중 "하지 마"처럼 직접 말한 금지 | 0건 |

기본 요약도 대부분은 잘 지킵니다. 문제는 빠진 몇 건이 "어느 안으로 승인했는지", "무엇을 골랐는지"처럼 다음 작업을 좌우한다는 점입니다. 한 사람의 대화를 살펴본 결과라 사람마다 다를 수 있고, 플러그인을 쓴 뒤 얼마나 줄었는지는 아직 재지 않았습니다.

### 기본 압축과 무엇이 다른가

| | 기본 자동 압축 | compact-handoff를 함께 쓸 때 |
|---|---|---|
| 내가 한 말과 고른 답 | 요약에 담긴 만큼 남음 | 원문을 다시 넣음 |
| 답을 못 받은 질문 | 요약에 담긴 만큼 남음 | 지우지 말라고 요약에 지시하고, 현황판에 적은 것은 다시 넣음 |
| 압축 전 대화를 다시 보기 | Claude Code의 세션 기록에서 찾음 | 프로젝트 폴더의 읽기 쉬운 파일로도 남음 |
| 다른 세션으로 넘기기 | 직접 정리 | `pause-work`와 `resume-work`로 정리 |

**이런 분께 맞습니다:** 한 대화에서 몇 시간씩 일하거나, 여러 일을 번갈아 시키거나, "응, 진행해"처럼 짧게 답하며 일하는 경우입니다. 대화가 짧아 압축을 거의 만나지 않으면 필요 없습니다.

## 하는 일

![압축 직전에는 요약에 남길 것을 지시하고 원문을 저장하며, 압축 직후에는 사람이 한 말과 현황판을 다시 넣는 흐름](docs/images/flow.png)

| 때 | 하는 일 |
|---|---|
| 압축 직전 | 요약에 남길 것과 버릴 것을 지시하고, 대화 원문을 `docs/handoffs/precompact-<시각>.md`에 저장합니다 |
| 압축 직후 | 사람이 쓴 글과 질문에 고른 답을 원문 그대로 다시 넣습니다. 주제 현황판(`docs/handoffs/BOARD.md`)이 있으면 함께 넣고, 답할 것이 있으면 화면에 알립니다 |
| 대화를 새로 열거나 다시 열 때 | 답을 기다리는 건수와 가장 급한 것을 화면에 한 줄로 알립니다 |
| Claude의 답변이 끝날 때 | 답을 기다리는 질문이 새로 생기거나 바뀌었을 때만 그 질문을 화면에 알립니다 |
| `/compact-handoff:board` | 기다리는 질문을 선택 창으로 물어 답을 받고 정리합니다 |
| `/compact-handoff:pause-work` | 하던 일을 `HANDOFF.md`에, 결정을 `DECISIONS.md`에 정리합니다 |
| `/compact-handoff:resume-work` | 새 세션에서 그 기록을 읽고 실제 작업 상태와 대조한 뒤 이어 갑니다 |

다시 넣는 글은 한 번에 약 9,500자까지입니다. 넘으면 긴 글을 줄이고 고른 답과 최근 글을 먼저 넣으며, 전문은 `docs/handoffs/`에 파일로 남깁니다.

## 답을 기다리는 질문은 어떻게 확인하고 답하나

일하다 보면 Claude의 질문에 답하지 않고 다른 일로 넘어갈 때가 있습니다. 그런 질문은 잊히지 않도록 **주제 현황판**(`docs/handoffs/BOARD.md`)에 적어 둡니다. 별도 앱은 필요 없습니다. Claude Code 화면에서 알림을 보고 골라서 답합니다.

![화면에 답을 기다리는 질문이 뜨고, 질문 창에서 답을 고르면 현황판이 정리되는 흐름](docs/images/board.png)

**1. 알림을 봅니다.** 새 질문이 현황판에 적히면 답변 끝에 이렇게 표시됩니다. 대화를 새로 열거나, 다시 열거나, 압축된 직후에도 남은 건수를 알려 줍니다.

```text
현황판에 답을 기다리는 질문이 1건 추가되거나 바뀌었습니다.
- [로고] 12-29 로고 색을 정해 주세요. 기한은 01-05 (권함: 파랑)
선택해서 답하기: /compact-handoff:board
```

**2. `/compact-handoff:board`를 실행합니다.** 질문이 선택 창으로 하나씩 나옵니다. 화살표로 고르거나 직접 쓰면 됩니다. 아직 정하지 못했으면 「나중에 정하기」를 고르세요.

**3. 나머지는 Claude가 정리합니다.** 답한 질문은 현황판에서 지우고, 정한 내용은 `DECISIONS.md`에 남깁니다. 하지 않기로 한 일은 따로 적어 다시 묻지 않게 합니다.

알아 둘 점도 있습니다.

- 무엇을 현황판에 적을지는 Claude가 판단하므로 빠뜨릴 수 있습니다. 그럴 때는 "이 질문 현황판에 적어 둬"라고 말하세요.
- 이 규칙을 알려 주려고 대화를 새로 열 때와 압축 직후에 짧은 글을 Claude에게 넣습니다. 정할 것을 물을 때 글 대신 선택 창을 쓰라는 내용도 들어 있습니다.
- Claude Code를 닫아 둔 동안에는 알림이 오지 않습니다.
- 화면 알림은 macOS 터미널에서 확인했습니다. VS Code와 데스크톱 앱에서는 확인하지 못했습니다.

## pause-work와 resume-work는 언제 쓰나

**같은 일을 계속한다면 쓸 필요가 없습니다.** 압축이 여러 번 거듭돼도 훅이 매번 대화 처음부터의 사람 발언을 원문에서 다시 뽑아 넣으므로, 요약을 다시 요약하면서 지시가 닳는 일을 줄여 줍니다. 두 스킬은 **지금 대화를 끝내고 새 대화에서 이어 갈 때** 씁니다.

![지금 세션에서 pause-work로 HANDOFF.md와 DECISIONS.md를 만들고 새 세션에서 resume-work로 이어 가는 흐름](docs/images/handoff.png)

| 상황 | 이렇게 하세요 |
|---|---|
| 같은 일을 계속함 (압축이 여러 번 일어나도) | 그대로 진행. 압축은 훅에 맡김 |
| 잠시 쉬었다가 같은 대화로 돌아옴 | `claude --resume`으로 그 대화를 다시 엶 |
| 하던 일을 멈추고 다른 일을 먼저 함 | `pause-work` → 새 대화에서 다른 일 → 돌아올 때 `resume-work` |
| 큰 단계가 끝나 새 대화로 가볍게 시작하고 싶음 | `pause-work` → `/clear` → `resume-work` |
| 같은 프로젝트의 다른 세션에 일을 넘김 | `pause-work` → 그 세션에서 `resume-work` |

훅이 원문으로 되살리는 것은 **사람이 한 말과 고른 답**입니다. Claude가 알아낸 원인이나 실패한 시도는 요약 지시로 챙기지만 원문을 다시 넣지는 않습니다. 아주 긴 대화에서 이런 내용이 빠지는 것이 보이면, 그때 `pause-work`로 파일에 남겨 두세요.

### 왜 pause-work로 정리하나

새 대화는 앞 대화를 모릅니다. `pause-work`는 이어받는 데 필요한 것만 파일로 남깁니다.

- 어디까지 했고, 다음에 할 일은 무엇인지
- 무엇을 왜 정했고, 어떤 방법이 실패했는지
- 확인하지 못한 것과 사람의 답을 기다리는 것
- 아직 커밋하지 않은 변경

긴 대화를 통째로 끌고 가지 않아 새 대화를 가볍게 시작할 수 있습니다.

### 왜 resume-work로 이어받나

`HANDOFF.md`만 읽혀도 내용은 전달되지만, 그사이 파일이 바뀌었으면 틀린 상태에서 시작하게 됩니다. `resume-work`는 다음을 함께 합니다.

- 기록과 실제 파일 상태를 비교해 달라진 점을 알려 줍니다.
- 이미 실패한 방법과 지켜야 할 제약을 먼저 확인합니다.
- 다음 할 일을 보여 주고, 확인을 받은 뒤 시작합니다.
- 일을 시작하면 쓴 `HANDOFF.md`를 `docs/handoffs/`로 옮겨, 낡은 기록을 다시 읽지 않게 합니다.

명령을 외우지 않아도 됩니다. "여기까지 하고 정리", "이어서 하자"처럼 말하면 됩니다.

## 설치 전에 알아 둘 것

- **대화 원문이 프로젝트 폴더에 파일로 남습니다.** 대화에 붙여 넣은 비밀번호나 고객 정보도 그대로 들어갑니다. 저절로 지워지지 않으니 필요 없으면 `docs/handoffs/`에서 직접 지우세요.
- **`.gitignore`를 고칩니다.** 위 파일이 커밋되지 않도록 `docs/handoffs/`가 무시 대상이 아니면 한 줄을 추가합니다.
- **외부로 보내는 것은 기본으로 없습니다.** 아래 「결정 자동 추출」을 켰을 때만 대화 원문을 Claude에 한 번 더 보냅니다.
- 홈 폴더에서 바로 연 대화에는 작동하지 않습니다. 프로젝트 폴더에서 여세요.
- `claude -p`처럼 사람이 없는 실행에서는 발언을 다시 넣지 않습니다.

## 필요한 것

- Claude Code (2.1.358에서 시험)
- 파이썬 3.9 이상
- Windows, macOS, Linux

| 확인한 것 | Windows | macOS | Linux |
|---|---|---|---|
| 설치와 제거, 스크립트 자동 시험 | ✅ | ✅ | ✅ |
| 실제 Claude Code가 훅을 실행 | ✅ | ✅ | ✅ |
| 대화하면서 압축·알림·선택 창까지 확인 | 아직 | ✅ | 아직 |

위 두 줄은 코드를 올릴 때마다 GitHub에서 [자동으로 시험](.github/workflows/test.yml)합니다.

### Windows에서 준비할 것

- [파이썬](https://www.python.org/downloads/)을 설치할 때 **Add python.exe to PATH**를 켜세요. Microsoft Store 안내 창만 뜨는 `python3`는 진짜 파이썬이 아닙니다.
- [Git for Windows](https://git-scm.com/downloads/win) 설치를 권합니다. `npx`로 설치하면 Git Bash가 없어도 훅은 작동하지만, `claude plugin` 명령으로 설치하는 방법에는 필요하고 스킬도 더 매끄럽게 작동합니다.
- 파이썬을 다른 버전으로 바꿨다면 `npx` 설치 명령을 한 번 더 실행하세요. 설치할 때 찾은 파이썬 위치를 쓰기 때문입니다.

## 설치

설치한 뒤에는 **Claude Code를 새로 열어야** 훅과 스킬이 적용됩니다.

### Claude에게 맡기기

컴퓨터에서 실행 중인 Claude Code에 아래 한 줄을 붙여 넣으세요.

```text
https://github.com/rbals822/claude-compact-handoff 설치해줘
```

권한 설정에 따라 명령을 실행해도 되는지 묻는 창이 뜰 수 있습니다. 내용을 확인하고 허용하세요. 웹이나 앱의 일반 채팅에서는 내 컴퓨터에 설치할 수 없습니다.

### 직접 설치하기

Node.js 18 이상과 git이 있으면 터미널에서 한 줄로 설치합니다.

```bash
npx github:rbals822/claude-compact-handoff
```

플러그인을 `~/.claude/compact-handoff/`에 복사하고 등록합니다. 새 판으로 바꿀 때도 같은 명령을 다시 실행합니다.

Node.js 없이 설치하려면 다음 두 줄을 씁니다. 두 방법 중 하나만 쓰세요.

```bash
claude plugin marketplace add rbals822/claude-compact-handoff
claude plugin install compact-handoff@compact-handoff
```

설치하지 않고 한 번만 써 보려면 다음과 같이 엽니다.

```bash
claude --plugin-dir <내려받은 폴더>
```

이미 같은 일을 하는 PreCompact·SessionStart 훅이나 `pause-work`·`resume-work` 스킬이 있으면 두 번씩 작동합니다. 한쪽을 끄세요.

## 설정

**요약 규칙:** `~/.claude/CLAUDE.md`에 `# Compact instructions` 절이 있으면 그것을 쓰고, 없으면 [기본 규칙](rules/compact-instructions.md)을 씁니다. 바꾸고 싶으면 기본 규칙을 그 절로 복사해 고치세요.

**압축 시점:** 플러그인이 바꾸지 않습니다. Claude Code에서 `/autocompact 500k`처럼 직접 정할 수 있습니다. `/autocompact 1m`은 예전처럼 늦게, `/autocompact auto`는 기본값으로 압축합니다.

**결정 자동 추출 (기본 꺼짐):** 압축할 때마다 대화 원문을 Haiku로 보내 결정만 뽑고 `docs/decisions/precompact-pending.md`에 모읍니다. 사용량이 들고, 뽑힌 것 대부분은 검토에서 버려집니다. 켜려면 `~/.claude/settings.json`에 다음을 넣습니다. 모인 항목은 `pause-work`가 검토합니다.

```json
{ "env": { "COMPACT_HANDOFF_DECISIONS": "1" } }
```

## 끄기와 지우기

```bash
claude plugin disable compact-handoff@compact-handoff     # 잠시 끄기
npx github:rbals822/claude-compact-handoff uninstall                       # npx로 설치했을 때 지우기
claude plugin uninstall compact-handoff@compact-handoff   # claude plugin으로 설치했을 때 지우기
```

지워도 프로젝트에 만든 `HANDOFF.md`, `DECISIONS.md`, `docs/handoffs/`, `docs/decisions/`와 `.gitignore`에 추가한 줄은 남습니다.

## 고치는 사람에게

```bash
python3 -m unittest discover -s tests
claude plugin validate .
```

## 라이선스

[MIT](LICENSE). 저작권 표시만 남기면 자유롭게 쓰고, 고치고, 다시 배포할 수 있습니다.
