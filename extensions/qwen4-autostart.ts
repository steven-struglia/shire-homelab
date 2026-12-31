import { realpathSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

const provider = "local-qwen4";
const healthUrl = "http://127.0.0.1:9932/health";
const unit = "homelab-qwen4.service";
const logHint = `journalctl --user -u ${unit} -n 30`;
const root = resolve(dirname(realpathSync(fileURLToPath(import.meta.url))), "..");
const serverScript = resolve(root, "scripts/inference/try_qwen4.sh");

export default function (pi: ExtensionAPI) {
  let startup: Promise<void> | undefined;
  let controller: AbortController | undefined;
  let launch: ReturnType<ExtensionAPI["exec"]> | undefined;

  function systemctl(...args: string[]) {
    return pi.exec("systemctl", ["--user", ...args, unit], { timeout: 5000 });
  }

  async function health() {
    try {
      return (await fetch(healthUrl, { signal: AbortSignal.timeout(1500) })).status;
    } catch {
      return 0;
    }
  }

  async function start(ctx: ExtensionContext, signal: AbortSignal) {
    const status = await health();
    signal.throwIfAborted();
    if (status === 200) return;
    if (status !== 0 && status !== 503) throw new Error(`Unexpected HTTP ${status} from ${healthUrl}`);

    ctx.ui.setStatus("qwen4", "Starting Qwen4…");
    if (status === 0) {
      // One named transient user service across Pi sessions. Systemd owns the
      // server and its children, not the first Pi session to request it.
      launch = pi.exec("systemd-run", [
        "--user", "--collect", `--unit=${unit}`, "--property=Type=exec",
        `--working-directory=${root}`, "--", serverScript,
      ], { timeout: 10000 });
      const result = await launch;
      signal.throwIfAborted();
      if (result.code !== 0 && (await systemctl("is-active")).code !== 0 && (await health()) === 0) {
        throw new Error(result.stderr.trim() || "Could not start the Qwen4 user service");
      }
    }

    const deadline = Date.now() + 180_000;
    while (Date.now() < deadline) {
      signal.throwIfAborted();
      const current = await health();
      if (current === 200) return;
      if (current !== 0 && current !== 503) throw new Error(`Unexpected HTTP ${current} from ${healthUrl}`);
      if (current === 0 && (await systemctl("is-active")).code !== 0) {
        throw new Error("Qwen4 stopped before it became ready");
      }
      await delay(1000, undefined, { signal });
    }
    throw new Error("Qwen4 did not become ready within 3 minutes");
  }

  function ensureReady(ctx: ExtensionContext) {
    if (!startup) {
      const attempt = new AbortController();
      controller = attempt;
      startup = start(ctx, attempt.signal).catch((error: unknown) => {
        if (!attempt.signal.aborted) ctx.ui.notify(`Qwen4: ${String(error)}. Logs: ${logHint}`, "error");
        throw error;
      }).finally(() => {
        ctx.ui.setStatus("qwen4", undefined);
        startup = undefined;
        controller = undefined;
        launch = undefined;
      });
    }
    return startup;
  }

  pi.on("model_select", (event, ctx) => {
    if (event.model.provider === provider) void ensureReady(ctx).catch(() => {});
    else ctx.ui.setStatus("qwen4", undefined);
  });

  // Also covers restored sessions, direct CLI selection, and a stopped server.
  pi.on("before_provider_request", async (_event, ctx) => {
    if (ctx.model?.provider === provider) await ensureReady(ctx);
  });

  pi.registerCommand("qwen4-stop", {
    description: "Stop the Pi-managed Qwen4 server and free GPU memory",
    handler: async (_args, ctx) => {
      controller?.abort();
      await launch?.catch(() => {});
      const result = await systemctl("stop");
      if ((await health()) !== 0) {
        ctx.ui.notify("A Qwen4 server is still running; if you started it in another terminal, stop it there.", "warning");
      } else if (result.code === 0 || /not loaded/.test(result.stderr)) {
        ctx.ui.notify("Pi-managed Qwen4 is stopped", "info");
      } else {
        ctx.ui.notify(result.stderr.trim() || "Could not stop the Qwen4 user service", "error");
      }
    },
  });
}
