import { useState } from "react";
import { AGENT_MAP } from "../agents";
import GlowingEffect from "./aceternity/GlowingEffect";
import ThoughtLine from "./reactbits/ThoughtLine";

// Purely presentational — reached/active/label come from the caller, derived from
// either a real streamed backend event (agents.js's deriveLiveState, for the create/
// reject negotiation loop) or a static description (App.jsx's approve flow, which is a
// single non-streamed step with nothing to visualize node-by-node).
//
// Rendered as React Bits' ThoughtLine: the live label shimmers with a running timer,
// and every distinct label the stream has produced so far stacks underneath as a
// trace — earlier hand-offs ticked off, the current one pulsing. Because the labels
// come from real graph state, the trace is the actual negotiation (Financial checking
// round 1, Logistics revising for round 2, …), not a canned loading script.
export default function PendingTurn({ active, label }) {
  const [trail, setTrail] = useState(() => (label ? [label] : []));

  // A new streamed label extends the trace — adjusted during render (React's pattern
  // for state derived from a changing prop) rather than in an effect.
  if (label && trail[trail.length - 1] !== label) setTrail([...trail, label]);

  const agent = AGENT_MAP[active] || AGENT_MAP.orchestrator;
  // Finished steps read as statements, not as still-running ellipses.
  const steps = trail.map((t, i) => (i < trail.length - 1 ? t.replace(/…$/, "") : t));

  return (
    <div className="message-row assistant">
      <div className="agent-turn pending-turn" style={{ "--card-accent": agent.color }}>
        <GlowingEffect />
        <ThoughtLine
          className="pending-thought"
          label={label || "Planning…"}
          steps={steps.length > 1 ? steps : []}
          color="var(--text-primary)"
          glyphColor={agent.color}
          fontSize={15}
          collapseOnSettle={false}
        />
      </div>
    </div>
  );
}
