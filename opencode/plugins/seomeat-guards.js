/**
 * SEOMEAT scope guard for OpenCode.
 *
 * Thin adapter around the bundled Python guard
 * (`seomeat-killer-copywriters/scripts/seomeat_pretool_guard.py`).
 * The guard only becomes active in a workspace that contains
 * `.seomeat-active-run.json`, i.e. while a SEOMEAT Run Pack is running there.
 * With no active Run Pack this plugin does nothing and adds no overhead
 * beyond a single `existsSync` check per write/shell tool call.
 *
 * Contract: Python guard reads a Claude-style payload on stdin and returns
 * exit code 2 (block) with the reason on stderr, or 0 (allow).
 */

const fs = require("fs")
const os = require("os")
const path = require("path")
const { spawnSync } = require("child_process")

const PLUGIN_ROOT =
  process.env.SEOMEAT_PLUGIN_ROOT ||
  path.join(os.homedir(), ".config", "opencode", "seomeat-killer-copywriters")
const GUARD = path.join(PLUGIN_ROOT, "scripts", "seomeat_pretool_guard.py")
const PYTHON = process.env.SEOMEAT_PYTHON || "python3"
const MARKER = ".seomeat-active-run.json"
const MAX_UP_LEVELS = 12
const TIMEOUT_MS = 15000

// OpenCode tool id -> tool_name the Python guard understands.
const TOOL_MAP = {
  write: "Write",
  edit: "Edit",
  patch: "apply_patch",
  shell: "shell",
}

function findRunWorkspace(start) {
  if (!start) return undefined
  const home = path.resolve(os.homedir())
  let dir = path.resolve(start)
  for (let i = 0; i < MAX_UP_LEVELS; i += 1) {
    // Never arm the guard for the home directory or the filesystem root:
    // a stray marker there must not gate unrelated work.
    if (dir === home || dir === path.parse(dir).root) break
    const candidate = path.join(dir, MARKER)
    try {
      const stat = fs.lstatSync(candidate)
      if (stat.isFile() && !stat.isSymbolicLink()) return dir
    } catch {
      // keep walking up
    }
    const parent = path.dirname(dir)
    if (parent === dir) break
    dir = parent
  }
  return undefined
}

function buildToolInput(tool, args) {
  const source = args && typeof args === "object" ? args : {}
  const input = { ...source }

  const filePath = source.file_path || source.filePath || source.path
  if (filePath) input.file_path = filePath

  if (tool === "shell") {
    input.command = source.command || ""
  } else if (tool === "patch") {
    input.command =
      source.patch || source.patchText || source.diff || source.input || ""
  } else if (tool === "edit") {
    if (source.oldString !== undefined && input.old_string === undefined) {
      input.old_string = source.oldString
    }
    if (source.newString !== undefined && input.new_string === undefined) {
      input.new_string = source.newString
    }
  }
  return input
}

function runGuard(payload, cwd) {
  return spawnSync(PYTHON, ["-X", "utf8", GUARD], {
    input: JSON.stringify(payload),
    cwd,
    timeout: TIMEOUT_MS,
    encoding: "utf8",
    maxBuffer: 1024 * 1024,
  })
}

const plugin = {
  async setup(ctx) {
    const baseDir =
      (ctx && ctx.location && ctx.location.directory) || process.cwd()

    await ctx.tool.hook("execute.before", async (event) => {
      const tool = String(event && event.tool)
      const mapped = TOOL_MAP[tool]
      if (!mapped) return

      const workspace = findRunWorkspace(baseDir)
      if (!workspace) return

      const payload = {
        hook_event_name: "PreToolUse",
        cwd: workspace,
        session_id: event.sessionID,
        tool_name: mapped,
        tool_input: buildToolInput(tool, event.input),
      }

      let result
      try {
        result = runGuard(payload, workspace)
      } catch {
        return // never break normal work because of the guard itself
      }

      if (result.error) return
      if (result.status === 2) {
        const reason =
          (result.stderr || "").trim() ||
          "SEOMEAT scope guard blocked this write: the active Run Pack owns this step."
        throw new Error(reason)
      }
    })
  },
}
Object.defineProperty(plugin, "id", {
  value: "seomeat-guards",
  enumerable: false,
  writable: false,
  configurable: false,
})
module.exports = plugin
