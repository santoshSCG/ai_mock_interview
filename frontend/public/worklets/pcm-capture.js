// AudioWorklet: microphone float samples -> 16-bit PCM frames of ~40 ms.
// The AudioContext runs at 16 kHz, so the browser resamples the mic for us.
class PcmCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new Int16Array(640); // 40 ms at 16 kHz
    this.length = 0;
  }

  process(inputs) {
    const channel = inputs[0] && inputs[0][0];
    if (!channel) return true;
    let sum = 0;
    for (let i = 0; i < channel.length; i++) {
      const s = Math.max(-1, Math.min(1, channel[i]));
      sum += s * s;
      this.frame[this.length++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      if (this.length === this.frame.length) {
        this.port.postMessage({
          pcm: this.frame.buffer.slice(0),
          level: Math.sqrt(sum / channel.length),
        });
        this.length = 0;
      }
    }
    return true;
  }
}

registerProcessor("pcm-capture", PcmCapture);
