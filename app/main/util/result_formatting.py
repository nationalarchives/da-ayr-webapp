from app.main.util.date_validator import format_opensearch_date

OPENSEARCH_FIELD_NAME_MAP = {
    "file_name": {"display_name": "File name", "allow_fuzzy": True},
    "description": {"display_name": "Description", "allow_fuzzy": True},
    "transferring_body": {
        "display_name": "Transferring body",
        "allow_fuzzy": True,
    },
    "foi_exemption_code": {"display_name": "FOI code", "allow_fuzzy": True},
    "content": {"display_name": "Content", "allow_fuzzy": True},
    "closure_start_date": {
        "display_name": "Closure start date",
        "allow_fuzzy": False,
    },
    "end_date": {"display_name": "Record date", "allow_fuzzy": False},
    "date_last_modified": {"display_name": "Record date", "allow_fuzzy": False},
    "citeable_reference": {
        "display_name": "Citeable reference",
        "allow_fuzzy": False,
    },
    "series_name": {"display_name": "Series name", "allow_fuzzy": False},
    "transferring_body_description": {
        "display_name": "Transferring body description",
        "allow_fuzzy": True,
    },
    "consignment_reference": {
        "display_name": "Consignment ref",
        "allow_fuzzy": False,
    },
}

def format_opensearch_results(results):
    """Format date fields of the _source object inside results"""
    results_clone = results.copy()
    for result in results_clone:
        for key, value in result["_source"].items():
            if "date" in key:
                result["_source"][key] = format_opensearch_date(value or "")
    return results_clone


def filter_opensearch_highlight_results(results):
    """Filter highlight results for fields that are not needed"""
    results_clone = results.copy()
    for result in results_clone:
        if result.get("highlight", None):
            keys_to_remove = [
                key
                for key in result["highlight"].keys()
                if key not in OPENSEARCH_FIELD_NAME_MAP
            ]
            for key in keys_to_remove:
                del result["highlight"][key]
    return results_clone


def rearrange_opensearch_results_for_relevant_fields(results, sort):
    """
    Rearrange OpenSearch results to display relevant highlight fields based on the specified sort order.

    Args:
        results (list): A list of OpenSearch result dictionaries.
        sort (str): The field used for sorting ("file_name", "description", "metadata", or "content").

    Returns:
        list: The rearranged OpenSearch results with updated highlight fields.
    """
    results_clone = results.copy()

    for result in results_clone:
        if "highlight" not in result:
            continue
        highlight_fields = result["highlight"]

        if sort == "file_name":
            ordered_highlight = reorder_fields(highlight_fields, ["file_name"])
        elif sort == "description":
            ordered_highlight = reorder_fields(
                highlight_fields, ["description", "file_name"]
            )
        elif sort == "metadata":
            ordered_highlight = reorder_fields(
                highlight_fields, [], ["file_name", "content"]
            )
        elif sort == "content":
            ordered_highlight = reorder_fields(
                highlight_fields, ["content", "file_name"]
            )
        else:
            ordered_highlight = highlight_fields

        result["highlight"] = ordered_highlight

    return results_clone


def reorder_fields(fields, priority_fields=[], last_fields=[]):
    """
    Rearranges a dictionary's fields based on priority and last field rules.

    Args:
        fields (dict): Dictionary of fields to reorder.
        priority_fields (list): Fields to move to the top in order.
        last_fields (list): Fields to move to the bottom in order.

    Returns:
        dict: Reordered dictionary of fields.
    """
    fields_at_top = {k: fields[k] for k in priority_fields if k in fields}
    fields_at_bottom = {k: fields[k] for k in last_fields if k in fields}
    middle_fields = {
        k: v
        for k, v in fields.items()
        if k not in fields_at_top and k not in fields_at_bottom
    }
    ordered_fields = {**fields_at_top, **middle_fields, **fields_at_bottom}

    return ordered_fields


def post_process_opensearch_results(results, sort):
    results = format_opensearch_results(results)
    results = filter_opensearch_highlight_results(results)
    results = rearrange_opensearch_results_for_relevant_fields(results, sort)
    return results