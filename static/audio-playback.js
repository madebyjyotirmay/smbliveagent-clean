export class AudioPlayback {
  constructor() { this.nodes = new Set(); this.next = 0; }
  async start() { this.context = new AudioContext({sampleRate:24000}); await this.context.resume(); }
  push(data) {
    if (!this.context || this.context.state === 'closed') return;
    if (data.byteLength % 2) return;
    if (this.next - this.context.currentTime > 8) { this.clear(); return; }
    const pcm = new DataView(data), buffer = this.context.createBuffer(1, data.byteLength / 2, 24000);
    const channel = buffer.getChannelData(0);
    for (let i = 0; i < channel.length; i++) channel[i] = pcm.getInt16(i * 2, true) / 32768;
    const source = this.context.createBufferSource(); source.buffer = buffer; source.connect(this.context.destination);
    this.nodes.add(source); source.onended = () => this.nodes.delete(source);
    this.next = Math.max(this.context.currentTime, this.next); source.start(this.next); this.next += buffer.duration;
  }
  clear() { this.nodes.forEach(node => { try { node.stop(); } catch {} }); this.nodes.clear(); this.next = 0; }
  async stop() { this.clear(); if (this.context && this.context.state !== 'closed') await this.context.close(); }
}
