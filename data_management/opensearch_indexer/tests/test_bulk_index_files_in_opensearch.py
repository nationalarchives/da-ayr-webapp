import re
from datetime import datetime
from unittest import mock
from uuid import uuid4

import boto3
import opensearch_indexer.index_consignment.bulk_index_consignment as bulk_index_module
import pytest
import sqlalchemy
import sqlalchemy.exc
from moto import mock_aws
from opensearch_indexer.index_consignment.bulk_index_consignment import (
    ConsignmentBulkIndexError,
    RateLimitedRequestsHttpConnection,
    bulk_index_consignment,
    bulk_index_files_in_opensearch,
    construct_documents,
    fetch_files_in_consignment,
    format_bulk_indexing_error_message,
    prepare_bulk_metadata_update_actions,
    reindex_consignment_metadata,
    reindex_consignment_metadata_from_aws,
    validate_text_extraction,
)
from opensearchpy import RequestsHttpConnection
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

from data_management.conftest import (
    Body,
    Consignment,
    FFIDMetadata,
    File,
    Series,
)


def test_rate_limited_connection_paces_requests(monkeypatch):
    monkeypatch.setenv("OPENSEARCH_MAX_REQUESTS_PER_SECOND", "2")
    monkeypatch.setattr(bulk_index_module, "_next_opensearch_request_at", 0.0)
    now = [0.0]
    delays = []

    monkeypatch.setattr(bulk_index_module.time, "monotonic", lambda: now[0])

    def sleep(delay):
        delays.append(delay)
        now[0] += delay

    monkeypatch.setattr(bulk_index_module.time, "sleep", sleep)
    connection = RateLimitedRequestsHttpConnection.__new__(
        RateLimitedRequestsHttpConnection
    )

    with mock.patch.object(
        RequestsHttpConnection, "perform_request", return_value=None
    ) as perform_request:
        connection.perform_request("POST", "/_bulk")
        connection.perform_request("POST", "/_bulk")

    assert delays == [0.5]
    assert perform_request.call_count == 2


@pytest.mark.parametrize("rate", ["invalid", "0", "inf"])
def test_rate_limit_rejects_invalid_values(monkeypatch, rate):
    monkeypatch.setenv("OPENSEARCH_MAX_REQUESTS_PER_SECOND", rate)

    with pytest.raises(
        ValueError,
        match="OPENSEARCH_MAX_REQUESTS_PER_SECOND must be a positive finite number",
    ):
        bulk_index_module._rate_limit_opensearch_request()


