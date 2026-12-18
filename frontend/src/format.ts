/** Yanıt metnini paragraflara, madde işaretli satırlara ve [n] kaynak işaretlerine ayırır. */

export type Piece = { kind: "text"; text: string } | { kind: "source"; number: number };
export type Block = { kind: "paragraph"; pieces: Piece[] } | { kind: "list"; items: Piece[][] };

const MARKER = /\s*\[(\d+(?:\s*,\s*\d+)*)\]/g;

export function pieces(text: string): Piece[] {
  const result: Piece[] = [];
  let last = 0;
  for (const match of text.matchAll(MARKER)) {
    if (match.index > last) result.push({ kind: "text", text: text.slice(last, match.index) });
    for (const number of match[1].split(",")) result.push({ kind: "source", number: Number(number.trim()) });
    last = match.index + match[0].length;
  }
  if (last < text.length) result.push({ kind: "text", text: text.slice(last) });
  return result;
}

export function blocks(text: string): Block[] {
  const result: Block[] = [];
  for (const line of text.split("\n").map((l) => l.trim()).filter(Boolean)) {
    const item = line.match(/^[-•]\s+(.*)$/);
    const previous = result.at(-1);
    if (item && previous?.kind === "list") previous.items.push(pieces(item[1]));
    else if (item) result.push({ kind: "list", items: [pieces(item[1])] });
    else result.push({ kind: "paragraph", pieces: pieces(line) });
  }
  return result;
}

/** "2025-01-31" → "31.01.2025" (sitedeki tarih biçimi). */
export function turkishDate(iso: string): string {
  const match = iso.match(/^(\d{4})-(\d{2})-(\d{2})/);
  return match ? `${match[3]}.${match[2]}.${match[1]}` : iso;
}
