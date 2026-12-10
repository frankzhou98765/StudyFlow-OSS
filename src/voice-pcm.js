class VoicePcm extends AudioWorkletProcessor {
  frame = new Float32Array(1600);
  offset = 0;

  process(inputs) {
    const input = inputs[0]?.[0];
    if (!input) return true;
    let start = 0;
    while (start < input.length) {
      const count = Math.min(this.frame.length - this.offset, input.length - start);
      this.frame.set(input.subarray(start, start + count), this.offset);
      start += count;
      this.offset += count;
      if (this.offset === this.frame.length) {
        this.port.postMessage(this.frame, [this.frame.buffer]);
        this.frame = new Float32Array(1600);
        this.offset = 0;
      }
    }
    return true;
  }
}

registerProcessor('zhixu-voice-pcm', VoicePcm);
