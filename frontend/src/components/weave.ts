/** The printed block-out pattern of a carbon form, one per token. The same token always gets the same
 *  pattern, so a person can be followed through a report without being known. */
const made = new Map<string, string>()
export const TILE = [8, 7] as const

export function weave(text: string): string {
  const kept = made.get(text)
  if (kept) return kept
  let r = 2166136261
  for (let i = 0; i < text.length; i++) r = Math.imul(r ^ text.charCodeAt(i), 16777619)
  r = (Math.imul(r ^ (r >>> 15), 2246822507) ^ (r >>> 13)) >>> 0 || 1
  const next = () => { r ^= r << 13; r >>>= 0; r ^= r >>> 17; r ^= r << 5; r >>>= 0; return r % 100 }
  // A quarter is drawn at random and mirrored both ways, which is what makes it look woven
  const quarter = Array.from({ length: 4 }, () => Array.from({ length: 5 }, () => next() < 56))
  if (quarter.flat().filter(Boolean).length < 7) quarter[1] = quarter[2] = [true, false, true, true, false]
  let d = ''
  for (let y = 0; y < TILE[1]; y++) for (let x = 0; x < TILE[0]; x++) if (quarter[y < 4 ? y : 6 - y][x < 5 ? x : 8 - x]) d += `M${x} ${y}h1v1h-1z`
  const url = `url("data:image/svg+xml,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 8 7' shape-rendering='crispEdges'><path d='${d}'/></svg>`)}")`
  if (made.size > 5000) made.clear()
  made.set(text, url)
  return url
}
/** Used as a mask, so the pattern takes the ink colour of whatever paper it is on. */
export const woven = (text: string) => ({ maskImage: weave(text), WebkitMaskImage: weave(text) })
