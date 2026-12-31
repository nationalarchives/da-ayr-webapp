import logging
from unittest.mock import MagicMock, Mock, patch

import pymupdf
import pytest
from flask import Flask

from app.main.util.render_utils import (
    _open_pdf,
    format_restrictions_on_use,
    generate_breadcrumb_values,
    get_download_filename,
    get_file_extension,
    get_file_puid,
    search_within_pdf,
)

RENDER_UTILS_LOGGER = "app.main.util.render_utils"


@pytest.mark.parametrize(
    "rights_copyright, restrictions_on_use, copyright_details, expected",
    [
        (None, None, None, None),
        (" Crown copyright ", None, None, ["Copyright: Crown copyright."]),
        (
            None,
            "May be used under licence",
            None,
            ["May be used under licence."],
        ),
        (None, None, "Some details.", ["Some details."]),
        (
            "Crown copyright",
            "May be used under licence",
            None,
            ["Copyright: Crown copyright.", "May be used under licence."],
        ),
        (
            "Crown copyright",
            None,
            "Some details.",
            ["Copyright: Crown copyright.", "Some details."],
        ),
        (
            None,
            "May be used under licence",
            "Some details.",
            ["May be used under licence.", "Some details."],
        ),
        (
            " Crown copyright ",
            "May be used under licence",
            "Some details.",
            [
                "Copyright: Crown copyright.",
                "May be used under licence.",
                "Some details.",
            ],
        ),
        (" ", "", None, None),
    ],
)
def test_format_restrictions_on_use(
    rights_copyright, restrictions_on_use, copyright_details, expected
):
    assert (
        format_restrictions_on_use(
            rights_copyright, restrictions_on_use, copyright_details
        )
        == expected
    )


def _make_pdf_with_text(text: str) -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 100), text)
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def test_get_file_extension_with_ffid_extension():
    mock_file = Mock()
    mock_file.ffid_metadata.Extension = "PDF"
    mock_file.FileName = "ignored.txt"

    ext = get_file_extension(mock_file)
    assert ext == "pdf"


def test_get_file_puid_with_ffid_puid():
    mock_file = Mock()
    mock_file.ffid_metadata.PUID = "fmt/40"
    puid = get_file_puid(mock_file)
    assert puid == "fmt/40"


def test_get_file_extension_with_ffid_extension_none_uses_filename():
    mock_file = Mock()
    mock_file.ffid_metadata.Extension = None
    mock_file.FileName = "example.DOC"

    ext = get_file_extension(mock_file)
    assert ext == "doc"


def test_generate_breadcrumb_values():
    mock_file = Mock()
    mock_file.consignment.consignment_id = "consignment_id"
    mock_file.consignment.series.series_id = "series_id"
    mock_file.consignment.series.body.BodyId = "body_id"
    mock_file.consignment.series.Name = "Series Name"
    mock_file.consignment.ConsignmentId = "consignment_id"
    mock_file.consignment.ConsignmentReference = "consignment_reference"
    mock_file.FileName = "file_name.pdf"

    result = generate_breadcrumb_values(mock_file)

    assert result[0]["transferring_body_id"] == "body_id"
    assert result[3]["series"] == "Series Name"
    assert result[4]["consignment_id"] == "consignment_id"
    assert result[5]["consignment_reference"] == "consignment_reference"
    assert result[6]["file_name"] == "file_name.pdf"


def test_get_download_filename():
    mock_file = Mock()
    mock_file.CiteableReference = "CITEREF-123"
    mock_file.FileName = "example.txt"
    assert get_download_filename(mock_file) == "CITEREF-123.txt"

    mock_file.FileName = "no_extension"
    assert get_download_filename(mock_file) is None


MINIMAL_VALID_PDF_TWO_PAGES = (
    b"%PDF-1.4\n"
    b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    b"2 0 obj\n<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>\nendobj\n"
    b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>\nendobj\n"
    b"4 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] >>\nendobj\n"
    b"xref\n0 5\n0000000000 65535 f \n0000000010 00000 n \n0000000061 00000 n \n0000000120 00000 n \n0000000179 00000 n \n"  # noqa
    b"trailer\n<< /Root 1 0 R /Size 5 >>\nstartxref\n238\n%%EOF"
)


@patch("app.main.util.render_utils.get_pdf_from_s3")
def test_search_within_pdf_returns_hits_for_matches(
    mock_get_pdf_from_s3,
):
    mock_get_pdf_from_s3.return_value = _make_pdf_with_text("hello world")

    app = Flask(__name__)
    with app.app_context():
        response = search_within_pdf(
            query="hello",
            bucket="test-bucket",
            key="test/key",
        )

    data = response.get_json()
    assert data["total"] >= 1
    assert len(data["hits"]) == data["total"]

    hit = data["hits"][0]
    assert hit["page"] == 1
    for key in ("x", "y", "w", "h"):
        assert 0 <= hit["rect"][key] <= 1


