import { AGENTS } from "../agents";

/**
 * The live representation of the four-agent DAG. Motion here always reports something
 * real: `active` is the agent genuinely awaiting a response right now, `reached` are
 * agents whose work is already in the returned history, `failed` marks the point the
 * negotiation gave up. A historical turn passes no `active` and gets a calm, settled
 * strip; only the transient pending turn (see PendingTurn.jsx) animates.
 */
export default function PipelineStrip({ reached = [], active = null, failed = false, size = "sm", showLabels = false }) {
  return (
    <div className={`pipeline-strip pipeline-strip--${size}`}>
      {AGENTS.map((agent, i) => {
        const isReached = reached.includes(agent.id);
        const isActive = active === agent.id;
        const isFailed = failed && isReached && i === reached.length - 1;
        const nodeState = isFailed ? "failed" : isActive ? "active" : isReached ? "done" : "pending";

        const next = AGENTS[i + 1];
        const lineFilled = next && reached.includes(next.id);

        return (
          <div className="pipeline-segment" key={agent.id}>
            <div
              className={`pipeline-node pipeline-node--${nodeState}`}
              style={{ "--agent-color": agent.color }}
              title={agent.label}
            >
              <span className="pipeline-node-dot" />
              {showLabels && <span className="pipeline-node-label">{agent.label}</span>}
            </div>
            {next && (
              <div
                className={`pipeline-line ${lineFilled ? "pipeline-line--filled" : ""}`}
                style={{ "--from": agent.color, "--to": next.color }}
              />
            )}
          </div>
        );
      })}
    </div>
  );
}
