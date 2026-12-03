import { useEffect, useLayoutEffect, useRef } from "react";
import { animate } from "motion/react";

/**
 * The five agents drawn as one transit network across the top of the chat. Each agent
 * owns a coloured line; Logistics (upper track) and Financial (lower track) run as a
 * loop between two interchanges, because that negotiation is where the plan is made.
 * Every state it shows is real: `reached` agents are in the plan's history, `active` is
 * the agent genuinely working right now (from the streamed backend events), `failed`
 * marks where a negotiation gave up. The train sits at the live station, or at the last
 * one reached, and runs the route between them.
 */
const W = 980;
const H = 178;
const ROUTE = "M20 60 H150 H250 L290 100 H380 L420 60 H600 L640 100 H760 L800 60 H950";

const SEGMENTS = [
  { id: "orchestrator", d: "M20 60 H150" },
  { id: "compliance", d: "M150 60 H250 L290 100 H380" },
  { id: "logistics", d: "M380 100 L420 60 H600 L640 100" },
  { id: "financial", d: "M380 100 L420 140 H600 L640 100" },
  { id: "documentation", d: "M640 100 H760 L800 60 H950" },
];

const STATIONS = [
  { id: "orchestrator", label: "Orchestrator", sub: "reads the request", x: 150, y: 60, ly: 34, sy: 20 },
  { id: "compliance", label: "Compliance", sub: "permits and fees", x: 290, y: 100, ly: 130, sy: 145 },
  { id: "logistics", label: "Logistics", sub: "sources vendors", x: 510, y: 60, ly: 34, sy: 20 },
  { id: "financial", label: "Financial", sub: "checks the sum", x: 510, y: 140, ly: 170, sy: null },
  { id: "documentation", label: "Documentation", sub: "writes the plan", x: 950, y: 60, ly: 34, sy: 20, anchor: "end" },
];

// Where the train stops for each agent, as a point on ROUTE. Financial sits on the lower
// track, which the single route does not pass, so its train stop is the far interchange.
const STOP_POINT = {
  start: [20, 60],
  orchestrator: [150, 60],
  compliance: [290, 100],
  logistics: [510, 60],
  financial: [640, 100],
  documentation: [950, 60],
};

function lengthAt(path, [x, y]) {
  const total = path.getTotalLength();
  let best = 0;
  let bestDist = Infinity;
  for (let d = 0; d <= total; d += 2) {
    const p = path.getPointAtLength(d);
    const dist = (p.x - x) ** 2 + (p.y - y) ** 2;
    if (dist < bestDist) {
      bestDist = dist;
      best = d;
    }
  }
  return best;
}

export default function NetworkBand({ reached = [], active = null, failed = false, guide, stage, planLabel }) {
  const svgRef = useRef(null);
  const routeRef = useRef(null);
  const trainRef = useRef(null);
  const stopsRef = useRef(null);
  const atRef = useRef(0);
  const controlsRef = useRef(null);

  const lastReached = [...reached].reverse().find((id) => STOP_POINT[id]);
  const target = active || lastReached || "start";

  const placeTrain = () => {
    const svg = svgRef.current;
    const route = routeRef.current;
    const train = trainRef.current;
    if (!svg || !route || !train) return;
    const box = svg.getBoundingClientRect();
    const wrap = svg.parentElement.getBoundingClientRect();
    const p = route.getPointAtLength(atRef.current);
    train.style.transform = `translate(${box.left - wrap.left + (p.x / W) * box.width}px, ${
      box.top - wrap.top + (p.y / H) * box.height
    }px)`;
  };

  useLayoutEffect(() => {
    const route = routeRef.current;
    if (!route) return;
    stopsRef.current = Object.fromEntries(Object.entries(STOP_POINT).map(([id, pt]) => [id, lengthAt(route, pt)]));
    atRef.current = stopsRef.current[target] ?? 0;
    placeTrain();
    // Only the first placement is instant; later moves animate (effect below).
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    const to = stopsRef.current?.[target];
    if (to === undefined) return undefined;
    controlsRef.current?.stop();
    const reduce = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduce) {
      atRef.current = to;
      placeTrain();
      return undefined;
    }
    controlsRef.current = animate(atRef.current, to, {
      duration: 1.1,
      ease: [0.16, 1, 0.3, 1],
      onUpdate: (v) => {
        atRef.current = v;
        placeTrain();
      },
    });
    return () => controlsRef.current?.stop();
  }, [target]);

  useEffect(() => {
    const svg = svgRef.current;
    if (!svg) return undefined;
    const ro = new ResizeObserver(() => placeTrain());
    ro.observe(svg);
    return () => ro.disconnect();
  }, []);

  const stateOf = (id) => {
    if (failed && id === lastReached) return "failed";
    if (id === active) return "live";
    if (reached.includes(id)) return "done";
    return "idle";
  };
  const segmentLit = (id) => reached.includes(id) || id === active;

  return (
    <div className={`network ${active || reached.length ? "is-running" : ""}`}>
      <div className="network-guide" aria-live="polite">
        <span className="network-guide-main">
          {guide ? <b>{guide}</b> : null}
          {stage ? <span>{guide ? " · " : ""}{stage}</span> : null}
        </span>
        {planLabel && <span className="network-guide-plan num">{planLabel}</span>}
      </div>
      <div className="network-frame">
        <svg
          ref={svgRef}
          className="network-svg"
          viewBox={`0 0 ${W} ${H}`}
          role="img"
          aria-label="Agent network: Orchestrator, Compliance, Logistics and Financial negotiating, Documentation"
        >
          {SEGMENTS.map((s) => (
            <path
              key={s.id}
              className={`network-seg ${segmentLit(s.id) ? "is-lit" : ""}`}
              d={s.d}
              style={{ stroke: `var(--agent-${s.id})` }}
            />
          ))}
          <path ref={routeRef} d={ROUTE} fill="none" stroke="none" />
          <g className="network-interchange" aria-hidden="true">
            <circle cx="380" cy="100" r="11" />
            <circle cx="640" cy="100" r="11" />
          </g>
          {STATIONS.map((st) => (
            <g key={st.id} className={`network-station is-${stateOf(st.id)}`} style={{ "--station-line": `var(--agent-${st.id})` }}>
              <circle className="network-halo" cx={st.x} cy={st.y} r="12" />
              <circle className="network-ring" cx={st.x} cy={st.y} r="9" />
              <path
                className="network-tick"
                d={`M${st.x - 4} ${st.y}l3 3 5-6`}
                stroke={`var(--agent-${st.id})`}
              />
              <text className="network-label" x={st.x} y={st.ly} textAnchor={st.anchor || "middle"}>
                {st.label}
              </text>
              {st.sy && (
                <text className="network-sub" x={st.x} y={st.sy} textAnchor={st.anchor || "middle"}>
                  {st.sub}
                </text>
              )}
            </g>
          ))}
        </svg>
        <span ref={trainRef} className={`network-train ${active ? "is-live" : ""}`} aria-hidden="true" />
      </div>
    </div>
  );
}
