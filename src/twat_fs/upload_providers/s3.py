# this_file: src/twat_fs/upload_providers/s3.py

"""
AWS S3 provider for file uploads.
This module provides functionality to upload files to Amazon S3 storage service.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, BinaryIO, ClassVar, cast
from urllib.parse import quote

import boto3
from botocore.config import Config
from loguru import logger

from twat_fs.upload_providers.provider_types import UploadResult
from twat_fs.upload_providers.core import NonRetryableError, redact
from twat_fs.upload_providers.simple import BaseProvider
from twat_fs.upload_providers.protocols import ProviderHelp, ProviderClient
from twat_fs.upload_providers.utils import (
    create_provider_help,
    destination_name,
    get_env_credentials,
    log_upload_attempt,
    standard_upload_wrapper,
)

# Use standardized provider help format
PROVIDER_HELP: ProviderHelp = create_provider_help(
    setup_instructions="""To use AWS S3 storage:
1. Create an AWS account if you don't have one
2. Create an S3 bucket to store your files
3. Set up AWS credentials by either:
   - Creating an IAM user and setting AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY
   - Using AWS CLI: run 'aws configure'
   - Setting up IAM roles if running on AWS infrastructure
4. Set the following environment variables:
   - AWS_S3_BUCKET: Name of your S3 bucket
   - AWS_DEFAULT_REGION: AWS region (e.g. us-east-1)
   Optional:
   - AWS_ENDPOINT_URL: Custom S3 endpoint
   - AWS_S3_PATH_STYLE: Set to 'true' for path-style endpoints
   - AWS_ROLE_ARN: ARN of role to assume""",
    dependency_info="""Additional setup needed:
1. Install the AWS SDK: pip install boto3
2. If using AWS CLI: pip install awscli
3. Configure AWS credentials using one of the methods above
4. Ensure your IAM user/role has necessary S3 permissions:
   - s3:PutObject
   - s3:GetObject
   - s3:ListBucket""",
    max_size="5 GB (single PUT)",
    retention="Permanent",
    auth_required="AWS credentials",
)


def _prevent_put_replay(request: Any, **_kwargs: Any) -> None:
    """Botocore's region redirects can bypass the configured attempt limit."""
    if request.context["retries"]["attempt"] != 1:
        msg = "Refusing to resend S3 PUT. Check the bucket region and endpoint."
        raise NonRetryableError(msg, "s3")


