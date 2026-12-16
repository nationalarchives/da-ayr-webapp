from unittest.mock import Mock, patch

import pytest
from opensearchpy import ConnectionTimeout, OpenSearch, RequestError
from werkzeug.exceptions import (
    GatewayTimeout,
    InternalServerError,
    NotFound,
)

from app.main.util.opensearch_execution import execute_search, setup_opensearch
from app.main.util.search_utils import (
    OPENSEARCH_MINIMUM_SHOULD_MATCH,
    build_dsl_search_query,
    build_search_results_query,
    build_should_clauses,
    extract_search_terms,
    get_all_fields_excluding,
    get_filtered_list,
    get_open_search_fields_to_search_on_and_sorting,
    get_pagination_info,
    is_fuzzy_field,
)

fields_all = [
    "file_name^1",
    "description^1",
    "transferring_body^1",
    "foi_exemption_code^1",
    "content^1",
    "closure_start_date^1",
    "end_date^1",
    "date_last_modified^1",
    "citeable_reference^1",
    "series_name^1",
    "transferring_body_description^1",
    "consignment_reference^1",
]

fields_metadata = [
    "description^1",
    "transferring_body^1",
    "foi_exemption_code^1",
    "closure_start_date^1",
    "end_date^1",
    "date_last_modified^1",
    "citeable_reference^1",
    "series_name^1",
    "transferring_body_description^1",
    "consignment_reference^1",
]

fields_without_file_name = [
    "description^1",
    "transferring_body^1",
    "foi_exemption_code^1",
    "content^1",
    "closure_start_date^1",
    "end_date^1",
    "date_last_modified^1",
    "citeable_reference^1",
    "series_name^1",
    "transferring_body_description^1",
    "consignment_reference^1",
]


@pytest.mark.parametrize(
    "search_area, expected_fields, sort, expected_sorting",
    [
        (
            "all",
            [
                "file_name^3",
                *fields_without_file_name,
            ],
            "file_name",
            [{"_score": {"order": "desc"}}],
        ),
        (
            "metadata",
            [
                "description^1",
                "transferring_body^1",
                "foi_exemption_code^1",
                "closure_start_date^1",
                "end_date^1",
                "date_last_modified^1",
                "citeable_reference^1",
                "series_name^1",
                "transferring_body_description^1",
                "consignment_reference^1",
            ],
            "metadata",
            [{"_score": {"order": "desc"}}],
        ),
        (
            "record",
            ["file_name^3", "content^1"],
            "file_name",
            [{"_score": {"order": "desc"}}],
        ),
        (
            "all",
            [
                "file_name^3",
                *fields_without_file_name,
            ],
            "file_name",
            [{"_score": {"order": "desc"}}],
        ),
        (
            "all",
            [
                "file_name^2",
                "description^3",
                "transferring_body^1",
                "foi_exemption_code^1",
                "content^1",
                "closure_start_date^1",
                "end_date^1",
                "date_last_modified^1",
                "citeable_reference^1",
                "series_name^1",
                "transferring_body_description^1",
                "consignment_reference^1",
            ],
            "description",
            [{"_score": {"order": "desc"}}],
        ),
        (
            "all",
            [
                "file_name^1",
                "description^1",
                "transferring_body^1",
                "foi_exemption_code^1",
                "content^1",
                "closure_start_date^1",
                "end_date^1",
                "date_last_modified^1",
                "citeable_reference^1",
                "series_name^1",
                "transferring_body_description^1",
                "consignment_reference^1",
            ],
            "content",
            [{"_score": {"order": "desc"}}],
        ),
        (
            "all",
            fields_all,
            "least_matches",
            [{"_score": {"order": "asc"}}],
        ),
        (
            "",
            [
                "file_name^3",
                *fields_without_file_name,
            ],
            "file_name",
            [{"_score": {"order": "desc"}}],
        ),
        (
            None,
            [
                "file_name^3",
                *fields_without_file_name,
            ],
            "file_name",
            [{"_score": {"order": "desc"}}],
        ),
        (
            "invalid_area",
            ["file_name^3", *fields_without_file_name],
            "file_name",
            [{"_score": {"order": "desc"}}],
        ),
    ],
)
def test_get_open_search_fields_to_search_on_and_sorting(
    search_area, expected_fields, sort, expected_sorting
):
    actual_fields, sorting = get_open_search_fields_to_search_on_and_sorting(
        search_area, sort
    )
    assert sorting == expected_sorting
    assert actual_fields == expected_fields


