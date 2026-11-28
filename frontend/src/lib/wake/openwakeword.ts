/**
 * openWakeWord in TypeScript: the same streaming pipeline as the official Python package
 * (openwakeword.utils.AudioFeatures + Model.predict), run with ONNX Runtime.
 *
 * Audio: 16 kHz mono, int16-scaled samples (−32768..32767) in a Float32Array.
 * Every 80 ms (1280 samples):
 *   1. melspectrogram.onnx on the newest 1280 + 480 samples → ~8 frames × 32 bins, then x/10 + 2
 *   2. embedding_model.onnx on the newest 76 mel frames → one 96-d embedding
 *   3. the wake model on the newest N embeddings (N = 16 for the stock models) → score 0..1
 *
 * This file has no browser APIs so it can be checked against the Python reference in Node.
 */

export interface OrtTensor {
  readonly data: Float32Array | ArrayLike<number>
  readonly dims: readonly number[]
}
export interface OrtSession {
  readonly inputNames: readonly string[]
  readonly outputNames: readonly string[]
  run(feeds: Record<string, OrtTensor>): Promise<Record<string, OrtTensor>>
}
export interface OrtModule {
  InferenceSession: { create(model: Uint8Array, options?: object): Promise<OrtSession> }
  Tensor: new (type: 'float32', data: Float32Array, dims: number[]) => OrtTensor
}

export const FRAME = 1280 // 80 ms at 16 kHz
const HISTORY = 160 * 3 // extra samples the mel model needs on the left
const MEL_WINDOW = 76
const MEL_MAX = 10 * 97
const FEATURE_MAX = 120
const WARMUP_PREDICTIONS = 5 // openWakeWord ignores the first 5 predictions

export interface WakeFiles {
  melspectrogram: Uint8Array
  embedding: Uint8Array
  model: Uint8Array
}

export interface DetectorOptions {
  /** Embeddings the wake model reads. 16 for openWakeWord's stock models. */
  inputFrames?: number
  sessionOptions?: object
}

export class WakeDetector {
  private ort: OrtModule
  private mel: OrtSession
  private emb: OrtSession
  private wake: OrtSession
  private readonly nInput: number
  private raw = new Float32Array(0)
  private pending: number[] = []
  private melRows: Float32Array[] = []
  private features: Float32Array[] = []
  private predictions = 0
  lastScore = 0

  private constructor(ort: OrtModule, mel: OrtSession, emb: OrtSession, wake: OrtSession, n: number) {
    this.ort = ort
    this.mel = mel
    this.emb = emb
    this.wake = wake
    this.nInput = n
    this.reset()
  }

  static async create(ort: OrtModule, files: WakeFiles, opts: DetectorOptions = {}) {
    const o = opts.sessionOptions ?? {}
    const [mel, emb, wake] = await Promise.all([
      ort.InferenceSession.create(files.melspectrogram, o),
      ort.InferenceSession.create(files.embedding, o),
      ort.InferenceSession.create(files.model, o),
    ])
    return new WakeDetector(ort, mel, emb, wake, opts.inputFrames ?? 16)
  }

  reset() {
    this.raw = new Float32Array(0)
    this.pending = []
    // Same starting state as the Python package: a block of ones.
    this.melRows = Array.from({ length: MEL_WINDOW }, () => new Float32Array(32).fill(1))
    this.features = []
    this.predictions = 0
    this.lastScore = 0
  }

  /**
   * Feed audio. Returns one score per completed 80 ms frame (often zero or one score).
   * Until enough audio has been heard to fill the model's window (~1.3 s), scores are 0.
   */
  async process(samples: Float32Array | ArrayLike<number>): Promise<number[]> {
    for (let i = 0; i < samples.length; i++) this.pending.push(samples[i])
    const scores: number[] = []
    while (this.pending.length >= FRAME) {
      const chunk = Float32Array.from(this.pending.splice(0, FRAME))
      scores.push(await this.step(chunk))
    }
    return scores
  }

  private async step(chunk: Float32Array): Promise<number> {
    // Keep only the samples the mel model needs: this chunk plus 480 samples of history.
    const joined = new Float32Array(this.raw.length + chunk.length)
    joined.set(this.raw)
    joined.set(chunk, this.raw.length)
    const input = joined.subarray(Math.max(0, joined.length - FRAME - HISTORY))
    this.raw = joined.slice(Math.max(0, joined.length - HISTORY))

    const melOut = await this.run(this.mel, input, [1, input.length])
    const frames = melOut.data.length / 32
    for (let f = 0; f < frames; f++) {
      const row = new Float32Array(32)
      for (let b = 0; b < 32; b++) row[b] = Number(melOut.data[f * 32 + b]) / 10 + 2
      this.melRows.push(row)
    }
    if (this.melRows.length > MEL_MAX) this.melRows.splice(0, this.melRows.length - MEL_MAX)

    const window = new Float32Array(MEL_WINDOW * 32)
    const start = this.melRows.length - MEL_WINDOW
    for (let r = 0; r < MEL_WINDOW; r++) window.set(this.melRows[start + r], r * 32)
    const embOut = await this.run(this.emb, window, [1, MEL_WINDOW, 32, 1])
    this.features.push(Float32Array.from(embOut.data as ArrayLike<number>))
    if (this.features.length > FEATURE_MAX) this.features.shift()

    if (this.features.length < this.nInput) {
      this.predictions++
      return (this.lastScore = 0)
    }
    const feats = new Float32Array(this.nInput * 96)
    const off = this.features.length - this.nInput
    for (let i = 0; i < this.nInput; i++) feats.set(this.features[off + i], i * 96)
    const out = await this.run(this.wake, feats, [1, this.nInput, 96])
    const score = this.predictions++ < WARMUP_PREDICTIONS ? 0 : Number(out.data[0])
    return (this.lastScore = score)
  }

  /** The newest 96-d embedding (for testing against the reference implementation). */
  get lastEmbedding(): Float32Array | undefined {
    return this.features[this.features.length - 1]
  }

  get lastMel(): Float32Array {
    return this.melRows[this.melRows.length - 1]
  }

  get melFrameCount(): number {
    return this.melRows.length
  }

  private async run(session: OrtSession, data: Float32Array, dims: number[]) {
    const out = await session.run({ [session.inputNames[0]]: new this.ort.Tensor('float32', data, dims) })
    return out[session.outputNames[0]]
  }
}

/**
 * Turns a stream of scores into wake events: the score must reach `threshold` on `patience`
 * consecutive frames, and after a detection nothing fires again for `debounceMs`.
 */
export class Trigger {
  private run = 0
  private quietUntil = 0
  threshold: number
  patience: number
  debounceMs: number

  constructor(threshold = 0.5, patience = 1, debounceMs = 2000) {
    this.threshold = threshold
    this.patience = patience
    this.debounceMs = debounceMs
  }

  push(score: number, now: number): boolean {
    if (now < this.quietUntil) return false
    this.run = score >= this.threshold ? this.run + 1 : 0
    if (this.run >= this.patience) {
      this.run = 0
      this.quietUntil = now + this.debounceMs
      return true
    }
    return false
  }
}
