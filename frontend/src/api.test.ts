import { describe, expect, it, vi } from 'vitest'
import { canAnalyze, canStartInterview, currentVersion, errorMessage, api, savedResumes, streamRecommendations, uploadResume, safeExternalUrl, setUnauthorizedHandler } from './api'
import type { Resume, Job } from './api'

describe('workflow prerequisites', () => {
  const resumes: Resume[] = [{ id: 'r', name: '简历', versions: [{ id: 'draft', resume_id: 'r', name: '简历', number: 1, status: 'needs_confirmation', text: 'SQL', parse_error: null }, { id: 'confirmed', resume_id: 'r', name: '简历', number: 2, status: 'confirmed', text: 'SQL', parse_error: null }] }]
  const job: Job = { id: 'j', title: '分析', company: '', location: '', description: 'SQL', requirements: [], revision: 1, status: 'confirmed' }
  it('finds the selected historical version instead of always using the latest', () => {
    expect(currentVersion(resumes, 'draft')?.number).toBe(1)
    expect(currentVersion(resumes, 'confirmed')?.number).toBe(2)
  })
  it('selectors expose one current saved resume and exclude drafts, history and failed imports', () => {
    const saved = resumes[0]!
    const latest = saved.versions[1]!
    const inputs: Resume[] = [
      { ...saved, versions: [...saved.versions, { ...latest, id: 'older', number: 0 }] },
      { ...saved, id: 'pending', versions: [...saved.versions, { ...latest, id: 'new-draft', number: 3, status: 'needs_confirmation' }] },
      { ...saved, id: 'failed', versions: [{ ...latest, status: 'parse_failed' }] },
      { ...saved, id: 'empty', versions: [{ ...latest, text: '' }] },
    ]
    const result = savedResumes(inputs)
    expect(result).toHaveLength(1)
    expect(result[0]?.versions.map(version => version.id)).toEqual(['confirmed'])
    expect(result[0]?.name).toBe(latest.name)
    expect(inputs[0]?.versions).toHaveLength(3)
  })
  it('requires both inputs to be confirmed', () => {
    expect(canAnalyze(currentVersion(resumes, 'draft'), job)).toBe(false)
    expect(canAnalyze(currentVersion(resumes, 'confirmed'), { ...job, status: 'needs_confirmation' })).toBe(false)
    expect(canAnalyze(currentVersion(resumes, 'confirmed'), job)).toBe(true)
    expect(canAnalyze(undefined, job)).toBe(false)
  })
  it('allows interview practice with selected inputs that contain text before confirmation', () => {
    const resumes: Resume[] = [{ id: 'r', name: '简历', versions: [{ id: 'draft', resume_id: 'r', name: '简历', number: 1, status: 'needs_confirmation', text: 'SQL 项目经历', parse_error: null }] }]
    const job: Job = { id: 'j', title: '分析', company: '', location: '', description: 'SQL 数据分析', requirements: [], revision: 1, status: 'needs_confirmation' }
    expect(canStartInterview(currentVersion(resumes, 'draft'), job)).toBe(true)
    expect(canStartInterview({ ...resumes[0].versions[0], text: '' }, job)).toBe(false)
    expect(canStartInterview(resumes[0].versions[0], { ...job, description: '' })).toBe(false)
  })
})
describe('API errors', () => {
  it('renders validation messages in readable text', () => {
    expect(errorMessage([{ msg: '内容不能为空' }])).toBe('内容不能为空')
  })
  it('does not report an unsuccessful upload as completed', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: '仅支持 PDF、DOCX 和 UTF-8 TXT 文件' }), { status: 415 })))
    try { await expect(api('/resumes', { method: 'POST', body: new FormData() })).rejects.toThrow('仅支持 PDF') } finally { vi.unstubAllGlobals() }
  })
})


describe('progressive matching', () => {
  it('handles split stream chunks and returns only the final committed result', async () => {
    const progress = {id:'', jobs:[{priority_score:85}]}
    const complete = {id:'saved', jobs:[{priority_score:90},{priority_score:85}]}
    const text = JSON.stringify({type:'progress',result:progress})+'\n'+JSON.stringify({type:'complete',result:complete})+'\n'
    const stream = new ReadableStream({start(controller) {
      controller.enqueue(new TextEncoder().encode(text.slice(0,35)))
      controller.enqueue(new TextEncoder().encode(text.slice(35)))
      controller.close()
    }})
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(stream,{headers:{'Content-Type':'application/x-ndjson'}})))
    const receive = vi.fn()
    try {
      expect(await streamRecommendations({method:'POST'}, receive)).toEqual(complete)
      expect(receive).toHaveBeenCalledWith(progress)
    } finally { vi.unstubAllGlobals() }
  })
  it('rejects a failed or truncated stream instead of completing partial rankings', async () => {
    for (const text of ['{"detail":{"message":"failed"}}\n', '{"type":"progress","result":{"id":"","jobs":[]}}\n']) {
      vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(text,{headers:{'Content-Type':'application/x-ndjson'}})))
      try { await expect(streamRecommendations({}, vi.fn())).rejects.toThrow() }
      finally { vi.unstubAllGlobals() }
    }
  })
})

describe('audit regression fixes', () => {
  it('allows only http and https external URLs', () => {
    expect(safeExternalUrl('https://job.zzu.edu.cn/detail/1')).toBe('https://job.zzu.edu.cn/detail/1')
    expect(safeExternalUrl('http://example.com/job')).toBe('http://example.com/job')
    expect(safeExternalUrl('javascript:alert(1)')).toBeUndefined()
    expect(safeExternalUrl('data:text/html,<script>alert(1)</script>')).toBeUndefined()
    expect(safeExternalUrl('not-a-url')).toBeUndefined()
    expect(safeExternalUrl('')).toBeUndefined()
  })

  it('invokes unauthorized handler on 401 for protected endpoints only', async () => {
    const handler = vi.fn()
    setUnauthorizedHandler(handler)
    vi.stubGlobal('fetch', vi.fn().mockImplementation(() => Promise.resolve(new Response(JSON.stringify({ detail: '请先登录' }), { status: 401 }))))
    try {
      await expect(api('/resumes')).rejects.toThrow('请先登录')
      expect(handler).toHaveBeenCalledTimes(1)
      await expect(api('/auth/login', { method: 'POST', body: '{}' })).rejects.toThrow('请先登录')
      expect(handler).toHaveBeenCalledTimes(1)
    } finally {
      setUnauthorizedHandler(null)
      vi.unstubAllGlobals()
    }
  })

  it('parses uploadResume NDJSON with blank lines and without trailing newline', async () => {
    const resume = { id: 'r1', name: '简历', versions: [] }
    const text = '\n{"progress":25}\n\n' + JSON.stringify({ progress: 100, resume })
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(text, { headers: { 'Content-Type': 'application/x-ndjson' } })))
    const onStart = vi.fn()
    try {
      expect(await uploadResume(new FormData(), onStart)).toEqual(resume)
      expect(onStart).toHaveBeenCalledTimes(1)
    } finally {
      vi.unstubAllGlobals()
    }
  })
})
