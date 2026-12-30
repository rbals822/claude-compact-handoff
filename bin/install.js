#!/usr/bin/env node
/*
 * Role: `npx` 한 줄로 플러그인을 설치하거나(`install`, 기본) 지운다(`uninstall`)
 * Key Features: 사전 확인(claude·python3), 고정 폴더로 복사, claude plugin CLI 로 등록, 다시 실행하면 새 판으로 교체
 * Dependencies: node 18+ 표준 모듈, claude CLI, python3 3.9+
 * Notes: npx 가 받은 폴더는 캐시라 언제든 지워진다. 그 경로를 등록하면 훅이 조용히 멈추므로 Claude 설정 폴더로 옮긴 뒤 등록한다.
 *        윈도우에는 Git Bash 가 없을 수도 있어, 찾은 python.exe 를 셸 없이 바로 부르도록 훅 등록을 바꿔 쓴다.
 */
"use strict";
const fs = require("fs");
const os = require("os");
const path = require("path");
const { spawnSync } = require("child_process");

const NAME = "compact-handoff";
const ID = `${NAME}@${NAME}`;
const SRC = path.resolve(__dirname, "..");
const CONFIG = process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), ".claude");
const DEST = path.join(CONFIG, NAME);
const PARTS = [".claude-plugin", "hooks", "rules", "scripts", "skills", "README.md", "LICENSE"];

const WINDOWS = process.platform === "win32";

const run = (cmd, args) => spawnSync(cmd, args, { encoding: "utf8" });

// claude 를 부른다. 윈도우에서 npm 으로 설치한 claude 는 .cmd 라 셸을 거쳐야 하고, 그때는 빈칸 있는 경로를 따옴표로 감싼다
function runClaude(args) {
  if (!WINDOWS) return run("claude", args);
  const found = (run("where", ["claude"]).stdout || "").split(/\r?\n/).filter(Boolean);
  const exe = found.find((p) => /\.exe$/i.test(p));
  if (exe) return run(exe, args);
  const cmd = found.find((p) => /\.cmd$/i.test(p));
  if (!cmd) return { status: 1 };
  return spawnSync([cmd, ...args].map((a) => `"${a}"`).join(" "), { encoding: "utf8", shell: true });
}

// 3.9 이상인 파이썬의 실제 경로. 윈도우의 python3 는 스토어 안내용 가짜일 수 있어 직접 돌려 보고 고른다
function findPython() {
  const code = "import sys; print(sys.executable) if sys.version_info >= (3, 9) else sys.exit(1)";
  for (const name of WINDOWS ? ["python", "python3", "py"] : ["python3"]) {
    const r = run(name, ["-X", "utf8", "-c", code]);
    if (r.status === 0 && r.stdout.trim()) return r.stdout.trim();
  }
  return null;
}

// 훅 등록을 셸 없이 python.exe 를 바로 부르는 꼴로 바꾼다
function useWindowsPython(dir, python) {
  const file = path.join(dir, "hooks", "hooks.json");
  const config = JSON.parse(fs.readFileSync(file, "utf8"));
  for (const groups of Object.values(config.hooks)) {
    for (const hook of groups.flatMap((g) => g.hooks)) {
      const [, script, rest] = hook.command.match(/py\.sh" (\S+)(.*)$/);
      hook.command = python;
      hook.args = ["${CLAUDE_PLUGIN_ROOT}/" + script, ...rest.trim().split(/\s+/).filter(Boolean)];
    }
  }
  fs.writeFileSync(file, JSON.stringify(config, null, 2) + "\n");
}

// 이유를 한 줄로 알리고 끝낸다
function fail(message) {
  console.error(`설치 도구 오류: ${message}`);
  process.exit(1);
}

// claude 명령을 돌리고 실패하면 그 출력을 그대로 보인다
function claude(...args) {
  const r = runClaude(args);
  if (r.status !== 0) fail(`claude ${args.join(" ")}\n${r.stdout || ""}${r.stderr || ""}`);
}

// 파일을 하나씩 복사한다. 윈도우의 Node 22 는 fs.cpSync 에 한글 경로를 주면 엉뚱한 이름의 폴더에 복사한다
function copy(from, to) {
  if (!fs.statSync(from).isDirectory()) return fs.copyFileSync(from, to);
  fs.mkdirSync(to, { recursive: true });
  for (const name of fs.readdirSync(from)) copy(path.join(from, name), path.join(to, name));
}

// 이 도구가 만든 폴더인지 본다. 이름만 같은 남의 폴더를 덮어쓰거나 지우지 않기 위해서다
function isOurs(dir) {
  try {
    return JSON.parse(fs.readFileSync(path.join(dir, ".claude-plugin", "plugin.json"), "utf8")).name === NAME;
  } catch {
    return false;
  }
}

function install() {
  const python = findPython();
  if (!python) fail(`파이썬 3.9 이상이 필요합니다.${WINDOWS ? " https://www.python.org/downloads/ 에서 설치할 때 「Add python.exe to PATH」를 켜세요." : ""}`);
  if (fs.existsSync(DEST) && !isOurs(DEST)) fail(`${DEST} 에 다른 내용이 있어 멈췄습니다.`);

  // 옆에 다 복사한 뒤 바꿔 끼운다. 도중에 끊겨도 반쪽짜리 플러그인이 남지 않게
  const next = `${DEST}.new-${process.pid}`;
  fs.mkdirSync(next, { recursive: true });
  for (const p of PARTS) copy(path.join(SRC, p), path.join(next, p));
  if (WINDOWS) useWindowsPython(next, python);
  try {
    fs.rmSync(DEST, { recursive: true, force: true, maxRetries: 5, retryDelay: 200 });
    fs.renameSync(next, DEST);
  } catch (e) {
    fail(`${DEST} 를 바꾸지 못했습니다. Claude Code 를 모두 닫고 다시 실행하세요. (${e.code})`);
  }

  claude("plugin", "marketplace", "add", DEST);
  claude("plugin", "install", ID);
  console.log(`설치했습니다: ${DEST}\nClaude Code 를 새로 열면 적용됩니다.`);
  console.log("압축할 때마다 대화 원문이 프로젝트의 docs/handoffs/ 에 저장됩니다. 자세한 내용은 README.md 에 있습니다.");
  try {
    const s = JSON.parse(fs.readFileSync(path.join(CONFIG, "settings.json"), "utf8"));
    if (s.hooks && s.hooks.PreCompact) console.log("주의: settings.json 에 다른 PreCompact 훅이 있습니다. 같은 일을 하는 훅이면 한쪽을 끄세요.");
  } catch {} // 설정 파일이 없으면 겹칠 훅도 없다
}

function uninstall() {
  claude("plugin", "uninstall", ID);
  claude("plugin", "marketplace", "remove", NAME);
  if (isOurs(DEST)) fs.rmSync(DEST, { recursive: true, force: true });
  console.log("지웠습니다. 프로젝트에 만든 HANDOFF.md, DECISIONS.md, docs/ 의 기록은 그대로 있습니다.");
}

if (runClaude(["--version"]).status !== 0) fail("claude 명령을 찾지 못했습니다. Claude Code 를 먼저 설치하세요.");
const command = process.argv[2] || "install";
if (command === "install") install();
else if (command === "uninstall") uninstall();
else fail(`모르는 명령입니다: ${command} (install 또는 uninstall)`);
