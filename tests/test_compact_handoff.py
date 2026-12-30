"""
Role: compact_handoff.py 를 훅이 부르는 방식(stdin JSON) 그대로 돌려 확인한다
Key Features: 임시 git 저장소와 가짜 대화 기록, 임시 CLAUDE_CONFIG_DIR 로 사용자 설정과 격리
Dependencies: python3 표준 라이브러리, git
"""
import json
import os
import shutil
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
            {"type": "user", "entrypoint": entrypoint, "message": {"content": "배포는 하지 마 🚫"}},
            {"type": "assistant", "message": {"content": [{"type": "text", "text": "A안으로 고칠까요?"}]}},
            {"type": "user", "message": {"content": "응 진행해"}},
            {"type": "user", "message": {"content": [{"type": "tool_result", "content": "x"}]},
             "toolUseResult": {"answers": {"색은?": "파랑"}}},
        ]
        self.transcript.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows), encoding="utf-8")

    def run_hook(self, event, *args, cwd=None, entrypoint="cli", **extra):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "COMPACT_HANDOFF"))}
        env.update(CLAUDE_CONFIG_DIR=str(self.config), CLAUDE_CODE_ENTRYPOINT=entrypoint, PYTHONIOENCODING="cp949")  # 한글 윈도우의 기본 인코딩
        payload = {"hook_event_name": event, "cwd": str(cwd or self.root), "transcript_path": str(self.transcript), "session_id": "abcdefgh", **extra}
        r = subprocess.run([sys.executable, "-B", str(SCRIPT), *args], input=json.dumps(payload, ensure_ascii=False), capture_output=True, encoding="utf-8", env=env)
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
        for args, source in (("--board", "compact"), ("--start", "startup")):
            out = json.loads(self.run_hook("SessionStart", args, source=source))
            self.assertNotIn("systemMessage", out)  # 알릴 것이 없으면 사람 화면은 조용하다
            self.assertIn("현황판 규칙", out["hookSpecificOutput"]["additionalContext"])
        self.board()
        out = json.loads(self.run_hook("SessionStart", "--board", source="compact"))
        self.assertIn("색을 정해", out["hookSpecificOutput"]["additionalContext"])
        self.assertIn("답 대기 1건", out["systemMessage"])
        out = json.loads(self.run_hook("SessionStart", "--start", source="startup"))
        self.assertIn("답 대기 1건, 열린 주제 1건", out["systemMessage"])

    def test_stop_notifies_only_changes(self):
        self.assertEqual(self.run_hook("Stop", "--stop"), "")
        self.board()
        path = self.root / "docs" / "handoffs" / "BOARD.md"
        self.assertIn("[로고]", json.loads(self.run_hook("Stop", "--stop"))["systemMessage"])
        self.assertEqual(self.run_hook("Stop", "--stop"), "")
        path.write_text(path.read_text(encoding="utf-8").replace("기한은 01-05", "기한은 01-05\n  - 권함: 파랑"), encoding="utf-8")
        self.assertIn("(권함: 파랑)", json.loads(self.run_hook("Stop", "--stop"))["systemMessage"])
        path.write_text("## 답 대기\n\n없음\n", encoding="utf-8")
        self.assertEqual(self.run_hook("Stop", "--stop"), "")  # 답해서 지운 것은 알리지 않는다

    def test_start_notice_is_not_repeated_by_stop(self):
        self.board()
        self.run_hook("SessionStart", "--start", source="resume")
        self.assertEqual(self.run_hook("Stop", "--stop"), "")
        self.assertEqual(self.run_hook("Stop", "--stop", entrypoint="sdk-cli", session_id="other"), "")

    def test_long_history_stays_under_limit(self):
        rows = [{"type": "user", "entrypoint": "cli", "message": {"content": f"{i}번 " + "가" * 700}} for i in range(120)]
        self.transcript.write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
        out = self.run_hook("SessionStart", source="compact")
        self.assertLess(len(out), 10000)
        self.assertIn("119번", out)
        self.assertTrue((self.root / "docs" / "handoffs" / "human-abcdefgh.md").is_file())

    def test_registered_commands_run(self):
        # hooks.json 에 적힌 명령 그대로 돌린다. 경로에 빈칸이 있어도 돼야 한다
        if not shutil.which("sh"):
            self.skipTest("sh 없음")
        plugin = SCRIPT.parent.parent
        copy = self.root.parent / "plug in"
        for part in ("hooks", "scripts", "rules"):
            shutil.copytree(plugin / part, copy / part)
        command = json.loads((copy / "hooks" / "hooks.json").read_text(encoding="utf-8"))["hooks"]["PreCompact"][0]["hooks"][0]["command"]
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.config)}
        payload = json.dumps({"hook_event_name": "PreCompact", "cwd": str(self.root), "transcript_path": str(self.transcript)})
        r = subprocess.run([shutil.which("sh"), "-c", command.replace("${CLAUDE_PLUGIN_ROOT}", copy.as_posix())],
                           input=payload, capture_output=True, encoding="utf-8", env=env)
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertIn("반드시 남길 것", r.stdout)

    def test_rotate_decisions(self):
        old = "".join(f"## 2025-01-{d:02d}\n" + "- 결정 → 내용\n" * 60 for d in range(1, 11))
        (self.root / "DECISIONS.md").write_text("# Decisions Log\n\n" + old, encoding="utf-8")
        script = SCRIPT.parent.parent / "skills" / "pause-work" / "scripts" / "rotate_decisions.py"
        r = subprocess.run([sys.executable, "-B", str(script), "--root", str(self.root)], capture_output=True, encoding="utf-8",
                           env={**os.environ, "PYTHONIOENCODING": "cp949"})
        self.assertEqual((r.returncode, r.stderr), (0, ""))
        self.assertTrue((self.root / "docs" / "decisions" / "2025-01.md").is_file())

    def test_bad_input_never_blocks(self):
        r = subprocess.run([sys.executable, "-B", str(SCRIPT)], input="not json", capture_output=True, encoding="utf-8")
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
