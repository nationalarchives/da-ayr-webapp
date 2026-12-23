import errno
import json
import re
import socket
import sqlite3
import sys
from contextlib import contextmanager, nullcontext
from unittest.mock import MagicMock, Mock

import pytest
from botocore.exceptions import ClientError
from consolidated_record_report.aws import (
    entrypoint_errors,
    report_task,
)
from consolidated_record_report.aws import (
    lambda_function as handler,
)
from consolidated_record_report.aws import (
    report_config as aws_config,
)
from consolidated_record_report.aws import (
    report_runner as report,
)
from consolidated_record_report.aws import (
    report_sources as sources,
)
from consolidated_record_report.core import (
    report_config,
    report_services,
    report_workload,
)
from consolidated_record_report.core import (
    report_reconciliation as reconciliation,
)
from consolidated_record_report.core.report_errors import (
    DuplicateRecordError,
    IndexResponseError,
    InventoryError,
    ObservationError,
)
from opensearchpy import TransportError

FILE_ID = "11111111-1111-4111-8111-111111111111"
OTHER_ID = "22222222-2222-4222-8222-222222222222"


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("Tests must not access the network")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket.socket, "connect_ex", blocked)
    monkeypatch.setenv("AWS_EC2_METADATA_DISABLED", "true")
    monkeypatch.setenv("AWS_SHARED_CREDENTIALS_FILE", "/dev/null")
    monkeypatch.setenv("AWS_CONFIG_FILE", "/dev/null")


@pytest.fixture
def config(monkeypatch):
    value = {
        "account_id": "123456789012",
        "region": "eu-west-2",
        "domain_endpoint": "example.eu-west-2.es.amazonaws.com",
        "original_bucket": "synthetic-originals",
        "access_copy_bucket": "synthetic-copies",
        "database_host": "proxy.proxy-abc.eu-west-2.rds.amazonaws.com",
        "database_name": "ayr",
        "database_user": "ayr_web_app",
        "report_bucket": "synthetic-reports",
        "kms_key_arn": "arn:aws:kms:eu-west-2:123456789012:key/example",
        "audit_name": "int-opensearch-indexer-skipped-failed-report-lambda",
        "allow_full_scan": False,
    }
    monkeypatch.setenv("REPORT_CONFIG", json.dumps(value))
    return value


@pytest.fixture
def context():
    return Mock()


@pytest.fixture
def runtime(monkeypatch, config):
    session = Mock()
    clients = {}
    for service in ("sts", "rds", "s3"):
        clients[service] = Mock()
    clients["sts"].get_caller_identity.return_value = {
        "Account": config["account_id"]
    }
    clients["rds"].generate_db_auth_token.return_value = "synthetic-token"
    session.client.side_effect = lambda name, **kwargs: clients[name]
    clients["s3"].get_paginator.return_value.paginate.return_value = []
    monkeypatch.setattr(sources.boto3, "Session", Mock(return_value=session))
    connection = MagicMock()
    cursor = connection.cursor.return_value.__enter__.return_value
    cursor.__iter__.return_value = iter([])
    cursor.fetchone.return_value = (True,)
    monkeypatch.setattr(
        sources.psycopg2, "connect", Mock(return_value=connection)
    )
    search = Mock()
    monkeypatch.setattr(sources, "OpenSearch", Mock(return_value=search))
    monkeypatch.setattr(sources, "AWSV4SignerAuth", Mock())
    return session, clients, connection, cursor, search


@pytest.mark.parametrize(
    "event",
    [
        None,
        [],
        {"command": []},
        {"consignment": None},
        {"consignment": "../x"},
        {"consignment": "x" * 101},
        {"allow_full_scan": True},
        {"run_id": "../bad"},
        {"run_id": 123},
    ],
)
def test_invalid_scope_rejected(event):
    with pytest.raises(ValueError):
        report_config.parse_scope(event)


def test_full_scan_rejected_before_credentials_or_sources(config, monkeypatch):
    session = Mock()
    monkeypatch.setattr(sources.boto3, "Session", session)
    with pytest.raises(ValueError):
        report.run_aws_report({})
    session.assert_not_called()


