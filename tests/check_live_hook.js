/*
 * Role: 설치된 플러그인의 훅을 실제 Claude Code 가 실행하는지 본다(CI 용)
 * Notes: 로그인하지 않은 `claude -p` 도 대화 시작 훅은 돌리고 디버그 기록에 종료 코드를 남긴다. 모델은 부르지 않는다.
 */
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");

const log = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "cch-")), "debug.log");
spawnSync(`claude -p hi --debug-file "${log}"`, { shell: true, encoding: "utf8", timeout: 60000 });
const text = fs.existsSync(log) ? fs.readFileSync(log, "utf8") : "";
const lines = text.split("\n").filter((l) => l.includes("SessionStart:startup") && l.includes("compact_handoff.py"));
console.log(lines.join("\n") || text.split("\n").filter((l) => /hook/i.test(l)).slice(0, 30).join("\n"));
process.exit(lines.some((l) => l.includes("finished with status 0")) ? 0 : 1);
