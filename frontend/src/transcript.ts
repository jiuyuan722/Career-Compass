// Merge incremental ASR changes without overwriting the user's correction.
export function mergeTranscript(base: string, edited: string, incoming: string): string {
  if (edited === base) return incoming
  if (incoming === base) return edited
  let start = 0
  while (start < base.length && start < edited.length && base[start] === edited[start]) start++
  let end = base.length
  let localEnd = edited.length
  while (end > start && localEnd > start && base[end - 1] === edited[localEnd - 1]) { end--; localEnd-- }
  let remoteStart = 0
  while (remoteStart < base.length && remoteStart < incoming.length && base[remoteStart] === incoming[remoteStart]) remoteStart++
  let remoteEnd = base.length
  let newEnd = incoming.length
  while (remoteEnd > remoteStart && newEnd > remoteStart && base[remoteEnd - 1] === incoming[newEnd - 1]) { remoteEnd--; newEnd-- }
  const replacement = edited.slice(start, localEnd)
  if (remoteStart >= end) return incoming.slice(0, start) + replacement + incoming.slice(end)
  if (remoteEnd <= start) {
    const offset = newEnd - remoteEnd
    return incoming.slice(0, start + offset) + replacement + incoming.slice(end + offset)
  }
  // Concurrent edits to the same words prefer the user's text; keep newly appended speech.
  return edited + incoming.slice(Math.max(base.length, remoteStart))
}
