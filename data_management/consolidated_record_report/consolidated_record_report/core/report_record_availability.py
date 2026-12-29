"""Classify and aggregate observations from the report's data sources."""

import csv
import json
import os
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from consolidated_record_report.core.report_errors import (
    ObservationError,
)
from format_policy import (
    CONVERTIBLE_PUIDS,
    SUPPORTED_TEXTRACT_PUIDS,
    TEXTRACT_FILE_PUIDS_CONVERT_TO_SUPPORTED_MAP,
    UNIVERSAL_VIEWER_SUPPORTED_APPLICATION_PUIDS,
    UNIVERSAL_VIEWER_SUPPORTED_IMAGE_PUIDS,
)

NATIVE_PUIDS = (
    UNIVERSAL_VIEWER_SUPPORTED_APPLICATION_PUIDS.keys()
    | UNIVERSAL_VIEWER_SUPPORTED_IMAGE_PUIDS.keys()
)
EXTRACTION_PUIDS = (
    SUPPORTED_TEXTRACT_PUIDS.keys()
    | TEXTRACT_FILE_PUIDS_CONVERT_TO_SUPPORTED_MAP.keys()
)
PUID_PATTERN = re.compile(r"(?:x-)?fmt/\d+")
ORIGINAL_SIZE_BOUNDS = (
    (1_000, "1 to 999 bytes"),
    (10_000, "1 KB to <10 KB"),
    (100_000, "10 KB to <100 KB"),
    (1_000_000, "100 KB to <1 MB"),
    (10_000_000, "1 MB to <10 MB"),
    (100_000_000, "10 MB to <100 MB"),
    (1_000_000_000, "100 MB to <1 GB"),
    (10_000_000_000, "1 GB to <10 GB"),
    (100_000_000_000, "10 GB to <100 GB"),
    (1_000_000_000_000, "100 GB to <1 TB"),
)
ORIGINAL_SIZE_GROUPS = (
    "0 bytes",
    *(label for _, label in ORIGINAL_SIZE_BOUNDS),
    "1 TB and above",
    "missing",
    "unknown",
)


@dataclass(frozen=True, slots=True)
class FileObservation:
    """Source observations for one database file.

    A None document means the file is not indexed. A None object size means
    the object is missing, unless storage_unknown is True.
    """

    puid: str
    document: Mapping | None
    original_size: int | None
    copy_size: int | None
    storage_unknown: bool = False

    def __post_init__(self):
        if type(self.storage_unknown) is not bool:
            raise ObservationError("Invalid storage observation")
        for size in (self.original_size, self.copy_size):
            # bool is an int subclass, but it is not a valid object size.
            if size is not None and (type(size) is not int or size < 0):
                raise ObservationError("Invalid object size")
            if self.storage_unknown and size is not None:
                raise ObservationError(
                    "Unknown storage cannot have a known size"
                )
        if self.document is not None:
            for field in ("file_puid", "text_extraction_status", "content"):
                value = self.document.get(field)
                if value is not None and not isinstance(value, str):
                    raise ObservationError(f"Invalid indexed {field}")


def original_size_group(size: int) -> str:
    if type(size) is not int or size < 0:
        raise ValueError("Original size must be a non-negative integer")
    if size == 0:
        return "0 bytes"
    return next(
        (label for upper, label in ORIGINAL_SIZE_BOUNDS if size < upper),
        "1 TB and above",
    )


def index_metric(item: FileObservation) -> tuple[str, str]:
    return (
        ("not_indexed", "cause_unknown")
        if item.document is None
        else ("indexed", "metadata_present")
    )


def text_status_metric(item: FileObservation) -> tuple[str, str]:
    if item.document is None:
        return "not_indexed", ""
    status = item.document.get("text_extraction_status")
    if status in ("FAILED", "SKIPPED", "SUCCEEDED"):
        return status.lower(), ""
    return "unknown", ""


def text_metric(item: FileObservation) -> tuple[str, str]:
    document = item.document
    if document is None:
        return "not_indexed", "metadata_absent"
    content = document.get("content")
    if content and content.strip():
        return "content_available", "non_empty_text"
    status = document.get("text_extraction_status")
    if status == "FAILED":
        return "failed", "error_not_recorded_in_index"
    if status == "SKIPPED":
        puid = document.get("file_puid")
        if puid in (None, "", "None", "null"):
            return "skipped", "missing_indexed_file_type"
        if puid not in EXTRACTION_PUIDS:
            return "skipped", "indexed_type_unsupported_by_current_extractor"
        return "skipped", "supported_type_skipped_reason_unknown"
    if status == "SUCCEEDED":
        return "succeeded_without_text", (
            "empty_or_whitespace_text"
            if "content" in document
            else "content_field_missing"
        )
    return "no_text", "missing_status" if not status else "unrecognised_status"


