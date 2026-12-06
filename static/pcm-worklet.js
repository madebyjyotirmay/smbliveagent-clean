class PCMProcessor extends AudioWorkletProcessor {
  constructor() { super(); this.samples = []; this.position = 0; }
  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    this.samples.push(...input);
    const ratio = sampleRate / 16000;
    const output = [];
    while (this.position + ratio < this.samples.length) {
      const start = Math.floor(this.position), end = Math.floor(this.position + ratio);
      let value = 0;
      for (let i = start; i < end; i++) value += this.samples[i];
      output.push(Math.round(Math.max(-1, Math.min(1, value / Math.max(1, end - start))) * 32767));
      this.position += ratio;
    }
    const consumed = Math.floor(this.position);
    this.samples.splice(0, consumed); this.position -= consumed;
    if (output.length) this.port.postMessage(new Int16Array(output).buffer);
    return true;
  }
}
registerProcessor('pcm-capture', PCMProcessor);
