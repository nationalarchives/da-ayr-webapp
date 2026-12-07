from app.main.util.record_row_formatting import (
    _format_browse_search_hit_for_record_row,
    _format_search_hit_for_record_row,
)


def test_format_search_hit_with_missing_fields_returns_none_values():
    assert _format_search_hit_for_record_row({}) == {
        "file_id": None,
        "file_name": None,
        "date_of_record": None,
        "series": None,
        "closure_type": None,
        "opening_date": None,
        "transferring_body": None,
        "file_path": None,
        "consignment_reference": None,
        "search_result_snippet": None,
    }


def test_format_search_hit_uses_last_modified_when_end_date_is_missing():
    result = _format_search_hit_for_record_row(
        {"_source": {"date_last_modified": "2024-02-03"}}
    )

    assert result["date_of_record"] == "2024-02-03"


def test_format_search_hit_joins_highlighted_content_as_a_snippet():
    result = _format_search_hit_for_record_row(
        {"highlight": {"content": ["first match", "second match"]}}
    )

    assert result["search_result_snippet"] == "first match ... second match"


def test_format_search_hit_without_highlights_has_no_snippet():
    result = _format_search_hit_for_record_row({"highlight": {}})

    assert result["search_result_snippet"] is None


def test_format_browse_hit_with_missing_fields_returns_none_values():
    assert _format_browse_search_hit_for_record_row({}) == {
        "transferring_body_id": None,
        "transferring_body": None,
        "series_id": None,
        "series": None,
        "consignment_id": None,
        "consignment_reference": None,
        "consignment_transfer_complete_date": None,
        "file_id": None,
        "file_name": None,
        "file_path": None,
        "closure_type": None,
        "opening_date": None,
        "date_of_record": None,
    }


def test_format_browse_hit_uses_last_modified_when_end_date_is_missing():
    result = _format_browse_search_hit_for_record_row(
        {"_source": {"date_last_modified": "2024-02-03T00:00:00Z"}}
    )

    assert result["date_of_record"] == "03/02/2024"


def test_format_browse_hit_preserves_invalid_dates():
    result = _format_browse_search_hit_for_record_row(
        {
            "_source": {
                "consignment_transfer_complete_date": "not-a-date",
                "opening_date": "2024-13-40",
                "end_date": "not-a-date",
            }
        }
    )

    assert result["consignment_transfer_complete_date"] == "not-a-date"
    assert result["opening_date"] == "2024-13-40"
    assert result["date_of_record"] == "not-a-date"