class S3Provider(BaseProvider):
    """Provider for AWS S3 uploads"""

    PROVIDER_HELP: ClassVar[ProviderHelp] = PROVIDER_HELP
    # provider_name will be set as an instance variable in __init__

    # Required environment variables
    REQUIRED_ENV_VARS: ClassVar[list[str]] = [
        "AWS_S3_BUCKET",
    ]

    # Optional environment variables
    OPTIONAL_ENV_VARS: ClassVar[list[str]] = [
        "AWS_DEFAULT_REGION",
        "AWS_ENDPOINT_URL",
        "AWS_S3_PATH_STYLE",
        "AWS_ROLE_ARN",
        "AWS_WEB_IDENTITY_TOKEN_FILE",
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
    ]

    def __init__(self, credentials: dict[str, Any]) -> None:
        """
        Initialize the S3 provider with credentials.

        Args:
            credentials: Dictionary containing S3 credentials and configuration
        """
        self.provider_name = "s3"
        self.credentials = credentials
        self.client = self._create_client()

    def _create_client(self) -> Any:
        """
        Create and return an S3 client using boto3.

        Returns:
            boto3.client: Configured S3 client

        Raises:
            NonRetryableError: If client creation fails
        """
        client_kwargs: dict[str, Any] = {}
        if self.credentials.get("AWS_DEFAULT_REGION"):
            client_kwargs["region_name"] = self.credentials["AWS_DEFAULT_REGION"]
        # Add credentials if provided
        if self.credentials.get("AWS_ACCESS_KEY_ID"):
            client_kwargs["aws_access_key_id"] = self.credentials["AWS_ACCESS_KEY_ID"]
        if self.credentials.get("AWS_SECRET_ACCESS_KEY"):
            client_kwargs["aws_secret_access_key"] = self.credentials["AWS_SECRET_ACCESS_KEY"]
        if self.credentials.get("AWS_SESSION_TOKEN"):
            client_kwargs["aws_session_token"] = self.credentials["AWS_SESSION_TOKEN"]

        try:
            # Explicit keys win over web identity. Without either, boto3 uses its normal credential chain.
            role = self.credentials.get("AWS_ROLE_ARN")
            if role and not self.credentials.get("AWS_WEB_IDENTITY_TOKEN_FILE"):
                sts = boto3.client("sts", **client_kwargs)
                temporary = sts.assume_role(RoleArn=role, RoleSessionName="twat-fs")["Credentials"]
                client_kwargs.update(
                    aws_access_key_id=temporary["AccessKeyId"],
                    aws_secret_access_key=temporary["SecretAccessKey"],
                    aws_session_token=temporary["SessionToken"],
                )
            if self.credentials.get("AWS_ENDPOINT_URL"):
                client_kwargs["endpoint_url"] = self.credentials["AWS_ENDPOINT_URL"]
            path_style = self.credentials.get("AWS_S3_PATH_STYLE", "").lower() == "true"
            client_kwargs["config"] = Config(
                retries={"total_max_attempts": 1}, s3={"addressing_style": "path"} if path_style else None
            )
            client = boto3.client("s3", **client_kwargs)
            client.meta.events.register_first("request-created.s3.PutObject", _prevent_put_replay)
            return client
        except Exception as e:
            msg = f"Failed to create S3 client: {redact(e)}"
            raise NonRetryableError(msg, self.provider_name) from None

    def _get_s3_url(self, key: str) -> str:
        """
        Generate the URL for an uploaded file.

        Args:
            key: S3 object key

        Returns:
            str: URL to the uploaded file
        """
        bucket = self.credentials["AWS_S3_BUCKET"]
        key = quote(key)
        if endpoint_url := self.credentials.get("AWS_ENDPOINT_URL"):
            return f"{endpoint_url.rstrip('/')}/{bucket}/{key}"
        else:
            region = self.credentials.get("AWS_DEFAULT_REGION", "us-east-1")
            return f"https://s3.{region}.amazonaws.com/{bucket}/{key}"

    def upload_file_impl(
        self,
        file: BinaryIO,
        remote_path: str | Path | None = None,
        *,
        unique: bool = False,
        force: bool = False,
    ) -> UploadResult:
        """Write a single object, requiring the key to be unused unless explicitly forced."""
        key = destination_name(file.name, remote_path, unique)
        bucket = self.credentials["AWS_S3_BUCKET"]
        condition = {} if force is True else {"IfNoneMatch": "*"}
        file.seek(0)
        try:
            self.client.put_object(Bucket=bucket, Key=key, Body=file, **condition)
        except Exception as e:
            msg = f"S3 upload failed: {redact(e)}"
            if condition:
                msg += " (create-only using IfNoneMatch. Only force=True permits an unconditional write.)"
            raise NonRetryableError(msg, self.provider_name) from None

        url = self._get_s3_url(key)
        log_upload_attempt(provider_name=self.provider_name, file_path=file.name, success=True)
        return UploadResult(
            url=url,
            metadata={"provider": self.provider_name, "success": True, "bucket": bucket, "key": key, "raw_url": url},
        )

    @classmethod
    def get_credentials(cls) -> dict[str, Any] | None:
        """
        Get S3 credentials from environment variables.

        Returns:
            Optional[Dict[str, Any]]: Credentials dictionary or None if required vars missing
        """
        # Use get_env_credentials utility
        creds = get_env_credentials(cls.REQUIRED_ENV_VARS, cls.OPTIONAL_ENV_VARS)
        if not creds:
            return None

        return creds

    @classmethod
    def get_provider(cls) -> ProviderClient | None:
        """
        Initialize and return an S3 provider if credentials are available.

        Returns:
            Optional[ProviderClient]: Provider instance or None if initialization fails
        """
        try:
            credentials = cls.get_credentials()
            if not credentials:
                return None

            provider = cls(credentials)

            # Test the client by listing buckets
            try:
                provider.client.list_buckets()
                return cast(ProviderClient, provider)
            except Exception as e:
                logger.warning(f"Failed to validate S3 client: {redact(e)}")
                return None

        except Exception as e:
            logger.error(f"Error initializing S3 provider: {redact(e)}")
            return None


# Module-level functions to implement the Provider protocol
def get_credentials() -> dict[str, Any] | None:
    """Get S3 credentials from environment variables."""
    return S3Provider.get_credentials()


def get_provider() -> ProviderClient | None:
    """Initialize and return an S3 provider if credentials are available."""
    return S3Provider.get_provider()


def upload_file(
    local_path: str | Path,
    remote_path: str | Path | None = None,
    *,
    unique: bool = False,
    force: bool = False,
    upload_path: str | None = None,
    **kwargs: Any,
) -> UploadResult:
    """
    Upload a file to AWS S3 and return its URL.

    Args:
        local_path: Path to the file to upload
        remote_path: Exact S3 key, or a prefix ending in / to append the local name
        unique: Append a random suffix before the extension
        force: Allow an existing object to be replaced
        upload_path: Custom base upload path (ignored for S3)
        **kwargs: Additional arguments

    Returns:
        UploadResult: URL of the uploaded file

    Raises:
        FileNotFoundError: If the file doesn't exist
        ValueError: If the path is not a file
        PermissionError: If the file can't be read
        RuntimeError: If the upload fails
    """
    return standard_upload_wrapper(
        get_provider(),
        "s3",
        local_path,
        remote_path,
        unique=unique,
        force=force,
        upload_path=upload_path,
        **kwargs,
    )
