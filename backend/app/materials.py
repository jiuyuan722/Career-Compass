"""Conservative label extraction; evidence always refers to supplied text."""
import re

LABELS = {
    '姓名': r'(?:姓名|持证人|学生姓名)',
    '单位或机构': r'(?:单位名称|用人单位|颁发机构|发证机构|学校名称)',
    '材料名称': r'(?:证书名称|材料名称|协议名称)',
    '日期': r'(?:签订日期|发证日期|颁发日期|有效期|日期)',
    '编号': r'(?:证书编号|协议编号|证件编号|编号)',
}

def fields(text):
    result = []
    for line in text.splitlines():
        for label, pattern in LABELS.items():
            match = re.fullmatch(r'\s*' + pattern + r'\s*[:：]\s*(.{1,300}?)\s*', line)
            if match:
                result.append({'label': label, 'value': match.group(1), 'source': line})
    return result[:100]
