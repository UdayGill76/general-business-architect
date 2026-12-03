import { useEffect, useRef, useState } from "react";
import CardStudio from "./CardStudio";
import CompliancePanel from "./CompliancePanel";
import DocumentsPanel from "./DocumentsPanel";
import FormsPanel from "./FormsPanel";
import GuestsPanel from "./GuestsPanel";
import "./workspace.css";

export default function PlanWorkspace({ plan, onPlanUpdate, busy }) {
  const isWedding = plan.task_spec?.event_type === "wedding";
  const tabs = [
    { id: "documents", label: "Documents", count: plan.documents_index?.length || undefined },
    { id: "card", label: "Invitation" },
    { id: "forms", label: "Fill legal forms" },
    { id: "guests", label: isWedding ? "Guests & gifts" : "Guests", count: plan.guests?.length || undefined },
    { id: "permits", label: "Permits", count: plan.compliance_report?.items?.length },
  ];
  const [tab, setTab] = useState("documents");
  const rootRef = useRef(null);

  // An answer card's "Open the Permits tab" (or similar) switches here and scrolls to it.
  useEffect(() => {
    function onOpen(event) {
      setTab(event.detail);
      rootRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    }
    window.addEventListener("gba:open-tab", onOpen);
    return () => window.removeEventListener("gba:open-tab", onOpen);
  }, []);
  const current = tabs.find((t) => t.id === tab) ? tab : "documents";

  return (
    <section className="workspace" aria-label="Event workspace" ref={rootRef}>
      <div className="workspace-tabs" role="tablist">
        {tabs.map((t) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            aria-selected={current === t.id}
            className={`workspace-tab ${current === t.id ? "is-active" : ""}`}
            onClick={() => setTab(t.id)}
          >
            {t.label}
            {t.count ? <span className="workspace-tab-count">{t.count}</span> : null}
          </button>
        ))}
      </div>
      <div className="workspace-body" role="tabpanel">
        {current === "permits" && <CompliancePanel plan={plan} />}
        {current === "guests" && <GuestsPanel plan={plan} onPlanUpdate={onPlanUpdate} busy={busy} />}
        {current === "forms" && <FormsPanel plan={plan} onPlanUpdate={onPlanUpdate} />}
        {current === "card" && <CardStudio plan={plan} onPlanUpdate={onPlanUpdate} />}
        {current === "documents" && <DocumentsPanel plan={plan} onPlanUpdate={onPlanUpdate} />}
      </div>
    </section>
  );
}
