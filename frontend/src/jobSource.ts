type SourceJob = { source_url?: string; source_snapshot?: { source_url?: string } }

export function jobSourceUrl(job: SourceJob): string | null {
  try {
    const url = new URL(job.source_url || job.source_snapshot?.source_url || '')
    return ['https:', 'http:'].includes(url.protocol) ? url.href : null
  } catch { return null }
}

export function openJobSource(job: SourceJob) {
  const url = jobSourceUrl(job)
  if (url) window.open(url, '_blank', 'noopener,noreferrer')
}
