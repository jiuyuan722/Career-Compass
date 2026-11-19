"""Read-only adapter for publicly rendered Zhengzhou University job pages."""
import base64
import html
import re
import time
import zlib
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

BASE_URL = 'https://job.zzu.edu.cn'
CATEGORIES = {'full_time': '/job/search/d_category/0', 'internship': '/job/search/d_category/1'}
USER_AGENT = 'CareerCompassJobImport/1.0'


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_data(self, data):
        value = data.strip()
        if value:
            self.parts.append(value)


def _text(markup):
    parser = _Text()
    parser.feed(markup)
    return re.sub(r'\s+', ' ', ' '.join(parser.parts)).strip()


def _page_text(response):
    response.raise_for_status()
    return response.content.decode('utf-8', 'replace')


def _decode_markup(raw):
    try:
        return raw.decode('utf-8')
    except UnicodeDecodeError:
        return raw.decode('gb18030', 'replace')


def _fragments(page):
    for encoded in re.findall(r'unzip\("([A-Za-z0-9+/=]+)"\)', page):
        try:
            unpacked = zlib.decompress(base64.b64decode(encoded, validate=True)).decode('utf-8', 'replace')
            inner = re.search(r'view\d+d\s+([A-Za-z0-9+/=\s]+)', unpacked)
            if inner:
                markup = _decode_markup(base64.b64decode(re.sub(r'\s', '', inner.group(1)), validate=True))
                yield markup
        except (ValueError, zlib.error):
            continue


def parse_listing(page, category):
    if category not in CATEGORIES:
        raise ValueError('unsupported Zhengzhou University job category')
    fragments = list(_fragments(page))
    if not fragments:
        raise ValueError('public job list format was not recognized')
    markup = max(fragments, key=len)
    starts = list(re.finditer(r'<li\s+data-id=["\'](\d+)["\']\s*>', markup, re.I))
    if not starts and not re.search(r'暂无(?:岗位|职位|数据)|没有(?:找到|符合)', _text(markup)):
        raise ValueError('public job list format was not recognized')
    jobs = []
    for index, start in enumerate(starts):
        end = starts[index + 1].start() if index + 1 < len(starts) else len(markup)
        card = markup[start.end():end]
        anchors = list(re.finditer(r'<a\b([^>]*)>(.*?)</a>', card, re.I | re.S))
        company = ''
        title = ''
        source_url = ''
        for anchor in anchors:
            attrs, content = anchor.groups()
            href = re.search(r'href=["\']([^"\']+)', attrs, re.I)
            if not href:
                continue
            if '/company/view/id/' in href.group(1):
                company = _text(content)
            elif '/job/view/id/' in href.group(1):
                source_url = urljoin(BASE_URL, href.group(1))
                title = _text(content)
                title_attr = re.search(r'title=["\']([^"\']+)', attrs, re.I)
                title = html.unescape(title_attr.group(1)) if title_attr else title
        if not source_url or not title:
            continue
        plain = _text(card)
        salary = ''
        location = ''
        date = ''
        education = ''
        work_type = ''
        salary_match = re.search(r'<div\s+class=["\'][^"\']*salary[^"\']*["\'].*?<p[^>]*>(.*?)</p>', card, re.I | re.S)
        if salary_match:
            salary = _text(salary_match.group(1))
        date_match = re.search(r'<div\s+class=["\'][^"\']*name[^"\']*["\'].*?<span[^>]*>(.*?)</span>', card, re.I | re.S)
        if date_match:
            date = _text(date_match.group(1))
        # The card places location after salary in a list item; keep it unknown if layout changes.
        if salary_match:
            tail = card[salary_match.end():]
            location_match = re.search(r'<li[^>]*>(.*?)</li>', tail, re.I | re.S)
            if location_match:
                location = _text(location_match.group(1))
            for label in re.findall(r'<li[^>]*>(.*?)</li>', tail, re.I | re.S):
                value = _text(label)
                if value in {'全职', '实习', '兼职', '不限'} and not work_type:
                    work_type = value
                    continue
                if re.fullmatch(r'(?:学历[：:]?)?(?:不限|高中|中专|大专|专科|本科|硕士|博士)(?:及以上|以上)?', value):
                    education = value
                    break
        jobs.append({
            'source': '郑州大学就业网', 'source_key': f'zzu:{start.group(1)}',
            'source_job_id': start.group(1), 'source_url': source_url,
            'title': title[:120], 'company': company[:120], 'location': location[:120],
            'salary': salary[:120], 'category': {'全职': 'full_time', '实习': 'internship', '兼职': 'part_time', '不限': 'unspecified'}.get(work_type, 'unknown'),
            'work_type_label': work_type, 'published_at': date[:40],
            'description': '', 'education': education, 'major': '', 'collected_at': None,
            'last_checked_at': None, 'active': True, 'status': 'needs_review',
            'description_quality': 'missing', 'list_text': plain[:2000],
        })
    return jobs


