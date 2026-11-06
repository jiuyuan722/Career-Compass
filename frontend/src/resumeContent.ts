import type { ResumeContent, ResumeEntry, ResumeSection, ExpectationFilters } from './api'

export const clone = <T>(value: T): T => JSON.parse(JSON.stringify(value))
export const emptyFilters = (): ExpectationFilters => ({ positions: [], locations: [], categories: [], education: '', min_salary: 0, industries: [], majors: [], job_functions: [], published_days: 0 })
export const newEntry = (): ResumeEntry => ({ id: crypto.randomUUID(), title: '', organization: '', role: '', start: '', end: '', degree: '', major: '', description: '' })
export const sectionNames: Record<ResumeSection, string> = { work: '工作/实习经历', projects: '项目经历', education: '教育经历', certificates: '资格证书', organizations: '社团/组织经历', volunteering: '志愿者经历', skills: '专业技能' }
export const emptyContent = (other = ''): ResumeContent => ({ version: 1, personal: { name: '', gender: '', birth_date: '', identity: '', phone: '', wechat: '', email: '', birthplace: '' }, advantages: '', work: [], projects: [], education: [], certificates: [], organizations: [], volunteering: [], skills: [], other })

export function hasResumeContent(content?: ResumeContent): boolean {
  if (!content) return false
  return Object.values(content.personal).some(value => value.trim()) || !!content.advantages.trim()
    || (Object.keys(sectionNames) as ResumeSection[]).some(key => content[key].some(entry =>
      Object.entries(entry).some(([field, value]) => field !== 'id' && value.trim())))
}

export function hasExpectationFilters(filters: ExpectationFilters): boolean {
  return Object.values(filters).some(value => Array.isArray(value) ? value.length > 0 : Boolean(value))
}
