// Pi extension of the agent layer: it hands each event to `pixi run hook`,
// which holds the rules (tools/agents/agents.py). This file only translates.
// Pi loads project extensions once the project is trusted (/trust).
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { spawnSync } from "node:child_process";

// Ask agents.py, with a payload in Claude's format; the reason when it refuses.
function refusal(event: string, payload: object): string | undefined {
  const cwd = process.cwd();
  const result = spawnSync("pixi", ["run", "--quiet", "hook", "claude", event], {
    cwd,
    input: JSON.stringify({ cwd, ...payload }),
    encoding: "utf8",
  });
  if (result.status === 2) return (result.stderr || result.stdout).trim();
  return undefined;
}

function edited(toolName: string, input: any): string | undefined {
  return toolName === "edit" || toolName === "write" ? input?.path : undefined;
}

export default function (pi: ExtensionAPI) {
  pi.on("tool_call", async (event: any) => {
    const path = edited(event.toolName, event.input);
    const reason =
      event.toolName === "bash"
        ? refusal("PreToolUse", { tool_name: "Bash", tool_input: { command: event.input.command } })
        : path
          ? refusal("PreToolUse", { tool_name: "Write", tool_input: { file_path: path } })
          : undefined;
    if (reason) return { block: true, reason };
  });

  pi.on("tool_result", async (event: any) => {
    const path = edited(event.toolName, event.input);
    const report = path && refusal("PostToolUse", { tool_name: "Write", tool_input: { file_path: path } });
    if (report) return { content: [...event.content, { type: "text", text: report }] };
  });

  // Before the agent settles, check the changed files; send it back once.
  let sentBack = false;
  pi.on("agent_before_settle", async (event: any) => {
    if (sentBack) {
      sentBack = false;
      return;
    }
    const report = refusal("Stop", { stop_hook_active: false });
    if (!report) return;
    sentBack = true;
    const entry = { type: "custom_message", customType: "agents-check", content: report, display: true };
    return { entries: [...event.entries, entry], continue: true };
  });
}
