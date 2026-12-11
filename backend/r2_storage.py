import os
from functools import lru_cache
import boto3
from botocore.config import Config

@lru_cache(maxsize=1)
def r2_client():
    return boto3.client("s3", endpoint_url=os.environ["R2_ENDPOINT_URL"],
        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
        region_name="auto", config=Config(signature_version="s3v4", connect_timeout=5, read_timeout=20, retries={"max_attempts":2}))

def r2_enabled():
    return bool(os.getenv("VERCEL")) and all(os.getenv(k) for k in ("R2_ENDPOINT_URL","R2_ACCESS_KEY_ID","R2_SECRET_ACCESS_KEY","R2_BUCKET_NAME"))

