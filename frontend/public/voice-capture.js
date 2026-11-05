// Audio stays in memory. Send 100 ms of mono 16 kHz signed little-endian PCM.
class VoiceCapture extends AudioWorkletProcessor {
  constructor() {
    super()
    this.phase = 0
    this.sum = 0
    this.count = 0
    this.samples = []
    this.port.onmessage = event => {
      if (event.data === 'flush') {
        this.flush()
        this.port.postMessage('flushed')
      }
    }
  }
  flush() {
    if (!this.samples.length) return
    const bytes = new ArrayBuffer(this.samples.length * 2)
    const view = new DataView(bytes)
    this.samples.forEach((value, index) => view.setInt16(index * 2, value, true))
    this.port.postMessage(bytes, [bytes])
    this.samples = []
  }
  process(inputs) {
    const channel = inputs[0]?.[0]
    if (!channel) return true
    for (const input of channel) {
      this.sum += input
      this.count++
      this.phase += 16000
      if (this.phase >= sampleRate) {
        const value = Math.max(-1, Math.min(1, this.sum / this.count))
        this.samples.push(Math.round(value * (value < 0 ? 32768 : 32767)))
        this.phase -= sampleRate
        this.sum = 0
        this.count = 0
        if (this.samples.length >= 1600) this.flush()
      }
    }
    return true
  }
}
registerProcessor('voice-capture', VoiceCapture)
