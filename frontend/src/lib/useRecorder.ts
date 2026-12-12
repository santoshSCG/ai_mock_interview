"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { MAX_RECORDING_MS, isRecordingSupported, pickMimeType } from "@/lib/recorder";

export type RecorderStatus = "idle" | "recording" | "unsupported" | "denied";

export function useRecorder(onClip: (clip: Blob) => void) {
  const [status, setStatus] = useState<RecorderStatus>("idle");
  const recorderRef = useRef<MediaRecorder | null>(null);
  const timeoutRef = useRef<number | null>(null);
  const onClipRef = useRef(onClip);

  useEffect(() => {
    onClipRef.current = onClip;
  }, [onClip]);

  const stop = useCallback(() => {
    if (timeoutRef.current !== null) {
      window.clearTimeout(timeoutRef.current);
      timeoutRef.current = null;
    }
    if (recorderRef.current?.state === "recording") {
      recorderRef.current.stop();
    }
  }, []);

  const start = useCallback(async () => {
    if (!isRecordingSupported()) {
      setStatus("unsupported");
      return;
    }
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setStatus("denied");
      return;
    }
    const mimeType = pickMimeType((t) => MediaRecorder.isTypeSupported(t));
    const recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    const chunks: Blob[] = [];
    recorder.ondataavailable = (e) => {
      if (e.data.size > 0) chunks.push(e.data);
    };
    recorder.onstop = () => {
      stream.getTracks().forEach((track) => track.stop());
      recorderRef.current = null;
      setStatus("idle");
      const clip = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
      if (clip.size > 0) onClipRef.current(clip);
    };
    recorderRef.current = recorder;
    recorder.start();
    setStatus("recording");
    timeoutRef.current = window.setTimeout(stop, MAX_RECORDING_MS);
  }, [stop]);

  useEffect(() => stop, [stop]);

  return { status, start, stop };
}
