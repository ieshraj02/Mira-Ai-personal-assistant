/**
 * Always-on wake-word listening in the browser with openWakeWord + ONNX Runtime Web.
 * Audio stays on the device; only a detection event leaves this module.
 *
 * CPU: one WASM thread, 80 ms frames, and if inference falls behind, old frames are dropped
 * rather than queued. It only runs while the assistant is idle (the voice pipeline takes the
 * microphone over once you start talking).
 */
import { endpoints } from '../endpoints'
import { FRAME, Trigger, WakeDetector, type OrtModule } from './openwakeword'

const files = new Map<string, Promise<Uint8Array>>()

function cached(key: string, load: () => Promise<Blob>): Promise<Uint8Array> {
  let p = files.get(key)
  if (!p) {
    p = load().then(async (b) => new Uint8Array(await b.arrayBuffer()))
    p.catch(() => files.delete(key))
    files.set(key, p)
  }
  return p
}

// Runs on the audio thread: downsample to 16 kHz and post 80 ms frames of int16-scaled floats.
const WORKLET = `
class WakeTap extends AudioWorkletProcessor {
  constructor() { super(); this.ratio = sampleRate / 16000; this.pos = 0; this.buf = new Float32Array(${FRAME}); this.n = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (; this.pos < ch.length; this.pos += this.ratio) {
      const v = ch[Math.floor(this.pos)];
      this.buf[this.n++] = Math.max(-1, Math.min(1, v)) * 32767;
      if (this.n === ${FRAME}) { this.port.postMessage(this.buf.slice(0)); this.n = 0; }
    }
    this.pos -= ch.length;
    return true;
  }
}
registerProcessor('wake-tap', WakeTap);
`

export interface WakeOptions {
  modelId: string
  threshold: number
  deviceId?: string | null
  onWake: () => void
  onScore?: (score: number) => void
}

export class WakeListener {
  private stream: MediaStream
  private ctx: AudioContext
  private node: AudioWorkletNode
  private stopped = false

  private constructor(stream: MediaStream, ctx: AudioContext, node: AudioWorkletNode) {
    this.stream = stream
    this.ctx = ctx
    this.node = node
  }

  static async start(opts: WakeOptions): Promise<WakeListener> {
    const ortWeb = await import('onnxruntime-web/wasm')
    ortWeb.env.wasm.numThreads = 1
    const [melspectrogram, embedding, model] = await Promise.all([
      cached('mel', () => endpoints.wakeRuntimeFile('melspectrogram')),
      cached('emb', () => endpoints.wakeRuntimeFile('embedding_model')),
      cached(`model:${opts.modelId}`, () => endpoints.wakeModelFile(opts.modelId)),
    ])
    const detector = await WakeDetector.create(
      ortWeb as unknown as OrtModule,
      { melspectrogram, embedding, model },
      { sessionOptions: { executionProviders: ['wasm'], graphOptimizationLevel: 'all' } },
    )
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        deviceId: opts.deviceId ? { exact: opts.deviceId } : undefined,
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    })
    let ctx: AudioContext
    try {
      ctx = new AudioContext({ sampleRate: 16000 })
    } catch {
      ctx = new AudioContext() // the worklet resamples
    }
    const url = URL.createObjectURL(new Blob([WORKLET], { type: 'application/javascript' }))
    await ctx.audioWorklet.addModule(url)
    URL.revokeObjectURL(url)
    const src = ctx.createMediaStreamSource(stream)
    const node = new AudioWorkletNode(ctx, 'wake-tap')
    src.connect(node)
    const listener = new WakeListener(stream, ctx, node)

    const trigger = new Trigger(opts.threshold, 1, 2000)
    let busy = false
    let backlog: Float32Array | null = null
    const run = async (frame: Float32Array) => {
      busy = true
      try {
        for (const score of await detector.process(frame)) {
          opts.onScore?.(score)
          if (trigger.push(score, performance.now()) && !listener.stopped) opts.onWake()
        }
      } finally {
        busy = false
      }
      if (backlog && !listener.stopped) {
        const next = backlog
        backlog = null
        void run(next)
      }
    }
    node.port.onmessage = (e: MessageEvent<Float32Array>) => {
      if (listener.stopped) return
      if (busy) backlog = e.data // keep only the newest frame if we fall behind
      else void run(e.data)
    }
    return listener
  }

  stop() {
    if (this.stopped) return
    this.stopped = true
    this.node.port.onmessage = null
    this.node.disconnect()
    this.stream.getTracks().forEach((t) => t.stop())
    void this.ctx.close()
  }
}
