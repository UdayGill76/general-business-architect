import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import DocumentPanel from "../components/DocumentPanel";
import { documentView, panelClick } from "../documentViewer";

const doc = { url: "http://localhost:8000/api/requests/r1/documents/file?name=card%2Fcard.png", name: "card/card.png", title: "Card" };

describe("DocumentPanel", () => {
  it("shows the document with download, expand and hide controls", () => {
    const onClose = vi.fn();
    const onToggle = vi.fn();
    render(<DocumentPanel doc={doc} expanded={false} onToggleExpanded={onToggle} onClose={onClose} />);
    expect(screen.getByText("Card")).toBeTruthy();
    expect(screen.getByLabelText("Download").getAttribute("href")).toBe(`${doc.url}&download=true`);
    fireEvent.click(screen.getByLabelText("Expand to full window"));
    expect(onToggle).toHaveBeenCalled();
    fireEvent.click(screen.getByLabelText("Hide document panel"));
    expect(onClose).toHaveBeenCalled();
  });

  it("closes on Escape, or leaves full window first when expanded", () => {
    const onClose = vi.fn();
    const onToggle = vi.fn();
    const { rerender } = render(<DocumentPanel doc={doc} expanded onToggleExpanded={onToggle} onClose={onClose} />);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onToggle).toHaveBeenCalledTimes(1);
    expect(onClose).not.toHaveBeenCalled();
    rerender(<DocumentPanel doc={doc} expanded={false} onToggleExpanded={onToggle} onClose={onClose} />);
    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("panelClick", () => {
  it("opens the panel on a plain click and leaves ctrl-click to the browser", () => {
    const open = vi.fn();
    const handler = panelClick(open, doc);
    const plain = { button: 0, preventDefault: vi.fn() };
    handler(plain);
    expect(open).toHaveBeenCalledWith(doc);
    expect(plain.preventDefault).toHaveBeenCalled();
    const ctrl = { button: 0, ctrlKey: true, preventDefault: vi.fn() };
    handler(ctrl);
    expect(open).toHaveBeenCalledTimes(1);
    expect(ctrl.preventDefault).not.toHaveBeenCalled();
  });
});

describe("documentView", () => {
  const card = { title: "Cost breakdown" };
  it("shows a document only in the conversation it was opened from", () => {
    expect(documentView({ owner: "a", activeId: "a", openDoc: card, lastDoc: card }).panel).toBe(card);
    expect(documentView({ owner: "a", activeId: "a", openDoc: null, lastDoc: card }).reopen).toBe(card);
    // A new chat, or the one left after deleting "a", shows neither panel nor reopen tab.
    expect(documentView({ owner: "a", activeId: "b", openDoc: card, lastDoc: card })).toEqual({ panel: null, reopen: null });
    expect(documentView({ owner: null, activeId: "b", openDoc: null, lastDoc: null })).toEqual({ panel: null, reopen: null });
  });
});
