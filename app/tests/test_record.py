from datetime import date, datetime
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlparse

import boto3
import pytest
from bs4 import BeautifulSoup
from flask.testing import FlaskClient
from moto import mock_aws

from app.tests.assertions import assert_contains_html
from app.tests.factories import FileFactory, FileMetadataFactory

db_date_format = "%Y-%m-%d"
python_date_format = "%d/%m/%Y"


def get_summary_rows(summary_list):
    return [
        (
            row.select_one("dt").get_text(strip=True),
            row.select_one("dd").get_text(strip=True),
        )
        for row in summary_list.select(":scope > div")
    ]


def assert_summary_rows(summary_list, expected_rows):
    rows = get_summary_rows(summary_list)
    positions = []

    for key, value in expected_rows:
        matches = [
            (index, actual_value)
            for index, (actual_key, actual_value) in enumerate(rows)
            if actual_key == key
        ]
        assert len(matches) == 1, f"Expected one summary row for '{key}'"
        index, actual_value = matches[0]
        assert value in actual_value
        positions.append(index)

    assert positions == sorted(positions), "Summary rows are out of order"


def get_summary_row(summary_list, key):
    return next(
        row
        for row in summary_list.select(":scope > div")
        if row.select_one("dt").get_text(strip=True) == key
    )


def assert_summary_fields_visible(summary_list, expected_fields):
    fields = [key for key, _ in get_summary_rows(summary_list)]
    assert fields == expected_fields


def assert_summary_fields_hidden(summary_list, hidden_fields):
    fields = [key for key, _ in get_summary_rows(summary_list)]
    assert all(field not in fields for field in hidden_fields)


def create_mock_s3_bucket_with_object(bucket_name, file):
    """
    Creates a dummy bucket to be used by tests
    """
    s3 = boto3.resource("s3", region_name="us-east-1")

    bucket = s3.create_bucket(Bucket=bucket_name)

    file_object = s3.Object(
        bucket_name, f"{file.consignment.ConsignmentReference}/{file.FileId}"
    )
    file_object.put(Body="record")
    return bucket


def expected_download_html_with_citeable_reference(
    jinja_env, file_id, file_name_download, file_name
):
    return jinja_env.from_string("""
        {% from 'govuk_frontend_jinja/components/button/macro.html' import govukButton %}
        <div class="rights-container">
            <h3 class="govuk-heading-m govuk-heading-m__rights-header">Rights to access</h3>
            {{ govukButton({
                'text': 'Download record',
                'href': '/download/' ~ file_id,
                'classes': 'govuk-button__download--record',
                'attributes': {'aria-label': 'Download record ' ~ file_name}
            }) }}
            <p class="govuk-body govuk-body--download-filename">
                The downloaded record will be named<br>
                <strong>{{ file_name_download }}</strong>
            </p>
            <p class="govuk-body govuk-body--terms-of-use">
                Refer to <a href="/terms-of-use" class="govuk-link govuk-link--ayr">Terms of use.</a>
            </p>
        </div>
    """).render(
        file_id=file_id,
        file_name_download=file_name_download,
        file_name=file_name,
    )


def expected_download_html_without_citeable_reference(
    jinja_env, file_id, file_name
):
    return jinja_env.from_string("""
        {% from 'govuk_frontend_jinja/components/button/macro.html' import govukButton %}
        <div class="rights-container">
            <h3 class="govuk-heading-m govuk-heading-m__rights-header">Rights to access</h3>
            {{ govukButton({
                'text': 'Download record',
                'href': '/download/' ~ file_id,
                'classes': 'govuk-button__download--record',
                'attributes': {'aria-label': 'Download record ' ~ file_name}
            }) }}
            <p class="govuk-body govuk-body--terms-of-use">
                Refer to <a href="/terms-of-use" class="govuk-link govuk-link--ayr">Terms of use.</a>
            </p>
        </div>
    """).render(file_id=file_id, file_name=file_name)


