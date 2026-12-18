import opensearchpy
from flask import abort, current_app
from opensearchpy import OpenSearch, RequestsHttpConnection

BROWSE_INDEX = "documents"
MAX_OPEN_SEARCH_RESULTS = 10_000


def setup_opensearch():
    """Setup and return an OpenSearch client"""
    verify_certs = current_app.config.get("OPEN_SEARCH_VERIFY_CERTS", True)
    ca_certs = (
        current_app.config.get("OPEN_SEARCH_CA_CERTS") if verify_certs else None
    )

    return OpenSearch(
        hosts=current_app.config.get("OPEN_SEARCH_HOST"),
        http_auth=current_app.config.get("OPEN_SEARCH_HTTP_AUTH"),
        connection_class=RequestsHttpConnection,
        use_ssl=current_app.config.get("OPEN_SEARCH_USE_SSL", True),
        verify_certs=verify_certs,
        ca_certs=ca_certs,
    )


def execute_search(
    open_search,
    dsl_query,
    page,
    per_page,
    max_results=None,
    index=None,
):
    """Execute the search query using OpenSearch"""
    from_ = per_page * (page - 1)
    size = per_page
    if max_results is not None:
        size = min(per_page, max_results - from_)
        if size <= 0:
            abort(404)

    response = execute_search_query(
        open_search,
        dsl_query,
        index=index,
        from_=from_,
        size=size,
    )
    total_hits = response.get("hits", {}).get("total", {}).get("value", 0)
    if page < 1 or (page > 1 and from_ >= total_hits):
        abort(404)
    return response


def execute_search_query(
    open_search,
    dsl_query,
    index=BROWSE_INDEX,
    from_=None,
    size=None,
):
    """Execute an OpenSearch query with the configured timeout."""
    search_args = {
        "body": dsl_query,
        "timeout": current_app.config["OPEN_SEARCH_TIMEOUT"],
    }
    if from_ is not None:
        search_args["from_"] = from_
    if size is not None:
        search_args["size"] = size
    if index is not None:
        search_args["index"] = index

    try:
        response = open_search.search(**search_args)
    except opensearchpy.exceptions.ConnectionTimeout:
        current_app.app_logger.exception("OpenSearch search request timed out")
        abort(504)
    except opensearchpy.exceptions.TransportError:
        current_app.app_logger.exception("OpenSearch search request failed")
        abort(500)

    if response.get("timed_out", False):
        current_app.app_logger.error("OpenSearch search timed out")
        abort(504)

    shards = response.get("_shards", {})
    if shards.get("failed", 0) > 0:
        current_app.app_logger.error(
            "OpenSearch search failed on %s shards: %s",
            shards["failed"],
            shards.get("failures", []),
        )
        abort(500)
    return response