@pytest.mark.parametrize(
    "field,value",
    [
        ("domain_endpoint", "http://example"),
        ("database_user", "other_user"),
        ("database_user", "availability_audit"),
        ("database_host", "untrusted.example"),
        ("allow_full_scan", "true"),
        ("account_id", "not-an-account"),
    ],
)
def test_invalid_deployment_bindings_rejected(
    config, monkeypatch, field, value
):
    config[field] = value
    monkeypatch.setenv("REPORT_CONFIG", json.dumps(config))
    with pytest.raises(ValueError):
        aws_config.load_config()


@pytest.mark.parametrize(
    "response",
    [
        [],
        {},
        {"docs": []},
        {"docs": ["invalid"]},
        {"docs": [{"_id": FILE_ID, "error": "sensitive"}]},
        {"docs": [{"_id": FILE_ID, "found": "false"}]},
        {"docs": [{"_id": OTHER_ID, "found": False}]},
        {"docs": [{"_id": FILE_ID, "found": True}]},
    ],
)
def test_bad_lookup_never_becomes_absence(response):
    search = Mock()
    search.mget.return_value = response
    with pytest.raises(RuntimeError):
        report_services.indexed_documents(search, [FILE_ID])


def test_empty_source_is_still_indexed():
    search = Mock()
    search.mget.return_value = {
        "docs": [{"_id": FILE_ID, "found": True, "_source": {}}]
    }
    assert report_services.indexed_documents(search, [FILE_ID]) == {FILE_ID: {}}


def test_index_retries_transient_errors_with_backoff(monkeypatch):
    search = Mock()
    search.mget.side_effect = [
        TransportError(429, "busy"),
        {"docs": [{"_id": FILE_ID, "found": False}]},
    ]
    sleep = Mock()
    monkeypatch.setattr(report_services.time, "sleep", sleep)
    assert report_services.indexed_documents(search, [FILE_ID]) == {
        FILE_ID: None
    }
    assert search.mget.call_count == 2
    sleep.assert_called_once()


def test_index_does_not_retry_access_errors(monkeypatch):
    search = Mock()
    search.mget.side_effect = TransportError(403, "denied")
    sleep = Mock()
    monkeypatch.setattr(report_services.time, "sleep", sleep)
    with pytest.raises(TransportError):
        report_services.indexed_documents(search, [FILE_ID])
    assert search.mget.call_count == 1
    sleep.assert_not_called()


def test_duplicate_lookup_results_fail():
    search = Mock()
    search.mget.return_value = {"docs": [{"_id": FILE_ID, "found": False}] * 2}
    with pytest.raises(RuntimeError):
        report_services.indexed_documents(search, [FILE_ID, OTHER_ID])


def test_inventory_pagination_and_owner(config):
    client = Mock()
    client.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": "TDR-1/a", "Size": 10}]},
        {"Contents": [{"Key": "TDR-1/b", "Size": 0}]},
    ]
    with report_services.object_inventory(
        client,
        "originals",
        "TDR-1",
        {"ExpectedBucketOwner": config["account_id"]},
    ) as inventory:
        assert inventory.get("TDR-1/a") == 10
        assert inventory.get("TDR-1/b") == 0
        assert inventory.get("TDR-1/missing") is None
    assert (
        client.get_paginator.return_value.paginate.call_args.kwargs[
            "ExpectedBucketOwner"
        ]
        == config["account_id"]
    )


def test_large_inventory_and_duplicate_detection(config):
    client = Mock()
    client.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": f"TDR-1/{i}", "Size": i} for i in range(100_001)]}
    ]
    with report_services.object_inventory(
        client,
        "originals",
        "TDR-1",
        {"ExpectedBucketOwner": config["account_id"]},
    ) as inventory:
        assert inventory.get("TDR-1/100000") == 100_000
    client.get_paginator.return_value.paginate.return_value = [
        {"Contents": [{"Key": "TDR-1/a", "Size": 1}]},
        {"Contents": [{"Key": "TDR-1/a", "Size": 2}]},
    ]
    with pytest.raises(RuntimeError, match="Duplicate"):
        with report_services.object_inventory(
            client,
            "originals",
            "TDR-1",
            {"ExpectedBucketOwner": config["account_id"]},
        ):
            pass


