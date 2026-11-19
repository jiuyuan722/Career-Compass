"""Local HTTP stand-in for browser tests; no real credentials or external calls."""
import argparse
import json
import time
import os
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

counts = Counter()


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.reply(200, {'status': 'ok'})

    def reply(self, status, body):
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.end_headers()
        try:
            self.wfile.write(json.dumps(body, ensure_ascii=False).encode())
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_POST(self):
        if self.path != '/chat/completions':
            return self.reply(501, {'error': 'Endpoint not modeled'})
        request = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        if self.headers.get('Authorization') != 'Bearer browser-test-key':
            return self.reply(401, {'error': 'Test authentication required'})
        prompt = request['messages'][0]['content']
        context = json.loads(request['messages'][1]['content'])
        if '"title": "MaterialFillOutput"' in prompt:
            excerpts = context['material_text'].splitlines()
            suggestions = []
            if '李明' in context['material_text'] and context['category'] == 'certificate':
                for label, value in [('姓名', '李明'), ('材料名称', '软件设计师'), ('单位或机构', '测试中心')]:
                    quote = next((line for line in excerpts if value in line), None)
                    if quote:
                        suggestions.append({'label': label, 'value': value, 'source': quote})
            return self.reply(200, {'choices': [{'finish_reason': 'stop', 'message': {
                'content': json.dumps({'fields': suggestions}, ensure_ascii=False),
            }}]})
        source = context.get('resume', '')
        profile_schema = '"title": "CareerProfileOutput"' in prompt
        if profile_schema:
            source = json.dumps(context['sources'], ensure_ascii=False)
        interview_schema = any(f'"title": "{title}"' in prompt for title in ('QuestionDecision', 'Assessment', 'CoachReview', 'InterviewPlan', 'Question', 'EvidenceAssessment', 'ReverseResponse'))
        if 'DS_UI_' not in source and 'zhang@example.com' not in source and '"title": "Feedback"' not in prompt and not interview_schema:
            return self.reply(503, {'error': 'Synthetic test documents only'})
        if '"title": "Extraction"' in prompt:
            if 'DS_UI_EMPTY' in source:
                return self.reply(200, {'choices': [{'finish_reason': 'stop', 'message': {'content': '{}'}}]})
            counts[source] += 1
            if 'DS_UI_RETRY' in source and counts[source] == 1:
                return self.reply(503, {'error': 'First extraction intentionally unavailable'})
            if 'DS_UI_RETRY' in source:
                time.sleep(.3)
            if 'DS_UI_SLOW_UPLOAD' in source:
                time.sleep(2)
            project = '项目经历\n项目名称：真实项目\n描述：使用 SQL 清洗数据'
            value = {'personal': {
                'name': {'value': '张华', 'quote': '张华'},
                'email': {'value': 'zhang@example.com', 'quote': 'zhang@example.com'},
                'phone': {'value': '13800000000', 'quote': '13800000000'},
            }, 'records': [{'section': 'projects', 'source': project, 'fields': {
                'title': {'value': '真实项目', 'quote': '项目名称：真实项目'},
                'description': {'value': '使用 SQL 清洗数据', 'quote': '描述：使用 SQL 清洗数据'},
            }}], 'expectations': []}
            if 'DS_UI_RETRY_INTENT' in source:
                goal = '求职意向：Java工程师，意向城市：郑州，期望月薪：8000元'
                value['expectations'] = [{'source': goal, 'positions': [{'value': 'Java工程师', 'quote': goal}], 'locations': [{'value': '郑州', 'quote': goal}], 'min_salary': {'value': '8000', 'quote': '期望月薪：8000元'}}]
        elif profile_schema:
            counts[source] += 1
            if 'DS_UI_PROFILE_RETRY' in source and counts[source] == 1:
                return self.reply(503, {'error': 'First profile intentionally unavailable'})
            quote = '使用 SQL 清洗数据'
            source_id = next((key for key, item in context['sources'].items() if any(quote in text for text in item['excerpts'])), None)
            evidence = {'source_id': source_id, 'quote': quote}
            value = {
                'strengths': [{'title': '数据清洗能力', 'reason': '在项目中用 SQL 完成数据清洗。', **evidence}] if source_id else [],
                'directions': [{'title': '数据分析', 'reason': '已有使用 SQL 处理数据的经历。', **evidence}] if source_id else [],
            }
        elif '"title": "MatchOutput"' in prompt:
            value = {'items': [{'index': index, 'status': '满足' if req['label'] == 'SQL' else '信息不足', 'evidence': 'SQL' if req['label'] == 'SQL' else '', 'explanation': '按输入文字判断'} for index, req in enumerate(context['requirements'])]}
        elif '"title": "DiagnosticOutput"' in prompt:
            value = {'suggestions': [{'evidence': 'SQL', 'advice': '补充真实项目行动'}], 'rewrite_quotes': ['SQL']}
        elif '"title": "Output"' in prompt and 'fact_to_confirm' in prompt:
            value = {'issues': [{'priority': '建议优化', 'category': '行动与结果', 'location': '项目经历',
                     'quote': 'SQL', 'reason': '个人行动描述不够具体', 'suggestion': '补充本人完成的具体步骤',
                     'fact_to_confirm': '实际承担的工作'}]}
        elif '"title": "Questions"' in prompt:
            value = {'questions': ['项目目标是什么？', '采用了什么方法？', '如何验证结果？']}
        elif '"title": "InterviewPlan"' in prompt:
            value = {'adaptations': [], 'focus': ['经历', '专业']}
        elif '"title": "Question"' in prompt:
            value = ({'action': 'finish'} if len(context['recent_turns']) >= 2 else
                     {'action': 'ask', 'question': '你如何验证项目成果？', 'module': '简历经历深挖', 'topic': '项目成果',
                      'indicator_ids': ['result'], 'reference_answer': '以真实验证过程和数据说明结果',
                      'reference_points': ['验证方法'], 'anchors': ['关键错误', '需指导', '基本完成', '独立完成', '复杂权衡']})
        elif '"title": "EvidenceAssessment"' in prompt:
            turn = ({'id': context['turn_id'], 'answer': context['answer']} if 'turn_id' in context else context['turns'][0])
            key = context.get('question_snapshot', {}).get('indicator_ids', ['introduction'])[0]
            value = {'scores': [{'indicator_id': key, 'raw_score': 3, 'reason': '能说明个人经历',
                                'evidence': [{'turn_id': turn['id'], 'quote': turn['answer'][:10]}]}], 'suggestion': '补充验证过程'}
        elif '"title": "ReverseResponse"' in prompt:
            value = {'answer': '岗位信息没有提供相关安排。'}
        elif '"title": "QuestionDecision"' in prompt:
            turns = context['recent_turns']
            value = ({'action': 'ask', 'question': '请介绍一个与岗位相关的项目。', 'module': '简历经历深挖', 'topic': '项目经历'} if not turns else
                     {'action': 'ask', 'question': '你如何验证项目成果？', 'module': '简历经历深挖', 'topic': '项目成果'} if len(turns) == 1 else
                     {'action': 'finish', 'question': '', 'topic': ''})
        elif '"title": "Assessment"' in prompt:
            value = {'clarity': 3, 'method': 2, 'result': 2, 'evidence': context['answer'][:10],
                     'suggestion': '补充可验证的项目结果', 'resume_gap_note': ''}
        elif '"title": "CoachReview"' in prompt:
            value = {'strengths': ['说明了个人行动'], 'improvements': ['补充结果证据'],
                     'suggestions': ['用真实数据复盘项目']}
        else:
            value = {'clarity': 4, 'method': 4, 'result': 4, 'evidence': context['answer'][:10], 'suggestion': '说明你的个人贡献', 'followup': '如何验证结果？'}
        self.reply(200, {'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(value, ensure_ascii=False)}}]})

    def log_message(self, *args):
        pass


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--port', type=int, default=8012)
    args = parser.parse_args()
    print(f'DeepSeek browser-test stub PID {os.getpid()}', flush=True)
    ThreadingHTTPServer(('127.0.0.1', args.port), Handler).serve_forever()
