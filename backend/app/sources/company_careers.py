"""Read official Tencent and NetEase career pages' public data endpoints."""
import re
from datetime import datetime, timezone

from .zzu import _text


def plain(value):
    value = str(value or '').replace('\\r\\n', '\n').replace('\\n', '\n')
    value = re.sub(r'</(?:p|div|li)>|<br\s*/?>', '\n', value, flags=re.I)
    return '\n'.join(_text(line) for line in value.splitlines() if _text(line))


def common(source, source_id, title, duties, requirements, url, raw):
    duties, requirements = plain(duties), plain(requirements)
    if not str(source_id).strip() or not str(title or '').strip() or not duties or not requirements:
        raise ValueError('岗位ID、名称、职责或任职要求缺失')
    return dict(source=source, source_job_id=str(source_id), source_key=f'{source}:{source_id}',
                source_url=url, title=plain(title), responsibilities_text=duties,
                requirements_text=requirements, description=f'岗位职责\n{duties}\n任职要求\n{requirements}',
                salary='', major='', industry='', education='', experience='', location='',
                published_at='', active=True, status='needs_review', description_quality='plain',
                raw_source=raw)


def tencent_job(raw):
    post_id = str(raw.get('PostId') or '')
    if not post_id.isdigit():
        raise ValueError('无效腾讯岗位ID')
    job = common('tencent', post_id, raw.get('RecruitPostName'), raw.get('Responsibility'),
                 raw.get('Requirement'), f'https://careers.tencent.com/jobdesc.html?postId={post_id}', raw)
    education = re.search(r'(博士|硕士|本科|大专|专科|高中)(?:及以上|以上)?(?:学历)?', job['requirements_text'])
    job.update(company='腾讯', location=plain(raw.get('LocationName')),
               experience=plain(raw.get('RequireWorkYearsName')), education=education.group(0) if education else '',
               job_function=plain(raw.get('CategoryName')), category='full_time', work_type_label='全职',
               source_label='腾讯招聘官网', source_updated_at=plain(raw.get('LastUpdateTime')))
    return job


def netease_job(raw):
    post_id = str(raw.get('id') or '')
    if not post_id.isdigit():
        raise ValueError('无效网易岗位ID')
    job = common('netease', post_id, raw.get('name'), raw.get('description'), raw.get('requirement'),
                 f'https://hr.163.com/job-detail.html?id={post_id}&lang=zh', raw)
    work_type = {'0': ('full_time', '全职'), '1': ('internship', '实习')}.get(str(raw.get('workType')), ('unknown', ''))
    places = raw.get('workPlaceNameList') or []
    updated = raw.get('updateTime')
    job.update(company='网易', location='、'.join(places), locations=places,
               education=plain(raw.get('reqEducationName')), experience=plain(raw.get('reqWorkYearsName')),
               job_function=plain(raw.get('firstPostTypeName')), category=work_type[0], work_type_label=work_type[1],
               headcount=raw.get('recruitNum'), department=plain(raw.get('firstDepName')),
               product=plain(raw.get('productName')), source_label='网易招聘官网',
               source_updated_at=datetime.fromtimestamp(updated / 1000, timezone.utc).isoformat() if isinstance(updated, (int, float)) else '')
    return job


def tencent_page(client, page, size=20):
    response = client.get('https://careers.tencent.com/tencentcareer/api/post/Query',
                          params={'pageIndex': page, 'pageSize': size, 'language': 'zh-cn', 'area': 'cn'})
    response.raise_for_status()
    data = response.json()
    if data.get('Code') != 200 or not isinstance(data.get('Data', {}).get('Posts'), list):
        raise ValueError('腾讯列表返回异常')
    return data['Data']['Posts'], data['Data']['Count']


def tencent_detail(client, post_id):
    response = client.get('https://careers.tencent.com/tencentcareer/api/post/ByPostId',
                          params={'postId': post_id, 'language': 'zh-cn'})
    response.raise_for_status()
    data = response.json()
    if data.get('Code') != 200 or not isinstance(data.get('Data'), dict):
        raise ValueError('腾讯详情返回异常')
    if str(data['Data'].get('PostId')) != str(post_id):
        raise ValueError('腾讯详情ID不一致')
    return tencent_job(data['Data'])


def netease_page(client, page, size=20, work_type=None):
    response = client.post('https://hr.163.com/api/hr163/position/queryPage',
                           json={'currentPage': page, 'pageSize': size, **({'workType': work_type} if work_type is not None else {})})
    response.raise_for_status()
    data = response.json()
    if data.get('code') != 200 or not isinstance(data.get('data', {}).get('list'), list):
        raise ValueError('网易列表返回异常')
    return data['data']['list'], data['data']['total']
