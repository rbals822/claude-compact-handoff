#!/bin/sh
# Role: 플러그인 안의 파이썬 스크립트를 맥·리눅스·윈도우(Git Bash)에서 같은 명령으로 실행한다
# Usage: sh py.sh <플러그인 루트 기준 스크립트 경로> [인자...]
# Notes: 윈도우의 python3 는 Microsoft Store 안내용 가짜 실행 파일일 수 있고 종료 코드 49 로 끝난다. 그때는 다음 이름을 쓴다.
#        파이썬이 없을 때 2 로 끝내지 않는다. 훅에서 2 는 「막기」라는 뜻이라 압축이 막힌다.
root=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd) || exit 1
script=$1
shift
case "$(uname -s)" in
  MINGW*|MSYS*|CYGWIN*) names="python python3 py" ;;
  *) names="python3 python" ;;
esac
for name in $names; do
  command -v "$name" >/dev/null 2>&1 || continue
  "$name" "$root/$script" "$@"
  code=$?
  [ "$code" -eq 49 ] || exit "$code"
done
echo "compact-handoff: python3 3.9 이상을 찾지 못했습니다." >&2
exit 1
