"""Bounded local DOC conversion with an isolated, macro-disabled profile."""
import io
import os
import shutil
import signal
import subprocess
import tempfile
import time
from contextlib import nullcontext
from pathlib import Path

import olefile

MAX_PDF_BYTES = 32 * 1024 * 1024


class ConversionError(Exception):
    pass


def check(data):
    try:
        with olefile.OleFileIO(io.BytesIO(data)) as document:
            if not document.exists('WordDocument'):
                raise ValueError()
            word = document.openstream('WordDocument').read()
            number = lambda offset: int.from_bytes(word[offset:offset + 2], 'little')
            # MS-DOC 2.5.1/2.5.2: FibBase, Word magic/version and selected Table stream.
            if len(word) < 32 or number(0) != 0xA5EC or number(2) not in {0xC1, 0xD9, 0x101, 0x10C, 0x112}:
                raise ValueError()
            flags = number(10)
            if not document.exists('1Table' if flags & 0x200 else '0Table'):
                raise ValueError()
            if not flags & 0x100:
                if len(word) < 154 or number(32) != 14 or number(62) != 22 or number(152) not in {93, 108, 136, 164, 183} or len(word) < 156 + number(152) * 8:
                    raise ValueError()
    except (OSError, ValueError, TypeError):
        raise ConversionError('文件内容与旧版 Word DOC 格式不一致。') from None


def executable():
    configured = os.getenv('LIBREOFFICE_PATH')
    if configured:
        found = shutil.which(configured) or (configured if Path(configured).is_file() else None)
        if found:
            return str(Path(found).resolve())
        raise ConversionError('DOC 转换组件配置无效，请联系管理员。')
    candidates = [shutil.which('soffice'), shutil.which('libreoffice')]
    if os.name == 'nt':
        candidates += [str(Path(os.getenv('ProgramFiles', 'C:/Program Files')) / 'LibreOffice/program/soffice.com'), str(Path(__file__).resolve().parents[2] / '.scratch/libreoffice/runtime/LibreOffice/program/soffice.com')]
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return candidate
    raise ConversionError('尚未配置 DOC 转换组件，请联系管理员或使用 DOCX、PDF 文件。')


def stop(process, job):
    if job is not None:
        job.terminate()
    else:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    process.wait(timeout=10)


def to_pdf(data):
    check(data)
    with olefile.OleFileIO(io.BytesIO(data)) as document:
        header = document.openstream('WordDocument').read(12)
        if len(header) < 12 or int.from_bytes(header[10:12], 'little') & 0x100:
            raise ConversionError('DOC 已加密或损坏，请提供可直接打开的文档。')
    command = executable()
    # Windows launcher wrappers can wait indefinitely in headless environments.
    # Launch the actual engine and handle its documented profile-bootstrap restart.
    engine = Path(command).with_name('soffice.bin')
    if os.name == 'nt' and Path(command).name.lower() in {'soffice.com', 'soffice.exe'} and engine.is_file():
        command = str(engine)
    try:
        timeout = float(os.getenv('DOC_CONVERSION_TIMEOUT_SECONDS', '45'))
        if not .1 <= timeout <= 120:
            raise ValueError()
    except ValueError:
        raise ConversionError('DOC 转换超时配置无效，请联系管理员。') from None
    with tempfile.TemporaryDirectory(prefix='resume-doc-', ignore_cleanup_errors=True) as temporary:
        root = Path(temporary)
        source, output, profile = root / 'source.doc', root / 'source.pdf', root / 'profile'
        (profile / 'user').mkdir(parents=True)
        (profile / 'user/registrymodifications.xcu').write_text('<?xml version="1.0" encoding="UTF-8"?><oor:items xmlns:oor="http://openoffice.org/2001/registry"><item oor:path="/org.openoffice.Office.Common/Security/Scripting"><prop oor:name="MacroSecurityLevel" oor:op="fuse"><value>3</value></prop></item></oor:items>', encoding='utf-8')
        source.write_bytes(data)
        options = {'creationflags': subprocess.CREATE_NO_WINDOW | 0x4} if os.name == 'nt' else {'start_new_session': True}
        try:
            deadline = time.monotonic() + timeout
            for bootstrap_attempt in range(2):
                with subprocess.Popen([command, '-env:UserInstallation=' + profile.as_uri(), '--headless', '--norestore', '--convert-to', 'pdf:writer_pdf_Export', '--outdir', str(root), str(source)], cwd=root, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, **options) as process:
                    if os.name == 'nt':
                        from app.integrations.windows_conversion_job import (
                            ConversionJob,
                        )
                        owner = ConversionJob(process)
                    else:
                        owner = nullcontext()
                    with owner as job:
                        try:
                            while process.poll() is None:
                                if time.monotonic() >= deadline:
                                    stop(process, job)
                                    raise ConversionError('DOC 转换超时，请精简文档或手动补充。')
                                try:
                                    if output.exists() and output.stat().st_size > MAX_PDF_BYTES:
                                        stop(process, job)
                                        raise ConversionError('DOC 转换结果过大，请精简文档。')
                                except FileNotFoundError:
                                    pass
                                time.sleep(.05)
                            if process.returncode == 81 and bootstrap_attempt == 0:
                                continue
                            if process.returncode != 0 or not output.is_file():
                                raise ConversionError('DOC 转换失败，请核对原文件或手动补充。')
                        finally:
                            if process.poll() is None:
                                try:
                                    stop(process, job)
                                except Exception:
                                    process.kill()
                break
            if output.stat().st_size > MAX_PDF_BYTES:
                raise ConversionError('DOC 转换结果过大，请精简文档。')
            result = output.read_bytes()
            if not result.startswith(b'%PDF-'):
                raise ConversionError('DOC 转换未生成有效 PDF，请核对原文件。')
            return result
        except OSError:
            raise ConversionError('DOC 转换组件无法运行，请联系管理员。') from None
