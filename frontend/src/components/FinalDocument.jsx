import DOMPurify from "dompurify";
import { marked } from "marked";

export default function FinalDocument({ markdown }) {
  if (!markdown) return null;
  const html = DOMPurify.sanitize(marked.parse(markdown));
  return (
    <div className="final-document">
      <div className="final-document-body" dangerouslySetInnerHTML={{ __html: html }} />
    </div>
  );
}
