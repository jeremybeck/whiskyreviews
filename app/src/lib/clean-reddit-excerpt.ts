// Port of the approved design 7b8bff2 clean-reddit-excerpt.ts.
// Named references intentionally use the small set allowed by the delivery brief.
export type ExcerptPart = { text: string; label: boolean }
const namedEntities: Record<string, string> = {
  amp: "&", lt: "<", gt: ">", quot: '"', apos: "'", nbsp: "\u00a0",
  hellip: "…", mdash: "—", ndash: "–", lsquo: "‘", rsquo: "’", ldquo: "“", rdquo: "”",
}
const escape = /[\\`*{}\[\]()#+\-.!_>~|&]/

/** Decode one source reference at a time; decoded text is never parsed again. */
function entity(value: string): string {
  if (!value.startsWith("#")) return Object.prototype.hasOwnProperty.call(namedEntities, value) ? namedEntities[value] : `&${value};`
  const number = value[1]?.toLowerCase() === "x" ? parseInt(value.slice(2), 16) : Number(value.slice(1))
  return number > 0 && number <= 0x10ffff && !(number >= 0xd800 && number <= 0xdfff)
    ? String.fromCodePoint(number) : "\ufffd"
}
const decodeOnce = (text: string) => text.replace(/&(#x[\da-f]+|#\d+|[a-z][\da-z]*);/gi, (_, name: string) => entity(name))

function closing(text: string, token: string, start: number): number {
  for (let index = text.indexOf(token, start); index >= 0; index = text.indexOf(token, index + token.length)) {
    let slashes = 0
    for (let before = index - 1; before >= 0 && text[before] === "\\"; before--) slashes++
    if (slashes % 2 === 0) return index
  }
  return -1
}

/** Plain text plus label spans only. No HTML, DOM, URL activation or markdown engine. */
export function cleanRedditExcerpt(raw: string): ExcerptPart[] {
  // Bound every parser/regex operation before scanning. Do not allocate the
  // whole input when a malformed caller supplies a very long excerpt.
  const chars: string[] = []
  for (const char of raw) { if (chars.length === 160) break; chars.push(char) }
  let text = chars.join("")
  // The export has no cut metadata. A full-length trailing word is treated as
  // clipped; short complete one-liners are kept verbatim.
  if (chars.length === 160 && /[\p{L}\p{N}]$/u.test(text)) {
    const boundary = text.search(/\s+\S+$/u)
    text = (boundary >= 0 ? text.slice(0, boundary).trimEnd() : "") + "…"
  }
  text = text.replace(/(^|\r?\n)[ \t]*(?:#{1,6}[ \t]+|[-+*][ \t]+|\d+[.)][ \t]+)/g, "$1")

  function scan(input: string, keepLabels: boolean): ExcerptPart[] {
    const parts: ExcerptPart[] = []
    const append = (value: string, label = false) => {
      if (!value) return
      const last = parts.at(-1)
      if (last?.label === label) last.text += value
      else parts.push({ text: value, label })
    }
    for (let i = 0; i < input.length;) {
      const rest = input.slice(i)
      if (input[i] === "\\" && escape.test(input[i + 1] ?? "")) {
        append(input[i + 1]); i += 2; continue
      }
      const reference = rest.match(/^&(#x[\da-f]+|#\d+|[a-z][\da-z]*);/i)
      if (reference) { append(entity(reference[1])); i += reference[0].length; continue }
      const autoLink = rest.match(/^<(?:https?:\/\/|ftp:\/\/|www\.)[^>]*(?:>|$)/i)
      if (autoLink) { i += autoLink[0].length; continue }
      const htmlText = rest.match(/^<\/?[a-z][^>]*>/i)
      if (htmlText) { append(decodeOnce(htmlText[0])); i += htmlText[0].length; continue }

      const labelStart = input[i] === "[" ? i + 1 : rest.startsWith("![") ? i + 2 : -1
      if (labelStart >= 0) {
        const end = closing(input, "]", labelStart)
        if (end >= 0 && input[end + 1] === "(") {
          let depth = 1, cursor = end + 2
          for (; cursor < input.length && depth; cursor++) {
            if (input[cursor] === "\\") { cursor++; continue }
            if (input[cursor] === "(") depth++
            if (input[cursor] === ")") depth--
          }
          for (const part of scan(input.slice(labelStart, end), false)) append(part.text)
          i = cursor; continue
        }
      }
      const url = rest.match(/^(?:(?:https?|ftp):\/\/|www\.|mailto:)[^\s<>]+/i)
      if (url && (i === 0 || /[\s([{"'“]/.test(input[i - 1]))) {
        const punctuation = url[0].match(/[.,;!?]+$/)?.[0] ?? ""
        if (punctuation && parts.length) parts.at(-1)!.text = parts.at(-1)!.text.trimEnd()
        append(punctuation)
        i += url[0].length; continue
      }
      const marker = rest.startsWith("**") ? "**" : rest.startsWith("__") ? "__" : undefined
      if (marker) {
        const end = closing(input, marker, i + 2)
        if (end >= 0) {
          const body = scan(input.slice(i + 2, end), false).map(part => part.text).join("")
          const colon = input[end + 2] === ":" && !body.trimEnd().endsWith(":")
          const value = body.trim() + (colon ? ":" : "")
          const label = keepLabels && /^[\p{L}][\p{L}\p{N} &/()\-]{0,31}:$/u.test(value)
          if (label) {
            append(body.match(/^\s*/)?.[0] ?? "")
            append(value, true)
            append(body.match(/\s*$/)?.[0] ?? "")
          } else append(body + (colon ? ":" : ""))
          i = end + 2 + (colon ? 1 : 0); continue
        }
        i += 2; continue
      }
      if ("*_`".includes(input[i]) || rest.startsWith("~~")) { i += rest.startsWith("~~") ? 2 : 1; continue }
      append(input[i]); i++
    }
    return parts
  }

  const result: ExcerptPart[] = []
  for (const part of scan(text, true)) {
    let value = part.text.replace(/\s+/gu, " ")
    if (!result.length || result.at(-1)!.text.endsWith(" ")) value = value.trimStart()
    if (value) result.push({ text: value, label: part.label })
  }
  if (result.length) result.at(-1)!.text = result.at(-1)!.text.trimEnd()
  return result.filter(part => part.text.length > 0)
}
