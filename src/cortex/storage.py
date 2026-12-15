'''
    The S3 side of uploads. The browser uploads straight to S3 with a presigned POST; the API never handles the file's bytes.
'''
import json
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from cortex.logger import setup_logger
from cortex.settings import settings

logger = setup_logger('storage')

BUCKET = settings.S3_BUCKET
UPLOAD_EXPIRES = 600  # seconds the upload URL stays valid
DOWNLOAD_EXPIRES = 300  # seconds a download link stays valid
QUEUE = "cortex-ingest"
VISIBILITY_TIMEOUT = 300  # seconds a worker has for one file before SQS hands the message to another; keep above the slowest file
MAX_RECEIVES = 3  # a message that fails this often moves to the dead-letter queue

_aws = dict(
    endpoint_url=settings.AWS_ENDPOINT_URL or None,
    region_name=settings.AWS_REGION,
    aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
    aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY.get_secret_value(),
)
# path style (host/bucket/key): LocalStack on localhost has no bucket.localhost name to resolve
s3 = boto3.client("s3", **_aws, config=Config(signature_version="s3v4", s3={"addressing_style": "path" if settings.AWS_ENDPOINT_URL else "auto"}))
sqs = boto3.client("sqs", **_aws)
# presigned links go to the browser, so they are signed for the address the browser reaches (signing makes no network call)
_public = {**_aws, "endpoint_url": settings.AWS_PUBLIC_ENDPOINT_URL or _aws["endpoint_url"]}
s3_public = boto3.client("s3", **_public, config=Config(signature_version="s3v4", s3={"addressing_style": "path" if _public["endpoint_url"] else "auto"}))


def ensure_bucket() -> None:
    '''
        Creates the bucket and its CORS rule when missing. Runs at startup; the rule lets a browser POST to the presigned URL.
    '''
    try:
        s3.head_bucket(Bucket=BUCKET)
    except ClientError:
        # outside us-east-1 the region has to be named explicitly
        extra = {} if settings.AWS_REGION == "us-east-1" else {"CreateBucketConfiguration": {"LocationConstraint": settings.AWS_REGION}}
        s3.create_bucket(Bucket=BUCKET, **extra)
        logger.info(f"Created bucket {BUCKET}")
    # shortcut: any origin may upload; the presigned URL is the real protection. Upgrade by listing your frontend's origin.
    s3.put_bucket_cors(Bucket=BUCKET, CORSConfiguration={"CORSRules": [
        {"AllowedMethods": ["POST","GET","DELETE"], "AllowedOrigins": ["*"], "AllowedHeaders": ["*"], "ExposeHeaders": ["ETag"]}]})


def ensure_queue() -> str:
    '''
        Creates the bucket, the queue with its dead-letter queue, and the S3 event that puts a message on the queue
        for every upload. Safe to run again. Returns the queue url.
    '''
    ensure_bucket()
    dlq_url = sqs.create_queue(QueueName=f"{QUEUE}-dlq")["QueueUrl"]
    dlq_arn = sqs.get_queue_attributes(QueueUrl=dlq_url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    url = sqs.create_queue(QueueName=QUEUE)["QueueUrl"]
    arn = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=["QueueArn"])["Attributes"]["QueueArn"]
    sqs.set_queue_attributes(QueueUrl=url, Attributes={
        "VisibilityTimeout": str(VISIBILITY_TIMEOUT),
        "RedrivePolicy": json.dumps({"deadLetterTargetArn": dlq_arn, "maxReceiveCount": MAX_RECEIVES}),
        # S3 may only send from our bucket (LocalStack does not enforce this; AWS does)
        "Policy": json.dumps({"Version": "2012-10-17", "Statement": [{
            "Effect": "Allow", "Principal": {"Service": "s3.amazonaws.com"}, "Action": "sqs:SendMessage", "Resource": arn,
            "Condition": {"ArnLike": {"aws:SourceArn": f"arn:aws:s3:::{BUCKET}"}}}]}),
    })
    # the bucket holds only uploads, so no prefix filter; this replaces any other notification rule on the bucket
    s3.put_bucket_notification_configuration(Bucket=BUCKET, NotificationConfiguration={
        "QueueConfigurations": [{"QueueArn": arn, "Events": ["s3:ObjectCreated:*"]}]})
    return url


def presigned_post(key: str, content_type: str) -> dict:
    '''
        {"url", "fields"} for one upload to `key`. S3 itself rejects a file over MAX_UPLOAD_BYTES or with another Content-Type,
        so an oversized or mislabelled upload never lands in the bucket.
    '''
    return s3_public.generate_presigned_post(
        BUCKET, key,
        Fields={"Content-Type": content_type},
        Conditions=[{"Content-Type": content_type}, ["content-length-range", 1, settings.MAX_UPLOAD_BYTES]],
        ExpiresIn=UPLOAD_EXPIRES)


def presigned_get(key: str, filename: str) -> str:
    '''
        A short-lived link that opens one file. Made when the user clicks a source, never stored: it works for anyone who has it until it expires.
    '''
    return s3_public.generate_presigned_url(
        "get_object", ExpiresIn=DOWNLOAD_EXPIRES,
        # inline: the browser shows a pdf or text instead of saving it; the name is the one the user uploaded
        Params={"Bucket": BUCKET, "Key": key, "ResponseContentDisposition": f"inline; filename*=UTF-8''{quote(filename)}"})


def delete_object(key: str) -> None:
    s3.delete_object(Bucket=BUCKET, Key=key)  # deleting a key that is not there is not an error in S3


def read_object(key: str) -> bytes:
    return s3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