def test_setup_opensearch(app):
    app.config["OPEN_SEARCH_HOST"] = "localhost"
    app.config["OPEN_SEARCH_HTTP_AUTH"] = ("test_user", "test_pass")
    app.config["OPEN_SEARCH_CA_CERTS"] = "test/path/to/certs"
    app.config["OPEN_SEARCH_VERIFY_CERTS"] = True
    client = setup_opensearch()
    assert isinstance(client, OpenSearch)
    assert client.transport.hosts == [{"host": "localhost"}]
    assert client.transport.kwargs.get("http_auth") == (
        "test_user",
        "test_pass",
    )
    assert client.transport.kwargs.get("ca_certs") == "test/path/to/certs"


@patch("app.main.util.opensearch_execution.OpenSearch")
def test_execute_search(mock_open_search, app):
    dsl_query = {"query": {"match_all": {}}}
    response = {
        "timed_out": False,
        "_shards": {"total": 2, "successful": 2, "failed": 0},
        "hits": {"total": {"value": 1}, "hits": [{"_id": "record"}]},
    }
    mock_open_search.search.return_value = response

    assert (
        execute_search(mock_open_search, dsl_query, page=1, per_page=10)
        == response
    )
    mock_open_search.search.assert_called_once_with(
        body={"query": {"match_all": {}}},
        from_=0,
        size=10,
        timeout=10,
    )


@pytest.mark.parametrize("hits", [[], [{"_id": "partial-result"}]])
@patch("app.main.util.opensearch_execution.OpenSearch")
def test_execute_search_rejects_shard_failures(
    mock_open_search, hits, app, caplog
):
    mock_open_search.search.return_value = {
        "_shards": {
            "total": 2,
            "successful": 1,
            "failed": 1,
            "failures": [
                {
                    "reason": {
                        "type": "illegal_argument_exception",
                        "reason": "Highlighting analysis limit exceeded",
                    }
                }
            ],
        },
        "hits": {"total": {"value": 10_000}, "hits": hits},
    }

    with pytest.raises(InternalServerError):
        execute_search(mock_open_search, {}, page=2, per_page=10)

    assert "OpenSearch search failed on 1 shards" in caplog.text
    assert "Highlighting analysis limit exceeded" in caplog.text


@patch("app.main.util.opensearch_execution.OpenSearch")
def test_execute_search_rejects_timed_out_response(
    mock_open_search, app, caplog
):
    mock_open_search.search.return_value = {
        "timed_out": True,
        "_shards": {"failed": 0},
        "hits": {"total": {"value": 0}, "hits": []},
    }

    with pytest.raises(GatewayTimeout):
        execute_search(mock_open_search, {}, page=2, per_page=10)

    assert "OpenSearch search timed out" in caplog.text


@pytest.mark.parametrize(
    "error, expected_exception, expected_log",
    [
        (
            ConnectionTimeout("Search request timed out"),
            GatewayTimeout,
            "OpenSearch search request timed out",
        ),
        (
            RequestError(400, "search_phase_execution_exception"),
            InternalServerError,
            "OpenSearch search request failed",
        ),
    ],
)
@patch("app.main.util.opensearch_execution.OpenSearch")
def test_execute_search_logs_request_errors(
    mock_open_search, error, expected_exception, expected_log, app, caplog
):
    mock_open_search.search.side_effect = error

    with pytest.raises(expected_exception):
        execute_search(mock_open_search, {}, page=1, per_page=10)

    assert expected_log in caplog.text


def test_execute_search_truncates_last_page_to_result_limit(app):
    open_search = Mock()
    open_search.search.return_value = {"hits": {"total": {"value": 10_001}}}

    execute_search(
        open_search,
        {"query": {"match_all": {}}},
        page=1667,
        per_page=6,
        max_results=10_000,
        index="documents",
    )

    open_search.search.assert_called_once_with(
        index="documents",
        body={"query": {"match_all": {}}},
        from_=9_996,
        size=4,
        timeout=10,
    )