def test_report_processes_more_than_one_million_records(config, tmp_path):
    rows = ((str(i), None, None) for i in range(1_000_001))
    result = reconciliation.reconciled_rows(
        rows,
        config,
        lambda ids: dict.fromkeys(ids),
        lambda bucket, consignment: nullcontext({}),
    )
    summary = report_workload.write_report(
        result, tmp_path / "report", scope_type="all_files"
    )
    assert summary["totals"]["database_files"] == 1_000_001
    unknown = [
        row
        for row in summary["breakdowns"]
        if row["dimension"] == "original_size" and row["state"] == "unknown"
    ]
    assert unknown[0]["count"] == 1_000_001


def test_only_aggregate_files_uploaded_completion_last(config, tmp_path):
    for name in ("counts.csv", "summary.json", "records.csv"):
        (tmp_path / name).write_text("{}")
    s3 = Mock()
    sources.publish(s3, config, tmp_path, "run-id")
    calls = s3.put_object.call_args_list
    assert [call.kwargs["Key"] for call in calls] == [
        "runs/run-id/counts.csv",
        "runs/run-id/summary.json",
    ]
    assert all(call.kwargs["BucketKeyEnabled"] is False for call in calls)
    assert all(
        call.kwargs["SSEKMSKeyId"] == config["kms_key_arn"] for call in calls
    )
    assert all(
        call.kwargs["ExpectedBucketOwner"] == config["account_id"]
        for call in calls
    )
    s3.reset_mock()
    s3.put_object.side_effect = RuntimeError("sensitive")
    with pytest.raises(RuntimeError):
        sources.publish(s3, config, tmp_path, "run-id")
    assert s3.put_object.call_count == 1


def test_summary_failure_is_propagated_after_counts_upload(config, tmp_path):
    for name in ("counts.csv", "summary.json"):
        (tmp_path / name).write_text("{}")
    s3 = Mock()
    s3.put_object.side_effect = [None, RuntimeError("summary upload failed")]
    with pytest.raises(RuntimeError, match="summary upload failed"):
        sources.publish(s3, config, tmp_path, "run-id")
    assert [call.kwargs["Key"] for call in s3.put_object.call_args_list] == [
        "runs/run-id/counts.csv",
        "runs/run-id/summary.json",
    ]


def test_run_empty_scoped_database_tls_readonly_and_safe_outputs(
    runtime, config
):
    _, clients, connection, cursor, _ = runtime
    result = report.run_aws_report({"consignment": "TDR-1"})
    assert re.fullmatch(r"[a-f0-9]{32}", result["run_id"])
    assert result["totals"]["database_files"] == 0
    args = sources.psycopg2.connect.call_args.kwargs
    assert args["sslmode"] == "verify-full"
    assert args["sslrootcert"] == sources.CA_FILE
    assert args["user"] == "ayr_web_app"
    assert "statement_timeout=0" in args["options"]
    assert "idle_in_transaction_session_timeout=0" in args["options"]
    clients["rds"].generate_db_auth_token.assert_called_once_with(
        DBHostname=config["database_host"],
        Port=5432,
        DBUsername="ayr_web_app",
    )
    assert (
        args["password"] == clients["rds"].generate_db_auth_token.return_value
    )
    connection.set_session.assert_called_once_with(
        readonly=True, isolation_level="REPEATABLE READ"
    )
    assert cursor.execute.call_args.args[1] == ("TDR-1",)
    assert "LEFT JOIN" in cursor.execute.call_args.args[0]
    connection.close.assert_called_once()
    connection.rollback.assert_called_once()
    clients["sts"].close.assert_called_once()
    clients["rds"].close.assert_called_once()
    clients["s3"].close.assert_called_once()
    assert clients["s3"].put_object.call_count == 2
    assert all(
        call.kwargs["IfNoneMatch"] == "*"
        for call in clients["s3"].put_object.call_args_list
    )


def test_unknown_consignment_does_not_publish(runtime):
    _, clients, _, cursor, _ = runtime
    cursor.fetchone.return_value = (False,)

    with pytest.raises(ValueError, match="Consignment not found"):
        report.run_aws_report({"consignment": "TDR-missing"})

    clients["s3"].put_object.assert_not_called()


