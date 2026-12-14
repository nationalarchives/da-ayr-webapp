"""Configure AWS clients and run the shared report workload."""

from contextlib import closing
from functools import partial
from typing import Any
from uuid import uuid4

from consolidated_record_report.aws import report_sources
from consolidated_record_report.aws.report_config import load_config
from consolidated_record_report.core import (
    report_services,
    report_workload,
)
from consolidated_record_report.core.report_config import parse_scope


def run_aws_report(event: dict[str, Any]) -> dict[str, Any]:
    """Run the report with verified AWS resources and credentials."""
    scope = parse_scope(event)
    run_id = event.get("run_id") or uuid4().hex
    config = load_config()
    if not scope and config.get("allow_full_scan") is not True:
        raise ValueError("Full scans require deployment approval")
    session = report_sources.create_session(config["region"])
    report_sources.verify_account(session, config["account_id"])
    # closing() closes each client even if later setup fails; a database
    # connection's own context manager controls its transaction, not its lifetime.
    with (
        closing(
            report_sources.database_connection(session, config)
        ) as connection,
        closing(report_sources.create_search_client(session, config)) as search,
        closing(report_sources.create_s3_client(session)) as s3,
    ):
        # Bind AWS clients and options without coupling the workload to AWS.
        return report_workload.run_report(
            connection,
            {
                "original_bucket": config["original_bucket"],
                "access_copy_bucket": config["access_copy_bucket"],
            },
            scope,
            run_id,
            partial(report_services.indexed_documents, search),
            partial(
                report_services.object_inventory,
                s3,
                list_options={"ExpectedBucketOwner": config["account_id"]},
            ),
            partial(report_sources.publish, s3, config),
        )
