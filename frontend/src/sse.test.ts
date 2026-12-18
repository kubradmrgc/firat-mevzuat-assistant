import { describe, expect, it } from "vitest";
import { readEvents } from "./sse";

function stream(...chunks: string[]) {
  const encoder = new TextEncoder();
  return new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) controller.enqueue(encoder.encode(chunk));
      controller.close();
    },
  });
}

async function collect(body: ReadableStream<Uint8Array>) {
  const events = [];
  for await (const event of readEvents(body)) events.push(event);
  return events;
}

describe("readEvents", () => {
  it("parçalara bölünmüş olayları birleştirir, yorumları atlar", async () => {
    const events = await collect(
      stream('event: status\ndata: {"stage": "sea', 'rching"}\n\n: ping\n\n', 'event: answer\r\ndata: {"text": "Ç"}\r\n\r\n'),
    );
    expect(events).toEqual([
      { event: "status", data: '{"stage": "searching"}' },
      { event: "answer", data: '{"text": "Ç"}' },
    ]);
  });

  it("çok satırlı veriyi ve sonda boş satırı olmayan olayı okur", async () => {
    expect(await collect(stream("data: a\ndata: b"))).toEqual([{ event: "message", data: "a\nb" }]);
  });
});