def test_execute_search_rejects_page_beyond_result_window(app):
    open_search = Mock()

    with pytest.raises(NotFound):
        execute_search(
            open_search,
            {"query": {"match_all": {}}},
            page=2,
            per_page=5,
            max_results=5,
        )

    open_search.search.assert_not_called()


def test_execute_search_rejects_page_beyond_total_hits(app):
    open_search = Mock()
    open_search.search.return_value = {"hits": {"total": {"value": 10}}}

    with pytest.raises(NotFound):
        execute_search(
            open_search,
            {"query": {"match_all": {}}},
            page=2,
            per_page=10,
        )

    open_search.search.assert_called_once_with(
        body={"query": {"match_all": {}}},
        from_=10,
        size=10,
        timeout=10,
    )


@patch("app.main.util.pagination.calculate_total_pages", return_value=10)
@patch("app.main.util.pagination.get_pagination", return_value={"page": 1})
def test_get_pagination_info(mock_calculate_total_pages, mock_get_pagination):
    results = {"hits": {"total": {"value": 100}}}
    total_records, pagination = get_pagination_info(results, 1, 10)
    assert total_records == 100
    assert pagination == {
        "next": 2,
        "pages": [1, 2, "ellipsis", 10],
        "previous": None,
    }


@pytest.mark.parametrize(
    "to_filter, filter, expected",
    [
        (["a", "b", "c"], ["b"], ["a", "c"]),
        (["a", "b", "c"], [], ["a", "b", "c"]),
        ([], ["a", "b"], []),
        ([], [], []),
        (["a", "b", "c"], ["a", "b", "c"], []),
        (["a", "b", "c", "d"], ["b", "d"], ["a", "c"]),
        (["a", "b", "c"], ["x", "y", "z"], ["a", "b", "c"]),
        (["a", 1, "b", 2, "c"], ["a", 2], [1, "b", "c"]),
        ([1, 2, 3, "a", "b"], [2, "a"], [1, 3, "b"]),
    ],
)
def test_get_filtered_list(to_filter, filter, expected):
    assert get_filtered_list(to_filter, filter) == expected


@patch("app.main.util.opensearch_execution.OpenSearch")
def test_get_all_fields_excluding(mock_open_search):
    mock_open_search.indices.get_mapping.return_value = {
        "documents": {
            "mappings": {
                "properties": {
                    "field1": {},
                    "field2": {},
                    "field3": {},
                }
            }
        }
    }
    fields = get_all_fields_excluding(mock_open_search, "documents", ["field2"])
    mock_open_search.indices.get_mapping.assert_called_once()
    assert fields == ["field1", "field3"]


def test_build_dsl_search_query():
    query = "test_query"
    quoted_phrases, single_terms = extract_search_terms(query)

    expected_base_dsl_search_query = {
        "query": {
            "bool": {
                "should": [
                    {
                        "multi_match": {
                            "query": "test_query",
                            "fields": ["field_1"],
                            "type": "phrase",
                            "lenient": True,
                        }
                    }
                ],
                "minimum_should_match": OPENSEARCH_MINIMUM_SHOULD_MATCH,
                "filter": [{"clause_1": "test_2"}],
            }
        },
        "sort": {"sort": "foobar"},
        "_source": {"excludes": ["content"]},
    }

    dsl_query = build_dsl_search_query(
        ["field_1"],
        [{"clause_1": "test_2"}],
        quoted_phrases,
        single_terms,
        {"sort": "foobar"},
    )
    assert dsl_query == expected_base_dsl_search_query


def test_build_dsl_search_query_groups_field_alternatives_per_term():
    search_fields, _ = get_open_search_fields_to_search_on_and_sorting("all")
    non_fuzzy_fields = [
        field for field in search_fields if not is_fuzzy_field(field)
    ]
    fuzzy_fields = [field for field in search_fields if is_fuzzy_field(field)]

    dsl_query = build_dsl_search_query(search_fields, [], [], ["gti"], [])
    bool_query = dsl_query["query"]["bool"]
    assert bool_query["minimum_should_match"] == (
        OPENSEARCH_MINIMUM_SHOULD_MATCH
    )
    assert len(bool_query["should"]) == 1

    term_group = bool_query["should"][0]["bool"]
    assert term_group["minimum_should_match"] == 1
    non_fuzzy_clause, fuzzy_clause = term_group["should"]
    assert non_fuzzy_clause["multi_match"]["fields"] == non_fuzzy_fields
    assert fuzzy_clause["multi_match"]["fields"] == fuzzy_fields

    quoted_dsl_query = build_dsl_search_query(
        search_fields, [], ["gti"], [], []
    )
    assert quoted_dsl_query["query"]["bool"]["minimum_should_match"] == 1


