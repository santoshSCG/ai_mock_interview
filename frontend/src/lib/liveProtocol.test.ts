import { describe, expect, it } from "vitest";

import { applyTranscript, liveUrl, parseServerEvent, type LiveLine } from "./liveProtocol";

describe("parseServerEvent", () => {
  it("accepts known events and rejects others", () => {
    expect(parseServerEvent('{"type":"ended"}')).toEqual({ type: "ended" });
    expect(parseServerEvent('{"type":"nope"}')).toBeNull();
    expect(parseServerEvent("not json")).toBeNull();
  });
});

describe("applyTranscript", () => {
  const q: LiveLine = { speaker: "interviewer", text: "Hello", final: false };

  it("updates the open line of the same speaker", () => {
    const lines = applyTranscript([q], { ...q, text: "Hello there" });
    expect(lines).toEqual([{ ...q, text: "Hello there" }]);
  });

  it("keeps the interviewer line open while the candidate barges in", () => {
    let lines = applyTranscript([q], { speaker: "candidate", text: "Sorry", final: false });
    lines = applyTranscript(lines, { ...q, text: "Hello there", final: true });
    expect(lines.map((l) => l.text)).toEqual(["Hello there", "Sorry"]);
  });

  it("starts a new line after a final one", () => {
    const lines = applyTranscript([{ ...q, final: true }], { ...q, text: "Next" });
    expect(lines).toHaveLength(2);
  });
});

describe("liveUrl", () => {
  it("uses the configured base", () => {
    expect(liveUrl("a b", "ws://127.0.0.1:8010/")).toBe(
      "ws://127.0.0.1:8010/api/interviews/a%20b/live",
    );
  });
});
