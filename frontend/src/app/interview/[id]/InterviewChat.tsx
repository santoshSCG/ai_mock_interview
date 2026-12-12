"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { ErrorBanner, errorText } from "@/components/ErrorBanner";
import { api, type InterviewerMessage, type Turn } from "@/lib/api";
import { useRecorder } from "@/lib/useRecorder";

type Busy = "loading" | "thinking" | "transcribing" | "ending" | null;

export function InterviewChat({ id }: { id: string }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [progress, setProgress] = useState({ count: 0, max: 10 });
  const [finished, setFinished] = useState(false);
  const [draft, setDraft] = useState("");
  const [draftSource, setDraftSource] = useState<"typed" | "voice">("typed");
  const [busy, setBusy] = useState<Busy>("loading");
  const [error, setError] = useState<string | null>(null);
  const [confirmEnd, setConfirmEnd] = useState(false);
  const startedRef = useRef(false);
  const router = useRouter();
  const bottomRef = useRef<HTMLDivElement>(null);

  const applyMessage = useCallback((msg: InterviewerMessage) => {
    setTurns((prev) => [
      ...prev,
      {
        speaker: "interviewer",
        text: msg.text,
        stage: msg.stage,
        timestamp: new Date().toISOString(),
        topic: null,
        is_followup: false,
        source: "generated",
      },
    ]);
    setProgress({ count: msg.main_question_count, max: msg.max_main_questions });
    setFinished(msg.is_final);
  }, []);

  useEffect(() => {
    if (startedRef.current) return;
    startedRef.current = true;
    (async () => {
      try {
        const view = await api.get(id);
        if (view.mode === "live" && view.state !== "completed") {
          router.replace(`/interview/${id}/live`);
          return;
        }
        setTurns(view.turns);
        setProgress({ count: view.main_question_count, max: view.max_main_questions });
        setFinished(view.state === "completed");
        if (view.state === "created") {
          setBusy("thinking");
          applyMessage(await api.start(id));
        }
      } catch (err) {
        setError(errorText(err));
      } finally {
        setBusy(null);
      }
    })();
  }, [id, applyMessage, router]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns, busy]);

  const onClip = useCallback(
    async (clip: Blob) => {
      setError(null);
      setBusy("transcribing");
      try {
        const { text } = await api.transcribe(id, clip);
        if (!text.trim()) {
          setError("We did not catch any speech. Try again or type your answer.");
        } else {
          setDraft((prev) => (prev.trim() ? `${prev.trim()} ${text}` : text));
          setDraftSource("voice");
        }
      } catch (err) {
        setError(errorText(err));
      } finally {
        setBusy(null);
      }
    },
    [id],
  );

  const recorder = useRecorder(onClip);
  const recording = recorder.status === "recording";

  async function send() {
    const text = draft.trim();
    if (!text || busy) return;
    setError(null);
    setBusy("thinking");
    const candidateTurn: Turn = {
      speaker: "candidate",
      text,
      stage: turns.at(-1)?.stage ?? "intro",
      timestamp: new Date().toISOString(),
      topic: null,
      is_followup: false,
      source: draftSource,
    };
    setTurns((prev) => [...prev, candidateTurn]);
    setDraft("");
    try {
      applyMessage(await api.answer(id, text, draftSource));
      setDraftSource("typed");
    } catch (err) {
      // Roll back so the candidate can retry the same answer.
      setTurns((prev) => prev.slice(0, -1));
      setDraft(text);
      setError(errorText(err));
    } finally {
      setBusy(null);
    }
  }

  async function endInterview() {
    setBusy("ending");
    setError(null);
    try {
      await api.end(id);
      setFinished(true);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(null);
      setConfirmEnd(false);
    }
  }

  const canAnswer = !finished && busy === null && turns.at(-1)?.speaker === "interviewer";

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <p className="text-sm text-slate-600" data-testid="progress">
          Question {Math.max(progress.count, 1)} of up to {progress.max}
        </p>
        {!finished && (
          <button
            type="button"
            onClick={() => (confirmEnd ? endInterview() : setConfirmEnd(true))}
            disabled={busy !== null || recording}
            className="rounded-lg border border-slate-300 px-3 py-1 text-sm hover:bg-slate-100 disabled:opacity-50"
          >
            {confirmEnd ? "Confirm: end now" : "End interview"}
          </button>
        )}
      </div>

      <ol className="flex flex-col gap-3" aria-live="polite" data-testid="transcript">
        {turns.map((turn, i) => (
          <li
            key={i}
            className={
              turn.speaker === "interviewer"
                ? "max-w-[85%] self-start rounded-2xl rounded-tl-sm bg-white px-4 py-3 shadow-sm"
                : "max-w-[85%] self-end rounded-2xl rounded-tr-sm bg-indigo-600 px-4 py-3 text-white"
            }
          >
            <span className="sr-only">
              {turn.speaker === "interviewer" ? "Interviewer" : "You"}:{" "}
            </span>
            {turn.text}
          </li>
        ))}
      </ol>
      {busy === "thinking" && <p className="text-sm text-slate-500">Interviewer is typing</p>}
      <div ref={bottomRef} />

      <ErrorBanner message={error} />

      {finished ? (
        <div className="rounded-lg border border-slate-200 bg-white p-4">
          <p className="mb-3">The interview is finished.</p>
          <Link
            href={`/interview/${id}/report`}
            className="inline-block rounded-lg bg-indigo-600 px-5 py-2 font-medium text-white hover:bg-indigo-700"
          >
            See my feedback
          </Link>
        </div>
      ) : (
        <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-3">
          <textarea
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                void send();
              }
            }}
            placeholder={
              busy === "transcribing"
                ? "Transcribing your answer"
                : "Press the mic to answer by voice, or type here"
            }
            rows={3}
            maxLength={5000}
            disabled={!canAnswer && busy !== "transcribing"}
            aria-label="Your answer"
            className="w-full resize-y rounded-lg border border-slate-300 px-3 py-2 disabled:bg-slate-50"
          />
          <div className="flex items-center justify-between gap-2">
            <button
              type="button"
              onClick={() => (recording ? recorder.stop() : void recorder.start())}
              disabled={!canAnswer && !recording}
              aria-pressed={recording}
              className={
                recording
                  ? "rounded-full bg-red-600 px-4 py-2 font-medium text-white"
                  : "rounded-full border border-slate-300 px-4 py-2 font-medium hover:bg-slate-100 disabled:opacity-50"
              }
            >
              {recording ? "Stop recording" : "Answer by voice"}
            </button>
            <button
              type="button"
              onClick={() => void send()}
              disabled={!canAnswer || !draft.trim() || recording}
              className="rounded-lg bg-indigo-600 px-5 py-2 font-medium text-white enabled:hover:bg-indigo-700 disabled:opacity-50"
            >
              Send
            </button>
          </div>
          {recorder.status === "denied" && (
            <p className="text-sm text-amber-700">
              Microphone access was blocked. Allow it in your browser, or type your answer.
            </p>
          )}
          {recorder.status === "unsupported" && (
            <p className="text-sm text-amber-700">
              Voice recording is not supported in this browser. Please type your answer.
            </p>
          )}
          {draftSource === "voice" && draft && (
            <p className="text-xs text-slate-500">
              Check the transcript and edit it before sending.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
