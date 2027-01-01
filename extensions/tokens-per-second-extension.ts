import { type ExtensionAPI, type MessageEndEvent, type ExtensionContext } from "@earendil-works/pi-coding-agent";
import { Type } from "typebox";

/**
 * Custom extension that displays conversation-wide average TPS.
 * Calculates TPS per prompt using durationMs and shows running average.
 * 
 * Usage:
 *   /tps                    - Toggle conversation TPS display on/off
 *   /tps toggle true/false - Explicitly enable/disable conversation TPS display
 */
export default function (pi: ExtensionAPI) {
  // Store for tracking conversation-wide TPS
  const conversationTracker = {
    started: false,
    totalTokens: 0,
    totalTimeMs: 0,
    lastTimestamp: 0,
  };

  // Register a command to toggle conversation TPS display
  pi.registerCommand("tps", {
    description: "Toggle conversation TPS display",
    parameters: Type.Object({
      toggle: Type.Optional(Type.Boolean),
    }),
    async handler(args, ctx: ExtensionContext) {
      const toggle = args ? (args.toggle !== undefined ? args.toggle : !conversationTracker.started) : false;
      conversationTracker.started = toggle;
      if (!toggle) {
        ctx.ui.notify("Conversation TPS display disabled", "info");
      }
      ctx.ui.notify(conversationTracker.started ? "Conversation TPS display enabled" : "Conversation TPS display disabled");
      return { content: [{ type: "text", text: `Conversation TPS display ${conversationTracker.started ? "enabled" : "disabled"}` }] };
    },
  });

  // Listen to message end to calculate TPS for completed prompts
  pi.on("message_end", async (event: MessageEndEvent, ctx: ExtensionContext) => {
    // Only track assistant messages
    if (event.message.role !== "assistant") return;

    // Get usage data
    const usage = event.message.usage;
    if (!usage || !usage.output) return;

    const now = Date.now();

    // Calculate time elapsed since conversation started
    if (conversationTracker.started) {
      const elapsedMs = event.message.durationMs ?? (now - conversationTracker.lastTimestamp);
      
      // Add this prompt's tokens and time to totals
      conversationTracker.totalTokens += usage.output;
      conversationTracker.totalTimeMs += elapsedMs;
      conversationTracker.lastTimestamp = now;
    }

    // Update status if enabled
    if (conversationTracker.started) {
      const avgTPS = conversationTracker.totalTimeMs > 0 
        ? (conversationTracker.totalTokens / (conversationTracker.totalTimeMs / 1000)).toFixed(1)
        : "N/A";
      
      const formattedTokens = conversationTracker.totalTokens.toLocaleString();
      const formattedTime = (conversationTracker.totalTimeMs / 1000).toFixed(1);
      
      ctx.ui.setStatus("tps", `⚡ ${avgTPS} TPS | 📊 ${formattedTokens} | ⏱️ ${formattedTime}s`);
    }
  });

  // Initialize conversation tracking on first message end
  pi.on("message_end", async (event, ctx: ExtensionContext) => {
    if (!conversationTracker.started) {
      conversationTracker.started = true;
      conversationTracker.lastTimestamp = Date.now();
    }
  });

  // Cleanup on session end
  pi.on("session_end", async (event, ctx: ExtensionContext) => {
    conversationTracker.started = false;
    ctx.ui.setStatus("tps", undefined);
  });
}
