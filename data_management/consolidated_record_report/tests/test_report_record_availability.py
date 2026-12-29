import csv
import json
import os

import pytest
from consolidated_record_report.core.report_record_availability import (
    METRICS,
    ORIGINAL_SIZE_GROUPS,
    FileObservation,
    access_metric,
    copy_metric,
    index_metric,
    original_size_group,
    policy_metric,
    size_metric,
    text_metric,
    text_status_metric,
    write_report,
)

from format_policy import (
    CONVERTIBLE_PUIDS,
    UNIVERSAL_VIEWER_SUPPORTED_APPLICATION_PUIDS,
    UNIVERSAL_VIEWER_SUPPORTED_IMAGE_PUIDS,
)


def item(puid="fmt/412", document=None, original=10, copy=None, unknown=False):
    return FileObservation(puid, document, original, copy, unknown)


@pytest.mark.parametrize(
    "puid",
    [
        *UNIVERSAL_VIEWER_SUPPORTED_APPLICATION_PUIDS,
        *UNIVERSAL_VIEWER_SUPPORTED_IMAGE_PUIDS,
    ],
)
def test_native_policy_uses_original(puid):
    assert policy_metric(item(puid)) == ("native", "")
    assert access_metric(item(puid)) == (
        "native_original_available",
        "native_type",
    )
    assert access_metric(item(puid, original=None, copy=10)) == (
        "not_renderable",
        "native_original_missing",
    )
    assert access_metric(item(puid, original=0)) == (
        "not_renderable",
        "native_original_empty",
    )


@pytest.mark.parametrize("puid", CONVERTIBLE_PUIDS)
def test_convertible_policy_uses_copy(puid):
    assert policy_metric(item(puid)) == ("convertible", "")
    assert access_metric(item(puid, copy=10)) == (
        "access_copy_available",
        "access_copy_present",
    )
    assert access_metric(item(puid)) == (
        "not_renderable",
        "supported_conversion_but_copy_missing_cause_unknown",
    )
    assert access_metric(item(puid, copy=0)) == (
        "not_renderable",
        "access_copy_empty",
    )


@pytest.mark.parametrize("puid", ["", "invalid", "fmt/99999"])
def test_unknown_and_unsupported_policy(puid):
    policy = policy_metric(item(puid, copy=10))[0]
    assert policy == ("unsupported" if puid == "fmt/99999" else "unknown")
    assert access_metric(item(puid, copy=10))[0] == (
        "not_renderable" if policy == "unsupported" else "unknown"
    )


@pytest.mark.parametrize("puid", ["fmt/20", "fmt/412"])
def test_storage_unknown_does_not_count_as_missing(puid):
    obs = item(puid, original=None, copy=None, unknown=True)
    assert size_metric(obs) == ("unknown", "")
    assert copy_metric(obs) == ("unknown", "")
    assert access_metric(obs) == ("unknown", "storage_or_format_unknown")


@pytest.mark.parametrize(
    "size,expected", [(None, "missing"), (0, "empty"), (1, "available")]
)
def test_access_copy_presence_is_independent_of_policy(size, expected):
    assert copy_metric(item("fmt/20", copy=size)) == (expected, "")


@pytest.mark.parametrize(
    "size,expected",
    [
        (0, "0 bytes"),
        (1, "1 to 999 bytes"),
        (999, "1 to 999 bytes"),
        (1000, "1 KB to <10 KB"),
        (9999, "1 KB to <10 KB"),
        (10000, "10 KB to <100 KB"),
        (100000, "100 KB to <1 MB"),
        (1000000, "1 MB to <10 MB"),
        (10000000, "10 MB to <100 MB"),
        (100000000, "100 MB to <1 GB"),
        (1000000000, "1 GB to <10 GB"),
        (10000000000, "10 GB to <100 GB"),
        (100000000000, "100 GB to <1 TB"),
        (1000000000000, "1 TB and above"),
    ],
)
def test_size_boundaries(size, expected):
    assert original_size_group(size) == expected


@pytest.mark.parametrize("size", [-1, True, 1.5, None])
def test_invalid_size(size):
    with pytest.raises(ValueError):
        original_size_group(size)


