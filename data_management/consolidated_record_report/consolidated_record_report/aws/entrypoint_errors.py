"""Classify entry-point failures without logging sensitive exception details."""

import errno
import sqlite3

import psycopg2
from botocore.exceptions import BotoCoreError, ClientError
from opensearchpy import TransportError

from consolidated_record_report.core.report_errors import (
    DuplicateRecordError,
    IndexResponseError,
    InventoryError,
    ObservationError,
)


class AccountMismatchError(RuntimeError):
    """The workload credentials belong to a different AWS account."""


class TaskLaunchError(RuntimeError):
    """ECS did not start the requested task."""


_DIRECT_ERROR_CATEGORIES = (
    (AccountMismatchError, "aws_account_mismatch"),
    (TaskLaunchError, "task_launch_failed"),
    (DuplicateRecordError, "duplicate_database_record"),
    (IndexResponseError, "invalid_index_response"),
    (InventoryError, "invalid_object_inventory"),
    (ObservationError, "invalid_source_observation"),
)


def _client_error_category(error: ClientError) -> str:
    code = error.response.get("Error", {}).get("Code", "")
    if code in {
        "AccessDenied",
        "AccessDeniedException",
        "UnauthorizedOperation",
    }:
        return "aws_access_denied"
    if code in {"SlowDown", "Throttling", "ThrottlingException"}:
        return "aws_throttled"
    if code in {"PreconditionFailed", "ConditionalRequestConflict"}:
        return "report_output_conflict"
    return "aws_service_error"


def _transport_error_category(error: TransportError) -> str:
    if error.status_code in {401, 403}:
        return "opensearch_access_denied"
    if error.status_code == 429:
        return "opensearch_throttled"
    return "opensearch_error"


def _base_error_category(error: Exception) -> str | None:
    if isinstance(error, sqlite3.Error):
        if getattr(error, "sqlite_errorcode", None) == sqlite3.SQLITE_FULL:
            return "temporary_storage_full"
        return "temporary_inventory_error"
    if isinstance(error, OSError) and error.errno == errno.ENOSPC:
        return "temporary_storage_full"
    if isinstance(error, ValueError):
        return "invalid_request_or_configuration"
    return None


def error_category(error: Exception) -> str:
    for error_type, category in _DIRECT_ERROR_CATEGORIES:
        if isinstance(error, error_type):
            return category
    base_category = _base_error_category(error)
    if base_category is not None:
        return base_category
    if isinstance(error, ClientError):
        return _client_error_category(error)
    if isinstance(error, BotoCoreError):
        return "aws_client_error"
    if isinstance(error, psycopg2.Error):
        return "database_error"
    if isinstance(error, TransportError):
        return _transport_error_category(error)
    return "unexpected_error"
