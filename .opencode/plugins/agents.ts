// OpenCode plugin of the agent layer: it hands each event to `pixi run hook`,
// which holds the rules (tools/agents/agents.py). This file only translates.
// One default export serves both plugin APIs: V2 calls setup(), V1 calls server().
import { spawnSync } from "node:child_process";

// Ask agents.py, with a payload in Claude's format; the reason when it refuses.
function refusal(cwd: string, event: string, payload: object): string | undefined {
  const result = spawnSync("pixi", ["run", "--quiet", "hook", "claude", event], {
    cwd,
    input: JSON.stringify({ cwd, ...payload }),
    encoding: "utf8",
  });
  if (result.status === 2) return (result.stderr || result.stdout).trim();
  return undefined;
}

const SHELL = new Set(["shell", "bash"]);
const EDIT = new Set(["edit", "write"]);

function before(cwd: string, tool: string, args: any): void {
  const path = args?.path ?? args?.filePath;
  const reason = SHELL.has(tool)
    ? refusal(cwd, "PreToolUse", { tool_name: "Bash", tool_input: { command: args?.command } })
    : EDIT.has(tool) && path
      ? refusal(cwd, "PreToolUse", { tool_name: "Write", tool_input: { file_path: path } })
      : undefined;
  if (reason) throw new Error(reason);
}

function after(cwd: string, tool: string, args: any): string | undefined {
  const path = args?.path ?? args?.filePath;
  if (!EDIT.has(tool) || !path) return undefined;
  return refusal(cwd, "PostToolUse", { tool_name: "Write", tool_input: { file_path: path } });
}

export default {
  id: "dev-framework-with-ai",

  // OpenCode V2
  async setup(ctx: any) {
    const cwd = ctx.location?.directory ?? process.cwd();
    await ctx.tool.hook("execute.before", (event: any) => before(cwd, event.tool, event.input));
    await ctx.tool.hook("execute.after", (event: any) => {
      const report = event.status === "completed" && after(cwd, event.tool, event.input);
      if (report) {
        event.result = { ...event.result, content: [...(event.result.content ?? []), { type: "text", text: report }] };
      }
    });

    // When a turn ends, check the changed files; send the agent back once.
    const sentBack = new Set<string>();
    const controller = new AbortController();
    void (async () => {
      const events = ctx.event.subscribe({ types: ["session.execution.succeeded"], signal: controller.signal });
      for await (const event of events) {
        const session = event.data.sessionID;
        if (sentBack.delete(session)) continue;
        const report = refusal(cwd, "Stop", { stop_hook_active: false });
        if (!report) continue;
        sentBack.add(session);
        await ctx.session.synthetic({ sessionID: session, text: report });
      }
    })();
    return () => controller.abort();
  },

  // OpenCode V1 (1.18.29 and newer): no end-of-turn check
  async server(input: any) {
    const cwd = input?.directory ?? process.cwd();
    return {
      "tool.execute.before": async (event: any, output: any) => before(cwd, event.tool, output.args),
      "tool.execute.after": async (event: any, output: any) => {
        const report = after(cwd, event.tool, event.args);
        if (report) output.output = `${output.output ?? ""}\n\n${report}`;
      },
    };
  },
};
