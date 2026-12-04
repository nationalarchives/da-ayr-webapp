from unittest.mock import Mock, patch

import pytest

from app.main.util.result_formatting import (
    _filter_opensearch_highlight_results,
    _format_opensearch_results,
    _rearrange_opensearch_results_for_relevant_fields,
    _reorder_fields,
)

from app.main.util.search_utils import OPENSEARCH_FIELD_NAME_MAP

@pytest.mark.parametrize(
    "input_results, expected_output",
    [
        # Case 1: All keys in highlight are valid (present in OPENSEARCH_FIELD_NAME_MAP)
        (
            [
                {
                    "highlight": {
                        key: [f"match_{key}"]
                        for key in OPENSEARCH_FIELD_NAME_MAP.keys()
                    }
                }
            ],
            [
                {
                    "highlight": {
                        key: [f"match_{key}"]
                        for key in OPENSEARCH_FIELD_NAME_MAP.keys()
                    }
                }
            ],
        ),
        # Case 2: Some keys in highlight are invalid (not in OPENSEARCH_FIELD_NAME_MAP)
        (
            [
                {
                    "highlight": {
                        "invalid_key_1": ["match_invalid_1"],
                        "file_name": ["match_file_name"],
                        "invalid_key_2": ["match_invalid_2"],
                        "description": ["match_description"],
                    }
                }
            ],
            [
                {
                    "highlight": {
                        "file_name": ["match_file_name"],
                        "description": ["match_description"],
                    }
                }
            ],
        ),
        # Case 3: Highlight contains only invalid keys
        (
            [
                {
                    "highlight": {
                        "invalid_key_1": ["match_invalid_1"],
                        "invalid_key_2": ["match_invalid_2"],
                    }
                }
            ],
            [{"highlight": {}}],
        ),
        # Case 4: Highlight is empty
        (
            [{"highlight": {}}],
            [{"highlight": {}}],
        ),
        # Case 5: No highlight key in the result
        (
            [{"title": "Title without highlight"}],
            [{"title": "Title without highlight"}],
        ),
        # Case 6: Empty results list
        (
            [],
            [],
        ),
    ],
)
def test_filter_opensearch_highlight_results(input_results, expected_output):
    assert _filter_opensearch_highlight_results(input_results) == expected_output


@pytest.mark.parametrize(
    "results, expected",
    [
        # typical case with one date in correct format
        (
            [{"_source": {"event_date": "2024-10-30T13:45:30"}}],
            [{"_source": {"event_date": "30/10/2024"}}],
        ),
        # multiple dates in the correct format
        (
            [
                {
                    "_source": {
                        "event_date": "2024-10-30T13:45:30",
                        "creation_date": "2023-08-20T07:15:00",
                    }
                }
            ],
            [
                {
                    "_source": {
                        "event_date": "30/10/2024",
                        "creation_date": "20/08/2023",
                    }
                }
            ],
        ),
        # no date field
        (
            [
                {
                    "_source": {
                        "name": "Test Event",
                        "description": "An event description",
                    }
                }
            ],
            [
                {
                    "_source": {
                        "name": "Test Event",
                        "description": "An event description",
                    }
                }
            ],
        ),
        # empty date string
        ([{"_source": {"event_date": ""}}], [{"_source": {"event_date": ""}}]),
        # invalid date format (should return the original string)
        (
            [{"_source": {"event_date": "30-10-2024 13:45"}}],
            [{"_source": {"event_date": "30-10-2024 13:45"}}],
        ),
        # empty results list
        ([], []),
    ],
)
def test_format_opensearch_results(results, expected):
    actual = _format_opensearch_results(results)
    assert actual == expected