@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.streaming_bulk"
)
@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.OpenSearch"
)
def test_index_file_content_and_metadata_in_opensearch(
    mock_open_search, mock_streaming_bulk, caplog
):
    """
    Test the `bulk_index_files_in_opensearch` function for successful indexing.

    Given:
    - A list of document dictionaries containing file IDs and content.
    - Mocked OpenSearch connection details.

    When:
    - `bulk_index_files_in_opensearch` is invoked.

    Then:
    - Documents are indexed in OpenSearch successfully.
    - OpenSearch client is initialized with the correct parameters.
    - Logs confirm the completion of the bulk indexing operation without errors.
    """
    open_search_host_url = "test_open_search_host_url"
    open_search_http_auth = mock.Mock()

    documents = [
        {
            "file_id": "8ffacc5a-443a-4568-a5c9-c9741955b40f",
            "document": {
                "a": "foo1",
                "b": "bar1",
            },
        },
        {
            "file_id": "a948a34f-6ba0-4ff2-bef6-a290aec31d3f",
            "document": {
                "c": "foo2",
                "d": "bar2",
            },
        },
        {
            "file_id": "47526ba9-88e5-4cc8-8bc1-d682a10fa270",
            "document": {
                "e": "foo3",
                "f": "bar3",
            },
        },
    ]

    mock_opensearch_response = {
        "took": 203,
        "errors": False,
        "items": [
            {
                "index": {
                    "_index": "documents",
                    "_id": "8ffacc5a-443a-4568-a5c9-c9741955b40f",
                    "_version": 26,
                    "result": "updated",
                    "_shards": {"total": 2, "successful": 1, "failed": 0},
                    "_seq_no": 420,
                    "status": 200,
                }
            },
            {
                "index": {
                    "_index": "documents",
                    "_id": "a948a34f-6ba0-4ff2-bef6-a290aec31d3f",
                    "_version": 26,
                    "result": "updated",
                    "_shards": {"total": 2, "successful": 1, "failed": 0},
                    "_seq_no": 421,
                    "_primary_term": 8,
                    "status": 200,
                }
            },
            {
                "index": {
                    "_index": "documents",
                    "_id": "47526ba9-88e5-4cc8-8bc1-d682a10fa270",
                    "_version": 26,
                    "result": "updated",
                    "_shards": {"total": 2, "successful": 1, "failed": 0},
                    "_seq_no": 422,
                    "_primary_term": 8,
                    "status": 200,
                }
            },
        ],
    }
    mock_streaming_bulk.return_value = [
        (True, item) for item in mock_opensearch_response["items"]
    ]

    bulk_index_files_in_opensearch(
        documents,
        open_search_host_url,
        open_search_http_auth,
    )

    mock_open_search.assert_called_once_with(
        open_search_host_url,
        http_auth=open_search_http_auth,
        use_ssl=True,
        verify_certs=True,
        ca_certs=None,
        connection_class=RateLimitedRequestsHttpConnection,
    )
    mock_streaming_bulk.assert_called_once_with(
        mock_open_search.return_value,
        mock.ANY,
        chunk_size=100,
        max_chunk_bytes=5 * 1024 * 1024,
        request_timeout=60,
        max_retries=5,
        initial_backoff=2,
        max_backoff=60,
        raise_on_error=False,
    )

    actions = list(mock_streaming_bulk.call_args.args[1])

    assert actions == [
        {
            "_op_type": "index",
            "_index": "documents",
            "_id": document["file_id"],
            "_source": document["document"],
        }
        for document in documents
    ]

    assert [rec.message for rec in caplog.records] == [
        "Opensearch bulk indexing completed. indexed=3 failed=0"
    ]


@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.streaming_bulk"
)
@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.OpenSearch"
)
def test_index_file_content_and_metadata_in_opensearch_with_document_indexing_errors(
    mock_open_search, mock_streaming_bulk, caplog
):
    """
    Test the `bulk_index_files_in_opensearch` function for error handling during indexing.

    Given:
    - A list of document dictionaries containing file IDs and content.
    - Mocked OpenSearch connection details.

    When:
    - `bulk_index_files_in_opensearch` is invoked, and OpenSearch returns errors for some documents.

    Then:
    - An exception is raised for the failed documents.
    - OpenSearch client is initialized with the correct parameters.
    - Logs indicate the presence of errors in the indexing operation.
    """
    open_search_host_url = "test_open_search_host_url"
    open_search_http_auth = mock.Mock()

    documents = [
        {
            "file_id": "8ffacc5a-443a-4568-a5c9-c9741955b40f",
            "document": {
                "a": "foo1",
                "b": "bar1",
            },
        },
        {
            "file_id": "a948a34f-6ba0-4ff2-bef6-a290aec31d3f",
            "document": {
                "c": "foo2",
                "d": "bar2",
            },
        },
        {
            "file_id": "47526ba9-88e5-4cc8-8bc1-d682a10fa270",
            "document": {
                "e": "foo3",
                "f": "bar3",
            },
        },
    ]

    mock_opensearch_response = {
        "took": 203,
        "errors": True,
        "items": [
            {
                "index": {
                    "_index": "documents",
                    "_id": "8ffacc5a-443a-4568-a5c9-c9741955b40f",
                    "_version": 26,
                    "result": "updated",
                    "_shards": {"total": 2, "successful": 1, "failed": 1},
                    "_seq_no": 420,
                    "status": 200,
                }
            },
            {
                "index": {
                    "_index": "documents",
                    "_id": "a948a34f-6ba0-4ff2-bef6-a290aec31d3f",
                    "_version": 26,
                    "result": "updated",
                    "_shards": {"total": 2, "successful": 1, "failed": 0},
                    "_seq_no": 421,
                    "_primary_term": 8,
                    "status": 200,
                }
            },
            {
                "index": {
                    "_index": "documents",
                    "_id": "47526ba9-88e5-4cc8-8bc1-d682a10fa270",
                    "error": {
                        "type": "document_missing_exception",
                        "reason": "[_doc][tt0816711]: document missing",
                        "index": "documents",
                        "shard": "0",
                        "index_uuid": "yhizhusbSWmP0G7OJnmcLg",
                    },
                    "status": 404,
                }
            },
        ],
    }

    mock_streaming_bulk.return_value = [
        (True, mock_opensearch_response["items"][0]),
        (True, mock_opensearch_response["items"][1]),
        (False, mock_opensearch_response["items"][2]),
    ]

    with pytest.raises(
        Exception,
        match=re.escape(
            (
                "Opensearch bulk indexing failed for 1 document(s): "
                "[{'document_id': '47526ba9-88e5-4cc8-8bc1-d682a10fa270', "
                "'status': 404, 'error': {'type': 'document_missing_exception', "
                "'reason': '[_doc][tt0816711]: document missing', "
                "'index': 'documents', 'shard': '0', "
                "'index_uuid': 'yhizhusbSWmP0G7OJnmcLg'}}]"
            )
        ),
    ):
        bulk_index_files_in_opensearch(
            documents,
            open_search_host_url,
            open_search_http_auth,
        )

    mock_open_search.assert_called_once_with(
        open_search_host_url,
        http_auth=open_search_http_auth,
        use_ssl=True,
        verify_certs=True,
        ca_certs=None,
        connection_class=RateLimitedRequestsHttpConnection,
    )
    mock_streaming_bulk.assert_called_once_with(
        mock_open_search.return_value,
        mock.ANY,
        chunk_size=100,
        max_chunk_bytes=5 * 1024 * 1024,
        request_timeout=60,
        max_retries=5,
        initial_backoff=2,
        max_backoff=60,
        raise_on_error=False,
    )

    assert [rec.message for rec in caplog.records] == [
        "Opensearch bulk indexing completed. indexed=2 failed=1"
    ]


