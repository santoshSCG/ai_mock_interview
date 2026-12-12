// Messages on the voice-mode WebSocket. Mirrors backend/app/api/live.py.

import type { Turn } from "@/lib/api";

export type ServerEvent =
  | {
      type: "ready";
      resumed: boolean;
      turns: Turn[];
      main_question_count: number;
      max_main_questions: number;
    }
  | { type: "transcript"; speaker: "interviewer" | "candidate"; text: string; final: boolean }
  | { type: "progress"; main_question_count: number; max_main_questions: number }
  | { type: "interrupted" }
  | { type: "turn_complete" }
  | { type: "ended" }
  | { type: "error"; message: string };

const TYPES = new Set([
  "ready",
  "transcript",
  "progress",
  "interrupted",
  "turn_complete",
  "ended",
  "error",
]);

export function parseServerEvent(raw: string): ServerEvent | null {
  try {
    const body: unknown = JSON.parse(raw);
    if (body && typeof body === "object" && "type" in body && TYPES.has(String(body.type))) {
      return body as ServerEvent;
    }
  } catch {
    // fall through
  }
  return null;
}

export interface LiveLine {
  speaker: "interviewer" | "candidate";
  text: string;
  final: boolean;
}

/** Apply a transcript event: update the open line for that speaker, or start a new one. */
export function applyTranscript(lines: LiveLine[], event: LiveLine): LiveLine[] {
  for (let i = lines.length - 1; i >= 0; i--) {
    const line = lines[i];
    if (line.final) break;
    if (line.speaker === event.speaker) {
      const next = lines.slice();
      next[i] = event;
      return next;
    }
  }
  return [...lines, event];
}

/** Backend WebSocket URL. Next.js rewrites do not proxy WebSockets, so connect directly. */
export function liveUrl(id: string, base = process.env.NEXT_PUBLIC_BACKEND_WS_URL): string {
  const origin =
    base ??
    `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.hostname}:8000`;
  return `${origin.replace(/\/$/, "")}/api/interviews/${encodeURIComponent(id)}/live`;
}
