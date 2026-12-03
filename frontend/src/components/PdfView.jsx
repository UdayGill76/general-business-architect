import { useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import "react-pdf/dist/Page/AnnotationLayer.css";
import "react-pdf/dist/Page/TextLayer.css";

// pdf.js renders every page itself, so a PDF looks the same in every browser and on
// phones (whose browsers will not show a PDF inside a page). Loaded only when a document
// is opened, from DocumentPanel.
pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

const GUTTER = 32;
// Width changes smaller than this are ignored. Pages sized to the panel used to resize
// the panel's own scrollbar in and out (no pages: no scrollbar, wider; pages: scrollbar,
// narrower; re-render...), which made a freshly opened PDF twitch for seconds. The
// scrollbar gutter is now reserved in CSS, and this guards against any leftover jitter.
const MIN_WIDTH_CHANGE = 24;
const RESIZE_SETTLE_MS = 120;

export default function PdfView({ url, title, zoom, onPages }) {
  const scrollRef = useRef(null);
  const pageRefs = useRef([]);
  const [width, setWidth] = useState(0);
  const [numPages, setNumPages] = useState(0);
  const [current, setCurrent] = useState(1);
  const [ready, setReady] = useState(false); // first page drawn: hide the loading cover

  // Fit-to-width follows the panel's width (side panel, full window, phone), settled
  // briefly so the panel's open animation does not re-render the pages every frame.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return undefined;
    let timer = null;
    const measure = () => {
      const next = Math.floor(el.clientWidth);
      setWidth((prev) => (prev === 0 || Math.abs(next - prev) >= MIN_WIDTH_CHANGE ? next : prev));
    };
    measure();
    const ro = new ResizeObserver(() => {
      clearTimeout(timer);
      timer = setTimeout(measure, RESIZE_SETTLE_MS);
    });
    ro.observe(el);
    return () => {
      clearTimeout(timer);
      ro.disconnect();
    };
  }, []);

  // The page counter tracks whichever page fills most of the view.
  useEffect(() => {
    const root = scrollRef.current;
    if (!root || !numPages) return undefined;
    const ratios = new Map();
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) ratios.set(Number(e.target.dataset.page), e.intersectionRatio);
        let best = 1;
        let bestRatio = -1;
        for (const [page, ratio] of ratios) {
          if (ratio > bestRatio) {
            best = page;
            bestRatio = ratio;
          }
        }
        setCurrent(best);
      },
      { root, threshold: [0, 0.25, 0.5, 0.75, 1] }
    );
    pageRefs.current.slice(0, numPages).forEach((el) => el && io.observe(el));
    return () => io.disconnect();
  }, [numPages]);

  const fit = zoom === "fit";
  const pageProps = fit ? { width: Math.max(200, width - GUTTER) } : { scale: zoom };

  return (
    <div className="pdf-view-wrap">
      <div className={`pdf-view ${ready ? "is-ready" : ""}`} ref={scrollRef} aria-busy={!ready}>
        <Document
          file={url}
          onLoadSuccess={({ numPages: n }) => {
            setNumPages(n);
            onPages?.(n);
          }}
          loading={null}
          error={<p className="pdf-view-note">This PDF could not be shown here. Use the download button above.</p>}
          onLoadError={() => setReady(true)}
        >
          {width > 0 &&
            Array.from({ length: numPages }, (_, i) => (
              <div key={i} className="pdf-view-page" data-page={i + 1} ref={(el) => (pageRefs.current[i] = el)}>
                <Page
                  pageNumber={i + 1}
                  {...pageProps}
                  loading={null}
                  onRenderSuccess={i === 0 ? () => setReady(true) : undefined}
                />
              </div>
            ))}
        </Document>
      </div>
      {!ready && (
        <div className="pdf-view-loading" role="status">
          <span className="pdf-view-spinner" aria-hidden="true" />
          <span>Preparing {title}…</span>
        </div>
      )}
      {ready && numPages > 0 && (
        <span className="pdf-view-counter num" aria-live="polite">
          Page {current} / {numPages}
        </span>
      )}
    </div>
  );
}
