"""Public job text and pagination from 河南省人才交流中心中原人才网."""
import re
from urllib.parse import urljoin

from lxml import html

from .company_careers import plain

BASE = 'https://www.zyrc.com.cn'


def listing(content):
    tree = html.fromstring(content)
    links = tree.xpath('//a[contains(@href,"/corp/pu/jobDetail/")]/@href')
    next_page = tree.xpath('//a[normalize-space(.)="下一页"]/@href')
    following = next_page[0] if next_page and next_page[0].startswith('/personjob/index/') else None
    return list(dict.fromkeys(urljoin(BASE, p) for p in links)), urljoin(BASE, following) if following else None


def parse_detail(url, content):
    match = re.fullmatch(r'https://www\.zyrc\.com\.cn/corp/pu/jobDetail/(\d+)/1\.html', url)
    if not match:
        raise ValueError('无效中原人才岗位链接')
    tree = html.fromstring(content)
    def value(xpath):
        return plain('\n'.join(e.text_content() for e in tree.xpath(xpath)))
    description = value('//pre[contains(@class,"preReset")]')
    title = value('//h3[contains(@class,"bold")]')
    company = value('//h3[contains(@class,"jobCorpName")]')
    if not title or not company or len(description) < 60 or '\ufffd' in description:
        raise ValueError('中原人才网JD缺失、过短或编码异常')
    def field(label):
        return value(f'//i[contains(@class,"u58")][parent::*[contains(.,"{label}")]]')
    identity = match.group(1)
    return dict(source='zyrc', source_job_id=identity, source_key='zyrc:'+identity,
                source_url=url, source_label='中原人才网', title=title, company=company,
                description=description, responsibilities_text='', requirements_text='',
                jd_validation='public_complete_text', industry=field('行业类型'),
                education=field('学历要求'), experience=field('经验要求'), location=field('工作地址'),
                salary=value('//h3[contains(@class,"jobSalary")]'), major='', job_function='',
                category='unknown', work_type_label='', published_at='',
                source_updated_at=value('//*[contains(@class,"updateTime")]'),
                active=True, status='needs_review', description_quality='plain',
                raw_source={'url': url, 'description': description})
