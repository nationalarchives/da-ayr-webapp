import csv
import io
import json
import os
from collections import Counter
from contextlib import closing
from functools import partial

import boto3
import psycopg2
import pytest
from botocore.config import Config
from botocore.exceptions import ClientError
from consolidated_record_report.core import (
    report_services,
    report_workload,
)
from opensearchpy import OpenSearch, RequestsHttpConnection
from opensearchpy.exceptions import AuthenticationException

CONSIGNMENT = "TDR-E2E"
NATIVE_ID = "11111111-1111-4111-8111-111111111111"
CONVERTIBLE_ID = "22222222-2222-4222-8222-222222222222"
UNSUPPORTED_ID = "33333333-3333-4333-8333-333333333333"
OTHER_ID = "55555555-5555-4555-8555-555555555555"
FOLDER_ID = "66666666-6666-4666-8666-666666666666"
RUN_ID = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
FULL_RUN_ID = "bbbbbbbbbbbbbbbbbbbbbbbbbbbbbbbb"
INDEX_CONTENT = "private integration-test text"


def postgres_connection():
    return psycopg2.connect(
        host=os.environ["REPORT_E2E_POSTGRES_HOST"],
        port=5432,
        dbname=os.environ["REPORT_E2E_POSTGRES_DB"],
        user=os.environ["REPORT_E2E_POSTGRES_USER"],
        password=os.environ["REPORT_E2E_POSTGRES_PASSWORD"],
        connect_timeout=10,
    )


def seed_database():
    with postgres_connection() as connection, connection.cursor() as cursor:
        cursor.execute('DROP TABLE IF EXISTS public."FFIDMetadata"')
        cursor.execute('DROP TABLE IF EXISTS public."File"')
        cursor.execute('DROP TABLE IF EXISTS public."Consignment"')
        cursor.execute(
            'CREATE TABLE public."Consignment" '
            '("ConsignmentId" uuid PRIMARY KEY, '
            '"ConsignmentReference" text NOT NULL)'
        )
        cursor.execute(
            'CREATE TABLE public."File" '
            '("FileId" uuid PRIMARY KEY, "ConsignmentId" uuid, '
            '"FileType" text NOT NULL)'
        )
        cursor.execute(
            'CREATE TABLE public."FFIDMetadata" '
            '("FileId" uuid NOT NULL, "PUID" text)'
        )
        cursor.execute(
            'INSERT INTO public."Consignment" VALUES (%s, %s)',
            ("44444444-4444-4444-8444-444444444444", CONSIGNMENT),
        )
        cursor.execute(
            'INSERT INTO public."Consignment" VALUES (%s, %s)',
            ("77777777-7777-4777-8777-777777777777", "TDR-OTHER"),
        )
        cursor.execute(
            'INSERT INTO public."Consignment" VALUES (%s, %s)',
            ("88888888-8888-4888-8888-888888888888", "TDR-EMPTY"),
        )
        file_rows = (
            (NATIVE_ID, "fmt/20"),
            (CONVERTIBLE_ID, "fmt/412"),
            (UNSUPPORTED_ID, "fmt/999999"),
        )
        for file_id, puid in file_rows:
            cursor.execute(
                'INSERT INTO public."File" '
                '("FileId", "ConsignmentId", "FileType") '
                "VALUES (%s, %s, 'File')",
                (file_id, "44444444-4444-4444-8444-444444444444"),
            )
            cursor.execute(
                'INSERT INTO public."FFIDMetadata" ("FileId", "PUID") '
                "VALUES (%s, %s)",
                (file_id, puid),
            )
        cursor.execute(
            'INSERT INTO public."File" ("FileId", "ConsignmentId", "FileType") '
            "VALUES (%s, %s, 'File'), (%s, %s, 'Folder')",
            (
                OTHER_ID,
                "77777777-7777-4777-8777-777777777777",
                FOLDER_ID,
                "44444444-4444-4444-8444-444444444444",
            ),
        )
        cursor.execute(
            "CREATE USER report_reader WITH PASSWORD %s",
            (os.environ["REPORT_E2E_REPORT_PASSWORD"],),
        )
        cursor.execute(
            'GRANT SELECT ON public."File", public."Consignment", '
            'public."FFIDMetadata" TO report_reader'
        )


