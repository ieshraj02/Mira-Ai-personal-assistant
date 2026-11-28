/**
 * Splits a growing stream of text into speakable sentences, so speech can start before the
 * whole answer has arrived. Markdown syntax and URLs are stripped for speaking.
 */
export class SentenceChunker {
  private buffer = ''
  private consumed = 0

  /** Feed the full text so far; returns newly completed sentences. */
  push(fullText: string): string[] {
    const fresh = fullText.slice(this.consumed)
    this.consumed = fullText.length
    this.buffer += fresh
    const out: string[] = []
    const re = /[^.!?\n]+(?:[.!?]+["')\]]*|\n+)(?=\s|$)/g
    let match: RegExpExecArray | null
    let last = 0
    while ((match = re.exec(this.buffer))) {
      const s = cleanForSpeech(match[0])
      if (s) out.push(s)
      last = re.lastIndex
    }
    this.buffer = this.buffer.slice(last)
    return out
  }

  /** Remaining text when the stream ends. */
  flush(): string[] {
    const s = cleanForSpeech(this.buffer)
    this.buffer = ''
    return s ? [s] : []
  }

  reset() {
    this.buffer = ''
    this.consumed = 0
  }
}

export function cleanForSpeech(text: string): string {
  return text
    .replace(/```[\s\S]*?```/g, ' (code shown on screen) ')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/https?:\/\/\S+/g, 'link on screen')
    .replace(/^\s{0,3}(#{1,6}|[-*+]|\d+\.)\s+/gm, '')
    .replace(/[*_~>#|]/g, '')
    .replace(/\[(\d+)\]/g, '')
    .replace(/\s+/g, ' ')
    .trim()
}
