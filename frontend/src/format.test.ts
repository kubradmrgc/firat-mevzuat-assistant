import { describe, expect, it } from "vitest";
import { blocks, pieces, turkishDate } from "./format";

describe("format", () => {
  it("kaynak işaretlerini ayırır", () => {
    expect(pieces("En az %70 [1] [2]. Ayrıca [3, 4]")).toEqual([
      { kind: "text", text: "En az %70" },
      { kind: "source", number: 1 },
      { kind: "source", number: 2 },
      { kind: "text", text: ". Ayrıca" },
      { kind: "source", number: 3 },
      { kind: "source", number: 4 },
    ]);
  });

  it("çelişki yanıtındaki madde işaretli satırları listeye çevirir", () => {
    const result = blocks("İki belge farklı:\n- Birinci “bir ay” [1]\n- İkinci “2 hafta” [2]");
    expect(result.map((b) => b.kind)).toEqual(["paragraph", "list"]);
    expect(result[1].kind === "list" && result[1].items.length).toBe(2);
  });

  it("tarihi sitedeki biçimde yazar", () => {
    expect(turkishDate("2025-01-31")).toBe("31.01.2025");
  });
});
