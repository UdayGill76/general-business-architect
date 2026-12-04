import { useState } from "react";
import { documentsZipUrl, documentUrl, generateDocuments } from "../../api";
import { panelClick, useDocumentViewer } from "../../documentViewer";

const GROUPS = ["Plan", "Permit pack", "Invitation"];

export default function DocumentsPanel({ plan, onPlanUpdate }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const docs = plan.documents_index || [];
  const openDocument = useDocumentViewer();

  async function regenerate() {
    setError(null);
    setBusy(true);
    try {
      onPlanUpdate(await generateDocuments(plan.request_id));
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="ws-stack">
      <div className="ws-actions">
        {docs.length > 0 && (
          <a className="btn-approve ws-link-button" href={documentsZipUrl(plan.request_id)} download>
            Download everything (.zip)
          </a>
        )}
        <button type="button" className="ws-btn" onClick={regenerate} disabled={busy}>
          {busy ? "Regenerating…" : docs.length ? "Regenerate with latest details" : "Generate documents"}
        </button>
      </div>
      <p className="ws-faint">Click any document to open it beside the chat. GEP produces these files; you send or submit them yourself.</p>
      {GROUPS.map((group) => {
        const items = docs.filter((d) => d.group === group);
        if (!items.length) return null;
        return (
          <section key={group} className="ws-stack">
            <p className="ws-callout-title">{group}</p>
            <div className="doc-grid">
              {items.map((d) => {
                const landscape = d.open.endsWith(".png") || d.name.endsWith(".csv") || d.name.includes("signage");
                return (
                  <a
                    key={d.name}
                    className="doc-tile"
                    href={documentUrl(plan.request_id, d.open)}
                    onClick={panelClick(openDocument, {
                      url: documentUrl(plan.request_id, d.open),
                      name: d.open,
                      title: d.title,
                    })}
                    title={`Open ${d.title}`}
                  >
                    <span className={`doc-thumb ${landscape ? "doc-thumb--landscape" : ""}`}>
                      {d.thumbnail ? (
                        <img src={documentUrl(plan.request_id, d.thumbnail)} alt="" loading="lazy" />
                      ) : (
                        <span className="ws-faint">No preview</span>
                      )}
                    </span>
                    <span className="doc-title">{d.title}</span>
                  </a>
                );
              })}
            </div>
          </section>
        );
      })}
      {error && <p className="ws-error">{error}</p>}
    </div>
  );
}
