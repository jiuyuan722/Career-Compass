"""Versioned, conservative role aliases; source titles and legacy filters stay intact."""
import re

# Stable keys are persisted in expectations; labels may evolve independently.
ROLE_PREFIX = 'role:v1:'
ROLES = [
    ('java', '技术研发', 'Java 开发', r'(?<![a-z])java\s*[-/（(]?\s*(?:开发|研发|后端|软件|工程师|程序员)|^java$'),
    ('python', '技术研发', 'Python 开发', r'python\s*[-/（(]?\s*(?:开发|研发|后端|软件|工程师|程序员)|^python$'),
    ('cpp', '技术研发', 'C/C++ 开发', r'c\+\+|c/c|c语言'),
    ('dotnet', '技术研发', '.NET 开发', r'\.net|c#'),
    ('go', '技术研发', 'Go 开发', r'golang|(?<![a-z])go\s*(?:开发|工程师)'),
    ('frontend', '技术研发', '前端开发', r'前端|web开发|javascript|vue|react'),
    ('backend', '技术研发', '后端开发', r'后端|服务端'),
    ('mobile', '技术研发', '移动端开发', r'android|ios开发|移动端|移动应用开发|鸿蒙开发'),
    ('software', '技术研发', '软件开发', r'软件开发|软件工程师|程序员'),
    ('testing', '技术研发', '软件测试', r'软件测试|测试开发|测试工程师|软件质量'),
    ('operations', '技术研发', '运维与网络', r'运维|网络工程师|系统管理员|网络管理'),
    ('security', '技术研发', '信息安全', r'信息安全|网络安全|安全渗透|安全研究'),
    ('embedded', '技术研发', '嵌入式开发', r'嵌入式|单片机|固件'),
    ('algorithm', '数据与算法', '算法与人工智能', r'算法|机器学习|深度学习|人工智能|大模型'),
    ('data-analysis', '数据与算法', '数据分析', r'数据分析|商业分析|数据挖掘'),
    ('data-engineering', '数据与算法', '数据开发', r'数据开发|大数据|数据仓库|数据库工程师|数据工程师'),
    ('product', '产品与设计', '产品经理', r'产品经理|产品助理|产品策划|产品专员'),
    ('ui', '产品与设计', 'UI/交互设计', r'ui设计|ux设计|交互设计|用户体验设计|界面设计'),
    ('visual', '产品与设计', '视觉与平面设计', r'视觉设计|平面设计|美工|品牌设计'),
    ('industrial-design', '产品与设计', '工业设计', r'工业设计|结构设计|产品设计'),
    ('user-research', '产品与设计', '用户研究', r'用户研究|用户调研'),
    ('content', '运营与传媒', '内容与新媒体运营', r'新媒体|内容运营|文案|编辑|短视频|直播运营'),
    ('ecommerce', '运营与传媒', '电商运营', r'电商运营|电子商务运营|淘宝运营|跨境电商'),
    ('user-operations', '运营与传媒', '用户与活动运营', r'用户运营|社群运营|活动运营|平台运营|运营专员'),
    ('media', '运营与传媒', '影视与传媒', r'摄影|摄像|视频剪辑|编导|播音|主持'),
    ('sales', '市场与销售', '销售与客户管理', r'销售|客户经理|大客户|商务拓展|业务员|业务代表'),
    ('marketing', '市场与销售', '市场与品牌', r'市场营销|市场专员|市场推广|品牌推广|品牌策划|公关'),
    ('trade', '市场与销售', '外贸与国际业务', r'外贸|国际贸易|海外业务'),
    ('customer-service', '市场与销售', '客户服务', r'客服|客户服务|售后服务'),
    ('hr', '职能与管理', '人力资源', r'人力资源|人事|招聘专员|招聘经理|薪酬|员工关系'),
    ('administration', '职能与管理', '行政与文秘', r'行政|文秘|秘书|办公室文员'),
    ('finance', '职能与管理', '财务与会计', r'财务|会计|出纳|税务'),
    ('audit', '职能与管理', '审计与风控', r'审计|风控|风险管理|合规'),
    ('legal', '职能与管理', '法务', r'法务|律师|法律顾问'),
    ('management-trainee', '职能与管理', '管理培训生', r'管培生|管理培训生|储备干部'),
    ('mechanical', '工程与制造', '机械工程', r'机械|机电|数控|模具'),
    ('electrical', '工程与制造', '电气与自动化', r'电气|电力|自动化|plc'),
    ('electronics', '工程与制造', '电子与硬件', r'电子工程|硬件|电路|半导体|芯片'),
    ('production', '工程与制造', '生产与工艺', r'生产管理|生产技术|工艺工程师|制造工程师'),
    ('quality', '工程与制造', '质量管理', r'质量工程师|质量管理|品质工程师|质量检验'),
    ('civil', '建筑与环境', '土木与建筑', r'土木|建筑|施工|工程造价|工程监理|工程预算'),
    ('environment', '建筑与环境', '环境与安全工程', r'环保|环境工程|环境监测|安全工程|安全管理'),
    ('supply-chain', '物流与供应链', '采购与供应链', r'采购|供应链'),
    ('logistics', '物流与供应链', '物流与仓储', r'物流|仓储|仓库|运输调度'),
    ('teaching', '教育与科研', '教学与教育', r'教师|老师|教学|教研|辅导员|教育咨询'),
    ('research', '教育与科研', '科研与实验', r'科研|实验员|实验技术|研究助理|研发研究员'),
    ('healthcare', '医疗与医药', '医疗与护理', r'医生|医师|护士|护理|医学检验|康复治疗'),
    ('pharma', '医疗与医药', '医药与生物研发', r'制药|药物|药品|生物研发|生物技术'),
    ('banking', '金融与服务', '银行与金融', r'银行|信贷|投资|证券|保险|金融分析'),
    ('hospitality', '金融与服务', '酒店与旅游', r'酒店|旅游|导游|餐饮'),
]
PATTERNS = [(ROLE_PREFIX + key, re.compile(pattern, re.I)) for key, _, _, pattern in ROLES]
ALIASES = {
    'java': ['Java工程师', 'Java开发工程师', 'Java研发工程师'],
    'python': ['Python工程师', 'Python开发工程师'],
    'cpp': ['C++工程师', 'C语言工程师'],
    'dotnet': ['C#工程师', '.NET工程师'],
    'go': ['Golang工程师', 'Go工程师'],
    'frontend': ['前端工程师', 'Web开发', 'JavaScript', 'Vue', 'React'],
    'backend': ['后端工程师', '服务端工程师'],
    'mobile': ['Android工程师', 'iOS开发', '鸿蒙开发'],
    'testing': ['测试工程师', '测试开发工程师'],
    'embedded': ['嵌入式工程师', '单片机工程师', '固件工程师'],
    'algorithm': ['算法工程师', '机器学习', '深度学习', '大模型'],
    'data-analysis': ['数据分析师', '商业分析', '数据挖掘'],
    'product': ['产品助理', '产品专员', '产品策划'],
    'hr': ['人事专员', '招聘专员', '薪酬专员'],
    'management-trainee': ['管培生', '储备干部'],
}


def role_ids(job):
    """Prefer explicit titles; use function metadata only for unclassified titles."""
    def identify(value):
        return {key for key, pattern in PATTERNS if pattern.search(value or '')}
    return identify(job.get('title')) or identify(job.get('job_function'))


def position_matches(job, selected):
    standardized = {value for value in selected if value.startswith(ROLE_PREFIX)}
    return bool(standardized.intersection(role_ids(job))) or any(
        value.casefold() in (job.get('title') or '').casefold()
        for value in selected if not value.startswith(ROLE_PREFIX)
    )


def catalogue(counts):
    return [{'value': ROLE_PREFIX + key, 'label': label, 'group': group,
             'aliases': ALIASES.get(key, []), 'count': counts[ROLE_PREFIX + key]}
            for key, group, label, _ in ROLES]