def parse_detail(page, character_map=None):
    fragments = list(_fragments(page))
    if not fragments:
        raise ValueError('public job detail format was not recognized')
    # The public detail renders JD first, then a separately compressed company introduction.
    markup = fragments[0]
    text = _text(markup)
    if character_map:
        text = text.translate(character_map)
    text = re.sub(r'^view\d+d\s*', '', text)
    text = re.sub(r'(?i)(联系人|联系电话|联系邮箱|联系方式|联系电话：).*$', '', text)
    text = re.sub(r'(?<!\d)1[3-9]\d{9}(?!\d)', '[联系方式已省略]', text)
    text = re.sub(r'(?i)\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b', '[邮箱已省略]', text)
    pua = sum('\ue000' <= ch <= '\uf8ff' for ch in text)
    quality = 'missing' if not text else ('obfuscated' if pua else 'plain')
    return text[:20000], quality


def parse_detail_metadata(page):
    fields = {}
    for field, label in {'major': '需求专业', 'job_function': '职能类别', 'experience': '工作经验',
                         'industry': '单位行业', 'headcount': '招聘人数', 'language': '语言要求'}.items():
        match = re.search(re.escape(label) + r'[：:]\s*(?:</label>\s*)?<span\b[^>]*>(.*?)</span>', page, re.I | re.S)
        fields[field] = _text(match.group(1))[:500] if match else ''
    return fields


def detail_unavailable(page):
    text = _text(page)
    if any(notice in text for notice in ('信息已过期，无法查看', '信息已过期,无法查看', '数据不存在或已过期')):
        return 'source_expired'
    if '数据正在审核中或审核未通过' in text:
        return 'source_under_review_or_rejected'
    return ''


def listing_pages(category, client, delay=0.25, max_pages=2000):
    """Walk the site's explicit next links; never interpret a truncated walk as complete."""
    url = urljoin(BASE_URL, CATEGORIES[category])
    visited, seen = set(), set()
    for page_number in range(1, max_pages + 1):
        if url in visited:
            raise ValueError('pagination repeated a page URL')
        visited.add(url)
        page = _page_text(client.get(url))
        jobs = parse_listing(page, category)
        unique = [job for job in jobs if job['source_key'] not in seen]
        if jobs and not unique:
            raise ValueError('pagination returned only repeated jobs')
        seen.update(job['source_key'] for job in unique)
        yield unique
        markup = '\n'.join(_fragments(page))
        next_link = re.search(r'<li\b[^>]*class=["\'][^"\']*\bnext\b[^"\']*["\'][^>]*>\s*<a\b[^>]*href=["\']([^"\']+)', markup, re.I)
        if not next_link:
            page_numbers = [int(n) for n in re.findall(r'/page/(\d+)', markup)]
            if page_numbers and max(page_numbers) > page_number:
                raise ValueError('pagination lost its next-page link before the last page')
            return
        next_url = urljoin(BASE_URL, html.unescape(next_link.group(1)))
        # This site renders a self-referencing "next" link even on the selected last page.
        if next_url == url:
            page_numbers = [int(n) for n in re.findall(r'/page/(\d+)', markup)]
            selected = re.search(r'<li\b[^>]*class=["\'][^"\']*\bselected\b[^"\']*["\'][^>]*>\s*<a\b[^>]*href=["\']([^"\']+)', markup, re.I)
            if selected and urljoin(BASE_URL, html.unescape(selected.group(1))) == url and page_numbers and max(page_numbers) == page_number:
                return
            raise ValueError('pagination repeated a page URL before a verified last page')
        url = next_url
        parsed = urlsplit(url)
        category_number = '0' if category == 'full_time' else '1'
        if parsed.scheme != 'https' or parsed.hostname != 'job.zzu.edu.cn' or f'/d_category/{category_number}/' not in parsed.path:
            raise ValueError('unexpected pagination destination')
        if delay:
            time.sleep(delay)
    raise ValueError('pagination safety limit reached; import is incomplete')


def collect(limit_per_category=10, client=None, delay=0.25):
    if not 1 <= limit_per_category <= 20:
        raise ValueError('limit_per_category must be between 1 and 20')
    owned_client = client is None
    client = client or httpx.Client(timeout=20, headers={'User-Agent': USER_AGENT})
    jobs = []
    try:
        for category, path in CATEGORIES.items():
            response = client.get(urljoin(BASE_URL, path))
            listings = parse_listing(_page_text(response), category)[:limit_per_category]
            for index, job in enumerate(listings):
                detail = client.get(job['source_url'])
                description, quality = parse_detail(_page_text(detail))
                job['description'] = description
                job['description_quality'] = quality
                job['status'] = 'needs_review'
                jobs.append(job)
                if delay and index < len(listings) - 1:
                    time.sleep(delay)
    finally:
        if owned_client:
            client.close()
    return jobs
