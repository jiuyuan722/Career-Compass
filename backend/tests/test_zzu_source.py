import base64
import zlib

import pytest

from app.sources import zzu


def packed_fragment(markup, encoding='utf-8'):
    inner = base64.b64encode(markup.encode(encoding)).decode()
    compressed = zlib.compress(f'view1d {inner}'.encode())
    outer = base64.b64encode(compressed).decode()
    return f'<script>Base64.decode(unzip("{outer}"))</script>'


def test_parse_public_job_card_fields_and_source_key():
    markup = '''<div class="job-box"><ul class="list"><li data-id="123">
      <div class="company"><a href="/company/view/id/456">郑州示例科技</a></div>
      <div class="name"><a href="/job/view/id/123" title="软件实习生">软件实习生</a><span>2026-10-27</span></div>
      <div class="salary"><p>2000-4000</p><ul><li>河南省郑州市</li></ul></div>
      </li></ul></div>'''
    job = zzu.parse_listing(packed_fragment(markup), 'internship')[0]
    assert job['source_key'] == 'zzu:123'
    assert job['title'] == '软件实习生'
    assert job['company'] == '郑州示例科技'
    assert job['location'] == '河南省郑州市'
    assert job['salary'] == '2000-4000'
    assert job['source_url'] == 'https://job.zzu.edu.cn/job/view/id/123'
    assert job['status'] == 'needs_review'


def test_parse_public_job_card_with_legacy_gb18030_payload():
    markup = '''<li data-id="456"><div><a href="/company/view/id/789">郑州科技有限公司</a>
      <a href="/job/view/id/456" title="软件开发工程师">软件开发工程师</a></div></li>'''
    job = zzu.parse_listing(packed_fragment(markup, 'gb18030'), 'full_time')[0]
    assert job['title'] == '软件开发工程师'
    assert job['company'] == '郑州科技有限公司'


def test_parse_detail_marks_font_mapped_text_for_review():
    text, quality = zzu.parse_detail(packed_fragment('<div>岗位职责 Python 开发</div>'))
    assert text == '岗位职责 Python 开发'
    assert quality == 'plain'
    text, quality = zzu.parse_detail(packed_fragment('<div>岗位\ue106职责</div>'))
    assert '\ue106' in text
    assert quality == 'obfuscated'

def test_parse_detail_removes_contact_details():
    text, _ = zzu.parse_detail(packed_fragment('<div>岗位职责：Python 开发 手机：13812345678 邮箱：hr@example.com</div>'))
    assert '13812345678' not in text
    assert 'hr@example.com' not in text


def test_unrecognized_listing_fails_closed():
    with pytest.raises(ValueError, match='format was not recognized'):
        zzu.parse_listing('<html>changed layout</html>', 'full_time')
    with pytest.raises(ValueError, match='format was not recognized'):
        zzu.parse_listing(packed_fragment('<div>changed card layout</div>'), 'full_time')


def test_import_batch_is_bounded():
    with pytest.raises(ValueError, match='between 1 and 20'):
        zzu.collect(limit_per_category=21, client=object())


def test_listing_keeps_explicit_education_for_strict_filtering():
    markup = '''<li data-id="123"><a href="/job/view/id/123">分析岗</a>
      <div class="salary"><p>6000-9000</p><ul><li>河南省郑州市</li>
      <li>全职</li><li>本科及以上</li></ul></div></li>'''
    job = zzu.parse_listing(packed_fragment(markup), 'full_time')[0]
    assert job['education'] == '本科及以上'
    assert job['major'] == ''


def test_detail_uses_job_description_instead_of_longer_company_introduction():
    page = packed_fragment('<p>岗位职责：SQL 数据分析</p>') + packed_fragment('<p>单位介绍：' + '公司历史' * 30 + '</p>')
    text, quality = zzu.parse_detail(page)
    assert text == '岗位职责：SQL 数据分析'
    assert quality == 'plain'


def test_all_listing_pages_follow_next_link_and_deduplicate():
    import httpx
    card = lambda i: f'<li data-id="{i}"><a href="/job/view/id/{i}">岗位{i}</a></li>'
    page1 = packed_fragment(card(1) + '<li class="next"><a href="/job/search/d_category/0/page/2">下一页</a></li>')
    page2 = packed_fragment(card(1) + card(2) + '<li class="page selected"><a href="/job/search/d_category/0/page/2">2</a></li><li class="next"><a href="/job/search/d_category/0/page/2">下一页</a></li>')
    def handler(request):
        return httpx.Response(200, text=page2 if request.url.path.endswith('/page/2') else page1)
    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        pages = list(zzu.listing_pages('full_time', client, delay=0))
    assert [[j['source_key'] for j in page] for page in pages] == [['zzu:1'], ['zzu:2']]


def test_full_listing_collection_stops_on_access_denial():
    import httpx
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(403))) as client:
        with pytest.raises(httpx.HTTPStatusError):
            list(zzu.listing_pages('full_time', client, delay=0))


def test_detail_metadata_preserves_only_explicit_fields():
    fields = zzu.parse_detail_metadata('<li>需求专业：<span>计算机</span></li><label>单位行业：</label><span>软件业</span>')
    assert fields['major'] == '计算机'
    assert fields['industry'] == '软件业'
    assert fields['experience'] == ''


def test_listing_category_comes_from_explicit_card_not_navigation_group():
    markup = '<li data-id="7"><a href="/job/view/id/7">分析岗</a><div class="salary"><p>6000</p><ul><li>郑州</li><li>实习</li><li>本科</li></ul></div></li>'
    assert zzu.parse_listing(packed_fragment(markup), 'full_time')[0]['category'] == 'internship'
    assert zzu.parse_listing(packed_fragment(markup.replace('实习', '不限')), 'full_time')[0]['category'] == 'unspecified'
