'''
    The ingest worker. S3 puts a message on the queue for every upload; the worker parses, embeds and indexes the file
    and moves the document to ready or failed. Run it next to the API: `uv run python -m cortex.worker`.
    A message that raises is left on the queue and comes back after the visibility timeout; on the last try the document is
    marked failed. Reindexing replaces the file's chunks, so a message handled twice does no harm.
'''
import json
from zipfile import BadZipFile
from datetime import datetime, timezone
from urllib.parse import unquote_plus

from pypdf.errors import PyPdfError

from cortex import documents, schema, storage
from cortex.ingestion.ingester import Ingester
from cortex.logger import setup_logger
from cortex.utils.store import store

logger = setup_logger('worker')
ingester = Ingester(store)
UNREADABLE = (ValueError, PyPdfError, BadZipFile)  # the file itself is bad: retrying will not help


def process(key: str, attempt: int) -> None:
    doc = documents.start(key)
    if doc is None:
        logger.info(f"Nothing to do for {key}")
        return
    fid = documents.file_id(doc)
    try:
        count = ingester.reindex(fid, doc["user_id"], storage.read_object(key), doc["created_at"], datetime.now(timezone.utc))
        if count == 0:  # a scanned pdf has no text layer
            raise ValueError("No readable text found in this file.")
    except Exception as e:
        logger.exception(f"Could not process {key} (attempt {attempt})")
        if isinstance(e, UNREADABLE) or attempt >= storage.MAX_RECEIVES:
            store.delete_file(fid)
            documents.finish(doc["id"], "failed", error=str(e) if type(e) is ValueError else "Could not read this file.")
            return
        raise
    if not documents.finish(doc["id"], "ready", chunk_count=count):
        store.delete_file(fid)  # the user deleted the document while it was being processed
        return
    logger.info(f"Indexed {key}: {count} chunks")


def handle(message: dict) -> None:
    attempt = int(message["Attributes"]["ApproximateReceiveCount"])
    for record in json.loads(message["Body"]).get("Records", []):  # the test event S3 sends on setup has none
        process(unquote_plus(record["s3"]["object"]["key"]), attempt)


def main() -> None:
    schema.init()
    queue = storage.ensure_queue()
    logger.info("Worker started")
    while True:
        for message in storage.sqs.receive_message(
                QueueUrl=queue, MaxNumberOfMessages=1, WaitTimeSeconds=20, AttributeNames=["ApproximateReceiveCount"]).get("Messages", []):
            try:
                handle(message)
            except Exception:
                continue  # already logged; the message returns after the visibility timeout
            storage.sqs.delete_message(QueueUrl=queue, ReceiptHandle=message["ReceiptHandle"])


if __name__ == "__main__":
    main()