@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.streaming_bulk"
)
@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.OpenSearch"
)
def test_index_file_content_and_metadata_in_opensearch_with_bulk_api_exception(
    mock_open_search, mock_streaming_bulk, caplog
):
    """
    Test the `bulk_index_files_in_opensearch` function for handling exceptions raised by the OpenSearch bulk API.

    Given:
    - A list of document dictionaries containing file IDs and content.
    - Mocked OpenSearch connection details.

    When:
    - `bulk_index_files_in_opensearch` is invoked, and the OpenSearch bulk API raises an exception.

    Then:
    - The exception is propagated as expected.
    - Logs capture the error details.
    """
    open_search_host_url = "test_open_search_host_url"
    open_search_http_auth = mock.Mock()

    documents = [
        {
            "file_id": "8ffacc5a-443a-4568-a5c9-c9741955b40f",
            "document": {"a": "foo1", "b": "bar1"},
        }
    ]

    mock_streaming_bulk.side_effect = Exception(
        "Simulated OpenSearch bulk API failure"
    )

    with pytest.raises(
        Exception, match="Simulated OpenSearch bulk API failure"
    ):
        bulk_index_files_in_opensearch(
            documents,
            open_search_host_url,
            open_search_http_auth,
        )

    mock_open_search.assert_called_once_with(
        open_search_host_url,
        http_auth=open_search_http_auth,
        use_ssl=True,
        verify_certs=True,
        ca_certs=None,
        connection_class=RateLimitedRequestsHttpConnection,
    )
    mock_streaming_bulk.assert_called_once_with(
        mock_open_search.return_value,
        mock.ANY,
        chunk_size=100,
        max_chunk_bytes=5 * 1024 * 1024,
        request_timeout=60,
        max_retries=5,
        initial_backoff=2,
        max_backoff=60,
        raise_on_error=False,
    )

    assert [rec.message for rec in caplog.records] == [
        "Opensearch bulk indexing call failed: Simulated OpenSearch bulk API failure"
    ]


