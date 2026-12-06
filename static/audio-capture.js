export class AudioCapture {
  async start(onFrame) {
    try {
      this.stream = await navigator.mediaDevices.getUserMedia({audio:{channelCount:1,echoCancellation:true,noiseSuppression:true}});
      this.context = new AudioContext();
      await this.context.audioWorklet.addModule('/pcm-worklet.js');
      this.node = new AudioWorkletNode(this.context, 'pcm-capture');
      this.node.port.onmessage = ({data}) => { if (!this.muted) onFrame(data); };
      this.source = this.context.createMediaStreamSource(this.stream);
      this.source.connect(this.node); this.node.connect(this.context.destination);
      await this.context.resume();
    } catch (error) { await this.stop(); throw error; }
  }
  mute(value) { this.muted = value; this.stream?.getTracks().forEach(track => { track.enabled = !value; }); }
  async stop() {
    this.stream?.getTracks().forEach(track => track.stop()); this.node?.disconnect(); this.source?.disconnect();
    if (this.context && this.context.state !== 'closed') await this.context.close();
  }
}
