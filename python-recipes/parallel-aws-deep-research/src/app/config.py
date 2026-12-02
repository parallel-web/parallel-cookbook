"""Shared settings and lazily created clients.

Every Lambda in this recipe imports from here. Clients are created on first use
and cached for the lifetime of the execution environment, so a warm Lambda
reuses its boto3 and Parallel connections across invocations.
"""

from __future__ import annotations

import json
import logging
import os
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

import boto3
from botocore.config import Config
from parallel import Parallel

logger = logging.getLogger("parallel_aws_deep_research")
logger.setLevel(os.environ.get("LOG_LEVEL", "INFO"))

# Task run statuses after which Parallel sends no further updates.
TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})

# Processors accepted by POST /research. Deep Research is optimized for the
# pro and ultra families; the cheaper tiers are kept for quick smoke tests.
ALLOWED_PROCESSORS = frozenset(
    {
        "lite",
        "lite-fast",
        "base",
        "base-fast",
        "core",
        "core-fast",
        "pro",
        "pro-fast",
        "ultra",
        "ultra-fast",
        "ultra2x",
        "ultra2x-fast",
        "ultra4x",
        "ultra4x-fast",
        "ultra8x",
        "ultra8x-fast",
    }
)

MAX_TOPIC_CHARS = 4000


def default_processor() -> str:
    return os.environ.get("DEFAULT_PROCESSOR", "pro-fast")


def utc_now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@lru_cache(maxsize=1)
def secrets() -> dict[str, str]:
    """Read the recipe's secret bundle from AWS Secrets Manager (once per container)."""
    response = boto3.client("secretsmanager").get_secret_value(SecretId=os.environ["SECRET_ARN"])
    return json.loads(response["SecretString"])


@lru_cache(maxsize=1)
def table() -> Any:
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])


@lru_cache(maxsize=1)
def stepfunctions() -> Any:
    return boto3.client("stepfunctions")


@lru_cache(maxsize=1)
def s3() -> Any:
    """S3 client whose pre-signed links work right after the bucket is created.

    By default boto3 signs links for the global ``s3.amazonaws.com`` host. Outside
    us-east-1, S3 redirects requests for a new bucket from that host for a while,
    which breaks the signature, and some SDK versions also fall back to SigV2,
    which newer regions reject. Pinning SigV4 and the regional endpoint avoids both.
    """
    region = os.environ.get("AWS_REGION") or os.environ.get("AWS_DEFAULT_REGION") or "us-east-1"
    return boto3.client(
        "s3",
        region_name=region,
        endpoint_url=f"https://s3.{region}.amazonaws.com",
        config=Config(signature_version="s3v4", s3={"addressing_style": "virtual"}),
    )


@lru_cache(maxsize=1)
def parallel_client() -> Parallel:
    # Every call this recipe makes returns quickly (create, retrieve, and result
    # on an already-completed run), so a short timeout keeps Lambdas snappy.
    return Parallel(api_key=secrets()["PARALLEL_API_KEY"], timeout=30.0, max_retries=2)