def test_validate_text_extraction_with_all_success_or_skipped_status():
    """
    Given a list of documents where all have either 'SUCCEEDED' or 'SKIPPED' text extraction status,
    When validate_text_extraction is called,
    Then it should return None, indicating no errors.
    """
    documents = [
        {
            "file_id": "1",
            "document": {
                "file_id": "1",
                "content": "Test file content",
                "text_extraction_status": "SUCCEEDED",
            },
        },
        {
            "file_id": "2",
            "document": {
                "file_id": "2",
                "text_extraction_status": "SKIPPED",
            },
        },
    ]
    assert validate_text_extraction(documents) is None


def test_validate_text_extraction_with_failed_status_returns_error_message():
    """
    Given a list of documents where some have 'FAILED' text extraction status,
    When validate_text_extraction is called,
    Then it should return an error message listing the file IDs with failed status.
    """
    documents = [
        {
            "file_id": "1",
            "document": {
                "file_id": "1",
                "content": "Test file content",
                "text_extraction_status": "SUCCEEDED",
            },
        },
        {
            "file_id": "2",
            "document": {
                "file_id": "2",
                "text_extraction_status": "FAILED",
            },
        },
        {
            "file_id": "3",
            "document": {
                "file_id": "3",
                "text_extraction_status": "FAILED",
            },
        },
    ]
    expected_error_message = (
        "Text extraction failed on the following documents:\n2\n3"
    )
    assert validate_text_extraction(documents) == expected_error_message


def test_format_bulk_indexing_error_message_with_both_errors():
    """
    Given a consignment reference, a text extraction error message, and a bulk index error message,
    When format_bulk_indexing_error_message is called,
    Then it should return a detailed error message including both errors.
    """
    consignment_reference = "test-consignment"
    text_extraction_error = "Failed to extract text for documents: 1, 2"
    bulk_index_error = "Bulk index timeout occurred for documents: 3, 4"

    result = format_bulk_indexing_error_message(
        consignment_reference, text_extraction_error, bulk_index_error
    )

    expected_message = (
        "Bulk indexing failed for consignment test-consignment:"
        "\nText Extraction Errors:\nFailed to extract text for documents: 1, 2"
        "\nBulk Index Errors:\nBulk index timeout occurred for documents: 3, 4"
    )
    assert result == expected_message


def test_format_bulk_indexing_error_message_with_only_text_extraction_error():
    """
    Given a consignment reference and a text extraction error message,
    When format_bulk_indexing_error_message is called with no bulk index error,
    Then it should return a detailed error message including only the text extraction error.
    """
    consignment_reference = "test-consignment"
    text_extraction_error = "Failed to extract text for documents: 1, 2"
    bulk_index_error = None

    result = format_bulk_indexing_error_message(
        consignment_reference, text_extraction_error, bulk_index_error
    )

    expected_message = (
        "Bulk indexing failed for consignment test-consignment:"
        "\nText Extraction Errors:\nFailed to extract text for documents: 1, 2"
    )
    assert result == expected_message


def test_format_bulk_indexing_error_message_with_only_bulk_index_error():
    """
    Given a consignment reference and a bulk index error message,
    When format_bulk_indexing_error_message is called with no text extraction error,
    Then it should return a detailed error message including only the bulk index error.
    """
    consignment_reference = "test-consignment"
    text_extraction_error = None
    bulk_index_error = "Bulk index timeout occurred for documents: 3, 4"

    result = format_bulk_indexing_error_message(
        consignment_reference, text_extraction_error, bulk_index_error
    )

    expected_message = (
        "Bulk indexing failed for consignment test-consignment:"
        "\nBulk Index Errors:\nBulk index timeout occurred for documents: 3, 4"
    )
    assert result == expected_message


def test_format_bulk_indexing_error_message_with_no_errors():
    """
    Given a consignment reference with no text extraction error or bulk index error,
    When format_bulk_indexing_error_message is called,
    Then it should return an error message with no specific error details.
    """
    consignment_reference = "test-consignment"
    text_extraction_error = None
    bulk_index_error = None

    result = format_bulk_indexing_error_message(
        consignment_reference, text_extraction_error, bulk_index_error
    )

    expected_message = "Bulk indexing failed for consignment test-consignment:"
    assert result == expected_message