def policy_metric(item: FileObservation) -> tuple[str, str]:
    if not PUID_PATTERN.fullmatch(item.puid):
        return "unknown", ""
    if item.puid in NATIVE_PUIDS:
        return "native", ""
    if item.puid in CONVERTIBLE_PUIDS:
        return "convertible", ""
    return "unsupported", ""


def copy_metric(item: FileObservation) -> tuple[str, str]:
    if item.storage_unknown:
        return "unknown", ""
    if item.copy_size is None:
        return "missing", ""
    return ("empty" if item.copy_size == 0 else "available"), ""


def access_metric(item: FileObservation) -> tuple[str, str]:
    policy, _ = policy_metric(item)
    if policy == "unknown":
        return "unknown", "storage_or_format_unknown"
    if policy == "unsupported":
        return "not_renderable", "unsupported_viewer_type"
    if item.storage_unknown:
        return "unknown", "storage_or_format_unknown"
    if policy == "native":
        if item.original_size is None:
            return "not_renderable", "native_original_missing"
        if item.original_size == 0:
            return "not_renderable", "native_original_empty"
        return "native_original_available", "native_type"
    if item.copy_size is None:
        return (
            "not_renderable",
            "supported_conversion_but_copy_missing_cause_unknown",
        )
    if item.copy_size == 0:
        return "not_renderable", "access_copy_empty"
    return "access_copy_available", "access_copy_present"


def size_metric(item: FileObservation) -> tuple[str, str]:
    if item.storage_unknown:
        return "unknown", ""
    if item.original_size is None:
        return "missing", ""
    return original_size_group(item.original_size), ""


METRICS: tuple[
    tuple[str, Callable[[FileObservation], tuple[str, str]]], ...
] = (
    ("index", index_metric),
    ("text", text_metric),
    ("text_status", text_status_metric),
    ("format_policy", policy_metric),
    ("access", access_metric),
    ("access_copy", copy_metric),
    ("original_size", size_metric),
)


def write_report(
    rows: Iterable[FileObservation], output: Path, *, scope_type: str
) -> dict[str, Any]:
    """Write aggregates; summary.json is the completion marker."""
    if scope_type not in {"single_consignment", "all_files"}:
        raise ValueError("Invalid scope type")
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    started = datetime.now(timezone.utc).isoformat()
    totals = Counter()
    counts = Counter(
        {
            ("original_size", group, "", "", ""): 0
            for group in ORIGINAL_SIZE_GROUPS
        }
    )
    for item in rows:
        totals["database_files"] += 1
        puid = item.puid if PUID_PATTERN.fullmatch(item.puid) else "unknown"
        for dimension, metric in METRICS:
            state, reason = metric(item)
            counts[
                (
                    dimension,
                    state,
                    reason,
                    "",
                    "" if dimension == "original_size" else puid,
                )
            ] += 1
            if dimension == "index":
                totals[state] += 1
            elif (
                dimension == "text"
                and item.document is not None
                and state != "content_available"
            ):
                totals["indexed_without_text"] += 1
            elif dimension == "access":
                if state == "not_renderable":
                    totals["not_renderable"] += 1
                elif state == "unknown":
                    totals["renderability_unknown"] += 1
    fields = (
        "dimension",
        "state",
        "reason",
        "error_category",
        "file_puid",
        "count",
    )
    breakdowns = [
        dict(zip(fields, (*key, count), strict=True))
        for key, count in sorted(counts.items())
    ]
    with (output / "counts.csv").open("x", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(breakdowns)
    summary = {
        "started_at": started,
        "completed_at": datetime.now(timezone.utc).isoformat(),
        "scope": {"restricted_details": False, "type": scope_type},
        "webapp_policy_commit": os.environ["WEBAPP_POLICY_COMMIT"],
        "totals": {
            key: totals[key]
            for key in (
                "database_files",
                "indexed",
                "not_indexed",
                "indexed_without_text",
                "not_renderable",
                "renderability_unknown",
            )
        },
        "breakdowns": breakdowns,
    }
    with (output / "summary.json").open("x") as stream:
        json.dump(summary, stream, indent=2)
        stream.write("\n")
    return summary