@pytest.mark.parametrize("search_area", ["metadata", "record"])
def test_quoted_phrase_only_searches_selected_fields(search_area):
    search_fields, _ = get_open_search_fields_to_search_on_and_sorting(
        search_area
    )

    should_clauses = build_should_clauses(search_fields, ["titanium"], [])

    assert should_clauses == [
        {
            "multi_match": {
                "query": "titanium",
                "fields": search_fields,
                "type": "phrase",
                "lenient": True,
            }
        }
    ]


def test_build_dsl_search_query_matches_none_when_no_terms():
    quoted_phrases, single_terms = extract_search_terms("+++")

    dsl_query = build_dsl_search_query(
        ["file_name", "content"],
        [],
        quoted_phrases,
        single_terms,
        [],
    )

    assert dsl_query["query"] == {"match_none": {}}


def test_build_dsl_search_query_and_non_fuzzy_fuzzy_search():
    query = '"non_fuzzy"+fuzzy+search'
    search_fields = ["field_1"]
    filter_clauses = [{"clause_1": "test_2"}]
    quoted_phrases, single_terms = extract_search_terms(query)

    expected_dsl_query = {
        "query": {
            "bool": {
                "should": [
                    {
                        "multi_match": {
                            "query": "non_fuzzy",
                            "fields": ["field_1"],
                            "type": "phrase",
                            "lenient": True,
                        }
                    },
                    {
                        "multi_match": {
                            "query": "fuzzy",
                            "fields": ["field_1"],
                            "type": "phrase",
                            "lenient": True,
                        }
                    },
                    {
                        "multi_match": {
                            "query": "search",
                            "fields": ["field_1"],
                            "type": "phrase",
                            "lenient": True,
                        }
                    },
                ],
                "minimum_should_match": 1,
                "filter": [{"clause_1": "test_2"}],
            }
        },
        "sort": {"sort": "foobar"},
        "_source": {"excludes": ["content"]},
    }

    dsl_query = build_dsl_search_query(
        search_fields,
        filter_clauses,
        quoted_phrases,
        single_terms,
        {"sort": "foobar"},
    )
    assert dsl_query == expected_dsl_query


def test_build_search_results_query_with_transferring_body_filter():
    transferring_body_id = "test_transferring_body_id"
    query = '"non_fuzzy"+fuzzy'
    quoted_phrases, single_terms = extract_search_terms(query)
    search_fields = [
        "file_name",
        "description",
        "foi_exemption_code",
        "content",
        "closure_start_date",
        "end_date",
        "date_last_modified",
        "citeable_reference",
        "series_name",
        "consignment_reference",
    ]

    dsl_query = build_search_results_query(
        search_fields,
        "test_highlight_key",
        quoted_phrases,
        single_terms,
        {"sort": "foobar"},
        transferring_body_id=transferring_body_id,
    )
    assert dsl_query == {
        "query": {
            "bool": {
                "should": [
                    {
                        "multi_match": {
                            "query": "non_fuzzy",
                            "fields": search_fields,
                            "type": "phrase",
                            "lenient": True,
                        }
                    },
                    {
                        "bool": {
                            "should": [
                                {
                                    "multi_match": {
                                        "query": "fuzzy",
                                        "fields": [
                                            "closure_start_date",
                                            "end_date",
                                            "date_last_modified",
                                            "citeable_reference",
                                            "series_name",
                                            "consignment_reference",
                                        ],
                                        "type": "phrase",
                                        "lenient": True,
                                    }
                                },
                                {
                                    "multi_match": {
                                        "query": "fuzzy",
                                        "fields": [
                                            "file_name",
                                            "description",
                                            "foi_exemption_code",
                                            "content",
                                        ],
                                        "fuzziness": "AUTO",
                                        "lenient": True,
                                        "operator": "AND",
                                    }
                                },
                            ],
                            "minimum_should_match": 1,
                        }
                    },
                ],
                "minimum_should_match": 1,
                "filter": [
                    {
                        "term": {
                            "transferring_body_id.keyword": "test_transferring_body_id"
                        }
                    }
                ],
            }
        },
        "sort": {"sort": "foobar"},
        "_source": {"excludes": ["content"]},
        "highlight": {
            "pre_tags": ["<test_highlight_key>"],
            "post_tags": ["</test_highlight_key>"],
            "type": "plain",
            "fragment_size": 200,
            "number_of_fragments": 5,
            "phrase_limit": 256,
            "require_field_match": True,
            "order": "score",
            "fields": {"*": {}},
            "max_analyzer_offset": 1_000_000,
        },
        "track_total_hits": True,
    }


