import { useCallback, useEffect, useRef, useState } from "react";
import { type Answer, AskError, ask, type Progress } from "./api";

export interface Turn {
  id: string;
  question: string;
  answer?: Answer;
  error?: string;
  progress?: Progress;
}

const STORAGE_KEY = "fu-mevzuat-asistani";

function load(): Turn[] {
  try {
    const saved = JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "[]") as Turn[];
    // Sayfa yenilendiğinde yarım kalan soru tekrar sorulabilsin diye atılır.
    return saved.filter((turn) => turn.answer || turn.error);
  } catch {
    return [];
  }
}

/** Sorular birbirinden bağımsızdır; konuşma yalnızca bu sekmede (sessionStorage) saklanır. */
export function useConversation() {
  const [turns, setTurns] = useState<Turn[]>(load);
  const controller = useRef<AbortController | null>(null);
  const busy = turns.some((turn) => !turn.answer && !turn.error);

  useEffect(() => {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(turns.filter((t) => t.answer || t.error)));
  }, [turns]);

  useEffect(() => () => controller.current?.abort(), []);

  const update = (id: string, change: Partial<Turn>) =>
    setTurns((all) => all.map((turn) => (turn.id === id ? { ...turn, ...change } : turn)));

  const submit = useCallback(async (question: string) => {
    const id = crypto.randomUUID();
    controller.current = new AbortController();
    setTurns((all) => [...all, { id, question, progress: { stage: "searching" } }]);
    try {
      const answer = await ask(question, (progress) => update(id, { progress }), controller.current.signal);
      update(id, { answer, progress: undefined });
    } catch (error) {
      if (controller.current?.signal.aborted) return;
      const message = error instanceof AskError ? error.message : "Beklenmeyen bir hata oluştu.";
      update(id, { error: message, progress: undefined });
    }
  }, []);

  const clear = () => {
    controller.current?.abort();
    setTurns([]);
  };

  return { turns, busy, submit, clear };
}
