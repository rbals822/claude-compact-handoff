"""
Role: compact_handoff.py 를 훅이 부르는 방식(stdin JSON) 그대로 돌려 확인한다
Key Features: 임시 git 저장소와 가짜 대화 기록, 임시 CLAUDE_CONFIG_DIR 로 사용자 설정과 격리
Dependencies: python3 표준 라이브러리, git
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "compact_handoff.py"


class HookTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root, self.config = base / "repo", base / "config"
        self.root.mkdir()
        self.config.mkdir()
        subprocess.run(["git", "init", "-q"], cwd=self.root, check=True)
        self.transcript = base / "t.jsonl"
        self.write("cli")

    def write(self, entrypoint):
        rows = [
            {"type": "user", "entrypoint": entrypoint, "message": {"content": "배포는 하지 마"}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "A안으로 고칠까요?"}]}},
            {"type": "user", "message": {"content": "응 진행해"}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]},
             "toolUseResult": {"answers": {"색은?": "파랑"}}},
        ]
        self.transcript.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")

    def run_hook(self, event, *args, cwd=None, entrypoint="cli", **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "COMPACT_HANDOFF"))}
        env.update(CLAUDE_CONFIG_DIR=str(self.config), CLAUDE_CODE_ENTRYPOINT=entrypoint)
        payload = {"hook_event_name": event, "cwd": str(cwd or self.root), "transcript_path": str(self.transcript), "session_id": "abcdefgh", **extra}
        r = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], input=json.dumps(payload), capture_output=True, text=True, env=env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        return r.stdout

    def board(self):
        d = self.root / "docs" / "handoffs"
        d.mkdir(parents=True)
        (d / "BOARD.md").write_text("## 답 대기\n\n- [로고] 01-02 색을 정해 주세요. 기한은 01-05\n\n## 열린 주제\n\n| 주제 | 상태 |\n|---|---|\n| 로고 | 답 대기 |\n", encoding="utf-8")

    def test_precompact_default_rules_and_dump(self):
        self.assertIn("반드시 남길 것", self.run_hook("PreCompact", trigger="manual"))
        dump = next((self.root / "docs" / "handoffs").glob("precompact-*.md")).read_text(encoding="utf-8")
        self.assertIn("배포는 하지 마", dump)
        self.assertIn("[답] 파랑", dump)
        self.assertIn("docs/handoffs/", (self.root / ".gitignore").read_text(encoding="utf-8"))
        self.run_hook("PreCompact", trigger="manual")
        self.assertEqual((self.root / ".gitignore").read_text(encoding="utf-8").count("docs/handoffs/"), 1)
        self.assertFalse((self.root / "docs" / "decisions").exists())  # 자동 추출은 기본 꺼짐

    def test_user_rules_win(self):
        (self.config / "CLAUDE.md").write_text("# A\n\n# Compact instructions\n내 규칙\n\n# B\n다른 절\n", encoding="utf-8")
        self.assertEqual(self.run_hook("PreCompact").strip(), "내 규칙")

    def test_restore_human_words(self):
        out = self.run_hook("SessionStart", source="compact")
        for s in ("배포는 하지 마", "응 진행해", "A안으로 고칠까요?", "[답] 파랑"):
            self.assertIn(s, out)

    def test_unattended_gets_nothing(self):
        self.write("sdk-cli")
        self.assertEqual(self.run_hook("SessionStart", source="compact"), "")
        self.board()
        self.assertEqual(self.run_hook("SessionStart", "--start", source="startup", entrypoint="sdk-cli"), "")

    def test_board(self):
        self.assertEqual(self.run_hook("SessionStart", "--board", source="compact").strip(), "")
        self.assertEqual(self.run_hook("SessionStart", "--start", source="startup"), "")
        self.board()
        self.assertIn("색을 정해", self.run_hook("SessionStart", "--board", source="compact"))
        out = json.loads(self.run_hook("SessionStart", "--start", source="startup"))
        self.assertIn("답 대기 1건, 열린 주제 1건", out["systemMessage"])

    def test_long_history_stays_under_limit(self):
        rows = [{"type": "user", "entrypoint": "cli", "message": {"content": f"{i}번 " + "가" * 700}} for i in range(120)]
        self.transcript.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        out = self.run_hook("SessionStart", source="compact")
        self.assertLess(len(out), 10000)
        self.assertIn("119번", out)
        self.assertTrue((self.root / "docs" / "handoffs" / "human-abcdefgh.md").is_file())

    def test_bad_input_never_blocks(self):
        r = subprocess.run([sys.executable, "-B", str(SCRIPT)], input="not json", capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