def test_build_search_results_query_with_browse_filters():
    query = '"non_fuzzy"+fuzzy'
    quoted_phrases, single_terms = extract_search_terms(query)
    search_fields = [
        "file_name",
        "description",
        "foi_exemption_code",
        "content",
        "closure_start_date",
        "end_date",
        "date_last_modified",
        "citeable_reference",
        "series_name",
        "consignment_reference",
    ]

    dsl_query = build_search_results_query(
        search_fields,
        "test_highlight_key",
        quoted_phrases,
        single_terms,
        {"sort": "foobar"},
        filters={
            "transferring_body": "first_body",
            "series": "first_series",
            "consignment_reference": "cbar",
            "record_status": "closed",
            "date_filter_field": "opening_date",
            "date_from": "2025-01-01",
            "date_to": "2025-12-31",
        },
    )

    assert dsl_query["query"]["bool"]["filter"] == [
        {"match_phrase": {"transferring_body": "first_body"}},
        {"match_phrase": {"series_name": "first_series"}},
        {"match_phrase": {"consignment_reference": "cbar"}},
        {
            "terms": {
                "closure_type.keyword": ["Closed", "Retained for security"]
            }
        },
        {
            "range": {
                "opening_date": {
                    "gte": "2025-01-01",
                    "lt": "2026-01-01",
                }
            }
        },
    ]


@pytest.mark.parametrize(
    "field, expected",
    [
        # Test fuzzy fields (allow_fuzzy=True) - should return True since function returns allow_fuzzy
        ("file_name", True),
        ("description", True),
        ("transferring_body", True),
        ("foi_exemption_code", True),
        ("content", True),
        ("transferring_body_description", True),
        # Test non-fuzzy fields (allow_fuzzy=False) - should return False since function returns allow_fuzzy
        ("closure_start_date", False),
        ("end_date", False),
        ("date_last_modified", False),
        ("citeable_reference", False),
        ("series_name", False),
        ("consignment_reference", False),
        # Test fields with boost suffixes
        ("file_name^2", True),
        ("description^3", True),
        ("closure_start_date^1", False),
        ("end_date^5", False),
        ("citeable_reference^10", False),
    ],
)
def test_is_fuzzy_field(field, expected):
    """
    Test the is_fuzzy_field function to ensure it correctly returns
    the allow_fuzzy value from OPENSEARCH_FIELD_NAME_MAP configuration.
    """
    assert is_fuzzy_field(field) == expected


@pytest.mark.parametrize(
    "field",
    [
        "unknown_field",
        "random_field^2",
        "",
        "field_with_no_config",
    ],
)
def test_is_fuzzy_field_unknown_fields(field):
    """
    Test that is_fuzzy_field returns False for fields not in OPENSEARCH_FIELD_NAME_MAP
    since it uses .get() with default False.
    """
    assert is_fuzzy_field(field) is False