def test_existing_run_id_does_not_publish_completion_marker(runtime):
    _, clients, _, _, _ = runtime
    clients["s3"].put_object.side_effect = ClientError(
        {"Error": {"Code": "PreconditionFailed", "Message": "existing object"}},
        "PutObject",
    )
    with pytest.raises(ClientError):
        report.run_aws_report({"consignment": "TDR-1", "run_id": "a" * 32})
    assert clients["s3"].put_object.call_count == 1
    assert clients["s3"].put_object.call_args.kwargs["IfNoneMatch"] == "*"


def test_full_scan_requires_explicit_deployment_enablement(
    runtime, config, monkeypatch
):
    config["allow_full_scan"] = True
    monkeypatch.setenv("REPORT_CONFIG", json.dumps(config))
    report.run_aws_report({})
    assert runtime[3].execute.call_args.args[1] == ()


def test_wrong_account_stops_before_database(runtime):
    runtime[1]["sts"].get_caller_identity.return_value = {
        "Account": "999999999999"
    }
    with pytest.raises(RuntimeError):
        report.run_aws_report({"consignment": "TDR-1"})
    sources.psycopg2.connect.assert_not_called()


def test_classifies_absent_index_copy_and_failed_text_without_exporting_ids(
    runtime, config
):
    _, clients, _, cursor, search = runtime
    cursor.__iter__.return_value = iter(
        [
            (FILE_ID, "TDR-1", "fmt/412"),
            (OTHER_ID, "TDR-1", "fmt/20"),
        ]
    )
    clients["s3"].get_paginator.return_value.paginate.side_effect = [
        [{"Contents": [{"Key": f"TDR-1/{OTHER_ID}", "Size": 10}]}],
        [],
    ]
    search.mget.return_value = {
        "docs": [
            {"_id": FILE_ID, "found": False},
            {
                "_id": OTHER_ID,
                "found": True,
                "_source": {
                    "text_extraction_status": "FAILED",
                    "content": "",
                    "file_puid": "fmt/20",
                },
            },
        ]
    }
    uploaded = {}

    def capture(**kwargs):
        uploaded[kwargs["Key"].rsplit("/", 1)[1]] = (
            kwargs["Body"].read().decode()
        )

    clients["s3"].put_object.side_effect = capture
    result = report.run_aws_report({"consignment": "TDR-1"})
    assert result["totals"]["database_files"] == 2
    assert result["totals"]["not_indexed"] == 1
    search.mget.assert_called_once_with(
        index="documents",
        body={"ids": [FILE_ID, OTHER_ID]},
        _source_includes=["text_extraction_status", "content", "file_puid"],
    )
    paginator_calls = clients[
        "s3"
    ].get_paginator.return_value.paginate.call_args_list
    assert [call.kwargs["Bucket"] for call in paginator_calls] == [
        "synthetic-originals",
        "synthetic-copies",
    ]
    assert all(call.kwargs["Prefix"] == "TDR-1/" for call in paginator_calls)
    assert all(
        call.kwargs["ExpectedBucketOwner"] == config["account_id"]
        for call in paginator_calls
    )
    assert FILE_ID not in str(uploaded)
    assert OTHER_ID not in str(uploaded)
    assert "TDR-1" not in str(uploaded)
    assert (
        json.loads(uploaded["summary.json"])["scope"]["type"]
        == "single_consignment"
    )
    assert "cause_unknown" in uploaded["counts.csv"]
    groups = {
        item["state"]: item["count"]
        for item in json.loads(uploaded["summary.json"])["breakdowns"]
        if item["dimension"] == "original_size"
    }
    assert groups["1 to 999 bytes"] == 1
    assert groups["missing"] == 1
    assert groups["unknown"] == 0


def test_source_error_cleans_scratch_and_closes_connections(
    runtime, monkeypatch, tmp_path
):
    _, clients, connection, cursor, search = runtime
    cursor.__iter__.return_value = iter([(FILE_ID, "TDR-1", None)])
    search.mget.side_effect = RuntimeError("sensitive source exception")
    real_temp = report_workload.tempfile.TemporaryDirectory
    monkeypatch.setattr(
        report_workload.tempfile,
        "TemporaryDirectory",
        lambda **kwargs: real_temp(dir=tmp_path, **kwargs),
    )
    with pytest.raises(RuntimeError):
        report.run_aws_report({"consignment": "TDR-1"})
    assert list(tmp_path.iterdir()) == []
    clients["s3"].put_object.assert_not_called()
    connection.close.assert_called_once()
    search.close.assert_called_once()


