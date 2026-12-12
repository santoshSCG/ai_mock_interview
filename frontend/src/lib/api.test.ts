import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, api } from "./api";

function mockFetch(response: Response | Error) {
  const fn = vi.fn(() =>
    response instanceof Error ? Promise.reject(response) : Promise.resolve(response),
  );
  vi.stubGlobal("fetch", fn);
  return fn;
}

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("returns parsed JSON", async () => {
    mockFetch(Response.json({ roles: [], interview_types: [] }));
    await expect(api.meta()).resolves.toEqual({ roles: [], interview_types: [] });
  });

  it("surfaces the backend detail message", async () => {
    mockFetch(Response.json({ detail: "Upload a PDF or DOCX file." }, { status: 400 }));
    await expect(api.meta()).rejects.toEqual(new ApiError(400, "Upload a PDF or DOCX file."));
  });

  it("handles non-JSON errors", async () => {
    mockFetch(new Response("oops", { status: 502 }));
    await expect(api.meta()).rejects.toThrow("Request failed (502).");
  });

  it("handles network failures", async () => {
    mockFetch(new TypeError("network"));
    await expect(api.meta()).rejects.toThrow("Cannot reach the server");
  });

  it("returns undefined for 204", async () => {
    mockFetch(new Response(null, { status: 204 }));
    await expect(api.remove("abc")).resolves.toBeUndefined();
  });

  it("sends answers as JSON with the source", async () => {
    const fn = mockFetch(
      Response.json({
        text: "Next",
        stage: "intro",
        is_final: false,
        main_question_count: 1,
        max_main_questions: 10,
      }),
    );
    await api.answer("abc", "hello", "voice");
    const [url, init] = fn.mock.calls[0] as unknown as [string, RequestInit];
    expect(url).toBe("/api/interviews/abc/turns");
    expect(JSON.parse(init.body as string)).toEqual({ text: "hello", source: "voice" });
  });
});