def test_fetch_files_in_consignment_invalid_column_with_logging(
    database, caplog
):
    """
    Given a databse without correctly setup tables
    When fetch_files_in_consignment is called with a consignment reference and the database url,
    Then it should log an error indicating the failure to retrieve file metadata.
    """
    database_url = database.url()
    # Create the engine and session
    engine = create_engine(database_url)

    # Minimal setup, omitting necessary schema parts
    with engine.connect() as connection:
        connection.execute(
            text(
                """
            CREATE TABLE Consignment (
                ConsignmentId SERIAL PRIMARY KEY,
                ConsignmentReference TEXT
            );
        """
            )
        )

    consignment_reference = "reference-123"
    with pytest.raises(sqlalchemy.exc.ProgrammingError):
        fetch_files_in_consignment(consignment_reference, database_url)

    assert (
        "Failed to retrieve file metadata for consignment reference: reference-123"
        in caplog.text
    )


@pytest.mark.parametrize(
    ("transfer_complete_datetime", "expected_transfer_complete_date"),
    [
        (
            datetime(2024, 5, 1, 13, 45),
            "2024-05-01T13:45:00",
        ),
        (None, None),
    ],
)
def test_fetch_files_in_consignment_includes_transfer_complete_date(
    temp_db,
    transfer_complete_datetime,
    expected_transfer_complete_date,
):
    session = sessionmaker(bind=temp_db)()
    body_id = uuid4()
    series_id = uuid4()
    consignment_id = uuid4()
    file_id = uuid4()
    consignment_reference = "transfer-date-test"

    session.add_all(
        [
            Body(BodyId=body_id, Name="body", Description="description"),
            Series(SeriesId=series_id, Name="series", BodyId=body_id),
            Consignment(
                ConsignmentId=consignment_id,
                SeriesId=series_id,
                ConsignmentType="Digital",
                ConsignmentReference=consignment_reference,
                TransferCompleteDatetime=transfer_complete_datetime,
            ),
            File(
                FileId=file_id,
                ConsignmentId=consignment_id,
                FileType="File",
                FileReference="file-reference",
                FileName="record.txt",
                FilePath="/record.txt",
            ),
        ]
    )
    session.commit()
    session.close()

    files = fetch_files_in_consignment(
        consignment_reference,
        str(temp_db.url),
    )

    assert len(files) == 1
    assert (
        files[0]["consignment_transfer_complete_date"]
        == expected_transfer_complete_date
    )


def test_prepare_bulk_metadata_update_actions_updates_all_metadata():
    files = [
        {
            "file_id": "file-1",
            "file_name": "record.txt",
            "consignment_transfer_complete_date": "2024-05-01T13:45:00",
        }
    ]

    actions = list(prepare_bulk_metadata_update_actions(files, "documents"))

    assert actions == [
        {
            "_op_type": "update",
            "_index": "documents",
            "_id": "file-1",
            "doc": {
                "file_name": "record.txt",
                "consignment_transfer_complete_date": "2024-05-01T13:45:00",
            },
        }
    ]


def test_prepare_bulk_metadata_update_actions_updates_present_metadata_key():
    files = [
        {
            "file_id": "file-1",
            "file_name": "record.txt",
            "consignment_transfer_complete_date": "2024-05-01T13:45:00",
        },
        {"file_id": "file-2", "file_name": "other.txt"},
    ]

    actions = list(
        prepare_bulk_metadata_update_actions(
            files,
            "documents",
            metadata_key="consignment_transfer_complete_date",
        )
    )

    assert actions == [
        {
            "_op_type": "update",
            "_index": "documents",
            "_id": "file-1",
            "doc": {
                "consignment_transfer_complete_date": ("2024-05-01T13:45:00")
            },
        },
    ]


@pytest.mark.parametrize(
    "metadata_key",
    ["file_id", "content", "unknown_field"],
)
def test_prepare_bulk_metadata_update_actions_skips_absent_key(
    metadata_key,
):
    files = [{"file_id": "file-1", "file_name": "record.txt"}]

    actions = list(
        prepare_bulk_metadata_update_actions(
            files, "documents", metadata_key=metadata_key
        )
    )

    assert actions == []