def test_database_setup_failure_closes_connection(runtime, config):
    session, _, connection, _, _ = runtime
    connection.set_session.side_effect = RuntimeError("synthetic setup error")
    with pytest.raises(RuntimeError):
        sources.database_connection(session, config)
    connection.close.assert_called_once()


@pytest.mark.parametrize("failing_client", ["search", "s3"])
def test_client_setup_failure_closes_previously_opened_clients(
    runtime, monkeypatch, failing_client
):
    _, clients, connection, _, search = runtime
    factory = (
        "create_search_client"
        if failing_client == "search"
        else "create_s3_client"
    )
    monkeypatch.setattr(
        sources, factory, Mock(side_effect=RuntimeError("setup failed"))
    )
    with pytest.raises(RuntimeError, match="setup failed"):
        report.run_aws_report({"consignment": "TDR-1"})
    connection.close.assert_called_once()
    if failing_client == "s3":
        search.close.assert_called_once()
    clients["s3"].close.assert_not_called()


def test_duplicate_database_records_across_batches_fail(config):
    rows = [(str(i), "TDR-1", None) for i in range(reconciliation.BATCH_SIZE)]
    rows.append((rows[-1][0], "TDR-1", None))
    with pytest.raises(DuplicateRecordError):
        list(
            reconciliation.reconciled_rows(
                rows,
                config,
                lambda ids: dict.fromkeys(ids),
                lambda bucket, consignment: nullcontext({}),
            )
        )


def test_second_inventory_failure_closes_first(config):
    closed = []

    @contextmanager
    def inventory(bucket, consignment):
        if bucket == config["access_copy_bucket"]:
            raise RuntimeError("inventory setup failed")
        try:
            yield {}
        finally:
            closed.append(bucket)

    with pytest.raises(RuntimeError, match="inventory setup failed"):
        list(
            reconciliation.reconciled_rows(
                [(FILE_ID, "TDR-1", None)],
                config,
                lambda ids: dict.fromkeys(ids),
                inventory,
            )
        )
    assert closed == [config["original_bucket"]]


def test_launcher_starts_task_with_fixed_configuration(monkeypatch, context):
    config = {
        "region": "eu-west-2",
        "cluster": "cluster",
        "task_definition": "task",
        "subnets": ["subnet"],
        "security_groups": ["sg"],
        "container_name": "record-report",
        "allow_full_scan": False,
    }
    monkeypatch.setenv("REPORT_LAUNCH_CONFIG", json.dumps(config))
    client = Mock()
    client.run_task.return_value = {
        "tasks": [{"taskArn": "task-arn"}],
        "failures": [],
    }
    monkeypatch.setattr(handler.boto3, "client", Mock(return_value=client))
    result = handler.lambda_handler({"consignment": "TDR-1"}, context)
    assert re.fullmatch(r"[a-f0-9]{32}", result["run_id"])
    assert result["task_arn"] == "task-arn"
    args = client.run_task.call_args.kwargs
    assert args["taskDefinition"] == "task"
    assert args["startedBy"] == result["run_id"]
    assert args["overrides"] == {
        "containerOverrides": [
            {
                "name": "record-report",
                "command": [
                    "--run-id",
                    result["run_id"],
                    "--consignment",
                    "TDR-1",
                ],
            }
        ]
    }
    client.close.assert_called_once()
    with pytest.raises(RuntimeError, match="launch failed"):
        handler.lambda_handler({"run_id": "a" * 32}, context)
    with pytest.raises(RuntimeError, match="launch failed"):
        handler.lambda_handler({}, context)
    assert client.run_task.call_count == 1


def test_full_scan_scope_is_explicit(runtime, config, monkeypatch):
    config["allow_full_scan"] = True
    monkeypatch.setenv("REPORT_CONFIG", json.dumps(config))
    uploaded = {}
    runtime[1]["s3"].put_object.side_effect = lambda **kwargs: uploaded.update(
        {kwargs["Key"].rsplit("/", 1)[1]: kwargs["Body"].read().decode()}
    )
    report.run_aws_report({})
    summary = json.loads(uploaded["summary.json"])
    assert summary["scope"]["type"] == "all_files"
    assert re.fullmatch(r"[a-f0-9]{40}", summary["webapp_policy_commit"])


