# compact-handoff

Claude Code 대화가 길어져 압축될 때 사람이 한 말과 결정이 사라지지 않게 하고, 하던 일을 다른 세션으로 넘기게 해 주는 플러그인입니다. 훅과 스킬이 함께 들어 있습니다.

## 하는 일

| 때 | 하는 일 |
|---|---|
| 압축 직전 | 요약에 남길 것과 버릴 것을 지시하고, 대화 원문을 `docs/handoffs/precompact-<시각>.md`에 저장합니다 |
| 압축 직후 | 사람이 쓴 글과 질문에 고른 답을 원문 그대로 다시 넣습니다. 주제 현황판(`docs/handoffs/BOARD.md`)이 있으면 함께 넣습니다 |
| 새 대화 시작 | 현황판이 있으면 답을 기다리는 건수와 가장 급한 것을 한 줄로 알립니다 |
| `/compact-handoff:pause-work` | 하던 일을 `HANDOFF.md`에, 결정을 `DECISIONS.md`에 정리합니다 |
| `/compact-handoff:resume-work` | 새 세션에서 그 기록을 읽고 실제 작업 상태와 대조한 뒤 이어 갑니다 |

같은 대화를 계속할 때는 훅만으로 충분합니다. 두 스킬은 다른 세션으로 넘길 때 씁니다. "여기까지 하고 정리", "이어서 하자"처럼 말해도 됩니다.

## 설치 전에 알아 둘 것

- **대화 원문이 프로젝트 폴더에 파일로 남습니다.** 대화에 붙여 넣은 비밀번호나 고객 정보도 그대로 들어갑니다. 저절로 지워지지 않으니 필요 없으면 `docs/handoffs/`에서 직접 지우세요.
- **`.gitignore`를 고칩니다.** 위 파일이 커밋되지 않도록 `docs/handoffs/`가 무시 대상이 아니면 한 줄을 추가합니다.
- **외부로 보내는 것은 기본으로 없습니다.** 아래 「결정 자동 추출」을 켰을 때만 대화 원문을 Claude에 한 번 더 보냅니다.
- 홈 폴더에서 바로 연 대화에는 작동하지 않습니다. 프로젝트 폴더에서 여세요.
- `claude -p`처럼 사람이 없는 실행에서는 발언을 다시 넣지 않습니다.

## 필요한 것

- Claude Code (2.1.358에서 시험)
- `python3` 3.9 이상
- macOS 또는 Linux. 시험은 macOS 터미널에서만 했습니다. Windows는 지원하지 않습니다.

## 설치

Node.js 18 이상이 있으면 한 줄로 설치합니다.

```bash
npx github:rbals822/claude-compact-handoff
```

플러그인을 `~/.claude/compact-handoff/`에 복사하고 등록합니다. 새 판으로 바꿀 때도 같은 명령을 다시 실행합니다.

Node.js 없이 설치하려면 다음 두 줄을 씁니다. 두 방법 중 하나만 쓰세요.

```bash
claude plugin marketplace add rbals822/claude-compact-handoff
claude plugin install compact-handoff@compact-handoff
```

설치한 뒤 Claude Code를 새로 열어야 훅과 스킬이 적용됩니다. 설치하지 않고 한 번만 써 보려면 다음과 같이 엽니다.

```bash
claude --plugin-dir <내려받은 폴더>
```

이미 같은 일을 하는 PreCompact·SessionStart 훅이나 `pause-work`·`resume-work` 스킬이 있으면 두 번씩 작동합니다. 한쪽을 끄세요.

## 설정

**요약 규칙:** `~/.claude/CLAUDE.md`에 `# Compact instructions` 절이 있으면 그것을 쓰고, 없으면 [기본 규칙](rules/compact-instructions.md)을 씁니다. 바꾸고 싶으면 기본 규칙을 그 절로 복사해 고치세요.

**압축 시점:** 플러그인이 바꾸지 않습니다. Claude Code의 `/config`에서 각자 정하세요.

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