def seed_sources(s3_client, search_client):
    s3_client.create_bucket(Bucket="report-e2e-originals")
    s3_client.create_bucket(Bucket="report-e2e-copies")
    s3_client.create_bucket(Bucket="report-e2e-output")
    originals = (
        (NATIVE_ID, b"native-original"),
        (CONVERTIBLE_ID, b"x" * 1200),
        (UNSUPPORTED_ID, b""),
    )
    for file_id, content in originals:
        s3_client.put_object(
            Bucket="report-e2e-originals",
            Key=f"{CONSIGNMENT}/{file_id}",
            Body=content,
        )
    s3_client.put_object(
        Bucket="report-e2e-copies",
        Key=f"{CONSIGNMENT}/{CONVERTIBLE_ID}",
        Body=b"converted-copy",
    )

    search_client.indices.create(index="documents")
    search_client.index(
        index="documents",
        id=NATIVE_ID,
        body={
            "file_puid": "fmt/20",
            "text_extraction_status": "SUCCEEDED",
            "content": INDEX_CONTENT,
        },
    )
    search_client.index(
        index="documents",
        id=UNSUPPORTED_ID,
        body={
            "file_puid": "fmt/999999",
            "text_extraction_status": "SKIPPED",
            "content": "",
        },
    )
    search_client.indices.refresh(index="documents")


