import { lazy, Suspense, useEffect, useRef, useState } from "react";

const PdfView = lazy(() => import("./PdfView"));
const ZOOMS = [
  { value: "fit", label: "Fit width" },
  { value: 0.5, label: "50%" },
  { value: 0.75, label: "75%" },
  { value: 1, label: "100%" },
  { value: 1.25, label: "125%" },
  { value: 1.5, label: "150%" },
  { value: 2, label: "200%" },
];

// The document viewer beside the chat: a header with the file name, download, expand to
// the whole window and hide, and the document itself underneath. PDFs use the browser's
// pages rendered by pdf.js (zoom menu and a page counter, the same on every device);
// images are shown directly, and text files (forms, CSV) in a plain frame.

function Icon({ d, size = 18 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9"
      strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {d.map((path) => (
        <path key={path} d={path} />
      ))}
    </svg>
  );
}

const ICONS = {
  file: ["M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z", "M14 3v5h5"],
  download: ["M12 4v11", "M7 10l5 5 5-5", "M5 20h14"],
  expand: ["M14 4h6v6", "M20 4l-7 7", "M10 20H4v-6", "M4 20l7-7"],
  collapse: ["M20 10h-6V4", "M14 10l7-7", "M4 14h6v6", "M10 14l-7 7"],
  hide: ["M4 5h16a1 1 0 0 1 1 1v12a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1z", "M15 5v14", "M9 10l2 2-2 2"],
};

function kindOf(name) {
  const ext = (name.split("?")[0].match(/\.([a-z0-9]+)$/i)?.[1] || "").toLowerCase();
  if (ext === "png" || ext === "jpg" || ext === "jpeg" || ext === "webp") return "image";
  return ext || "file";
}

export default function DocumentPanel({ doc, expanded, closing = false, onToggleExpanded, onClose }) {
  // Which document has finished loading; a new document shows the loading line again.
  const [loadedUrl, setLoadedUrl] = useState(null);
  const loaded = loadedUrl === doc.url;
  const [zoom, setZoom] = useState("fit");
  const closeRef = useRef(null);
  const kind = kindOf(doc.name || doc.url);
  const src = doc.url;
  const downloadUrl = `${doc.url}${doc.url.includes("?") ? "&" : "?"}download=true`;

  useEffect(() => {
    closeRef.current?.focus({ preventScroll: true });
  }, [doc.url]);

  useEffect(() => {
    function onKey(event) {
      if (event.key !== "Escape") return;
      if (expanded) onToggleExpanded();
      else onClose();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [expanded, onToggleExpanded, onClose]);

  return (
    <aside className={`doc-panel ${expanded ? "is-expanded" : ""} ${closing ? "is-closing" : ""}`} aria-label="Document viewer">
      <header className="doc-panel-head">
        <span className="doc-panel-file">
          <Icon d={ICONS.file} />
        </span>
        <span className="doc-panel-title" title={doc.title}>
          {doc.title}
        </span>
        <span className="doc-panel-kind">{kind}</span>
        {kind === "pdf" && (
          <label className="doc-panel-zoom">
            <span className="sr-only">Zoom</span>
            <select value={String(zoom)} onChange={(e) => setZoom(e.target.value === "fit" ? "fit" : Number(e.target.value))}>
              {ZOOMS.map((z) => (
                <option key={z.label} value={String(z.value)}>
                  {z.label}
                </option>
              ))}
            </select>
          </label>
        )}
        <span className="doc-panel-actions">
          <a className="doc-panel-btn" href={downloadUrl} download title="Download" aria-label="Download">
            <Icon d={ICONS.download} />
          </a>
          <button type="button" className="doc-panel-btn" onClick={onToggleExpanded}
            title={expanded ? "Back to side panel" : "Expand to full window"}
            aria-label={expanded ? "Back to side panel" : "Expand to full window"}>
            <Icon d={expanded ? ICONS.collapse : ICONS.expand} />
          </button>
          <button type="button" ref={closeRef} className="doc-panel-btn" onClick={onClose}
            title="Hide panel (Esc)" aria-label="Hide document panel">
            <Icon d={ICONS.hide} />
          </button>
        </span>
      </header>
      <div className={`doc-panel-body ${kind === "pdf" ? "is-pdf" : ""}`}>
        {kind !== "pdf" && !loaded && <div className="doc-panel-loading">Opening {doc.title}…</div>}
        {kind === "pdf" ? (
          <Suspense fallback={<div className="doc-panel-loading">Opening {doc.title}…</div>}>
            <PdfView key={doc.url} url={doc.url} title={doc.title} zoom={zoom} />
          </Suspense>
        ) : kind === "image" ? (
          <img className="doc-panel-image" src={src} alt={doc.title} onLoad={() => setLoadedUrl(doc.url)} />
        ) : (
          <iframe key={doc.url} className="doc-panel-frame" src={src} title={doc.title} onLoad={() => setLoadedUrl(doc.url)} />
        )}
      </div>
    </aside>
  );
}
