import { createContext, useContext } from "react";

// Opens a generated document (PDF, image, form, CSV) in the side panel next to the chat
// instead of a new browser tab. Components deep in the workspace call openDocument; App
// owns the panel. Outside the provider (tests, isolated renders) it falls back to a tab.
export const DocumentViewerContext = createContext(null);

export function useDocumentViewer() {
  const open = useContext(DocumentViewerContext);
  return (
    open ||
    ((doc) => {
      window.open(doc.url, "_blank", "noopener");
    })
  );
}

// For <a> links: a normal click opens the panel; ctrl/cmd/shift/middle click keeps the
// browser's own behaviour (new tab or window), so nothing is lost.
export function panelClick(openDocument, doc) {
  return (event) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    openDocument(doc);
  };
}