def test_prepare_bulk_metadata_update_actions_preserves_absent_metadata():
    files = [
        {"file_id": "file-1", "file_name": "one.txt"},
        {
            "file_id": "file-2",
            "file_name": "two.txt",
            "old_metadata": "still present in database",
        },
    ]

    actions = list(prepare_bulk_metadata_update_actions(files, "documents"))

    assert actions == [
        {
            "_op_type": "update",
            "_index": "documents",
            "_id": "file-1",
            "doc": {"file_name": "one.txt"},
        },
        {
            "_op_type": "update",
            "_index": "documents",
            "_id": "file-2",
            "doc": {
                "file_name": "two.txt",
                "old_metadata": "still present in database",
            },
        },
    ]


@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.streaming_bulk"
)
@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.OpenSearch"
)
@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.fetch_files_in_consignment"
)
def test_reindex_consignment_metadata_uses_partial_updates(
    mock_fetch_files, mock_open_search, mock_streaming_bulk
):
    mock_fetch_files.return_value = [
        {
            "file_id": "file-1",
            "consignment_transfer_complete_date": "2024-05-01T13:45:00",
        }
    ]
    mock_streaming_bulk.return_value = [
        (True, {"update": {"_id": "file-1", "status": 200}})
    ]

    updated_count = reindex_consignment_metadata(
        "consignment-reference",
        "postgresql://test",
        "https://opensearch.test",
        ("user", "password"),
        60,
        metadata_key="consignment_transfer_complete_date",
    )

    assert updated_count == 1
    mock_fetch_files.assert_called_once_with(
        "consignment-reference", "postgresql://test"
    )
    mock_open_search.assert_called_once_with(
        "https://opensearch.test",
        http_auth=("user", "password"),
        use_ssl=True,
        verify_certs=True,
        ca_certs=None,
        connection_class=RateLimitedRequestsHttpConnection,
    )
    actions = list(mock_streaming_bulk.call_args.args[1])
    assert actions == [
        {
            "_op_type": "update",
            "_index": "documents",
            "_id": "file-1",
            "doc": {
                "consignment_transfer_complete_date": ("2024-05-01T13:45:00")
            },
        }
    ]


def test_reindex_consignment_metadata_from_aws_builds_and_forwards_settings():
    secret_string = {
        "OPEN_SEARCH_HOST": "https://opensearch.test",
        "OPEN_SEARCH_BULK_INDEX_TIMEOUT": "60",
    }
    db_secret_string = {
        "username": "user",
        "password": "password",  # pragma: allowlist secret
    }

    with (
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment."
            "_build_db_url",
            return_value="postgresql://test",
        ) as mock_build_db_url,
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment."
            "_get_opensearch_auth",
            return_value=("user", "password"),
        ) as mock_get_auth,
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment."
            "reindex_consignment_metadata",
            return_value=2,
        ) as mock_reindex,
    ):
        updated_count = reindex_consignment_metadata_from_aws(
            "consignment-reference",
            secret_string,
            db_secret_string,
            metadata_key="custom_metadata",
        )

    assert updated_count == 2
    mock_build_db_url.assert_called_once_with(db_secret_string)
    mock_get_auth.assert_called_once_with(secret_string)
    mock_reindex.assert_called_once_with(
        "consignment-reference",
        "postgresql://test",
        "https://opensearch.test",
        ("user", "password"),
        60,
        metadata_key="custom_metadata",
    )


def test_reindex_consignment_metadata_raises_for_failed_bulk_item():
    with (
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment."
            "fetch_files_in_consignment",
            return_value=[{"file_id": "file-1", "file_name": "record.txt"}],
        ),
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment."
            "OpenSearch"
        ),
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment."
            "streaming_bulk",
            return_value=[
                (
                    False,
                    {
                        "update": {
                            "_id": "file-1",
                            "status": 400,
                            "error": {
                                "type": "mapper_parsing_exception",
                                "reason": "invalid metadata",
                            },
                        }
                    },
                )
            ],
        ),
    ):
        with pytest.raises(ConsignmentBulkIndexError) as exc_info:
            reindex_consignment_metadata(
                "consignment-reference",
                "postgresql://test",
                "https://opensearch.test",
                ("user", "password"),
                60,
            )

    error_message = str(exc_info.value)
    assert "file-1" in error_message
    assert "400" in error_message
    assert "invalid metadata" in error_message


