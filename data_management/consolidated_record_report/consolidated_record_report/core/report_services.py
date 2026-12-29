"""OpenSearch and S3-compatible operations independent of AWS authentication."""

import random
import sqlite3
import tempfile
import time
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from opensearchpy.exceptions import (
    ConnectionError,
    ConnectionTimeout,
    TransportError,
)

from consolidated_record_report.core.report_errors import (
    IndexResponseError,
    InventoryError,
)


class Inventory:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self.connection = connection

    def get(self, key: str) -> int | None:
        row = self.connection.execute(
            "SELECT size FROM objects WHERE key = ?", (key,)
        ).fetchone()
        return row[0] if row is not None else None


def indexed_documents(
    client, ids: list[str]
) -> dict[str, Mapping[str, Any] | None]:
    for attempt in range(4):
        try:
            response = client.mget(
                index="documents",
                body={"ids": ids},
                _source_includes=[
                    "text_extraction_status",
                    "content",
                    "file_puid",
                ],
            )
            break
        except TransportError as error:
            if attempt == 3 or not (
                isinstance(error, (ConnectionError, ConnectionTimeout))
                or error.status_code in {429, 502, 503, 504}
            ):
                raise
            time.sleep(random.uniform(0, 2**attempt))  # nosec B311
    if not isinstance(response, Mapping):
        raise IndexResponseError("Invalid index response")
    documents = response.get("docs")
    if not isinstance(documents, list) or len(documents) != len(ids):
        raise IndexResponseError("Incomplete index response")
    result = {}
    for document in documents:
        if not isinstance(document, Mapping):
            raise IndexResponseError("Invalid index response")
        file_id = document.get("_id")
        if (
            file_id not in ids
            or file_id in result
            or "error" in document
            or type(document.get("found")) is not bool
            or (
                document["found"]
                and not isinstance(document.get("_source"), dict)
            )
        ):
            raise IndexResponseError("Invalid index response")
        result[file_id] = document["_source"] if document["found"] else None
    return result


@contextmanager
def object_inventory(
    client,
    bucket: str,
    consignment: str | None,
    list_options: Mapping[str, Any],
) -> Iterator[Inventory]:
    """Keep the per-consignment object index on temporary disk, not in memory."""
    with tempfile.TemporaryDirectory(
        prefix="record-report-inventory-"
    ) as directory:
        connection = sqlite3.connect(f"{directory}/inventory.sqlite")
        try:
            connection.execute(
                "CREATE TABLE objects (key TEXT PRIMARY KEY, size INTEGER NOT NULL)"
            )
            if consignment:
                for page in client.get_paginator("list_objects_v2").paginate(
                    Bucket=bucket,
                    Prefix=f"{consignment}/",
                    PaginationConfig={"PageSize": 1000},
                    **list_options,
                ):
                    for item in page.get("Contents", []):
                        key, size = item["Key"], item["Size"]
                        if (
                            not isinstance(key, str)
                            or not key.startswith(f"{consignment}/")
                            or type(size) is not int
                            or size < 0
                        ):
                            raise InventoryError("Invalid object inventory")
                        try:
                            connection.execute(
                                "INSERT INTO objects VALUES (?, ?)", (key, size)
                            )
                        except sqlite3.IntegrityError as error:
                            raise InventoryError(
                                "Duplicate object inventory key"
                            ) from error
                connection.commit()
            yield Inventory(connection)
        finally:
            connection.close()


def publish_objects(
    s3,
    bucket: str,
    output: Path,
    run_id: str,
    storage_options: Mapping[str, Any],
) -> None:
    """Upload both files, writing the summary completion marker last."""
    with (
        (output / "counts.csv").open("rb") as counts,
        (output / "summary.json").open("rb") as summary,
    ):
        for filename, stream in (
            ("counts.csv", counts),
            ("summary.json", summary),
        ):
            s3.put_object(
                Bucket=bucket,
                Key=f"runs/{run_id}/{filename}",
                Body=stream,
                # Never overwrite output from another task with the same run ID.
                IfNoneMatch="*",
                ContentType="application/json"
                if filename.endswith(".json")
                else "text/csv",
                **storage_options,
            )