@pytest.mark.parametrize(
    "results, sort, expected_results",
    [
        # test case 1: sort by file_name, so file_name should be first
        (
            [
                {
                    "highlight": {
                        "file_name": ["example.txt"],
                        "description": ["desc"],
                    }
                }
            ],
            "file_name",
            [
                {
                    "highlight": {
                        "file_name": ["example.txt"],
                        "description": ["desc"],
                    }
                }
            ],
        ),
        # test case 2: sort by description, so description should be first, file_name second
        (
            [
                {
                    "highlight": {
                        "file_name": ["example.txt"],
                        "description": ["desc"],
                    }
                }
            ],
            "description",
            [
                {
                    "highlight": {
                        "description": ["desc"],
                        "file_name": ["example.txt"],
                    }
                }
            ],
        ),
        # test case 3: sort by metadata, file_name should be second to last, content last
        (
            [
                {
                    "highlight": {
                        "file_name": ["example.txt"],
                        "content": ["content1"],
                        "description": ["desc"],
                    }
                }
            ],
            "metadata",
            [
                {
                    "highlight": {
                        "description": ["desc"],
                        "file_name": ["example.txt"],
                        "content": ["content1"],
                    }
                }
            ],
        ),
        # test case 4: sort by content, so content should be first, file_name second
        (
            [
                {
                    "highlight": {
                        "file_name": ["example.txt"],
                        "content": ["content1"],
                        "description": ["desc"],
                    }
                }
            ],
            "content",
            [
                {
                    "highlight": {
                        "content": ["content1"],
                        "file_name": ["example.txt"],
                        "description": ["desc"],
                    }
                }
            ],
        ),
        # edge case 1: empty highlight dictionary
        (
            [{"highlight": {}}],
            "content",
            [{"highlight": {}}],
        ),
        # edge case 2: highlight without relevant fields
        (
            [{"highlight": {"metadata.size": ["1MB"], "author": ["John Doe"]}}],
            "file_name",
            [{"highlight": {"metadata.size": ["1MB"], "author": ["John Doe"]}}],
        ),
        # edge case 3: missing highlight field entirely
        (
            [{}],
            "content",
            [{}],
        ),
        # edge case 4: sorting order has no effect with unrelated fields
        (
            [
                {
                    "highlight": {
                        "content": ["content1"],
                        "file_name": ["example.txt"],
                    }
                }
            ],
            "non_existing_field",
            [
                {
                    "highlight": {
                        "content": ["content1"],
                        "file_name": ["example.txt"],
                    }
                }
            ],
        ),
    ],
)
def test_rearrange_opensearch_results_for_relevant_fields(
    results, sort, expected_results
):
    """
    Test the rearrange_opensearch_results_for_relevant_fields function to ensure it correctly
    reorders the entire result.
    """
    rearranged_results = _rearrange_opensearch_results_for_relevant_fields(
        results, sort
    )
    assert rearranged_results == expected_results


@pytest.mark.parametrize(
    "fields, priority_fields, last_fields, expected_order",
    [
        # test case 1: Prioritize file_name at the top
        (
            {
                "file_name": "file1",
                "description": "desc1",
                "content": "content1",
            },
            ["file_name"],
            [],
            {
                "file_name": "file1",
                "description": "desc1",
                "content": "content1",
            },
        ),
        # test case 2: Prioritize description and then file_name
        (
            {
                "file_name": "file1",
                "description": "desc1",
                "content": "content1",
            },
            ["description", "file_name"],
            [],
            {
                "description": "desc1",
                "file_name": "file1",
                "content": "content1",
            },
        ),
        # test case 3: Move file_name and content to the bottom
        (
            {
                "file_name": "file1",
                "description": "desc1",
                "content": "content1",
            },
            [],
            ["file_name", "content"],
            {
                "description": "desc1",
                "file_name": "file1",
                "content": "content1",
            },
        ),
        # test case 4: Prioritize content, then file_name
        (
            {
                "file_name": "file1",
                "description": "desc1",
                "content": "content1",
            },
            ["content", "file_name"],
            [],
            {
                "content": "content1",
                "file_name": "file1",
                "description": "desc1",
            },
        ),
        # edge case 1: No fields present
        ({}, ["file_name"], [], {}),
        # edge case 2: All fields should be prioritized
        ({"file_name": "file1"}, ["file_name"], [], {"file_name": "file1"}),
        # edge case 3: Priority and last fields overlap
        (
            {"file_name": "file1", "description": "desc1"},
            ["file_name"],
            ["file_name"],
            {"file_name": "file1", "description": "desc1"},
        ),
        # edge case 4: Fields exist in middle but should be prioritized to last
        (
            {"description": "desc1", "file_name": "file1"},
            [],
            ["file_name"],
            {"description": "desc1", "file_name": "file1"},
        ),
    ],
)
def test_reorder_fields(fields, priority_fields, last_fields, expected_order):
    """
    Test the reorder_fields function to ensure it rearranges fields correctly.
    """
    assert (
        _reorder_fields(fields, priority_fields, last_fields) == expected_order
    )