@pytest.mark.parametrize(
    "search_fields, quoted_phrases, single_terms, expected_should_clauses",
    [
        # Test case 1: Only fuzzy fields with single terms
        (
            ["file_name", "description", "content"],
            [],
            ["test", "search"],
            [
                {
                    "multi_match": {
                        "query": "test",
                        "fields": ["file_name", "description", "content"],
                        "fuzziness": "AUTO",
                        "operator": "AND",
                        "lenient": True,
                    }
                },
                {
                    "multi_match": {
                        "query": "search",
                        "fields": ["file_name", "description", "content"],
                        "fuzziness": "AUTO",
                        "operator": "AND",
                        "lenient": True,
                    }
                },
            ],
        ),
        # Test case 2: Only non-fuzzy fields with single terms
        (
            ["closure_start_date", "end_date", "citeable_reference"],
            [],
            ["2024", "reference"],
            [
                {
                    "multi_match": {
                        "query": "2024",
                        "fields": [
                            "closure_start_date",
                            "end_date",
                            "citeable_reference",
                        ],
                        "type": "phrase",
                        "lenient": True,
                    }
                },
                {
                    "multi_match": {
                        "query": "reference",
                        "fields": [
                            "closure_start_date",
                            "end_date",
                            "citeable_reference",
                        ],
                        "type": "phrase",
                        "lenient": True,
                    }
                },
            ],
        ),
        # Test case 3: Mixed fuzzy and non-fuzzy fields with single terms
        (
            [
                "file_name",
                "description",
                "closure_start_date",
                "citeable_reference",
            ],
            [],
            ["test"],
            [
                {
                    "bool": {
                        "should": [
                            {
                                "multi_match": {
                                    "query": "test",
                                    "fields": [
                                        "closure_start_date",
                                        "citeable_reference",
                                    ],
                                    "type": "phrase",
                                    "lenient": True,
                                }
                            },
                            {
                                "multi_match": {
                                    "query": "test",
                                    "fields": ["file_name", "description"],
                                    "fuzziness": "AUTO",
                                    "operator": "AND",
                                    "lenient": True,
                                }
                            },
                        ],
                        "minimum_should_match": 1,
                    }
                },
            ],
        ),
        # Test case 4: Only quoted phrases (should use phrase match for all fields)
        (
            ["file_name", "description", "closure_start_date"],
            ["exact phrase", "another phrase"],
            [],
            [
                {
                    "multi_match": {
                        "query": "exact phrase",
                        "fields": [
                            "file_name",
                            "description",
                            "closure_start_date",
                        ],
                        "type": "phrase",
                        "lenient": True,
                    }
                },
                {
                    "multi_match": {
                        "query": "another phrase",
                        "fields": [
                            "file_name",
                            "description",
                            "closure_start_date",
                        ],
                        "type": "phrase",
                        "lenient": True,
                    }
                },
            ],
        ),
        # Test case 5: Mixed quoted phrases and single terms with mixed field types
        (
            ["file_name", "closure_start_date", "content"],
            ["exact phrase"],
            ["fuzzy", "term"],
            [
                {
                    "multi_match": {
                        "query": "exact phrase",
                        "fields": [
                            "file_name",
                            "closure_start_date",
                            "content",
                        ],
                        "type": "phrase",
                        "lenient": True,
                    }
                },
                {
                    "bool": {
                        "should": [
                            {
                                "multi_match": {
                                    "query": "fuzzy",
                                    "fields": ["closure_start_date"],
                                    "type": "phrase",
                                    "lenient": True,
                                }
                            },
                            {
                                "multi_match": {
                                    "query": "fuzzy",
                                    "fields": ["file_name", "content"],
                                    "fuzziness": "AUTO",
                                    "operator": "AND",
                                    "lenient": True,
                                }
                            },
                        ],
                        "minimum_should_match": 1,
                    }
                },
                {
                    "bool": {
                        "should": [
                            {
                                "multi_match": {
                                    "query": "term",
                                    "fields": ["closure_start_date"],
                                    "type": "phrase",
                                    "lenient": True,
                                }
                            },
                            {
                                "multi_match": {
                                    "query": "term",
                                    "fields": ["file_name", "content"],
                                    "fuzziness": "AUTO",
                                    "operator": "AND",
                                    "lenient": True,
                                }
                            },
                        ],
                        "minimum_should_match": 1,
                    }
                },
            ],
        ),
        # Test case 6: Fields with boost suffixes
        (
            ["file_name^2", "description^3", "closure_start_date^1"],
            [],
            ["test"],
            [
                {
                    "bool": {
                        "should": [
                            {
                                "multi_match": {
                                    "query": "test",
                                    "fields": ["closure_start_date^1"],
                                    "type": "phrase",
                                    "lenient": True,
                                }
                            },
                            {
                                "multi_match": {
                                    "query": "test",
                                    "fields": [
                                        "file_name^2",
                                        "description^3",
                                    ],
                                    "fuzziness": "AUTO",
                                    "operator": "AND",
                                    "lenient": True,
                                }
                            },
                        ],
                        "minimum_should_match": 1,
                    }
                },
            ],
        ),
        # Test case 7: Empty search terms
        (
            ["file_name", "description"],
            [],
            [],
            [],
        ),
        # Test case 8: Empty search fields - no clauses generated since no fields to search
        (
            [],
            ["phrase"],
            ["term"],
            [],
        ),
        # Test case 9: All non-fuzzy fields with no single terms
        (
            ["closure_start_date", "end_date"],
            ["exact phrase"],
            [],
            [
                {
                    "multi_match": {
                        "query": "exact phrase",
                        "fields": ["closure_start_date", "end_date"],
                        "type": "phrase",
                        "lenient": True,
                    }
                },
            ],
        ),
        # Test case 10: All fuzzy fields with no quoted phrases
        (
            ["file_name", "description", "content"],
            [],
            ["search"],
            [
                {
                    "multi_match": {
                        "query": "search",
                        "fields": ["file_name", "description", "content"],
                        "fuzziness": "AUTO",
                        "operator": "AND",
                        "lenient": True,
                    }
                },
            ],
        ),
        (
            ["file_name", "description", "content"],
            [],
            ["TEST_1.PDF"],
            [
                {
                    "multi_match": {
                        "query": "TEST_1.PDF",
                        "fields": ["file_name", "description", "content"],
                        "fuzziness": "AUTO",
                        "operator": "AND",
                        "lenient": True,
                    }
                },
            ],
        ),
        (
            ["file_name", "closure_start_date"],
            [],
            ["report.pdf"],
            [
                {
                    "bool": {
                        "should": [
                            {
                                "multi_match": {
                                    "query": "report.pdf",
                                    "fields": ["closure_start_date"],
                                    "type": "phrase",
                                    "lenient": True,
                                }
                            },
                            {
                                "multi_match": {
                                    "query": "report.pdf",
                                    "fields": ["file_name"],
                                    "fuzziness": "AUTO",
                                    "operator": "AND",
                                    "lenient": True,
                                }
                            },
                        ],
                        "minimum_should_match": 1,
                    }
                },
            ],
        ),
    ],
)
def test_build_should_clauses(
    search_fields, quoted_phrases, single_terms, expected_should_clauses
):
    """
    Test the build_should_clauses function to ensure it correctly builds
    should clauses for OpenSearch queries with proper handling of fuzzy and non-fuzzy fields.
    """
    should_clauses = build_should_clauses(
        search_fields, quoted_phrases, single_terms
    )
    assert should_clauses == expected_should_clauses


