"""Public individual vacancies from 国家大学生就业服务平台."""
import re
from datetime import datetime, timezone

from lxml import html

from .company_careers import plain

BASE = 'https://www.ncss.cn'
# Sampling queries cover occupations, not inferred employer industry labels.
QUERIES = '教师 护士 医生 药师 会计 审计 财务 银行 证券 保险 机械 电气 自动化 电子 半导体 化工 材料 能源 环境 建筑 土木 造价 设计 物流 采购 供应链 外贸 法务 律师 人力 行政 销售 市场 运营 产品 软件 Java Python 数据 算法 网络 安全 测试 通信 农业 食品 生物 医药 旅游 酒店 餐饮 翻译 编辑 新闻 广告 视频 动画 游戏 汽车 质量 生产 技术员 维修 测绘 水利 地质 矿业 纺织 服装 统计 咨询 社工 康复 检验 口腔 交通 航空 船舶 金融 新媒体 客服 实习'.split()


def page(client, query, number):
    response = client.get(BASE + '/student/jobs/jobslist/ajax/', params={
        'jobName': query, 'recruitType': '0', 'offset': number, 'limit': 20})
    response.raise_for_status()
    result = response.json()
    if not result.get('flag') or not isinstance(result.get('data'), dict):
        raise ValueError('国家就业平台列表结构变化')
    data = result['data']
    if not isinstance(data.get('list'), list):
        raise ValueError('国家就业平台岗位列表缺失')
    return data['list'], data['pagenation']['total']


def parse_detail(raw, content):
    identity = str(raw.get('jobId') or '')
    if not re.fullmatch(r'[A-Za-z0-9]+', identity) or str(raw.get('recruitType')) != '0':
        raise ValueError('不是有效的独立岗位')
    tree = html.fromstring(content)
    def value(xpath):
        return plain('\n'.join(html.tostring(e, encoding='unicode') for e in tree.xpath(xpath)))
    title = value('//*[@id="jobName"]')
    description = value('//*[contains(concat(" ",normalize-space(@class)," ")," mainContent ")]')
    company = value('//*[@id="realCorpName"]') or plain(raw.get('recName'))
    if title != plain(raw.get('jobName')) or not company or len(description) < 60:
        raise ValueError('岗位详情缺失、过短或与列表不一致')
    if '\ufffd' in description or re.search(r'请.{0,5}登录.{0,8}查看', description):
        raise ValueError('JD编码异常或需要登录')
    # Preserve the complete original JD. Split only at an explicit source heading.
    split = re.search(r'(?:任职(?:资格|要求)|岗位要求|任职条件|招聘要求|资格要求)[：:\s]*', description)
    duties, requirements = ('', '')
    if split:
        duties, requirements = description[:split.start()].strip(), description[split.end():].strip()
    kinds = value('//ul[contains(@class,"job-title")]/li[2]')
    # Some pages use another class on the title list.
    if not kinds:
        kinds = value('//*[@id="jobName"]/following-sibling::li[1]')
    category = 'internship' if '实习' in kinds else 'full_time' if '全职' in kinds else 'unknown'
    def stamp(key):
        v = raw.get(key)
        return datetime.fromtimestamp(v / 1000, timezone.utc).isoformat() if isinstance(v, (int, float)) else ''
    salary = value('//ul[contains(@class,"salary")]/li[1]')
    industry = value('//*[@id="mainindustries"]')
    return dict(source='ncss', source_key='ncss:' + identity, source_job_id=identity,
                source_url=f'{BASE}/student/jobs/{identity}/detail.html', source_label='国家大学生就业服务平台',
                title=title, company=company, description=description, responsibilities_text=duties,
                requirements_text=requirements, jd_validation='public_complete_text',
                location=value('//*[contains(@class,"site-tag")]') or plain(raw.get('areaCodeName')),
                education=plain(raw.get('degreeName')), major=plain(raw.get('major')),
                salary='' if salary in {'面议', '--'} else salary, industry='' if industry == '--' else industry,
                experience='', job_function='', category=category, work_type_label=kinds.strip('[]'),
                published_at=stamp('publishDate'), source_updated_at=stamp('updateDate'),
                active=True, status='needs_review', description_quality='plain', raw_source=raw)


def detail(client, raw):
    response = client.get(f'{BASE}/student/jobs/{raw["jobId"]}/detail.html')
    response.raise_for_status()
    return parse_detail(raw, response.content.decode('utf-8'))