@pytest.mark.parametrize(
    "document,state,reason",
    [
        (None, "not_indexed", "metadata_absent"),
        (
            {"content": "text", "text_extraction_status": "FAILED"},
            "content_available",
            "non_empty_text",
        ),
        (
            {"text_extraction_status": "FAILED"},
            "failed",
            "error_not_recorded_in_index",
        ),
        (
            {"text_extraction_status": "SKIPPED", "file_puid": "fmt/99999"},
            "skipped",
            "indexed_type_unsupported_by_current_extractor",
        ),
        (
            {"text_extraction_status": "SKIPPED", "file_puid": "fmt/20"},
            "skipped",
            "supported_type_skipped_reason_unknown",
        ),
        (
            {"text_extraction_status": "SKIPPED"},
            "skipped",
            "missing_indexed_file_type",
        ),
        (
            {"text_extraction_status": "SUCCEEDED", "content": " "},
            "succeeded_without_text",
            "empty_or_whitespace_text",
        ),
        (
            {"text_extraction_status": "SUCCEEDED"},
            "succeeded_without_text",
            "content_field_missing",
        ),
        ({}, "no_text", "missing_status"),
        ({"text_extraction_status": "OTHER"}, "no_text", "unrecognised_status"),
    ],
)
def test_text_metric(document, state, reason):
    assert text_metric(item(document=document)) == (state, reason)


@pytest.mark.parametrize("status", ["FAILED", "SKIPPED", "SUCCEEDED"])
def test_indexed_status_independent_of_content(status):
    obs = item(document={"text_extraction_status": status, "content": "text"})
    assert text_status_metric(obs) == (status.lower(), "")
    assert text_metric(obs)[0] == "content_available"
    assert index_metric(obs) == ("indexed", "metadata_present")


@pytest.mark.parametrize(
    "kwargs",
    [
        {"original": -1},
        {"copy": True},
        {"copy": 1.5},
        {"unknown": True},
        {"document": {"content": []}},
        {"document": {"text_extraction_status": []}},
        {"document": {"file_puid": []}},
    ],
)
def test_invalid_observations_fail(kwargs):
    with pytest.raises(ValueError):
        item(**kwargs)


def test_aggregate_shapes_privacy_and_dimension_totals(tmp_path):
    observations = [
        item(
            "fmt/20", {"content": "secret", "text_extraction_status": "FAILED"}
        ),
        item("fmt/412", None, 1000, None),
        item("sensitive-invalid-puid", {}, None, None, True),
    ]
    output = tmp_path / "report"
    summary = write_report(
        iter(observations), output, scope_type="single_consignment"
    )
    assert summary["scope"] == {
        "restricted_details": False,
        "type": "single_consignment",
    }
    assert summary["webapp_policy_commit"] == os.environ["WEBAPP_POLICY_COMMIT"]
    assert summary["totals"] == {
        "database_files": 3,
        "indexed": 2,
        "not_indexed": 1,
        "indexed_without_text": 1,
        "not_renderable": 1,
        "renderability_unknown": 1,
    }
    for dimension, _ in METRICS:
        assert (
            sum(
                row["count"]
                for row in summary["breakdowns"]
                if row["dimension"] == dimension
            )
            == 3
        )
    sizes = {
        row["state"]
        for row in summary["breakdowns"]
        if row["dimension"] == "original_size"
    }
    assert sizes == set(ORIGINAL_SIZE_GROUPS)
    with (output / "counts.csv").open() as stream:
        csv_rows = list(csv.DictReader(stream))
    assert len(csv_rows) == len(summary["breakdowns"])
    assert all(not row["error_category"] for row in csv_rows)
    assert "secret" not in json.dumps(summary)
    assert "sensitive-invalid-puid" not in json.dumps(summary)
    assert output.stat().st_mode & 0o777 == 0o700
    with pytest.raises(FileExistsError):
        write_report([], output, scope_type="all_files")


def test_status_breakdown_by_puid_includes_content_and_not_indexed(tmp_path):
    rows = [
        item("fmt/20", {"content": "text", "text_extraction_status": "FAILED"}),
        item("fmt/20", {"text_extraction_status": "FAILED"}),
        item(
            "fmt/412",
            {"text_extraction_status": "SKIPPED", "file_puid": "fmt/412"},
        ),
        item("fmt/412"),
    ]
    summary = write_report(rows, tmp_path / "report", scope_type="all_files")
    statuses = {
        (row["state"], row["file_puid"]): row["count"]
        for row in summary["breakdowns"]
        if row["dimension"] == "text_status"
    }
    assert statuses == {
        ("failed", "fmt/20"): 2,
        ("skipped", "fmt/412"): 1,
        ("not_indexed", "fmt/412"): 1,
    }


def test_failure_does_not_publish_summary(tmp_path):
    def broken():
        yield item()
        raise RuntimeError("source failure")

    output = tmp_path / "report"
    with pytest.raises(RuntimeError):
        write_report(broken(), output, scope_type="all_files")
    assert not (output / "summary.json").exists()


def test_empty_report_and_invalid_scope(tmp_path):
    summary = write_report([], tmp_path / "empty", scope_type="all_files")
    assert summary["totals"]["database_files"] == 0
    assert len(summary["breakdowns"]) == len(ORIGINAL_SIZE_GROUPS)
    with pytest.raises(ValueError):
        write_report([], tmp_path / "invalid", scope_type="unknown")
