import { describe, expect, it } from "vitest";

import { pcm16ToFloat32, rms } from "./pcm";

describe("pcm16ToFloat32", () => {
  it("decodes little-endian int16", () => {
    const bytes = new Uint8Array([0x00, 0x80, 0xff, 0x7f, 0x00, 0x00, 0x01]); // min, max, 0, odd byte
    const out = pcm16ToFloat32(bytes.buffer);
    expect(out.length).toBe(3);
    expect(out[0]).toBe(-1);
    expect(out[1]).toBeCloseTo(1, 3);
    expect(out[2]).toBe(0);
  });
});

describe("rms", () => {
  it("is zero for silence and empty input", () => {
    expect(rms(new Float32Array(4))).toBe(0);
    expect(rms(new Float32Array(0))).toBe(0);
  });

  it("is the amplitude of a square wave", () => {
    expect(rms(new Float32Array([0.5, -0.5, 0.5, -0.5]))).toBeCloseTo(0.5);
  });
});