class TestRecord:
    @property
    def route_url(self):
        return "/record"

    @mock_aws
    def test_record_back_link_direct_navigation_goes_to_browse_without_query(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a user navigates directly to a record page
        When they inspect the back link
        Then it points to browse records with no sort or filters applied
        """
        file = FileFactory()
        bucket_name = "test_bucket"

        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}")

        assert response.status_code == 200

        soup = BeautifulSoup(response.data, "html.parser")
        back_link = soup.select_one("a.govuk-back-link")

        assert back_link is not None

        parsed_back_link = urlparse(back_link["href"])
        assert parsed_back_link.path == "/browse"
        assert parsed_back_link.query == ""

    def test_record_back_link_preserves_browse_filters_and_sort(
        self, client: FlaskClient, mock_all_access_user, browse_files
    ):
        """
        Given a user navigates to a record from browse records
        When they inspect the back link on the record page
        Then the record URL stays clean and the back link follows the previous page
        """
        mock_all_access_user(client)
        browse_query = (
            "transferring_body_filter=second_body"
            "&series_filter=second_series"
            "&sort=file_name-asc"
        )

        file = next(
            file
            for file in browse_files
            if file.consignment.series.body.Name == "second_body"
        )
        search_response = {
            "hits": {
                "total": {"value": 1, "relation": "eq"},
                "hits": [
                    {
                        "_source": {
                            "file_id": str(file.FileId),
                            "file_name": file.FileName,
                            "file_path": file.FilePath,
                            "closure_type": file.ClosureType,
                            "opening_date": None,
                            "end_date": None,
                            "date_last_modified": None,
                            "series_id": str(file.consignment.series.SeriesId),
                            "series_name": file.consignment.series.Name,
                            "transferring_body_id": str(
                                file.consignment.series.body.BodyId
                            ),
                            "transferring_body": (
                                file.consignment.series.body.Name
                            ),
                            "consignment_id": str(
                                file.consignment.ConsignmentId
                            ),
                            "consignment_reference": (
                                file.consignment.ConsignmentReference
                            ),
                            "consignment_transfer_complete_date": None,
                        }
                    }
                ],
            }
        }
        open_search = Mock()
        open_search.search.return_value = {
            "aggregations": {
                "browse_transferring_bodies": {"buckets": []},
                "browse_series_options": {"buckets": []},
                "browse_autofill_options": {"buckets": []},
            }
        }
        with (
            patch(
                "app.main.routes.setup_opensearch",
                return_value=open_search,
            ),
            patch(
                "app.main.routes.execute_search",
                return_value=search_response,
            ),
        ):
            browse_response = client.get(f"/browse?{browse_query}")

        assert browse_response.status_code == 200

        browse_soup = BeautifulSoup(browse_response.data, "html.parser")
        record_link = browse_soup.select_one(
            "tbody.govuk-table__body td[colspan='4'] > a[href^='/record/']"
        )

        assert record_link is not None

        record_href = record_link["href"]
        parsed_record_href = urlparse(record_href)
        assert parsed_record_href.path.startswith("/record/")
        assert parsed_record_href.query == ""

        referrer = f"http://localhost/browse?{browse_query}"

        record_response = client.get(record_href, headers={"Referer": referrer})

        assert record_response.status_code == 200

        record_soup = BeautifulSoup(record_response.data, "html.parser")
        back_link = record_soup.select_one("a.govuk-back-link")

        assert back_link is not None
        assert back_link["href"] == referrer

    @mock_aws
    def test_record_back_link_ignores_return_to_query_param(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a record page request includes return_to in query params
        When they inspect the back link
        Then the back link does not trust that query parameter
        """
        file = FileFactory()
        bucket_name = "test_bucket"

        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        return_to = "/search/results?query=test&search_area=metadata#browse"
        response = client.get(
            f"{self.route_url}/{file.FileId}",
            query_string={"return_to": return_to},
        )

        assert response.status_code == 200

        soup = BeautifulSoup(response.data, "html.parser")
        back_link = soup.select_one("a.govuk-back-link")

        assert back_link is not None
        parsed_back_link = urlparse(back_link["href"])
        assert parsed_back_link.path == "/browse"
        assert parsed_back_link.query == ""

    def test_record_invalid_id_raises_404(self, client: FlaskClient):
        """
        Given a UUID, `invalid_file_id`, not corresponding to the id
        of a file in the database
        When a GET request is made to records page
        Then a 404 http response is returned
        """
        response = client.get("{self.route_url}/some-id")

        assert response.status_code == 404

    @mock_aws
    def test_record_top_search(
        self, app, client: FlaskClient, mock_all_access_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
        Then the response status code should be 200
        And the HTML content should show top search component
        on the page
        """
        mock_all_access_user(client)

        file = FileFactory()

        bucket_name = "test_bucket"

        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()

        soup = BeautifulSoup(html, "html.parser")
        label = soup.find("legend", {"class": "top-search__els__heading"})
        label_text = label.get_text(strip=True)
        textbox = soup.find("input", {"id": "search-input"})
        button = soup.find("button", {"id": "search-submit"})

        assert label is not None and label_text == "Search for digital records"
        assert textbox is not None
        assert button is not None

    @mock_aws
    def test_record_header_and_title(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
        Then the response status code should be 200
        And the HTML content should show the header and title values
        """

        file = FileFactory()
        bucket_name = "test_bucket"

        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()

        rendered_file_name_html = app.jinja_env.from_string(
            '{%- for part in file_name.split("_") -%}{{ part | e }}{% if not loop.last %}_{% endif %}<wbr>{%- endfor -%}'
        ).render(file_name=file.FileName)

        expected_header_title_html = f"""
                                <span class="record-page__scope-text">{file.consignment.series.body.Name}</span>
                                </p>
                                <h1 class="record-page__heading" id="record-heading" aria-live="polite">{rendered_file_name_html}</h1>
                """

        assert_contains_html(
            expected_header_title_html,
            html,
            "h1",
            {"id": "record-heading"},
        )

    @mock_aws
    def test_record_record_arrangement(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
        Then the response status code should be 200
        And the HTML content should see record arrangement based on file path
        on the page
        """

        file = FileFactory(FilePath="data/content/test_folder/open_file.docx")
        bucket_name = "test_bucket"

        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        record_path_details = file.FilePath.split("/")

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()

        expected_arrangement_html = f"""
        <div class="record-container">
            <h2 class="govuk-heading-m govuk-heading-m__record-header">Record arrangement</h2>
            <ol class="record-arrangement-list">
                <li class="govuk-body__record-arrangement-list">{record_path_details[0]}</li>
                <li class="govuk-body__record-arrangement-list">{record_path_details[1]}</li>
                <li class="govuk-body__record-arrangement-list">{record_path_details[2]}</li>
                <li class="govuk-body__record-arrangement-list">{record_path_details[3]}</li>
            </ol>
        </div>
        """

        assert_contains_html(
            expected_arrangement_html,
            html,
            "div",
            {"class": "record-container"},
        )

    @mock_aws
    def test_record_record_alert_banner_is_visible_when_unsupported_file_extension(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
        Then the response status code should be 200
        If the extension of the File requested is not compatible with IIIF
        Then the alert banner responsible with alerting the user should be visible
        """

        file = FileFactory(ffid_metadata__Extension="docx")

        bucket_name = "test_bucket"

        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()

        soup = BeautifulSoup(html, "html.parser")
        banner = soup.find("h2", string="We cannot display this file")
        assert banner is not None

        link_tag = soup.select_one(
            ".ayr-alert-banner a.govuk-link--no-visited-state"
        )
        assert link_tag is not None
        assert (
            link_tag.get_text(strip=True)
            == "digitalarchivingaccess@nationalarchives.gov.uk"
        )
        assert link_tag["target"] == "_blank"
        mailto_url = urlparse(link_tag["href"])
        assert mailto_url.scheme == "mailto"
        assert (
            mailto_url.path == "digitalarchivingaccess@nationalarchives.gov.uk"
        )
        record_url = (
            f"{response.request.host_url.rstrip('/')}{self.route_url}/"
            f"{file.FileId}#record-view"
        )
        assert parse_qs(mailto_url.query) == {
            "subject": ["Help viewing file"],
            "body": [
                "Could you help me view this file in Access Your Records?\n\n"
                f"{file.FileName}\n{record_url}"
            ],
        }

    @mock_aws
    def test_record_record_alert_banner_is_visible_when_unsupported_file_extension_no_ffid_metadata(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File with no FFID metadata in the database
        When a standard user with request to view the record details page
        Then the response status code should be 200
        If the extension of the File requested is not compatible with IIIF
        Then the alert banner responsible with alerting the user should be visible
        """

        file = FileFactory(
            FileName="open_file.docx", ffid_metadata__Extension=None
        )

        bucket_name = "test_bucket"

        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()

        soup = BeautifulSoup(html, "html.parser")
        banner = soup.find("h2", string="We cannot display this file")
        assert banner is not None

    @mock_aws
    def test_record_alert_banner_not_visible_for_convertible_extension(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
        Then the response status code should be 200
        If the extension of the File requested is compatible with IIIF but is convertible
        Then the alert banner responsible with alerting the user should NOT be visible
        """

        file = FileFactory(ffid_metadata__PUID="fmt/40")
        bucket_name = "test_bucket"

        app.config["ACCESS_COPY_BUCKET"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()

        soup = BeautifulSoup(html, "html.parser")
        banner = soup.find("h2", string="We cannot display this file")
        assert banner is None

    @mock_aws
    def test_record_record_alert_banner_is_visible_when_unsupported_file_extension_and_non_convertible(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
        Then the response status code should be 200
        If the extension of the File requested is not compatible with IIIF and not in convertible_extensions
        Then the alert banner responsible with alerting the user should be visible
        """

        file = FileFactory(ffid_metadata__Extension="xlsxx")

        bucket_name = "test_bucket"

        app.config["ACCESS_COPY_BUCKET"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()

        soup = BeautifulSoup(html, "html.parser")
        banner = soup.find("h2", string="We cannot display this file")
        assert banner is not None

    @mock_aws
    def test_record_record_alert_banner_is_not_visible_when_supported_file_extension(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
        Then the response status code should be 200
        If the extension of the File requested is compatible with IIIF
        Then the alert banner responsible with alerting the user should NOT be visible
        """

        file = FileFactory(ffid_metadata__PUID="fmt/276")
        bucket_name = "test_bucket"

        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()

        soup = BeautifulSoup(html, "html.parser")
        banner = soup.find("h2", string="We cannot display this file")
        assert banner is None

    def test_record_standard_user_with_perms_can_download_record_without_citeable_reference(
        self, app, client: FlaskClient, mock_standard_user, jinja_env
    ):
        """
        Given a File in the database
        When a permitted standard user with request to view the record page
        Then the response status code should be 200
        And the HTML content should see record download component
        on the page
        """
        file = FileFactory(CiteableReference=None)
        mock_standard_user(
            client, file.consignment.series.body.Name, can_download=True
        )

        response = client.get(f"{self.route_url}/{file.FileId}")

        assert response.status_code == 200

        html = response.data.decode()
        expected_download_html = (
            expected_download_html_without_citeable_reference(
                jinja_env, file.FileId, file.FileName
            )
        )

        assert_contains_html(
            expected_download_html, html, "div", {"class": "rights-container"}
        )

    @mock_aws
    def test_record_standard_user_with_perms_can_download_record_with_citeable_reference(
        self, app, client: FlaskClient, mock_standard_user, jinja_env
    ):
        """
        Given a File in the database
        When a permitted standard user with request to view the record page
        Then the response status code should be 200
        And the HTML content should see record download component
        on the page
        """
        file = FileFactory(
            FileName="open_file.docx",
            CiteableReference="first_body/ABCDE",
            ffid_metadata__Extension="docx",
        )
        download_filename = (
            f"{file.CiteableReference}.{file.ffid_metadata.Extension}"
        )
        mock_standard_user(
            client, file.consignment.series.body.Name, can_download=True
        )

        response = client.get(f"{self.route_url}/{file.FileId}")

        assert response.status_code == 200

        html = response.data.decode()

        expected_download_html = expected_download_html_with_citeable_reference(
            jinja_env, file.FileId, download_filename, file.FileName
        )

        assert_contains_html(
            expected_download_html, html, "div", {"class": "rights-container"}
        )

    def test_record_standard_users_with_perms_can_see_download_button(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with download permissions requests the record page
        Then the response status code should be 200
        And the HTML content should show the download button
        And the download button should link to the correct download URL
        And the rights container should be visible on the page
        """
        file = FileFactory()
        mock_standard_user(
            client, file.consignment.series.body.Name, can_download=True
        )

        response = client.get(f"{self.route_url}/{file.FileId}")

        assert response.status_code == 200

        html = response.data.decode()
        soup = BeautifulSoup(html, "html.parser")

        button = soup.find(
            "a", string=lambda text: text and "Download record" in text
        )
        assert button is not None, (
            "Download button should be visible for a user with download permissions"
        )

        assert button["href"] == f"/download/{file.FileId}", (
            "Download button should link to the correct download URL"
        )

        rights_container = soup.find("div", {"class": "rights-container"})
        assert rights_container is not None, (
            "Rights container should be visible for a user with download permissions"
        )

    def test_record_standard_user_without_perms_cant_see_download_button(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with no permissions requests the record page
        Then the response status code should be 200
        And the HTML content should NOT see record download component
        on the page
        """
        file = FileFactory()
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}")

        assert response.status_code == 200

        html = response.data.decode()

        soup = BeautifulSoup(html, "html.parser")
        button = soup.find(
            "a", string=lambda text: text and "Download record" in text
        )

        assert button is None

    def test_record_aau_user_without_perms_cant_see_download_button(
        self, app, client: FlaskClient, mock_all_access_user
    ):
        """
        Given a File in the database
        When a standard user with no permissions requests the record page
        Then the response status code should be 200
        And the HTML content should NOT see record download component
        on the page
        """
        file = FileFactory()
        mock_all_access_user(client)

        response = client.get(f"{self.route_url}/{file.FileId}")

        assert response.status_code == 200

        html = response.data.decode()

        soup = BeautifulSoup(html, "html.parser")
        button = soup.find("a", string="Download record")
        assert button is None

    @mock_aws
    def test_record_summary_list_open_file(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
            and record closure type is 'Open' (never closed)
        Then the response status code should be 200
        And the HTML content should see summary list with specific items
        on the page
        """
        file = FileFactory(
            ClosureType="Open",
            EndDate=date(2023, 1, 15),
            DateLastModified=date(2023, 1, 15),
        )
        metadata_values = {
            "description": ("description", "open document file"),
            "former_reference": ("former_reference_department", "-"),
            "translated_title": ("file_name_translation", "-"),
            "physical_description": (
                "description_physical",
                "Two bound volumes",
            ),
            "related_material": ("related_material", "-"),
            "restrictions_on_use": ("restrictions_on_use", "-"),
            "note": ("note", "-"),
            "held_by": ("held_by", "The National Archives, Kew"),
            "legal_status": ("legal_status", "Public record(s)"),
            "rights_copyright": ("rights_copyright", "Crown copyright"),
            "copyright_details": ("copyright_details", "Some copyright detail"),
            "language": ("language", "English"),
        }
        metadata_by_key = {
            key: FileMetadataFactory(file=file, PropertyName=prop, Value=value)
            for key, (prop, value) in metadata_values.items()
        }
        bucket_name = "test_bucket"
        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)
        date_last_modified = file.DateLastModified.strftime(python_date_format)
        response = client.get(f"{self.route_url}/{file.FileId}#record-details")
        assert response.status_code == 200
        html = response.data.decode()
        soup = BeautifulSoup(html, "html.parser")
        summary_list = soup.find("dl", class_="govuk-summary-list--record")
        assert summary_list is not None

        assert_summary_rows(
            summary_list,
            [
                (
                    "Translated file name",
                    metadata_by_key["translated_title"].Value,
                ),
                (
                    "Physical description",
                    metadata_by_key["physical_description"].Value,
                ),
                ("Date of record", date_last_modified),
                ("Transferring body", file.consignment.series.body.Name),
                ("Series reference", file.consignment.series.Name),
                (
                    "Consignment reference",
                    file.consignment.ConsignmentReference,
                ),
                ("File reference", file.FileReference),
                ("Former reference", metadata_by_key["former_reference"].Value),
                ("Related material", metadata_by_key["related_material"].Value),
                ("Note", metadata_by_key["note"].Value),
                ("Held by", metadata_by_key["held_by"].Value),
                ("Legal status", metadata_by_key["legal_status"].Value),
                (
                    "Restrictions on use",
                    (
                        f"Copyright: {metadata_by_key['rights_copyright'].Value}."
                        f"{metadata_by_key['restrictions_on_use'].Value}."
                        f"{metadata_by_key['copyright_details'].Value}."
                    ),
                ),
                ("Language", metadata_by_key["language"].Value),
            ],
        )

    @mock_aws
    def test_record_metadata_with_open_record_status_and_hidden_empty_fields(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given an open record with id ID and empty fields `"Former reference"`... ..., ... ,
        When a standard user navigates to the record page with ID
        Then the response status code should be 200
        And the HTML content should show only the fields for open records
        And the closed-record-only fields should not be visible
        And empty fields are not visible
        """
        file = FileFactory(
            ClosureType="Open",
            EndDate=date(2023, 1, 15),
            DateLastModified=date(2023, 1, 15),
            OpeningDate=date(2023, 2, 25),
        )

        bucket_name = "test_bucket"
        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()
        soup = BeautifulSoup(html, "html.parser")
        summary_list = soup.find("dl", class_="govuk-summary-list--record")
        assert summary_list is not None

        assert_summary_fields_visible(
            summary_list,
            [
                "File name",
                "Description",
                "Citeable reference",
                "Status",
                "Date of record",
                "Transferring body",
                "Series reference",
                "Consignment reference",
                "File reference",
            ],
        )
        assert_summary_fields_hidden(
            summary_list,
            [
                "Alternative file name",
                "Alternative description",
                "Opening date",
                "Closure start date",
                "Closure period",
                "FOI exemption code(s)",
                "Former reference",
                "Translated file name",
                "Related material",
                "Restrictions on use",
                "Note",
                "Held by",
                "Legal status",
                "Rights copyright",
                "Language",
            ],
        )

    @mock_aws
    def test_record_summary_list_open_closed_before_file(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
            and record closure type is 'Open' (once closed or close before)
        Then the response status code should be 200
        And the HTML content should see summary list with specific items
        on the page
        """
        file = FileFactory(
            ClosureType="Open",
            EndDate=date(2023, 1, 15),
            DateLastModified=date(2023, 1, 15),
            OpeningDate=date(2023, 2, 25),
        )
        metadata_values = {
            "alternative_title": ("title_alternate", "alternate title"),
            "translated_title": ("file_name_translation", "-"),
            "description": ("description", "open once closed document file"),
            "alternative_description": ("description_alternate", "-"),
            "closure_start_date": ("closure_start_date", "2023-01-15"),
            "closure_period": ("closure_period", "10"),
            "foi_exemption_code": ("foi_exemption_code", "14(2)(b)"),
            "former_reference": (
                "former_reference_department",
                "former reference",
            ),
            "related_material": ("related_material", "-"),
            "restrictions_on_use": ("restrictions_on_use", "-"),
            "note": ("note", "-"),
            "held_by": ("held_by", "The National Archives, Kew"),
            "legal_status": ("legal_status", "Public record(s)"),
            "rights_copyright": ("rights_copyright", "Crown copyright"),
            "copyright_details": ("copyright_details", "Some copyright detail"),
            "language": ("language", "English"),
        }
        metadata_by_key = {
            key: FileMetadataFactory(file=file, PropertyName=prop, Value=value)
            for key, (prop, value) in metadata_values.items()
        }
        bucket_name = "test_bucket"
        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)
        closure_start_date = datetime.strptime(
            metadata_by_key["closure_start_date"].Value, db_date_format
        ).strftime(python_date_format)
        date_last_modified = file.DateLastModified.strftime(python_date_format)
        response = client.get(f"{self.route_url}/{file.FileId}#record-details")
        assert response.status_code == 200
        html = response.data.decode()
        soup = BeautifulSoup(html, "html.parser")
        summary_list = soup.find("dl", class_="govuk-summary-list--record")
        assert summary_list is not None

        assert_summary_rows(
            summary_list,
            [
                ("File name", file.FileName),
                (
                    "Alternative file name",
                    metadata_by_key["alternative_title"].Value,
                ),
                (
                    "Translated file name",
                    metadata_by_key["translated_title"].Value,
                ),
                ("Description", metadata_by_key["description"].Value),
                (
                    "Alternative description",
                    metadata_by_key["alternative_description"].Value,
                ),
                ("Citeable reference", str(file.CiteableReference)),
                ("Status", file.ClosureType),
                ("Closure start date", closure_start_date),
                (
                    "Closure period",
                    metadata_by_key["closure_period"].Value + " years",
                ),
                ("Date of record", date_last_modified),
                (
                    "FOI exemption code(s)",
                    metadata_by_key["foi_exemption_code"].Value,
                ),
                ("Transferring body", file.consignment.series.body.Name),
                ("Series reference", file.consignment.series.Name),
                (
                    "Consignment reference",
                    file.consignment.ConsignmentReference,
                ),
                ("File reference", file.FileReference),
                ("Former reference", metadata_by_key["former_reference"].Value),
                ("Related material", metadata_by_key["related_material"].Value),
                ("Note", metadata_by_key["note"].Value),
                ("Held by", metadata_by_key["held_by"].Value),
                ("Legal status", metadata_by_key["legal_status"].Value),
                (
                    "Restrictions on use",
                    (
                        f"Copyright: {metadata_by_key['rights_copyright'].Value}."
                        f"{metadata_by_key['restrictions_on_use'].Value}."
                        f"{metadata_by_key['copyright_details'].Value}."
                    ),
                ),
                ("Language", metadata_by_key["language"].Value),
            ],
        )

    @pytest.mark.parametrize(
        "additional_metadata, expected_lines",
        [
            ([], ["Copyright: Crown copyright."]),
            (
                [("copyright_details", "Some copyright detail")],
                [
                    "Copyright: Crown copyright.",
                    "Some copyright detail.",
                ],
            ),
            (
                [("restrictions_on_use", "May be used under licence")],
                [
                    "Copyright: Crown copyright.",
                    "May be used under licence.",
                ],
            ),
            (
                [
                    ("copyright_details", "Some copyright detail"),
                    ("restrictions_on_use", "May be used under licence"),
                ],
                [
                    "Copyright: Crown copyright.",
                    "May be used under licence.",
                    "Some copyright detail.",
                ],
            ),
        ],
    )
    @mock_aws
    def test_record_summary_list_omits_missing_restriction_lines(
        self,
        app,
        client: FlaskClient,
        mock_standard_user,
        additional_metadata,
        expected_lines,
    ):
        file = FileFactory(ClosureType="Open")
        FileMetadataFactory(
            file=file,
            PropertyName="rights_copyright",
            Value="Crown copyright",
        )
        for property_name, value in additional_metadata:
            FileMetadataFactory(
                file=file,
                PropertyName=property_name,
                Value=value,
            )

        bucket_name = "test_bucket"
        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200
        soup = BeautifulSoup(response.data.decode(), "html.parser")
        summary_list = soup.find("dl", class_="govuk-summary-list--record")
        assert summary_list is not None
        restriction_row = get_summary_row(summary_list, "Restrictions on use")
        lines = restriction_row.select("dd > p")
        assert [line.get_text(strip=True) for line in lines] == expected_lines
        assert "None." not in response.data.decode()

    @mock_aws
    def test_record_summary_list_closed_file(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record details page
            and record closure type is 'Closed'
        Then the response status code should be 200
        And the HTML content should see summary list with specific items
        on the page
        """
        file = FileFactory(
            ClosureType="Closed",
            DateLastModified=date(2023, 1, 15),
            OpeningDate=date(2023, 2, 25),
        )
        metadata_values = {
            "alternative_title": ("title_alternate", "alternate title"),
            "translated_title": ("file_name_translation", "-"),
            "description": ("description", "closed document file"),
            "alternative_description": ("description_alternate", "-"),
            "closure_start_date": ("closure_start_date", "2023-01-15"),
            "closure_period": ("closure_period", "10"),
            "foi_exemption_code": ("foi_exemption_code", "14(2)(b)"),
            "former_reference": (
                "former_reference_department",
                "former reference",
            ),
            "related_material": ("related_material", "-"),
            "restrictions_on_use": ("restrictions_on_use", "-"),
            "note": ("note", "-"),
            "held_by": ("held_by", "The National Archives, Kew"),
            "legal_status": ("legal_status", "Public record(s)"),
            "rights_copyright": ("rights_copyright", "Crown copyright"),
            "copyright_details": ("copyright_details", "Some copyright detail"),
            "language": ("language", "English"),
        }
        metadata_by_key = {
            key: FileMetadataFactory(file=file, PropertyName=prop, Value=value)
            for key, (prop, value) in metadata_values.items()
        }
        bucket_name = "test_bucket"
        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)
        closure_start_date = datetime.strptime(
            metadata_by_key["closure_start_date"].Value, db_date_format
        ).strftime(python_date_format)
        date_last_modified = file.DateLastModified.strftime(python_date_format)
        response = client.get(f"{self.route_url}/{file.FileId}#record-details")
        assert response.status_code == 200
        html = response.data.decode()
        soup = BeautifulSoup(html, "html.parser")
        summary_list = soup.find("dl", class_="govuk-summary-list--record")
        assert summary_list is not None

        assert_summary_rows(
            summary_list,
            [
                ("File name", file.FileName),
                (
                    "Alternative file name",
                    metadata_by_key["alternative_title"].Value,
                ),
                (
                    "Translated file name",
                    metadata_by_key["translated_title"].Value,
                ),
                ("Description", metadata_by_key["description"].Value),
                (
                    "Alternative description",
                    metadata_by_key["alternative_description"].Value,
                ),
                ("Citeable reference", str(file.CiteableReference)),
                ("Status", file.ClosureType),
                ("Closure start date", closure_start_date),
                (
                    "Closure period",
                    metadata_by_key["closure_period"].Value + " years",
                ),
                ("Date of record", date_last_modified),
                (
                    "FOI exemption code(s)",
                    metadata_by_key["foi_exemption_code"].Value,
                ),
                ("Transferring body", file.consignment.series.body.Name),
                ("Series reference", file.consignment.series.Name),
                (
                    "Consignment reference",
                    file.consignment.ConsignmentReference,
                ),
                ("File reference", file.FileReference),
                ("Former reference", metadata_by_key["former_reference"].Value),
                ("Related material", metadata_by_key["related_material"].Value),
                ("Note", metadata_by_key["note"].Value),
                ("Held by", metadata_by_key["held_by"].Value),
                ("Legal status", metadata_by_key["legal_status"].Value),
                (
                    "Restrictions on use",
                    (
                        f"Copyright: {metadata_by_key['rights_copyright'].Value}."
                        f"{metadata_by_key['restrictions_on_use'].Value}."
                        f"{metadata_by_key['copyright_details'].Value}."
                    ),
                ),
                ("Language", metadata_by_key["language"].Value),
            ],
        )

    @mock_aws
    def test_record_metadata_with_closed_record_status(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File in the database
        When a standard user navigates to the record page with the ID of a closed record
            and record closure type is 'Closed'
        Then the response status code should be 200
        And the HTML content should show 'Closed' as the Status field value
        And all closed-record-specific fields should be visible
        And open-record-only fields should not be visible
        """
        file = FileFactory(
            ClosureType="Closed",
            DateLastModified=date(2023, 1, 15),
        )
        metadata_values = {
            "alternative_title": ("title_alternate", "alternate title"),
            "translated_title": ("file_name_translation", "-"),
            "description": ("description", "closed document file"),
            "alternative_description": ("description_alternate", "-"),
            "closure_start_date": ("closure_start_date", "2023-01-15"),
            "closure_period": ("closure_period", "10"),
            "foi_exemption_code": ("foi_exemption_code", "14(2)(b)"),
            "former_reference": (
                "former_reference_department",
                "former reference",
            ),
            "related_material": ("related_material", "-"),
            "restrictions_on_use": ("restrictions_on_use", "-"),
            "note": ("note", "-"),
            "held_by": ("held_by", "The National Archives, Kew"),
            "legal_status": ("legal_status", "Public record(s)"),
            "rights_copyright": ("rights_copyright", "Crown copyright"),
            "copyright_details": ("copyright_details", "Some copyright detail"),
            "language": ("language", "English"),
        }
        for prop, value in metadata_values.values():
            FileMetadataFactory(file=file, PropertyName=prop, Value=value)
        bucket_name = "test_bucket"
        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")

        assert response.status_code == 200

        html = response.data.decode()
        soup = BeautifulSoup(html, "html.parser")
        summary_list = soup.find("dl", class_="govuk-summary-list--record")
        assert summary_list is not None

        assert_summary_rows(summary_list, [("Status", file.ClosureType)])
        assert_summary_fields_visible(
            summary_list,
            [
                "File name",
                "Alternative file name",
                "Translated file name",
                "Description",
                "Alternative description",
                "Citeable reference",
                "Status",
                "Closure start date",
                "Closure period",
                "Date of record",
                "FOI exemption code(s)",
                "Transferring body",
                "Series reference",
                "Consignment reference",
                "File reference",
                "Former reference",
                "Related material",
                "Note",
                "Held by",
                "Legal status",
                "Restrictions on use",
                "Language",
            ],
        )

    @mock_aws
    def test_record_view_renders(
        self, app, client: FlaskClient, mock_all_access_user
    ):
        """
        Given a File in the database
        When a standard user with request to view the record render page
        Then the response status code should be 200
        And the HTML content should show the record view tab with
        universal viewer displayed
        """
        mock_all_access_user(client)

        file = FileFactory(ffid_metadata__PUID="fmt/276")

        bucket_name = "test_bucket"

        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)

        response = client.get(f"{self.route_url}/{file.FileId}#record-view")

        assert response.status_code == 200

        html = response.data.decode()

        search_html = """
        <div class="uv" id="uv">
        </div>
        """

        assert_contains_html(
            search_html,
            html,
            "div",
            {"class": "uv"},
        )

    @mock_aws
    def test_record_summary_list_renders_evidence_provided_by_when_present(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File with evidence_provided_by metadata
        When the record details page is rendered
        Then the 'Evidence provided by' row is shown with the metadata value
        """
        file = FileFactory()

        evidence_value = "Evidence provided by test"
        FileMetadataFactory(
            file=file,
            PropertyName="evidence_provided_by",
            Value=evidence_value,
        )

        bucket_name = "test_bucket"
        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")
        assert response.status_code == 200

        html = response.data.decode()
        soup = BeautifulSoup(html, "html.parser")
        summary_list = soup.find("dl", class_="govuk-summary-list--record")
        assert summary_list is not None

        assert_summary_rows(
            summary_list, [("Evidence provided by", evidence_value)]
        )

    @mock_aws
    def test_record_summary_list_hides_evidence_provided_by_when_missing(
        self, app, client: FlaskClient, mock_standard_user
    ):
        """
        Given a File with no evidence_provided_by metadata
        When the record details page is rendered
        Then the 'Evidence provided by' row is not shown at all
        """
        file = FileFactory()

        bucket_name = "test_bucket"
        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_standard_user(client, file.consignment.series.body.Name)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")
        assert response.status_code == 200

        html = response.data.decode()
        soup = BeautifulSoup(html, "html.parser")
        summary_list = soup.find("dl", class_="govuk-summary-list--record")
        assert summary_list is not None

        assert_summary_fields_hidden(summary_list, ["Evidence provided by"])

    @mock_aws
    def test_record_page_displays_not_applicable_for_dri_consignment(
        self, app, client: FlaskClient, mock_all_access_user
    ):
        """
        Given a record with a consignment reference starting with DRI-TO-AYR-
        When the individual record page loads
        Then "Not applicable" is rendered instead of the raw reference in the details list
        """
        file = FileFactory(consignment__ConsignmentReference="DRI-TO-AYR-9999")

        bucket_name = "test_bucket"
        app.config["RECORD_BUCKET_NAME"] = bucket_name
        create_mock_s3_bucket_with_object(bucket_name, file)
        mock_all_access_user(client)

        response = client.get(f"{self.route_url}/{file.FileId}#record-details")
        assert response.status_code == 200

        html = response.data.decode()
        soup = BeautifulSoup(html, "html.parser")

        summary_list = soup.find("dl", class_="govuk-summary-list--record")
        assert summary_list is not None

        assert_summary_rows(
            summary_list, [("Consignment reference", "Not applicable")]
        )
        assert "DRI-TO-AYR-9999" not in summary_list.get_text()