def test_report_against_local_services():
    seed_database()
    session = boto3.Session(
        region_name="eu-west-2",
        aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["AWS_SECRET_ACCESS_KEY"],
    )
    s3_client = session.client(
        "s3",
        endpoint_url=os.environ["REPORT_E2E_RUSTFS_URL"],
        config=Config(s3={"addressing_style": "path"}),
    )
    search_client = OpenSearch(
        hosts=[os.environ["REPORT_E2E_OPENSEARCH_URL"]],
        http_auth=(
            os.environ["REPORT_E2E_OPENSEARCH_USER"],
            os.environ["REPORT_E2E_OPENSEARCH_PASSWORD"],
        ),
        use_ssl=True,
        verify_certs=False,
        ssl_show_warn=False,
        connection_class=RequestsHttpConnection,
        max_retries=0,
    )
    seed_sources(s3_client, search_client)
    with pytest.raises(psycopg2.OperationalError):
        psycopg2.connect(
            host=os.environ["REPORT_E2E_POSTGRES_HOST"],
            dbname=os.environ["REPORT_E2E_POSTGRES_DB"],
            user=os.environ["REPORT_E2E_REPORT_USER"],
            password="incorrect",  # pragma: allowlist secret
            connect_timeout=10,
        )
    with OpenSearch(
        hosts=[os.environ["REPORT_E2E_OPENSEARCH_URL"]],
        http_auth=(os.environ["REPORT_E2E_OPENSEARCH_USER"], "incorrect"),
        use_ssl=True,
        verify_certs=False,
        ssl_show_warn=False,
        max_retries=0,
    ) as unauthorised_search:
        with pytest.raises(AuthenticationException):
            unauthorised_search.info()
    with closing(
        boto3.client(
            "s3",
            endpoint_url=os.environ["REPORT_E2E_RUSTFS_URL"],
            region_name="eu-west-2",
            aws_access_key_id=os.environ["AWS_ACCESS_KEY_ID"],
            aws_secret_access_key="incorrect",  # pragma: allowlist secret
            config=Config(
                s3={"addressing_style": "path"}, retries={"max_attempts": 0}
            ),
        )
    ) as unauthorised_s3:
        with pytest.raises(ClientError):
            unauthorised_s3.list_objects_v2(Bucket="report-e2e-originals")
    config = {
        "original_bucket": "report-e2e-originals",
        "access_copy_bucket": "report-e2e-copies",
    }
    load_documents = partial(report_services.indexed_documents, search_client)
    load_inventory = partial(
        report_services.object_inventory,
        s3_client,
        list_options={},
    )
    publish = partial(
        report_services.publish_objects,
        s3_client,
        "report-e2e-output",
        storage_options={},
    )
    with psycopg2.connect(
        host=os.environ["REPORT_E2E_POSTGRES_HOST"],
        dbname=os.environ["REPORT_E2E_POSTGRES_DB"],
        user=os.environ["REPORT_E2E_REPORT_USER"],
        password=os.environ["REPORT_E2E_REPORT_PASSWORD"],
        connect_timeout=10,
    ) as connection:
        connection.set_session(readonly=True, isolation_level="REPEATABLE READ")
        result = report_workload.run_report(
            connection,
            config,
            CONSIGNMENT,
            RUN_ID,
            load_documents,
            load_inventory,
            publish,
        )
        with pytest.raises(ClientError) as duplicate:
            report_workload.run_report(
                connection,
                config,
                CONSIGNMENT,
                RUN_ID,
                load_documents,
                load_inventory,
                publish,
            )
        assert (
            duplicate.value.response["ResponseMetadata"]["HTTPStatusCode"]
            == 412
        )
        with pytest.raises(ValueError, match="Consignment not found"):
            report_workload.run_report(
                connection,
                config,
                "TDR-MISSING",
                "cccccccccccccccccccccccccccccccc",
                load_documents,
                load_inventory,
                publish,
            )
        assert "Contents" not in s3_client.list_objects_v2(
            Bucket="report-e2e-output",
            Prefix="runs/cccccccccccccccccccccccccccccccc/",
        )
        empty_result = report_workload.run_report(
            connection,
            config,
            "TDR-EMPTY",
            "dddddddddddddddddddddddddddddddd",
            load_documents,
            load_inventory,
            publish,
        )
        assert empty_result["totals"]["database_files"] == 0
        full_result = report_workload.run_report(
            connection,
            config,
            "",
            FULL_RUN_ID,
            load_documents,
            load_inventory,
            publish,
        )
    full_summary = json.loads(
        s3_client.get_object(
            Bucket="report-e2e-output", Key=f"runs/{FULL_RUN_ID}/summary.json"
        )["Body"].read()
    )
    assert full_result["totals"]["database_files"] == 4
    assert full_summary["scope"]["type"] == "all_files"
    assert full_summary["totals"] == full_result["totals"]
    assert result["run_id"] == RUN_ID
    summary_body = s3_client.get_object(
        Bucket="report-e2e-output", Key=f"runs/{RUN_ID}/summary.json"
    )["Body"].read()
    counts_body = s3_client.get_object(
        Bucket="report-e2e-output", Key=f"runs/{RUN_ID}/counts.csv"
    )["Body"].read()
    summary = json.loads(summary_body)
    counts = list(csv.DictReader(io.StringIO(counts_body.decode())))

    assert summary["scope"]["type"] == "single_consignment"
    assert summary["webapp_policy_commit"] == "0" * 40
    assert summary["totals"] == {
        "database_files": 3,
        "indexed": 2,
        "not_indexed": 1,
        "indexed_without_text": 1,
        "not_renderable": 1,
        "renderability_unknown": 0,
    }
    assert result["totals"] == summary["totals"]
    states = Counter()
    for row in counts:
        states[(row["dimension"], row["state"])] += int(row["count"])
    assert states[("index", "indexed")] == 2
    assert states[("index", "not_indexed")] == 1
    assert states[("access_copy", "available")] == 1
    assert states[("access_copy", "missing")] == 2
    assert states[("access", "native_original_available")] == 1
    assert states[("access", "access_copy_available")] == 1
    assert states[("access", "not_renderable")] == 1
    assert states[("text_status", "succeeded")] == 1
    assert states[("text_status", "skipped")] == 1
    assert states[("text_status", "not_indexed")] == 1
    assert states[("original_size", "0 bytes")] == 1
    assert states[("original_size", "1 to 999 bytes")] == 1
    assert states[("original_size", "1 KB to <10 KB")] == 1
    assert NATIVE_ID.encode() not in summary_body + counts_body
    assert CONVERTIBLE_ID.encode() not in summary_body + counts_body
    assert UNSUPPORTED_ID.encode() not in summary_body + counts_body
    assert OTHER_ID.encode() not in summary_body + counts_body
    assert FOLDER_ID.encode() not in summary_body + counts_body
    assert INDEX_CONTENT.encode() not in summary_body + counts_body
    assert [{**row, "count": int(row["count"])} for row in counts] == summary[
        "breakdowns"
    ]
    assert {
        item["Key"]
        for item in s3_client.list_objects_v2(
            Bucket="report-e2e-output", Prefix=f"runs/{RUN_ID}/"
        )["Contents"]
    } == {f"runs/{RUN_ID}/counts.csv", f"runs/{RUN_ID}/summary.json"}
    s3_client.close()
    search_client.close()
