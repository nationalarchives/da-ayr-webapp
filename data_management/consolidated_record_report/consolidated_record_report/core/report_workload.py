"""Run the report independently of service authentication and deployment."""

import tempfile
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager
from pathlib import Path
from typing import Any

from consolidated_record_report.core.report_reconciliation import (
    ObjectInventory,
    reconciled_rows,
)
from consolidated_record_report.core.report_record_availability import (
    write_report,
)

FILE_QUERY = """
SELECT f."FileId"::text AS file_id,
       c."ConsignmentReference" AS consignment_reference,
       ffid."PUID" AS file_puid
FROM public."File" f
LEFT JOIN public."Consignment" c ON c."ConsignmentId" = f."ConsignmentId"
LEFT JOIN public."FFIDMetadata" ffid ON ffid."FileId" = f."FileId"
WHERE f."FileType" = 'File'
"""


def run_report(
    connection,
    config: Mapping[str, str],
    scope: str,
    run_id: str,
    load_documents: Callable[[list[str]], dict[str, Mapping[str, Any] | None]],
    load_inventory: Callable[
        [str, str | None], AbstractContextManager[ObjectInventory]
    ],
    publish: Callable[[Path, str], None],
) -> dict[str, Any]:
    """Query, reconcile and publish a complete report using supplied services."""
    if scope:
        with connection.cursor() as cursor:
            cursor.execute(
                'SELECT EXISTS (SELECT 1 FROM public."Consignment" '
                'WHERE "ConsignmentReference" = %s)',
                (scope,),
            )
            if not cursor.fetchone()[0]:
                raise ValueError("Consignment not found")

    with tempfile.TemporaryDirectory(prefix="record-report-") as temporary:
        output = Path(temporary) / "report"
        # A named cursor streams rows instead of loading the entire result.
        with connection.cursor(name="record_availability") as cursor:
            cursor.itersize = 1_000
            query = FILE_QUERY
            parameters = ()
            if scope:
                query += ' AND c."ConsignmentReference" = %s'
                parameters = (scope,)
            # Reconciliation groups adjacent consignments and detects duplicate IDs.
            query += ' ORDER BY c."ConsignmentReference", f."FileId"'
            cursor.execute(query, parameters)
            summary = write_report(
                reconciled_rows(cursor, config, load_documents, load_inventory),
                output,
                scope_type="single_consignment" if scope else "all_files",
            )
        # End the read-only transaction before potentially slow uploads.
        connection.rollback()
        publish(output, run_id)
    return {"run_id": run_id, "totals": summary["totals"]}
