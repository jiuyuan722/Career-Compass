import type { JobMatchDetail } from './api'
type Item = JobMatchDetail['items'][number]
export function matchPreparation(items: Item[]) {
  return items.filter(item => item.score < 85 && item.category !== 'education' && !item.objective && item.kind !== 'identity' && item.status !== 'conflict')
    .sort((a,b) => Number(b.importance === 'core') - Number(a.importance === 'core') || a.score-b.score).slice(0,3)
    .map(item => {
      const text = item.requirement + ' ' + item.job_evidence
      let learn = `围绕“${item.requirement}”梳理基础概念、常见任务和实现方法，结合岗位要求选择学习范围。`
      let action = `完成一个包含“${item.requirement}”的小型实践，保留实现过程、测试方法与实际结果。`
      if (/框架|Spring|Django|Flask|后端服务/i.test(text)) {
        learn = '学习请求处理、参数校验、数据库访问、异常处理和接口测试；优先采用岗位明确要求的框架。'
        action = '完成包含登录、数据增删改查与分页查询的服务，并编写接口测试和运行说明。'
      } else if (/SQL|数据库|索引|查询/i.test(text)) {
        learn = '围绕项目学习 SQL、索引、事务和执行计划，理解查询性能问题的定位方法。'
        action = '选择一条真实查询，记录数据量与执行计划，对比优化前后实测耗时并说明原因。'
      } else if (/算法|数据结构/i.test(text)) {
        learn = '学习相关数据结构、算法实现与复杂度分析，理解岗位场景下的适用条件。'
        action = '实现一个与岗位任务相关的算法，对不同数据规模进行正确性和性能测试。'
      } else if (/测试|自动化/i.test(text)) {
        learn = '学习测试用例设计、边界条件、异常处理和自动化测试方法。'
        action = '为现有项目补充正常、边界与异常场景测试，记录发现的问题及修复验证。'
      }
      return { requirement:item.requirement, priority:item.importance === 'core' ? '优先准备' : '补充准备',
        gap:item.explanation || '当前简历尚未提供充分的相关实践证据。', learn, action,
        resume:item.resume_evidence ? '结合已有经历补充个人职责、采用的方法和真实结果；缺少的环节先通过实践补足。' : '如果已经做过，请补充实际使用场景、个人贡献和结果；尚未做过则先完成相关实践。' }
    })
}
