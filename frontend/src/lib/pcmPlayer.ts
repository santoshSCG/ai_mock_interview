// Gapless playback of streamed 24 kHz PCM chunks with the Web Audio API.

import { OUTPUT_SAMPLE_RATE, pcm16ToFloat32, rms } from "@/lib/pcm";

export class PcmPlayer {
  private readonly ctx: AudioContext;
  private readonly analyser: AnalyserNode;
  private readonly sources = new Set<AudioBufferSourceNode>();
  private readonly scratch: Float32Array<ArrayBuffer>;
  private nextTime = 0;

  constructor() {
    this.ctx = new AudioContext({ sampleRate: OUTPUT_SAMPLE_RATE });
    this.analyser = this.ctx.createAnalyser();
    this.analyser.fftSize = 512;
    this.analyser.connect(this.ctx.destination);
    this.scratch = new Float32Array(this.analyser.fftSize);
  }

  /** Must be called from a user gesture once, so the browser allows audio. */
  async resume(): Promise<void> {
    if (this.ctx.state === "suspended") await this.ctx.resume();
  }

  enqueue(chunk: ArrayBuffer): void {
    const samples = pcm16ToFloat32(chunk);
    if (samples.length === 0) return;
    const buffer = this.ctx.createBuffer(1, samples.length, OUTPUT_SAMPLE_RATE);
    buffer.copyToChannel(samples, 0);
    const source = this.ctx.createBufferSource();
    source.buffer = buffer;
    source.connect(this.analyser);
    // A small lead avoids clicks when the first chunk arrives just after playback idles.
    const startAt = Math.max(this.nextTime, this.ctx.currentTime + 0.03);
    source.start(startAt);
    this.nextTime = startAt + buffer.duration;
    this.sources.add(source);
    source.onended = () => this.sources.delete(source);
  }

  /** Barge-in: drop everything queued. */
  stop(): void {
    for (const source of this.sources) {
      try {
        source.stop();
      } catch {
        // already stopped
      }
    }
    this.sources.clear();
    this.nextTime = 0;
  }

  get playing(): boolean {
    return this.ctx.currentTime < this.nextTime;
  }

  /** Current output level, 0 to 1. */
  level(): number {
    if (!this.playing) return 0;
    this.analyser.getFloatTimeDomainData(this.scratch);
    return rms(this.scratch);
  }

  async close(): Promise<void> {
    this.stop();
    await this.ctx.close();
  }
}