# Dedicated search tests for all OPENSEARCH_FIELD_NAME_MAP fields


@pytest.mark.parametrize(
    "field, partial_term",
    [
        ("description", "desc"),
        ("content", "cont"),
        ("foi_exemption_code", "FOI"),
        ("transferring_body_description", "body"),
    ],
)
def test_fuzzy_field_partial_term_generates_fuzzy_clause(field, partial_term):
    """
    Fuzzy fields (allow_fuzzy=True) must produce a multi_match clause with
    fuzziness=AUTO when searched with a partial term, confirming they will
    return matching results for approximate input.
    """
    should_clauses = build_should_clauses([field], [], [partial_term])

    assert len(should_clauses) == 1
    clause = should_clauses[0]["multi_match"]
    assert clause["fuzziness"] == "AUTO"
    assert field in clause["fields"]


@pytest.mark.parametrize(
    "field, term",
    [
        ("citeable_reference", "TNA/123/456"),
        ("series_name", "Cabinet Papers"),
        ("end_date", "2024-01-01"),
        ("date_last_modified", "2024-01-01"),
        ("closure_start_date", "2024-01-01"),
    ],
)
def test_non_fuzzy_field_generates_phrase_clause(field, term):
    """
    Non-fuzzy fields (allow_fuzzy=False) must produce a phrase multi_match
    clause without fuzziness, confirming that only exact values will match
    and partial or misspelled terms will not.
    """
    should_clauses = build_should_clauses([field], [], [term])

    assert len(should_clauses) == 1
    clause = should_clauses[0]["multi_match"]
    assert clause["type"] == "phrase"
    assert "fuzziness" not in clause
    assert field in clause["fields"]
