import { useState } from "react";
import type { Citation } from "../api";
import { turkishDate } from "../format";
import { PdfIcon, WarningIcon } from "./Icons";

const LONG_QUOTE = 320;

export function SourceCard({ citation, id }: { citation: Citation; id: string }) {
  const [open, setOpen] = useState(false);
  const long = citation.quote.length > LONG_QUOTE;
  const place = [citation.label, citation.heading].filter(Boolean).join(" · ");
  return (
    <li className="source" id={id} tabIndex={-1}>
      <div className="source-head">
        <span className="source-number" aria-label={`Kaynak ${citation.number}`}>
          {citation.number}
        </span>
        <div>
          <p className="source-title">{citation.title}</p>
          <p className="source-place">
            {place && <span>{place}</span>}
            <span>Sayfa {citation.page}</span>
            {citation.publication_date && <span>Yayın: {turkishDate(citation.publication_date)}</span>}
          </p>
        </div>
      </div>
      <blockquote className={long && !open ? "quote clamped" : "quote"}>{citation.quote}</blockquote>
      <div className="source-actions">
        {long && (
          <button type="button" className="link-button" onClick={() => setOpen(!open)} aria-expanded={open}>
            {open ? "Daha az göster" : "Hükmün tamamını göster"}
          </button>
        )}
        <a className="pdf-link" href={citation.url} target="_blank" rel="noopener noreferrer">
          <PdfIcon size={16} /> PDF'te aç (s. {citation.page})
        </a>
      </div>
      {citation.ocr && (
        <p className="ocr-note">
          <WarningIcon size={14} /> Bu metin taranmış sayfadan okundu; lütfen PDF'ten doğrulayın.
        </p>
      )}
    </li>
  );
}
