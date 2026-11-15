export type BankQuestion = {
  id?: string; version?: number; question: string; module: string; indicator_ids: string[];
  job_keywords: string[]; knowledge_points: string[]; reference_answer: string;
  reference_points: string[]; anchors: string[]; enabled: boolean;
}
export type AdminAccount = { id: string; username: string; name: string; enabled: boolean; created_at: string | null; last_login_at: string | null }
export type ImportItem = {
  id: string; position: number; question: string; answer: string; status: string; reason: string;
  candidate: BankQuestion | null; suggested_answer?: string;
  original: { question: string; answer: string; location?: string; error?: string };
  conflicts?: BankQuestion[]; similar?: { id: string; question: string }[];
}
export type ImportTask = {
  id: string; filename: string; status: string; created_at: string; updated_at: string; revision: number;
  error: string; total: number; counts: Record<string, number>; items?: ImportItem[];
}
export type AuditEntry = { id: string; actor: string; created_at: string; action: string; target_id: string; before: unknown; after: unknown }
export function emptyQuestion(): BankQuestion {
  return { question: '', module: '岗位专业能力', indicator_ids: ['knowledge'], job_keywords: [], knowledge_points: [],
    reference_answer: '', reference_points: [''], anchors: ['', '', '', '', ''], enabled: true }
}
export const indicatorOptions: Record<string, { value: string; label: string }[]> = {
  岗位专业能力: [{ value: 'knowledge', label: '专业知识' }, { value: 'business', label: '业务理解' }, { value: 'tools', label: '工具实操描述' }, { value: 'quality', label: '质量意识' }],
  行为与通用能力: [{ value: 'cooperation', label: '团队协作' }, { value: 'communication', label: '沟通表达' }, { value: 'learning', label: '学习能力' }, { value: 'responsibility', label: '责任意识' }],
}
