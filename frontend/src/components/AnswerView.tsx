import type { Answer } from "../api";
import { blocks, type Piece } from "../format";
import { InfoIcon, WarningIcon } from "./Icons";
import { SourceCard } from "./SourceCard";

export function AnswerView({ answer, messageId }: { answer: Answer; messageId: string }) {
  const sourceId = (n: number) => `kaynak-${messageId}-${n}`;
  const known = new Set(answer.citations.map((c) => c.number));

  const show = (number: number) => {
    const card = document.getElementById(sourceId(number));
    if (!card) return;
    card.scrollIntoView({ behavior: "smooth", block: "nearest" });
    card.focus({ preventScroll: true });
    card.classList.remove("flash");
    void card.offsetWidth; // animasyonu yeniden başlatır
    card.classList.add("flash");
  };

  const render = (pieces: Piece[]) =>
    pieces.map((piece, i) =>
      piece.kind === "text" ? (
        <span key={i}>{piece.text}</span>
      ) : known.has(piece.number) ? (
        <button
          key={i}
          type="button"
          className="marker"
          onClick={() => show(piece.number)}
          aria-label={`Kaynak ${piece.number}'e git`}
        >
          {piece.number}
        </button>
      ) : null,
    );

  if (answer.refused) {
    return (
      <div className="answer refused">
        <InfoIcon size={18} />
        <p>{answer.text}</p>
      </div>
    );
  }

  return (
    <div className={answer.conflict ? "answer conflict" : "answer"}>
      {answer.conflict && (
        <p className="conflict-badge">
          <WarningIcon size={15} /> Çelişen hükümler
        </p>
      )}
      {blocks(answer.text).map((block, i) =>
        block.kind === "paragraph" ? (
          <p key={i}>{render(block.pieces)}</p>
        ) : (
          <ul key={i}>
            {block.items.map((item, j) => (
              <li key={j}>{render(item)}</li>
            ))}
          </ul>
        ),
      )}
      {answer.citations.length > 0 && (
        <section className="sources" aria-label="Kaynaklar">
          <h3>Kaynaklar</h3>
          {answer.citations.some((c) => c.unconfirmed) && (
            <p className="unconfirmed-note" role="note">
              Bu yanıtın dayandığı belgelerden bazılarının yürürlük durumu yetkili birimce teyit edilmedi. Resmî
              işlem öncesinde ilgili birime danışın.
            </p>
          )}
          <ol>
            {answer.citations.map((citation) => (
              <SourceCard key={citation.number} citation={citation} id={sourceId(citation.number)} />
            ))}
          </ol>
        </section>
      )}
    </div>
  );
}
