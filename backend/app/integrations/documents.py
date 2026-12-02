"""Real extraction; parsing failures remain recoverable drafts."""
import io
import re
import zipfile
from pathlib import Path

import pymupdf
from docx import Document
from fastapi import HTTPException

from app.integrations import legacy_doc, ocr
from app.modules.resumes import content as resume_content
from app.modules.resumes.profile import parse_profile

MAX_UPLOAD = 5 * 1024 * 1024
MAX_TEXT = 40000
MIMES = {'.pdf': {'application/pdf'}, '.docx': {'application/vnd.openxmlformats-officedocument.wordprocessingml.document'}, '.txt': {'text/plain'}}
MIMES.update({'.png': {'image/png'}, '.jpg': {'image/jpeg'}, '.jpeg': {'image/jpeg'}})
MIMES['.doc'] = {'application/msword'}
def check_upload(filename, mime, data, allow_doc=False):
    """校验文件大小、扩展名及内容特征；不同业务通过 allow_doc 控制旧 DOC 支持。"""
    suffix = Path(filename).suffix.lower()
    if suffix not in MIMES or (suffix == '.doc' and not allow_doc) or mime not in MIMES[suffix] | {'application/octet-stream'}:
        raise HTTPException(415, '仅支持 ' + ('DOC、' if allow_doc else '') + 'PDF、DOCX、UTF-8 TXT、PNG 和 JPEG 文件')
    if not data or len(data) > MAX_UPLOAD:
        raise HTTPException(413, '文件不能为空，且不得超过 5 MB')
    if suffix == '.pdf' and not data.startswith(b'%PDF-'):
        raise HTTPException(415, '文件内容与 PDF 格式不一致')
    if suffix in {'.png', '.jpg', '.jpeg'}:
        ocr.check_image(data, suffix)
    if suffix == '.doc':
        try:
            legacy_doc.check(data)
        except legacy_doc.ConversionError as error:
            raise HTTPException(415, str(error)) from None
    if suffix == '.docx':
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                if 'word/document.xml' not in archive.namelist():
                    raise ValueError()
                if sum(i.file_size for i in archive.infolist()) > 20 * 1024 * 1024:
                    raise HTTPException(413, 'DOCX 解压内容过大')
        except (zipfile.BadZipFile, ValueError):
            raise HTTPException(415, '文件内容与 DOCX 格式不一致')
    return suffix


def docx_text(data):
    word = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
    compatibility = '{http://schemas.openxmlformats.org/markup-compatibility/2006}'

    def read(node):
        if node.tag in {word + 'pPr', word + 'rPr'}:
            return ''
        if node.tag == compatibility + 'AlternateContent':
            # Modern shapes and their VML fallback represent the same content.
            branches = node.findall(compatibility + 'Choice') + node.findall(compatibility + 'Fallback')
            for branch in branches:
                text = read(branch)
                if text.strip():
                    return text
            return ''
        if node.tag == word + 't':
            return node.text or ''
        if node.tag == word + 'tab':
            return '\t'
        if node.tag in {word + 'br', word + 'cr'}:
            return '\n'
        text = ''.join(read(child) for child in node)
        if node.tag == word + 'p':
            return text + '\n'
        if node.tag == word + 'txbxContent':
            return '\n' + text
        return text

    return read(Document(io.BytesIO(data)).element.body).strip()


def extract_detail(data, suffix):
    """按文件类型提取文本及页数信息，必要时执行本地 OCR，并返回具体解析错误。"""
    pages = []
    def failed(message):
        return {'text': '', 'error': message, 'pages': pages}
    try:
        if suffix == '.doc':
            return extract_detail(legacy_doc.to_pdf(data), '.pdf')
        if suffix == '.pdf':
            with pymupdf.open(stream=data, filetype='pdf') as doc:
                if doc.needs_pass:
                    return failed('PDF 已加密，请提供未加密版本或手动录入。')
                if len(doc) > 50:
                    return failed('PDF 超过 50 页，请精简或手动录入。')
                chunks = []
                scanned = 0
                for number, page in enumerate(doc, 1):
                    value = page.get_text().strip()
                    if value:
                        pages.append({'page': number, 'method': 'text', 'lines': []})
                    else:
                        scanned += 1
                        if scanned > ocr.MAX_PAGES:
                            return failed(f'需 OCR 的页面超过 {ocr.MAX_PAGES} 页，请拆分文件。')
                        scale = min(2, ((ocr.MAX_PIXELS / max(1, page.rect.width * page.rect.height)) ** .5) * 0.98)
                        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
                        result = ocr.recognize(pix.pil_image())
                        value = result['text']
                        pages.append({'page': number, 'method': 'ocr', 'lines': result['lines']})
                    chunks.append(value)
                    if sum(map(len, chunks)) > MAX_TEXT:
                        return failed('提取文字超过 40,000 字，请精简文件或手动录入。')
                text = '\n'.join(chunks)
        elif suffix in {'.png', '.jpg', '.jpeg'}:
            result = ocr.recognize(data)
            text = result['text']
            pages.append({'page': 1, 'method': 'ocr', 'lines': result['lines']})
        elif suffix == '.docx':
            text = docx_text(data)
        else:
            text = data.decode('utf-8-sig')
        if not text.strip():
            return failed('未提取到文字，请上传清晰文件或手动录入。')
        if len(text) > MAX_TEXT:
            return failed('提取文字超过 40,000 字，请精简文件或手动录入。')
        return {'text': text.strip(), 'error': None, 'pages': pages}
    except (ocr.OCRError, legacy_doc.ConversionError) as exc:
        return failed(str(exc))
    except Exception:
        return failed('解析失败，请更换文件或在下方手动录入。')

def extract(data, suffix):
    result = extract_detail(data, suffix)
    return result['text'], result['error']

def lines(text):
    return [s.strip() for s in re.split(r'[\n；;。]+', text) if s.strip()]
def structure(text):
    content, content_evidence = resume_content.parse(text)
    return {'text': text, 'source_text': text, 'content': content, 'content_evidence': content_evidence, 'source_spans': resume_content.provenance_spans(content, content_evidence, text), 'parsed_profile': parse_profile(text), 'evidence': [{'label': f'片段 {i+1}', 'content': line, 'source': f'文本段 {i+1}'} for i, line in enumerate(lines(text))]}
def requirements(text):
    result = []
    for line in lines(text)[:30]:
        category = 'education' if any(x in line for x in ['学历', '本科', '硕士', '博士']) else 'experience' if any(x in line for x in ['经验', '经历', '年限']) else 'skill'
        result.append({'label': line, 'source': line, 'category': category, 'required': '优先' not in line})
    return result