@pytest.mark.parametrize(
    "error,category",
    [
        (ValueError("private"), "invalid_request_or_configuration"),
        (ObservationError("private"), "invalid_source_observation"),
        (DuplicateRecordError("private"), "duplicate_database_record"),
        (IndexResponseError("private"), "invalid_index_response"),
        (InventoryError("private"), "invalid_object_inventory"),
        (
            entrypoint_errors.AccountMismatchError("private"),
            "aws_account_mismatch",
        ),
        (entrypoint_errors.TaskLaunchError("private"), "task_launch_failed"),
        (OSError(errno.ENOSPC, "private"), "temporary_storage_full"),
        (sqlite3.OperationalError("private"), "temporary_inventory_error"),
        (sources.psycopg2.OperationalError("private"), "database_error"),
        (TransportError(403, "private"), "opensearch_access_denied"),
        (TransportError(429, "private"), "opensearch_throttled"),
        (
            ClientError(
                {"Error": {"Code": "AccessDenied", "Message": "private"}},
                "PutObject",
            ),
            "aws_access_denied",
        ),
        (
            ClientError(
                {"Error": {"Code": "PreconditionFailed", "Message": "private"}},
                "PutObject",
            ),
            "report_output_conflict",
        ),
        (
            ClientError(
                {"Error": {"Code": "SlowDown", "Message": "private"}},
                "ListObjectsV2",
            ),
            "aws_throttled",
        ),
        (RuntimeError("private"), "unexpected_error"),
    ],
)
def test_failure_categories_do_not_expose_exception(error, category):
    assert entrypoint_errors.error_category(error) == category


def test_full_sqlite_inventory_is_classified(tmp_path):
    with sqlite3.connect(tmp_path / "limited.sqlite") as db:
        db.execute("CREATE TABLE inventory (content BLOB)")
        db.execute("PRAGMA max_page_count = 2")
        with pytest.raises(sqlite3.OperationalError) as error:
            db.execute("INSERT INTO inventory VALUES (?)", (bytes(100_000),))
    assert (
        entrypoint_errors.error_category(error.value)
        == "temporary_storage_full"
    )


def test_launcher_failure_is_sanitized(monkeypatch, context, caplog):
    monkeypatch.setenv(
        "REPORT_LAUNCH_CONFIG",
        json.dumps(
            {
                "region": "eu-west-2",
                "cluster": "cluster",
                "task_definition": "task",
                "subnets": ["subnet"],
                "security_groups": ["sg"],
                "container_name": "record-report",
                "allow_full_scan": True,
            }
        ),
    )
    client = Mock()
    client.run_task.side_effect = RuntimeError("secret-record")
    monkeypatch.setattr(handler.boto3, "client", Mock(return_value=client))
    with pytest.raises(RuntimeError, match="launch failed"):
        handler.lambda_handler({}, context)
    assert "secret-record" not in caplog.text
    client.close.assert_called_once()


def test_launcher_logs_safe_category_when_ecs_does_not_start_task(
    monkeypatch, context, caplog
):
    monkeypatch.setenv(
        "REPORT_LAUNCH_CONFIG",
        json.dumps(
            {
                "region": "eu-west-2",
                "cluster": "cluster",
                "task_definition": "task",
                "subnets": ["subnet"],
                "security_groups": ["sg"],
                "container_name": "record-report",
                "allow_full_scan": True,
            }
        ),
    )
    client = Mock()
    client.run_task.return_value = {
        "tasks": [],
        "failures": [{"reason": "private"}],
    }
    monkeypatch.setattr(handler.boto3, "client", Mock(return_value=client))
    with pytest.raises(RuntimeError, match="launch failed"):
        handler.lambda_handler({}, context)
    assert "category=task_launch_failed" in caplog.text
    assert "private" not in caplog.text
    client.close.assert_called_once()


def test_task_entrypoint_runs_report(monkeypatch):
    runner = Mock(return_value={"run_id": "a" * 32})
    monkeypatch.setattr(report, "run_aws_report", runner)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "report_task",
            "--run-id",
            "a" * 32,
            "--consignment",
            "TDR-1",
        ],
    )
    report_task.main()
    runner.assert_called_once_with({"run_id": "a" * 32, "consignment": "TDR-1"})


