import { describe, expect, it } from "vitest";

import { pickMimeType } from "./recorder";

describe("pickMimeType", () => {
  it("prefers webm opus", () => {
    expect(pickMimeType(() => true)).toBe("audio/webm;codecs=opus");
  });

  it("falls back to mp4 for Safari", () => {
    expect(pickMimeType((t) => t === "audio/mp4")).toBe("audio/mp4");
  });

  it("returns undefined when nothing is supported", () => {
    expect(pickMimeType(() => false)).toBeUndefined();
  });
});