def test_reindex_consignment_metadata_logs_and_reraises_stream_exception(
    caplog,
):
    def fail_during_iteration():
        yield True, {"update": {"_id": "file-1", "status": 200}}
        raise RuntimeError("connection lost")

    with (
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment."
            "fetch_files_in_consignment",
            return_value=[{"file_id": "file-1", "file_name": "record.txt"}],
        ),
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment."
            "OpenSearch"
        ),
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment."
            "streaming_bulk",
            return_value=fail_during_iteration(),
        ),
    ):
        with pytest.raises(RuntimeError, match="connection lost"):
            reindex_consignment_metadata(
                "consignment-reference",
                "postgresql://test",
                "https://opensearch.test",
                ("user", "password"),
                60,
            )

    assert "OpenSearch metadata update failed: connection lost" in caplog.text


@pytest.mark.parametrize(
    ("file_label", "transfer_complete_date", "custom_metadata", "file_stream"),
    [
        (
            "first",
            "2024-05-01T13:45:00",
            "first value",
            b"first file content",
        ),
        ("second", None, "second value", b"second file content"),
    ],
)
def test_construct_documents_preserves_file_metadata(
    file_label, transfer_complete_date, custom_metadata, file_stream
):
    file = {
        "file_id": f"{file_label}-file-id",
        "file_name": f"{file_label}.txt",
        "file_reference": f"{file_label}-reference",
        "file_path": f"/{file_label}.txt",
        "citeable_reference": f"{file_label}-citeable-reference",
        "series_id": "series-id",
        "series_name": "series-name",
        "transferring_body": "body-name",
        "transferring_body_id": "body-id",
        "transferring_body_description": "body description",
        "consignment_id": "consignment-id",
        "consignment_reference": "consignment-reference",
        "consignment_transfer_complete_date": transfer_complete_date,
        "file_extension": "txt",
        "file_puid": "x-fmt/111",
        "CustomMetadata": custom_metadata,
    }

    with (
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment.get_s3_file",
            return_value=file_stream,
        ) as mock_get_s3_file,
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment.add_text_content",
            side_effect=lambda file, stream: {
                **file,
                "content": stream.decode(),
                "text_extraction_status": "SUCCEEDED",
            },
        ) as mock_add_text_content,
    ):
        documents = construct_documents([file], "test-bucket")

    expected_document = {
        **file,
        "content": file_stream.decode(),
        "text_extraction_status": "SUCCEEDED",
    }
    assert documents == [
        {"file_id": file["file_id"], "document": expected_document}
    ]
    mock_get_s3_file.assert_called_once_with(
        "test-bucket", f"consignment-reference/{file['file_id']}"
    )
    mock_add_text_content.assert_called_once_with(file, file_stream)


def test_construct_documents_processes_all_files():
    files = [
        {"file_id": "file-1", "consignment_reference": "consignment"},
        {"file_id": "file-2", "consignment_reference": "consignment"},
    ]
    with (
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment.get_s3_file",
            side_effect=lambda bucket, key: key.encode(),
        ),
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment.add_text_content",
            side_effect=lambda file, stream: {
                **file,
                "content": stream.decode(),
            },
        ),
    ):
        documents = construct_documents(files, "test-bucket")

    assert {
        document["file_id"]: document["document"]["content"]
        for document in documents
    } == {
        "file-1": "consignment/file-1",
        "file-2": "consignment/file-2",
    }


def test_construct_documents_with_no_files_returns_empty_list():
    with (
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment.get_s3_file"
        ) as mock_get_s3_file,
        mock.patch(
            "opensearch_indexer.index_consignment.bulk_index_consignment.add_text_content"
        ) as mock_add_text_content,
    ):
        documents = construct_documents([], "test-bucket")

    assert documents == []
    mock_get_s3_file.assert_not_called()
    mock_add_text_content.assert_not_called()


