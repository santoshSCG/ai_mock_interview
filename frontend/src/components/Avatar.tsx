"use client";

import { useEffect, useRef } from "react";

export type AvatarState = "idle" | "listening" | "thinking" | "speaking";

const LABELS: Record<AvatarState, string> = {
  idle: "Ready",
  listening: "Listening",
  thinking: "Thinking",
  speaking: "Speaking",
};

const RING: Record<AvatarState, string> = {
  idle: "stroke-slate-300",
  listening: "stroke-emerald-500",
  thinking: "stroke-amber-400",
  speaking: "stroke-indigo-500",
};

/**
 * Abstract interviewer avatar (not a real person). The mouth follows output volume while
 * speaking; this is not lip sync (Phase 3).
 */
export function Avatar({ state, level }: { state: AvatarState; level: () => number }) {
  const mouthRef = useRef<SVGRectElement>(null);
  const ringRef = useRef<SVGCircleElement>(null);

  useEffect(() => {
    let frame = 0;
    let smooth = 0;
    const tick = () => {
      const target = state === "speaking" ? Math.min(1, level() * 6) : 0;
      smooth += (target - smooth) * 0.35;
      mouthRef.current?.setAttribute("height", String(4 + smooth * 22));
      mouthRef.current?.setAttribute("y", String(128 - smooth * 11));
      ringRef.current?.setAttribute("stroke-width", String(4 + smooth * 6));
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [state, level]);

  return (
    <figure className="flex flex-col items-center gap-2" data-testid="avatar" data-state={state}>
      <svg
        viewBox="0 0 200 200"
        className="h-40 w-40"
        role="img"
        aria-label={`AI interviewer, ${LABELS[state].toLowerCase()}`}
      >
        <defs>
          <linearGradient id="face" x1="0" x2="0" y1="0" y2="1">
            <stop offset="0%" stopColor="#e0e7ff" />
            <stop offset="100%" stopColor="#c7d2fe" />
          </linearGradient>
        </defs>
        <circle
          ref={ringRef}
          cx="100"
          cy="100"
          r="94"
          fill="none"
          strokeWidth="4"
          className={`${RING[state]} transition-colors duration-300 ${state === "listening" ? "animate-pulse" : ""}`}
        />
        <circle cx="100" cy="100" r="82" fill="url(#face)" />
        <ellipse className="avatar-eye" cx="72" cy="88" rx="8" ry="10" fill="#312e81" />
        <ellipse className="avatar-eye" cx="128" cy="88" rx="8" ry="10" fill="#312e81" />
        <rect ref={mouthRef} x="78" y="128" width="44" height="4" rx="4" fill="#312e81" />
        {state === "thinking" && (
          <g fill="#f59e0b">
            <circle cx="150" cy="40" r="5" className="animate-pulse" />
            <circle cx="166" cy="28" r="7" className="animate-pulse" />
          </g>
        )}
      </svg>
      <figcaption className="text-sm font-medium text-slate-600" aria-live="polite">
        AI interviewer: {LABELS[state]}
      </figcaption>
    </figure>
  );
}
