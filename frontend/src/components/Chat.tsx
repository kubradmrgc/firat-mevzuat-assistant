import { useEffect, useRef } from "react";
import type { Progress } from "../api";
import { useConversation } from "../useConversation";
import { AnswerView } from "./AnswerView";
import { Composer } from "./Composer";
import { TrashIcon, WarningIcon } from "./Icons";

const EXAMPLES = [
  "Derslere devam zorunluluğu yüzde kaç?",
  "Kayıt dondurmak için hangi gerekçeler kabul edilir?",
  "Muafiyet başvurusunu ne zamana kadar yapmalıyım?",
  "Hazırlık sınıfında devam zorunluluğu var mı?",
];

const STAGES: Record<Progress["stage"], string> = {
  queued: "Sırada bekliyor",
  searching: "Mevzuat taranıyor",
  writing: "Yanıt hazırlanıyor ve kaynaklarla denetleniyor",
};

function progressText(progress: Progress) {
  if (progress.stage === "queued" && progress.ahead) return `Sırada bekliyor (önünüzde ${progress.ahead} soru var)`;
  return STAGES[progress.stage];
}

export function Chat({ compact = false }: { compact?: boolean }) {
  const { turns, busy, submit, clear } = useConversation();
  const end = useRef<HTMLDivElement>(null);
  const last = useRef<HTMLElement>(null);
  const lastDone = Boolean(turns.at(-1)?.answer || turns.at(-1)?.error);

  // Soru gönderilince en alta, yanıt gelince sorunun başına kaydırır; uzun yanıtın sonu değil başı görünür.
  useEffect(() => {
    if (lastDone) last.current?.scrollIntoView({ behavior: "smooth", block: "start" });
    else end.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, lastDone]);

  return (
    <div className={compact ? "chat compact" : "chat"}>
      <div className="log" role="log" aria-live="polite" aria-busy={busy}>
        {turns.length === 0 ? (
          <div className="welcome">
            <h2>Mevzuat hakkında soru sorun</h2>
            <p>
              Yanıtlar yalnızca yürürlükteki Fırat Üniversitesi mevzuatına dayanır. Her yanıtta dayandığı madde ve
              PDF sayfası gösterilir.
            </p>
            <div className="examples">
              {EXAMPLES.map((example) => (
                <button key={example} type="button" className="pill" onClick={() => submit(example)}>
                  {example}
                </button>
              ))}
            </div>
          </div>
        ) : (
          turns.map((turn, index) => (
            <article key={turn.id} className="turn" ref={index === turns.length - 1 ? last : undefined}>
              <p className="question">{turn.question}</p>
              {turn.answer && <AnswerView answer={turn.answer} messageId={turn.id} />}
              {turn.error && (
                <div className="answer failed" role="alert">
                  <WarningIcon size={18} />
                  <p>{turn.error}</p>
                </div>
              )}
              {turn.progress && (
                <p className="progress">
                  <span className="spinner" aria-hidden="true" />
                  {progressText(turn.progress)}…
                </p>
              )}
            </article>
          ))
        )}
        <div ref={end} />
      </div>
      <div className="dock">
        <Composer busy={busy} onSubmit={submit} autoFocus={!compact} />
        <div className="dock-footer">
          <p className="disclaimer">
            Yanıtlar yapay zekâ ile üretilir, hatalı olabilir ve resmî görüş değildir. Kişisel bilgilerinizi
            (kimlik no, sağlık bilgisi vb.) yazmayın. Resmî işlemler için ilgili birime başvurun.
          </p>
          {turns.length > 0 && !busy && (
            <button type="button" className="link-button clear" onClick={clear}>
              <TrashIcon size={14} /> Temizle
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
