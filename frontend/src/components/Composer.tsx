import { useEffect, useRef, useState } from "react";
import { SendIcon } from "./Icons";

export const MAX_LENGTH = 500;

interface Props {
  busy: boolean;
  onSubmit: (question: string) => void;
  autoFocus?: boolean;
}

export function Composer({ busy, onSubmit, autoFocus }: Props) {
  const [value, setValue] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const question = value.trim().replace(/\s+/g, " ");
  const ready = question.length >= 3 && !busy;

  useEffect(() => {
    const element = input.current;
    if (!element) return;
    element.style.height = "auto";
    element.style.height = `${Math.min(element.scrollHeight, 160)}px`;
    element.style.overflowY = element.scrollHeight > 160 ? "auto" : "hidden";
  }, [value]);

  useEffect(() => {
    if (!busy && autoFocus) input.current?.focus();
  }, [busy, autoFocus]);

  const submit = () => {
    if (!ready) return;
    onSubmit(question);
    setValue("");
  };

  return (
    <form
      className="composer"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <label htmlFor="soru" className="visually-hidden">
        Sorunuz
      </label>
      <textarea
        id="soru"
        ref={input}
        rows={1}
        value={value}
        maxLength={MAX_LENGTH}
        placeholder="Mevzuatla ilgili sorunuzu yazın…"
        onChange={(event) => setValue(event.target.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            submit();
          }
        }}
      />
      <button type="submit" className="send" disabled={!ready} aria-label="Gönder">
        <SendIcon size={18} />
      </button>
    </form>
  );
}
