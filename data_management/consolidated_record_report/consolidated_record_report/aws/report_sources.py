"""AWS authentication and resource configuration for the report."""

import base64
import json
from contextlib import closing
from pathlib import Path
from typing import Any

import boto3
import psycopg2
from botocore.config import Config
from opensearchpy import AWSV4SignerAuth, OpenSearch, RequestsHttpConnection

from consolidated_record_report.aws.entrypoint_errors import (
    AccountMismatchError,
)
from consolidated_record_report.core.report_services import publish_objects

CA_FILE = "/app/rds-ca.pem"
SDK_CONFIG = Config(
    connect_timeout=10,
    read_timeout=30,
    retries={"mode": "standard", "total_max_attempts": 4},
)


def create_session(region: str) -> boto3.Session:
    return boto3.Session(region_name=region)


def verify_account(session: boto3.Session, account_id: str) -> None:
    with closing(session.client("sts", config=SDK_CONFIG)) as sts:
        if sts.get_caller_identity()["Account"] != account_id:
            raise AccountMismatchError("Report account mismatch")


def create_search_client(
    session: boto3.Session, config: dict[str, Any]
) -> OpenSearch:
    credentials = session.get_credentials()
    if credentials is None:
        raise RuntimeError("No workload credentials")
    return OpenSearch(
        hosts=[{"host": config["domain_endpoint"], "port": 443}],
        http_auth=AWSV4SignerAuth(credentials, config["region"], "es"),
        use_ssl=True,
        verify_certs=True,
        connection_class=RequestsHttpConnection,
        timeout=30,
        max_retries=0,
    )


def create_s3_client(session: boto3.Session):
    return session.client("s3", config=SDK_CONFIG)


def database_connection(
    session: boto3.Session, config: dict[str, Any]
) -> psycopg2.extensions.connection:
    with closing(session.client("rds", config=SDK_CONFIG)) as rds:
        token = rds.generate_db_auth_token(
            DBHostname=config["database_host"],
            Port=5432,
            DBUsername=config["database_user"],
        )
    connection = psycopg2.connect(
        host=config["database_host"],
        port=5432,
        dbname=config["database_name"],
        user=config["database_user"],
        password=token,
        sslmode="verify-full",
        sslrootcert=CA_FILE,
        connect_timeout=10,
        application_name="record_availability_report",
        options="-c statement_timeout=0 -c lock_timeout=5000 "
        "-c idle_in_transaction_session_timeout=0",
    )
    try:
        connection.set_session(readonly=True, isolation_level="REPEATABLE READ")
    except Exception:
        connection.close()
        raise
    return connection


def publish(s3, config: dict[str, Any], output: Path, run_id: str) -> None:
    """Upload aggregates with the summary last as the run-completion marker."""
    encryption_context = base64.b64encode(
        json.dumps({"availability-report": config["audit_name"]}).encode()
    ).decode()
    publish_objects(
        s3,
        config["report_bucket"],
        output,
        run_id,
        {
            "ExpectedBucketOwner": config["account_id"],
            "ServerSideEncryption": "aws:kms",
            "SSEKMSKeyId": config["kms_key_arn"],
            "SSEKMSEncryptionContext": encryption_context,
            "BucketKeyEnabled": False,
        },
    )
