/**
 * Energy-based voice activity detection on the microphone stream. Used for automatic
 * end-of-speech detection, interruption (barge-in) while the assistant speaks, and the orb's
 * audio-reactive level. Runs entirely on-device.
 */
export interface VadOptions {
  /** Level (0..1) above which audio counts as speech. Adapts upward to background noise. */
  threshold?: number
  /** Silence after speech before end-of-speech fires. */
  silenceMs?: number
  /** Sustained speech needed to count as the user starting to talk. */
  speechMs?: number
}

export class Vad {
  private ctx: AudioContext
  private analyser: AnalyserNode
  private data: Float32Array<ArrayBuffer>
  private raf = 0
  private speaking = false
  private aboveSince = 0
  private belowSince = 0
  private noiseFloor = 0.01
  level = 0
  onLevel: (level: number) => void = () => {}
  onSpeechStart: () => void = () => {}
  onSpeechEnd: () => void = () => {}

  private readonly opts: Required<VadOptions>

  constructor(stream: MediaStream, opts: VadOptions = {}) {
    this.opts = { threshold: 0.04, silenceMs: 1100, speechMs: 250, ...opts }
    this.ctx = new AudioContext()
    const src = this.ctx.createMediaStreamSource(stream)
    this.analyser = this.ctx.createAnalyser()
    this.analyser.fftSize = 1024
    src.connect(this.analyser)
    this.data = new Float32Array(this.analyser.fftSize)
    this.loop()
  }

  private loop = () => {
    this.analyser.getFloatTimeDomainData(this.data)
    let sum = 0
    for (const v of this.data) sum += v * v
    const rms = Math.sqrt(sum / this.data.length)
    if (!this.speaking) this.noiseFloor = this.noiseFloor * 0.995 + rms * 0.005
    this.level = Math.min(1, rms * 8)
    this.onLevel(this.level)
    const threshold = Math.max(this.opts.threshold, this.noiseFloor * 3)
    const now = performance.now()
    if (rms > threshold) {
      this.belowSince = 0
      if (!this.aboveSince) this.aboveSince = now
      if (!this.speaking && now - this.aboveSince >= this.opts.speechMs) {
        this.speaking = true
        this.onSpeechStart()
      }
    } else {
      this.aboveSince = 0
      if (this.speaking) {
        if (!this.belowSince) this.belowSince = now
        if (now - this.belowSince >= this.opts.silenceMs) {
          this.speaking = false
          this.onSpeechEnd()
        }
      }
    }
    this.raf = requestAnimationFrame(this.loop)
  }

  close() {
    cancelAnimationFrame(this.raf)
    void this.ctx.close()
  }
}

export async function openMic(deviceId?: string | null): Promise<MediaStream> {
  return navigator.mediaDevices.getUserMedia({
    audio: {
      deviceId: deviceId ? { exact: deviceId } : undefined,
      echoCancellation: true,
      noiseSuppression: true,
      autoGainControl: true,
    },
  })
}

export async function listAudioDevices() {
  const all = await navigator.mediaDevices.enumerateDevices()
  return {
    inputs: all.filter((d) => d.kind === 'audioinput'),
    outputs: all.filter((d) => d.kind === 'audiooutput'),
  }
}
