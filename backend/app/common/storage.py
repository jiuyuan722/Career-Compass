"""Private files. Files are served only after API ownership checks."""
import os
from pathlib import Path

from fastapi import HTTPException
from fastapi.responses import FileResponse, RedirectResponse


class LocalStore:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
    def put(self, key, data):
        (self.root / key).write_bytes(data)
    def read(self, key):
        path = self.root / key
        if not path.is_file():
            raise HTTPException(404, '原文件不存在')
        return path.read_bytes()
    def delete(self, key):
        (self.root / key).unlink(missing_ok=True)
    def response(self, key, filename):
        if not (self.root / key).is_file():
            raise HTTPException(404, '原文件不存在')
        return FileResponse(self.root / key, filename=filename)

class S3Store:
    def __init__(self):
        import boto3
        from botocore.config import Config
        self.bucket = os.environ['S3_BUCKET']
        options = {'aws_access_key_id': os.environ['S3_ACCESS_KEY'], 'aws_secret_access_key': os.environ['S3_SECRET_KEY'], 'region_name': os.getenv('S3_REGION', 'us-east-1'), 'config': Config(signature_version='s3v4', s3={'addressing_style': 'path'}, connect_timeout=5, read_timeout=15, retries={'max_attempts': 2})}
        self.client = boto3.client('s3', endpoint_url=os.getenv('S3_ENDPOINT'), **options)
        self.signer = boto3.client('s3', endpoint_url=os.getenv('S3_PUBLIC_ENDPOINT') or os.getenv('S3_ENDPOINT'), **options)
    def put(self, key, data):
        try:
            self.client.put_object(Bucket=self.bucket, Key=key, Body=data, ContentType='application/octet-stream')
        except Exception:
            raise HTTPException(503, '文件存储暂不可用，请重试')
    def read(self, key):
        try:
            return self.client.get_object(Bucket=self.bucket, Key=key)['Body'].read(5 * 1024 * 1024 + 1)
        except Exception:
            raise HTTPException(503, '无法读取原文件，请检查存储服务')
    def delete(self, key):
        try:
            self.client.delete_object(Bucket=self.bucket, Key=key)
        except Exception:
            raise HTTPException(503, '文件删除失败，请稍后重试')
    def response(self, key, filename):
        # The opaque storage key is the download name on the signed URL.
        url = self.signer.generate_presigned_url('get_object', Params={'Bucket': self.bucket, 'Key': key}, ExpiresIn=60)
        return RedirectResponse(url)

def file_store(path):
    if os.getenv('STORAGE_BACKEND', 'local') == 's3':
        return S3Store()
    return LocalStore(path)