def test_task_entrypoint_runs_shared_workload_with_aws_bindings(
    runtime, config, monkeypatch
):
    _, clients, _, cursor, search = runtime
    cursor.__iter__.return_value = iter([(FILE_ID, "TDR-1", None)])
    search.mget.return_value = {"docs": [{"_id": FILE_ID, "found": False}]}
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "report_task",
            "--run-id",
            "a" * 32,
            "--consignment",
            "TDR-1",
        ],
    )
    report_task.main()
    search.mget.assert_called_once()
    calls = clients["s3"].get_paginator.return_value.paginate.call_args_list
    assert len(calls) == 2
    assert all(
        call.kwargs["ExpectedBucketOwner"] == config["account_id"]
        for call in calls
    )
    uploads = clients["s3"].put_object.call_args_list
    assert [call.kwargs["Key"] for call in uploads] == [
        f"runs/{'a' * 32}/counts.csv",
        f"runs/{'a' * 32}/summary.json",
    ]
    assert all(
        call.kwargs["SSEKMSKeyId"] == config["kms_key_arn"] for call in uploads
    )


def test_task_entrypoint_exits_nonzero_on_failure(monkeypatch, caplog):
    monkeypatch.setattr(
        report,
        "run_aws_report",
        Mock(side_effect=RuntimeError("secret-record")),
    )
    monkeypatch.setattr(sys, "argv", ["report_task", "--run-id", "a" * 32])
    with pytest.raises(SystemExit) as failure:
        report_task.main()
    assert failure.value.code == 1
    assert "secret-record" not in caplog.text


def test_task_logs_safe_category_for_incomplete_index(
    runtime, monkeypatch, caplog
):
    _, _, _, cursor, search = runtime
    cursor.__iter__.return_value = iter([(FILE_ID, "TDR-1", None)])
    search.mget.return_value = {"docs": []}
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "report_task",
            "--run-id",
            "a" * 32,
            "--consignment",
            "TDR-1",
        ],
    )
    with pytest.raises(SystemExit) as failure:
        report_task.main()
    assert failure.value.code == 1
    assert "category=invalid_index_response" in caplog.text
    assert FILE_ID not in caplog.text
    assert "TDR-1" not in caplog.text


def test_absent_consignment_metadata_is_not_dropped(config):
    search, s3 = Mock(), Mock()
    search.mget.return_value = {"docs": [{"_id": FILE_ID, "found": False}]}
    rows = list(
        reconciliation.reconciled_rows(
            [(FILE_ID, None, None)],
            config,
            lambda ids: report_services.indexed_documents(search, ids),
            lambda bucket, consignment: report_services.object_inventory(
                s3,
                bucket,
                consignment,
                {"ExpectedBucketOwner": config["account_id"]},
            ),
        )
    )
    assert len(rows) == 1
    assert rows[0].document is None
    assert rows[0].storage_unknown
    assert rows[0].original_size is None
    assert rows[0].copy_size is None
    s3.get_paginator.assert_not_called()


def test_unknown_original_size_is_published_without_counting_missing(
    runtime, config, monkeypatch
):
    config["allow_full_scan"] = True
    monkeypatch.setenv("REPORT_CONFIG", json.dumps(config))
    _, clients, _, cursor, search = runtime
    cursor.__iter__.return_value = iter([(FILE_ID, None, None)])
    search.mget.return_value = {"docs": [{"_id": FILE_ID, "found": False}]}
    uploaded = {}

    def capture(**kwargs):
        uploaded[kwargs["Key"].rsplit("/", 1)[1]] = (
            kwargs["Body"].read().decode()
        )

    clients["s3"].put_object.side_effect = capture
    report.run_aws_report({})
    summary = json.loads(uploaded["summary.json"])
    groups = {
        row["state"]: row["count"]
        for row in summary["breakdowns"]
        if row["dimension"] == "original_size"
    }
    assert groups["unknown"] == 1
    assert groups["missing"] == 0
    assert sum(groups.values()) == 1
    assert summary["totals"]["not_renderable"] == 0
    assert summary["totals"]["renderability_unknown"] == 1
    assert not any(
        row["dimension"] == "access_conversion_evidence"
        for row in summary["breakdowns"]
    )
    clients["s3"].get_paginator.assert_not_called()
