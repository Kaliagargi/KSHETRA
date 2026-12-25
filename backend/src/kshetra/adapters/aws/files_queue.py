"""S3 for files and SQS for jobs."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import boto3


class S3Files:
    def __init__(self, bucket: str, region: str) -> None:
        self._s3: Any = boto3.client("s3", region_name=region)
        self._bucket = bucket

    def read(self, key: str) -> bytes:
        return bytes(self._s3.get_object(Bucket=self._bucket, Key=key)["Body"].read())

    def write(self, key: str, data: bytes) -> None:
        self._s3.put_object(Bucket=self._bucket, Key=key, Body=data)

    def delete(self, prefix: str) -> None:
        pages = self._s3.get_paginator("list_objects_v2").paginate(
            Bucket=self._bucket, Prefix=prefix
        )
        for page in pages:
            keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
            if keys:
                self._s3.delete_objects(Bucket=self._bucket, Delete={"Objects": keys})


class SqsQueue:
    def __init__(self, url: str, region: str) -> None:
        self._sqs: Any = boto3.client("sqs", region_name=region)
        self._url = url

    def send(self, job_id: UUID) -> None:
        body = json.dumps({"job_id": str(job_id)})
        self._sqs.send_message(QueueUrl=self._url, MessageBody=body)