@patch("app.main.util.render_utils.get_pdf_from_s3")
def test_search_within_pdf_returns_no_hits_for_no_matches(
    mock_get_pdf_from_s3,
):
    mock_get_pdf_from_s3.return_value = _make_pdf_with_text("hello world")

    app = Flask(__name__)
    with app.app_context():
        response = search_within_pdf(
            query="not in the document",
            bucket="test-bucket",
            key="test/key",
        )

    data = response.get_json()
    assert data == {"total": 0, "hits": []}


def test_search_within_pdf_skips_pages_with_zero_dimensions(caplog):
    """A malformed page with a zero-size width or height would cause a
    ZeroDivisionError when normalising hit rects and should be skipped
    (with a warning logged) rather than crashing the whole search."""
    zero_page = Mock()
    zero_page.rect = Mock(width=0, height=0)

    good_page = Mock()
    good_page.rect = Mock(width=200, height=100)
    good_page.search_for.return_value = [pymupdf.Rect(10, 10, 50, 30)]
    good_page.get_textbox = Mock(return_value="needle")

    mock_doc = MagicMock()
    mock_doc.page_count = 2
    mock_doc.load_page.side_effect = [zero_page, good_page]

    app = Flask(__name__)
    with (
        patch(
            "app.main.util.render_utils.get_pdf_from_s3", return_value=b"unused"
        ),
        patch("app.main.util.render_utils._open_pdf") as mock_open_pdf,
    ):
        mock_open_pdf.return_value.__enter__.return_value = mock_doc
        with (
            app.app_context(),
            caplog.at_level(logging.WARNING, logger=RENDER_UTILS_LOGGER),
        ):
            response = search_within_pdf(
                query="needle", bucket="test-bucket", key="test/key"
            )

    data = response.get_json()
    assert data["total"] == 1
    assert data["hits"][0]["page"] == 2
    assert any(
        "zero width or height" in record.message for record in caplog.records
    )


def _mupdf_messages(records):
    return [r.message for r in records if r.message.startswith("MuPDF:")]


def test_open_pdf_logs_recoverable_messages_at_debug(caplog):
    """A repairable PDF opens fine and its MuPDF messages are logged at DEBUG."""
    with caplog.at_level(logging.DEBUG, logger=RENDER_UTILS_LOGGER):
        with _open_pdf(MINIMAL_VALID_PDF_TWO_PAGES) as doc:
            assert doc.page_count == 2

    messages = _mupdf_messages(caplog.records)
    assert messages, "expected MuPDF repair messages to be logged"
    assert "repairing PDF document" in messages[0]
    assert all(
        r.levelno == logging.DEBUG
        for r in caplog.records
        if r.message.startswith("MuPDF:")
    )


def test_open_pdf_clean_pdf_logs_nothing(caplog):
    """A well formed PDF produces no MuPDF messages, so nothing is logged."""
    clean_pdf = _make_pdf_with_text("hello")
    with caplog.at_level(logging.DEBUG, logger=RENDER_UTILS_LOGGER):
        with _open_pdf(clean_pdf) as doc:
            assert doc.page_count == 1

    assert _mupdf_messages(caplog.records) == []


def test_open_pdf_empty_bytes_raises_file_data_error():
    """Genuine open failures propagate as pymupdf.FileDataError."""
    with pytest.raises(pymupdf.FileDataError):
        with _open_pdf(b""):
            pass


def test_open_pdf_garbage_raises_file_data_error():
    with pytest.raises(pymupdf.FileDataError):
        with _open_pdf(b"this is not a pdf"):
            pass


def test_open_pdf_propagates_body_exceptions_untouched():
    """Errors raised inside the with body must keep their type and message."""
    with pytest.raises(KeyError, match="unrelated"):
        with _open_pdf(MINIMAL_VALID_PDF_TWO_PAGES):
            raise KeyError("unrelated")


def test_open_pdf_restores_mupdf_display_flags():
    """The context manager re-enables MuPDF stderr display on exit."""
    pymupdf.TOOLS.mupdf_display_errors(True)
    pymupdf.TOOLS.mupdf_display_warnings(True)

    with _open_pdf(MINIMAL_VALID_PDF_TWO_PAGES):
        assert pymupdf.TOOLS.mupdf_display_errors() is False
        assert pymupdf.TOOLS.mupdf_display_warnings() is False

    assert pymupdf.TOOLS.mupdf_display_errors() is True
    assert pymupdf.TOOLS.mupdf_display_warnings() is True


def test_open_pdf_restores_mupdf_display_flags_on_failure():
    """Flags are restored even when opening fails."""
    pymupdf.TOOLS.mupdf_display_errors(True)
    pymupdf.TOOLS.mupdf_display_warnings(True)

    with pytest.raises(pymupdf.FileDataError):
        with _open_pdf(b""):
            pass

    assert pymupdf.TOOLS.mupdf_display_errors() is True
    assert pymupdf.TOOLS.mupdf_display_warnings() is True
