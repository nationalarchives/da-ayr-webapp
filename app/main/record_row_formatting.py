import hmac
import secrets
import uuid
from datetime import datetime

def _format_search_hit_for_record_row(search_record):
    source = search_record.get("_source") or {}
    snippet = None
    highlight = search_record.get("highlight") or {}
    if highlight.get("content"):
        snippet = " ... ".join(highlight["content"])

    return {
        "file_id": source.get("file_id"),
        "file_name": source.get("file_name"),
        "date_of_record": source.get("end_date")
        or source.get("date_last_modified"),
        "series": source.get("series_name") or source.get("series"),
        "closure_type": source.get("closure_type"),
        "opening_date": source.get("opening_date"),
        "transferring_body": source.get("transferring_body"),
        "file_path": source.get("file_path"),
        "consignment_reference": source.get("consignment_reference"),
        "search_result_snippet": snippet,
    }


def _format_browse_search_hit_for_record_row(search_record):
    source = search_record.get("_source") or {}
    return {
        "transferring_body_id": source.get("transferring_body_id"),
        "transferring_body": source.get("transferring_body"),
        "series_id": source.get("series_id"),
        "series": source.get("series_name"),
        "consignment_id": source.get("consignment_id"),
        "consignment_reference": source.get("consignment_reference"),
        "consignment_transfer_complete_date": _format_browse_date(
            source.get("consignment_transfer_complete_date")
        ),
        "file_id": source.get("file_id"),
        "file_name": source.get("file_name"),
        "file_path": source.get("file_path"),
        "closure_type": source.get("closure_type"),
        "opening_date": _format_browse_date(source.get("opening_date")),
        "date_of_record": _format_browse_date(
            source.get("end_date") or source.get("date_last_modified")
        ),
    }


def _format_browse_date(value):
    if not isinstance(value, str):
        return value

    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).strftime(
            "%d/%m/%Y"
        )
    except ValueError:
        return value
