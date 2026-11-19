import json

import httpx
import pytest
from sqlalchemy import select

from app.database import SharedJob
from app.import_company_jobs import activate_catalogue, save_job
from app.import_diverse_jobs import collect
from app.sources.ncss import parse_detail, page
from test_main import app, client


RAW = {'jobId': 'abc123', 'jobName': '机械工程师', 'recName': '机械公司', 'recruitType': '0',
       'degreeName': '本科', 'major': '机械工程', 'publishDate': 1794970800000}
JD = '负责机械设备设计、装配与维护，参与生产线调试并整理技术文档。\n任职要求：机械相关专业，能够阅读图纸，熟练使用CAD，具有良好的团队协作能力。'


def markup(description=JD, title='机械工程师'):
    return f'<ul><li id="jobName">{title}</li><li>[全职]</li></ul><pre class="mainContent">{description}</pre><span id="realCorpName">机械公司</span><span id="mainindustries">机械制造</span><div class="site-tag">河南省郑州市</div>'


def test_public_detail_preserves_original_fields_and_explicit_sections():
    job = parse_detail(RAW, markup())
    assert job['description'] == JD
    assert job['category'] == 'full_time'
    assert job['industry'] == '机械制造'
    assert job['salary'] == '' and job['experience'] == ''
    assert job['education'] == '本科' and job['major'] == '机械工程'
    assert job['requirements_text'].startswith('机械相关专业')
    assert job['responsibilities_text'].startswith('负责机械设备')
    assert job['source_url'].endswith('/abc123/detail.html')
    assert job['published_at']
    rich = markup().replace('<pre class="mainContent">', '<div class="mainContent mainContent-geshi">').replace('</pre>', '</div>')
    assert parse_detail(RAW, rich)['description'] == JD
    paragraphs = rich.replace(JD, '<p>'+JD.replace('\n', '</p><p>')+'</p>')
    assert parse_detail(RAW, paragraphs)['description'] == JD


@pytest.mark.parametrize('raw,content', [
    (RAW, markup('详情见附件')), (RAW, '<html>请登录</html>'),
    (RAW, markup(title='其他岗位')), ({**RAW, 'recruitType': '1'}, markup()),
    (RAW, markup(JD+'\ufffd')),
])
def test_reject_announcements_missing_jd_and_structure_change(raw, content):
    with pytest.raises(ValueError):
        parse_detail(raw, content)


def test_combined_jd_without_invented_sections_can_be_activated(client, tmp_path):
    from app.database import database
    engine, sessions = database(f'sqlite:///{tmp_path.as_posix()}/catalogue.db')
    SharedJob.__table__.create(engine)
    description = JD.replace('任职要求：', '')
    job = parse_detail(RAW, markup(description))
    assert job['requirements_text'] == job['responsibilities_text'] == ''
    with sessions.begin() as session:
        save_job(session, job)
    assert activate_catalogue(sessions, client.app.state.sessions) == 1
    with client.app.state.sessions() as session:
        row = session.scalar(select(SharedJob))
        assert row.payload['description'] == description
        assert row.payload['status'] == 'published'
    engine.dispose()


def test_round_robin_target_dedup_resumption_and_rejected_details(client, monkeypatch, tmp_path):
    monkeypatch.setattr('app.sources.ncss.QUERIES', ['机械', '护士'])
    def serve(request):
        if 'ajax' in request.url.path:
            q = request.url.params['jobName']
            rows = [RAW, {**RAW, 'jobId': 'bad'}] if q == '机械' else [{**RAW, 'jobId': 'nurse', 'jobName': '护士'}]
            return httpx.Response(200, json={'flag': True, 'data': {'list': rows, 'pagenation': {'total': 1}}})
        if '/bad/' in request.url.path:
            return httpx.Response(200, text='<html>附件</html>')
        return httpx.Response(200, text=markup(title='护士' if 'nurse' in request.url.path else RAW['jobName']))
    output = tmp_path/'progress.json'
    with httpx.Client(transport=httpx.MockTransport(serve)) as http:
        report = collect(client.app.state.sessions, http, target=2, output=output, delay=0)
        assert report['inserted'] == 2 and report['rejected'] == 1
        assert json.loads(output.read_text(encoding='utf8'))['inserted'] == 2
        again = collect(client.app.state.sessions, http, target=2, delay=0)
        assert again['initial'] == 2 and again['inserted'] == 0
    with client.app.state.sessions() as session:
        assert len(list(session.scalars(select(SharedJob)))) == 2


def test_list_structure_validation():
    with httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={'flag': True, 'data': None}))) as http:
        with pytest.raises(ValueError):
            page(http, '教师', 1)


def test_zyrc_metadata_pagination_and_original_jd():
    from app.sources.zyrc import listing, parse_detail as parse_zyrc
    url = 'https://www.zyrc.com.cn/corp/pu/jobDetail/123/1.html'
    content = f'''<h3 class="bold">机械工程师</h3><h3 class="jobCorpName">机械公司</h3>
    <h3 class="jobSalary">7000-9999元</h3><pre class="preReset">{JD}</pre>
    <p>行业类型<i class="u58">机械制造</i></p><span>学历要求<i class="u58">本科</i></span>'''
    job = parse_zyrc(url, content)
    assert job['description'] == JD and job['industry'] == '机械制造'
    assert job['education'] == '本科' and job['category'] == 'unknown'
    assert job['salary'] == '7000-9999元'
    links, following = listing('<a href="/corp/pu/jobDetail/123/1.html">岗位</a><a href="/personjob/index/2">下一页</a>')
    assert links == [url] and following.endswith('/personjob/index/2')
    assert listing('<a href="javascript:void(0)">下一页</a>')[1] is None
    with pytest.raises(ValueError):
        parse_zyrc(url, '<html>登录</html>')


def test_zyrc_collector_pagination_and_existing_rows(client, tmp_path):
    from app.import_zyrc_jobs import collect as collect_zyrc
    def serve(request):
        if 'jobDetail' in request.url.path:
            return httpx.Response(200, text=f'<h3 class="bold">机械工程师</h3><h3 class="jobCorpName">机械公司</h3><pre class="preReset">{JD}</pre>')
        next_link = '<a href="/personjob/index/2">下一页</a>' if request.url.path.endswith('/index') else ''
        return httpx.Response(200, text='<a href="/corp/pu/jobDetail/123/1.html">岗位</a>'+next_link)
    with httpx.Client(transport=httpx.MockTransport(serve)) as http:
        result = collect_zyrc(client.app.state.sessions, http, tmp_path/'progress.json')
    assert result['pages'] == 2 and result['inserted'] == 1 and not result['rejected']
