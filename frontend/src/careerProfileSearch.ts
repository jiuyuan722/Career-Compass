export function careerDirectionKeywords(title: string): string[] {
  const terms = ['网络安全', '数据库', '后端', '前端', '数据分析', '数据开发', '测试', '算法', '深度学习', '机器学习', '嵌入式', '产品', '运营', '财务', '会计', '营销', '设计', '人力资源', '机械', '电气', '土木', '教师', '护理', '临床', '法务']
  return [...new Set([title.trim(), ...terms.filter(term => title.includes(term)), ...title.split(/[／/、与及]+/).map(term => term.trim()).filter(term => term.length >= 2)])].filter(Boolean).slice(0, 5)
}

// These values constrain job titles / standard roles, never incidental words in a JD.
export function careerDirectionPositions(title: string): string[] {
  const groups: [RegExp, string[]][] = [
    [/后端|服务端|后台/, ['role:v1:backend', 'role:v1:java', 'role:v1:go', 'role:v1:python', 'role:v1:dotnet']],
    [/前端/, ['role:v1:frontend']], [/数据分析/, ['role:v1:data-analysis']],
    [/数据库|数据开发|大数据/, ['role:v1:data-engineering']],
    [/网络安全|信息安全|渗透/, ['role:v1:security', '安全测试', '渗透测试']],
    [/测试/, ['role:v1:testing']], [/算法|人工智能|深度学习|机器学习/, ['role:v1:algorithm']],
    [/嵌入式/, ['role:v1:embedded']], [/产品经理/, ['role:v1:product']],
    [/财务|会计/, ['role:v1:finance']], [/人力资源/, ['role:v1:hr']],
    [/机械/, ['role:v1:mechanical']], [/电气/, ['role:v1:electrical']],
  ]
  const roles = groups.filter(([pattern]) => pattern.test(title)).flatMap(([,values]) => values)
  return [...new Set(roles.length ? roles : [title.trim()])].filter(Boolean)
}

export function careerDirectionIntroduction(title: string): string {
  const descriptions: [RegExp, string][] = [
    [/网络安全|信息安全|渗透/, '这一方向主要围绕系统与数据安全开展工作，包括安全检测、风险分析和防护工具研发。偏文本处理的研发岗位，还会涉及海量数据过滤、字符串匹配与存储性能优化，重视编程、算法和问题定位能力。'],
    [/后端|服务端|后台/, '后端开发主要负责业务系统的服务逻辑、接口和数据库设计，保障数据处理正确、服务稳定。日常工作包括需求拆解、接口开发、数据库访问与性能优化，需要把编程能力落实到可运行、可维护的业务功能中。'],
    [/数据库|数据开发|大数据/, '这一方向主要负责数据的采集、清洗、存储与加工，为业务应用和分析提供可靠的数据。工作通常涉及 SQL、数据库设计、数据处理流程及性能优化，关注数据质量、处理效率和系统稳定性。'],
    [/数据分析/, '数据分析主要通过数据清洗、指标设计与分析，帮助团队理解业务表现、定位问题并支持决策。日常工作包括 SQL 查询、数据整理、可视化和分析结果表达，需要将数据现象与具体业务问题联系起来。'],
    [/前端/, '前端开发主要负责网页与应用界面的实现，将产品设计转化为可交互的页面。工作包括组件开发、接口对接、交互处理与性能优化，需要兼顾代码质量、设备适配和用户体验。'],
    [/测试/, '这一方向主要围绕软件质量开展测试设计、问题排查与验证。测试开发还会编写自动化脚本和工具，提高回归验证效率，需要理解业务流程、接口行为和缺陷定位方法。'],
    [/算法|人工智能|深度学习|机器学习/, '这一方向主要通过数据、算法和模型解决具体业务问题，工作涉及数据处理、模型训练、实验对比与效果优化。除模型原理外，也重视工程实现、实验设计和结果分析能力。'],
    [/嵌入式/, '嵌入式开发主要面向设备与硬件系统，负责底层程序、驱动或设备功能的实现与调试。工作关注软硬件协同、资源使用和运行稳定性，需要扎实的编程与故障定位能力。'],
  ]
  return descriptions.find(([pattern]) => pattern.test(title))?.[1] || ''
}
