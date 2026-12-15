"""Join database records with index and object-store observations."""

from collections.abc import Callable, Iterator, Mapping
from contextlib import AbstractContextManager
from itertools import batched, groupby
from typing import Any, Protocol

from consolidated_record_report.core.report_errors import (
    DuplicateRecordError,
)
from consolidated_record_report.core.report_record_availability import (
    FileObservation,
)

BATCH_SIZE = 25


class ObjectInventory(Protocol):
    """Only key lookup is needed, regardless of inventory storage."""

    def get(self, key: str) -> int | None: ...


def reconciled_rows(
    cursor,
    config: Mapping[str, str],
    load_documents: Callable[[list[str]], dict[str, Mapping[str, Any] | None]],
    load_inventory: Callable[
        [str, str | None], AbstractContextManager[ObjectInventory]
    ],
) -> Iterator[FileObservation]:
    """Yield one database-backed observation per file, failing on incomplete lookups."""
    previous_id = None
    # groupby groups adjacent rows; the database query must order by consignment.
    for consignment, files in groupby(cursor, lambda row: row[1]):
        with (
            load_inventory(config["original_bucket"], consignment) as originals,
            load_inventory(config["access_copy_bucket"], consignment) as copies,
        ):
            for batch in batched(files, BATCH_SIZE):
                ids = [file_id for file_id, _, _ in batch]
                for file_id in ids:
                    if file_id == previous_id:
                        raise DuplicateRecordError("Database duplicate")
                    previous_id = file_id
                documents = load_documents(ids)
                for file_id, _, puid in batch:
                    key = f"{consignment}/{file_id}"
                    yield FileObservation(
                        puid=(puid or "").lower().strip(),
                        document=documents[file_id],
                        original_size=originals.get(key),
                        copy_size=copies.get(key),
                        storage_unknown=not bool(consignment),
                    )
