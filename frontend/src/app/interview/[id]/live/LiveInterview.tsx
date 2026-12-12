"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";

import { Avatar, type AvatarState } from "@/components/Avatar";
import { ErrorBanner } from "@/components/ErrorBanner";
import { useLiveInterview } from "@/lib/useLiveInterview";

export function LiveInterview({ id }: { id: string }) {
  const live = useLiveInterview(id);
  const [draft, setDraft] = useState("");
  const [confirmEnd, setConfirmEnd] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);
  const { status, lines, speaking } = live;

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [lines]);

  const last = lines.at(-1);
  let avatarState: AvatarState = "idle";
  if (status === "live" || status === "ended") {
    if (speaking.interviewer) avatarState = "speaking";
    else if (speaking.candidate || (last?.speaker === "candidate" && !last.final))
      avatarState = "listening";
    else if (status === "live" && last?.speaker === "candidate") avatarState = "thinking";
    else if (status === "live") avatarState = "listening";
  } else if (status === "connecting" || status === "reconnecting") {
    avatarState = "thinking";
  }

  function send() {
    if (live.sendText(draft)) setDraft("");
  }

  const inCall = status === "live";

  return (
    <div className="flex flex-col gap-5">
      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-600" data-testid="progress">
          Question {Math.max(live.progress.count, 1)} of up to {live.progress.max}
        </p>
        {inCall && (
          <button
            type="button"
            onClick={() => (confirmEnd ? live.end() : setConfirmEnd(true))}
            className="rounded-lg border border-slate-300 px-3 py-1 text-sm hover:bg-slate-100"
          >
            {confirmEnd ? "Confirm: end now" : "End interview"}
          </button>
        )}
      </div>

      <Avatar state={avatarState} level={live.level} />

      {(status === "idle" || status === "error") && (
        <div className="space-y-3 rounded-lg border border-slate-200 bg-white p-4">
          <p>
            This is a spoken interview with an AI interviewer. It listens and replies in real time;
            you can interrupt it at any point. Your audio is streamed for the conversation and not
            stored; the transcript is kept for your feedback.
          </p>
          <p className="text-sm text-slate-600">Headphones are recommended to avoid echo.</p>
          <button
            type="button"
            onClick={() => void live.join()}
            className="rounded-lg bg-indigo-600 px-5 py-2 font-medium text-white hover:bg-indigo-700"
          >
            {status === "error" ? "Rejoin" : "Join interview"}
          </button>
          {status === "idle" && (
            <p className="text-sm text-slate-600">
              Prefer text?{" "}
              <Link href={`/interview/${id}`} className="text-indigo-700 underline">
                Use the text chat instead
              </Link>
              .
            </p>
          )}
        </div>
      )}
      {status === "connecting" && <p className="text-sm text-slate-500">Connecting</p>}
      {status === "reconnecting" && (
        <p className="text-sm text-amber-700">Connection dropped. Reconnecting</p>
      )}

      <ErrorBanner message={live.error} />

      <ol
        className="flex max-h-[45vh] flex-col gap-3 overflow-y-auto"
        aria-live="polite"
        data-testid="transcript"
      >
        {lines.map((line, i) => (
          <li
            key={i}
            data-final={line.final}
            className={
              line.speaker === "interviewer"
                ? "max-w-[85%] self-start rounded-2xl rounded-tl-sm bg-white px-4 py-3 shadow-sm"
                : "max-w-[85%] self-end rounded-2xl rounded-tr-sm bg-indigo-600 px-4 py-3 text-white"
            }
          >
            <span className="sr-only">
              {line.speaker === "interviewer" ? "Interviewer" : "You"}:{" "}
            </span>
            {line.text}
          </li>
        ))}
        <div ref={bottomRef} />
      </ol>

      {status === "ended" && (
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <p className="mb-3">The interview is finished. Your feedback is being prepared.</p>
          <Link
            href={`/interview/${id}/report`}
            className="inline-block rounded-lg bg-indigo-600 px-5 py-2 font-medium text-white hover:bg-indigo-700"
          >
            See my feedback
          </Link>
        </div>
      )}

      {inCall && (
        <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={live.toggleMute}
              aria-pressed={live.muted}
              className={
                live.muted
                  ? "rounded-full bg-amber-100 px-4 py-2 font-medium text-amber-900"
                  : "rounded-full border border-slate-300 px-4 py-2 font-medium hover:bg-slate-100"
              }
            >
              {live.muted ? "Unmute microphone" : "Mute microphone"}
            </button>
            <span className="text-sm text-slate-500">
              {live.muted ? "The interviewer cannot hear you." : "Just speak to answer."}
            </span>
          </div>
          <div className="flex gap-2">
            <input
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  send();
                }
              }}
              maxLength={5000}
              placeholder="Or type an answer"
              aria-label="Type an answer"
              className="flex-1 rounded-lg border border-slate-300 px-3 py-2"
            />
            <button
              type="button"
              onClick={send}
              disabled={!draft.trim()}
              className="rounded-lg bg-indigo-600 px-5 py-2 font-medium text-white enabled:hover:bg-indigo-700 disabled:opacity-50"
            >
              Send
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
