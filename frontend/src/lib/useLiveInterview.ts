"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { INPUT_SAMPLE_RATE } from "@/lib/pcm";
import { PcmPlayer } from "@/lib/pcmPlayer";
import {
  applyTranscript,
  liveUrl,
  parseServerEvent,
  type LiveLine,
  type ServerEvent,
} from "@/lib/liveProtocol";

export type LiveStatus = "idle" | "connecting" | "live" | "ended" | "error";

const SPEAKING_LEVEL = 0.02;
const SPEAKING_HOLD_MS = 400;

interface Audio {
  ws: WebSocket;
  player: PcmPlayer;
  capture: AudioContext;
  stream: MediaStream;
}

/** Voice-mode session: mic -> WebSocket -> speaker, plus the live transcript. */
export function useLiveInterview(id: string) {
  const [status, setStatus] = useState<LiveStatus>("idle");
  const [lines, setLines] = useState<LiveLine[]>([]);
  const [progress, setProgress] = useState({ count: 0, max: 10 });
  const [error, setError] = useState<string | null>(null);
  const [muted, setMuted] = useState(false);
  const [speaking, setSpeaking] = useState({ interviewer: false, candidate: false });

  const audioRef = useRef<Audio | null>(null);
  const mutedRef = useRef(false);
  const endedRef = useRef(false);
  const lastVoiceRef = useRef(0);

  const teardownMic = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    audio.stream.getTracks().forEach((t) => t.stop());
    void audio.capture.close().catch(() => undefined);
  }, []);

  const teardown = useCallback(() => {
    const audio = audioRef.current;
    if (!audio) return;
    audioRef.current = null;
    audio.ws.onclose = null;
    audio.ws.close();
    audio.stream.getTracks().forEach((t) => t.stop());
    void audio.capture.close().catch(() => undefined);
    void audio.player.close().catch(() => undefined);
  }, []);

  const onEvent = useCallback(
    (event: ServerEvent, player: PcmPlayer) => {
      switch (event.type) {
        case "ready":
          setStatus("live");
          setLines(event.turns.map((t) => ({ speaker: t.speaker, text: t.text, final: true })));
          setProgress({ count: event.main_question_count, max: event.max_main_questions });
          break;
        case "transcript":
          setLines((prev) => applyTranscript(prev, event));
          break;
        case "progress":
          setProgress({ count: event.main_question_count, max: event.max_main_questions });
          break;
        case "interrupted":
          player.stop();
          break;
        case "ended":
          endedRef.current = true;
          setStatus("ended");
          teardownMic();
          break;
        case "error":
          setError(event.message);
          setStatus("error");
          break;
        case "turn_complete":
          break;
      }
    },
    [teardownMic],
  );

  const join = useCallback(async () => {
    if (audioRef.current) return;
    setError(null);
    setStatus("connecting");
    endedRef.current = false;
    let stream: MediaStream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
      });
    } catch {
      setError("Microphone access was blocked. Allow it in your browser, or use text mode.");
      setStatus("error");
      return;
    }
    let player: PcmPlayer;
    let capture: AudioContext;
    let node: AudioWorkletNode;
    try {
      player = new PcmPlayer();
      await player.resume();
      // The browser resamples the mic to 16 kHz (Chrome, Edge, Safari; Firefox refuses).
      capture = new AudioContext({ sampleRate: INPUT_SAMPLE_RATE });
      await capture.audioWorklet.addModule("/worklets/pcm-capture.js");
      node = new AudioWorkletNode(capture, "pcm-capture");
      capture.createMediaStreamSource(stream).connect(node);
    } catch {
      stream.getTracks().forEach((t) => t.stop());
      setError("This browser cannot run the voice interview. Use Chrome, or switch to text mode.");
      setStatus("error");
      return;
    }

    const ws = new WebSocket(liveUrl(id));
    ws.binaryType = "arraybuffer";
    audioRef.current = { ws, player, capture, stream };

    node.port.onmessage = (e: MessageEvent<{ pcm: ArrayBuffer; level: number }>) => {
      if (mutedRef.current) return;
      if (e.data.level > SPEAKING_LEVEL) lastVoiceRef.current = performance.now();
      if (ws.readyState === WebSocket.OPEN) ws.send(e.data.pcm);
    };
    ws.onmessage = (e: MessageEvent<ArrayBuffer | string>) => {
      if (typeof e.data === "string") {
        const event = parseServerEvent(e.data);
        if (event) onEvent(event, player);
      } else {
        player.enqueue(e.data);
      }
    };
    ws.onclose = () => {
      if (endedRef.current) return;
      teardown();
      setStatus("error");
      setError((prev) => prev ?? "The connection was lost. Rejoin to continue where you left off.");
    };
  }, [id, onEvent, teardown]);

  // Poll speaking state for the avatar (cheap; drives a CSS state, not every frame).
  useEffect(() => {
    if (status !== "live" && status !== "ended") return;
    const timer = window.setInterval(() => {
      const interviewer = audioRef.current?.player.playing ?? false;
      const candidate =
        !mutedRef.current && performance.now() - lastVoiceRef.current < SPEAKING_HOLD_MS;
      setSpeaking((prev) =>
        prev.interviewer === interviewer && prev.candidate === candidate
          ? prev
          : { interviewer, candidate },
      );
    }, 100);
    return () => window.clearInterval(timer);
  }, [status]);

  useEffect(() => teardown, [teardown]);

  const level = useCallback(() => audioRef.current?.player.level() ?? 0, []);

  const sendText = useCallback((text: string) => {
    const ws = audioRef.current?.ws;
    if (!ws || ws.readyState !== WebSocket.OPEN || !text.trim()) return false;
    audioRef.current?.player.stop();
    ws.send(JSON.stringify({ type: "text", text: text.trim() }));
    return true;
  }, []);

  const end = useCallback(() => {
    const ws = audioRef.current?.ws;
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "end" }));
  }, []);

  const toggleMute = useCallback(() => {
    mutedRef.current = !mutedRef.current;
    setMuted(mutedRef.current);
  }, []);

  return {
    status,
    lines,
    progress,
    error,
    muted,
    speaking,
    level,
    join,
    sendText,
    end,
    toggleMute,
  };
}