@mock_aws
def test_construct_documents_s3_error_logging(caplog):
    """
    Given a list of file metadata and a bucket name,
    When the function attempts to retrieve files from S3 and encounters an error (e.g., file not found),
    Then it should log the error and raise an exception.
    """
    files = [
        {
            "file_id": 1,
            "consignment_reference": "consignment-123",
        },
    ]
    bucket_name = "test-bucket"

    # Create the mock bucket
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket=bucket_name)

    # No files are uploaded to the bucket, so retrieving any file should fail.
    # The file we are trying to access does not exist in the mocked bucket.

    with pytest.raises(Exception):
        with caplog.at_level("ERROR"):
            construct_documents(files, bucket_name)

    # Assert that the correct error message is logged
    assert (
        "Failed to obtain file consignment-123/1: An error occurred (NoSuchKey) when calling "
        "the GetObject operation: The specified key does not exist."
    ) in caplog.text


# Test for bulk_index_consignment error handling when bulk index operation fails
@mock.patch(
    "opensearch_indexer.index_consignment.bulk_index_consignment.bulk_index_files_in_opensearch"
)
@mock_aws
def test_bulk_index_consignment_error_handling(
    mock_bulk_index_files_in_opensearch, caplog, database
):
    """
    Given a consignment reference and files,
    When the bulk indexing fails,
    Then it should log the error and raise a ConsignmentBulkIndexError.
    """

    # Prepare input data
    database_url = database.url()
    consignment_reference = "consignment-123"
    bucket_name = "test-bucket"
    open_search_host_url = "https://opensearch.example.com"
    open_search_http_auth = ("username", "password")
    open_search_bulk_index_timeout = 30

    # Insert mock data into PostgreSQL
    engine = create_engine(database_url)
    from data_management.conftest import Base

    Base.metadata.create_all(engine)  # Create tables for the test
    Session = sessionmaker(bind=engine)
    session = Session()

    body_id = uuid4()
    series_id = uuid4()
    consignment_id = uuid4()

    consignment_reference = "TDR-2024-XYWZ"

    file_id = uuid4()

    session.add_all(
        [
            Consignment(
                ConsignmentId=consignment_id,
                ConsignmentType="foo",
                ConsignmentReference=consignment_reference,
                SeriesId=series_id,
            ),
            Series(SeriesId=series_id, Name="series-name", BodyId=body_id),
            Body(
                BodyId=body_id,
                Name="body-name",
                Description="transferring body description",
            ),
            File(
                FileId=file_id,
                FileType="File",
                FileName="test-document.txt",
                FileReference="file-123",
                FilePath="/path/to/file",
                CiteableReference="cite-ref-123",
                ConsignmentId=consignment_id,
            ),
            FFIDMetadata(
                FileId=file_id,
                Extension="txt",
                FormatName="Plain Text",
                ExtensionMismatch=False,
                FFID_Software="Siegfried",
                FFID_SoftwareVersion="1.0",
                FFID_BinarySignatureFileVersion="1",
                FFID_ContainerSignatureFileVersion="1",
                PUID="x-fmt/111",
            ),
        ]
    )
    # Insert mock consignment and file data
    session.commit()

    # Upload a file to S3 (mocked by moto)
    s3 = boto3.client("s3", region_name="us-east-1")
    s3.create_bucket(Bucket=bucket_name)
    s3.put_object(
        Bucket=bucket_name,
        Key=f"{consignment_reference}/{file_id}",
        Body=b"Test file content",
    )

    # Mock OpenSearch bulk indexing to raise an error
    mock_bulk_index_files_in_opensearch.side_effect = Exception(
        "Some opensearch bulk indexing error string."
    )

    # Run the function and capture logs
    with pytest.raises(
        ConsignmentBulkIndexError,
        match=(
            "Bulk indexing failed for consignment TDR-2024-XYWZ:\n"
            "Bulk Index Errors:\nSome opensearch bulk indexing error string."
        ),
    ):
        with caplog.at_level("ERROR"):
            bulk_index_consignment(
                consignment_reference,
                bucket_name,
                database_url,
                open_search_host_url,
                open_search_http_auth,
                open_search_bulk_index_timeout,
            )
