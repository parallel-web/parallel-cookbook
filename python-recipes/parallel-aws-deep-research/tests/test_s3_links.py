"""Pre-signed report links must be SigV4 on the bucket's regional endpoint.

The default boto3 client signs for the global s3.amazonaws.com host, which S3
redirects for a newly created bucket outside us-east-1, so the link fails.
"""

from urllib.parse import parse_qs, urlparse

import pytest

from app import config


@pytest.mark.parametrize("region", ["us-east-2", "us-east-1", "eu-west-1"])
def test_presigned_links_are_regional_sigv4(env, monkeypatch, region) -> None:
    monkeypatch.setenv("AWS_REGION", region)
    config.s3.cache_clear()
    try:
        url = config.s3().generate_presigned_url(
            "get_object", Params={"Bucket": "reports-test", "Key": "reports/rsch_1/report.md"}, ExpiresIn=60
        )
    finally:
        config.s3.cache_clear()

    parsed = urlparse(url)
    query = parse_qs(parsed.query)
    assert parsed.netloc == f"reports-test.s3.{region}.amazonaws.com"
    assert query["X-Amz-Algorithm"] == ["AWS4-HMAC-SHA256"]
    assert f"/{region}/s3/aws4_request" in query["X-Amz-Credential"][0]
