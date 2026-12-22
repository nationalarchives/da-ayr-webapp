import uuid
from datetime import datetime

import pytest
import werkzeug
from flask.testing import FlaskClient

from app.main.db.queries import (
    get_file_metadata,
)
from app.tests.factories import FileMetadataFactory

per_page = 5
db_date_format = "%Y-%m-%d"
python_date_format = "%d/%m/%Y"


class TestGetFileMetadata:
    def test_get_file_metadata_return_no_results(self, client: FlaskClient):
        """
        Given a UUID not corresponding to the id of a file in the database
        When get_file_metadata is called with it
        Then werkzeug.exceptions.NotFound is raised
        """
        non_existent_file_id = uuid.uuid4()
        with pytest.raises(werkzeug.exceptions.NotFound):
            get_file_metadata(non_existent_file_id)

    def test_get_file_metadata_return_results(
        self, client: FlaskClient, record_files
    ):
        """
        Given a file with associated metadata,
        When get_file_metadata is called with its UUID,
        Then a tuple of specific metadata for the file is returned
        """
        file = record_files[1]["file_object"]
        physical_description = FileMetadataFactory(
            file=file,
            PropertyName="description_physical",
            Value="Two bound volumes",
        )

        assert get_file_metadata(file_id=file.FileId) == (
            {
                "file_id": file.FileId,
                "file_name": file.FileName,
                "file_path": file.FilePath,
                "citeable_reference": file.CiteableReference,
                "alternative_title": record_files[1]["alternative_title"].Value,
                "description": record_files[1]["description"].Value,
                "evidence_provided_by": None,
                "alternative_description": record_files[1][
                    "alternative_description"
                ].Value,
                "closure_type": file.ClosureType,
                "closure_start_date": str(
                    datetime.strptime(
                        record_files[1]["closure_start_date"].Value,
                        db_date_format,
                    ).strftime(python_date_format)
                ),
                "closure_period": record_files[1]["closure_period"].Value,
                "opening_date": file.OpeningDate.strftime(python_date_format),
                "end_date": file.EndDate.strftime(python_date_format),
                "date_of_record": (
                    file.EndDate or file.DateLastModified
                ).strftime(python_date_format),
                "foi_exemption_code": record_files[1][
                    "foi_exemption_code"
                ].Value,
                "file_reference": file.FileReference,
                "former_reference": record_files[1]["former_reference"].Value,
                "file_name_translation": record_files[1][
                    "translated_title"
                ].Value,
                "description_physical": physical_description.Value,
                "related_material": record_files[1]["related_material"].Value,
                "note": record_files[1]["note"].Value,
                "held_by": record_files[1]["held_by"].Value,
                "legal_status": record_files[1]["legal_status"].Value,
                "rights_copyright": record_files[1]["rights_copyright"].Value,
                "restrictions_on_use": record_files[1][
                    "restrictions_on_use"
                ].Value,
                "copyright_details": None,
                "language": record_files[1]["language"].Value,
                "transferring_body": file.consignment.series.body.Name,
                "series": file.consignment.series.Name,
                "consignment_reference": file.consignment.ConsignmentReference,
            }
        )

    def test_get_file_metadata_return_results_with_no_metadata(
        self, client: FlaskClient, record_files
    ):
        """
        Given a file with no associated file metadata,
        When get_file_metadata is called with its UUID,
        Then a dict of metadata for the file is returned
            and all the file metadata fields are None
        """
        file = record_files[3]["file_object"]

        assert get_file_metadata(file_id=file.FileId) == (
            {
                "file_id": file.FileId,
                "file_name": file.FileName,
                "file_path": file.FilePath,
                "citeable_reference": file.CiteableReference,
                "alternative_title": record_files[3]["alternative_title"].Value,
                "description": record_files[3]["description"].Value,
                "evidence_provided_by": None,
                "alternative_description": record_files[3][
                    "alternative_description"
                ].Value,
                "closure_type": file.ClosureType,
                "closure_start_date": record_files[3][
                    "closure_start_date"
                ].Value,
                "closure_period": record_files[3]["closure_period"].Value,
                "opening_date": file.OpeningDate,
                "date_of_record": None,
                "foi_exemption_code": record_files[3][
                    "foi_exemption_code"
                ].Value,
                "file_reference": file.FileReference,
                "former_reference": record_files[3]["former_reference"].Value,
                "file_name_translation": record_files[3][
                    "translated_title"
                ].Value,
                "description_physical": None,
                "related_material": record_files[3]["related_material"].Value,
                "note": record_files[3]["note"].Value,
                "held_by": record_files[3]["held_by"].Value,
                "legal_status": record_files[3]["legal_status"].Value,
                "rights_copyright": record_files[3]["rights_copyright"].Value,
                "restrictions_on_use": record_files[3][
                    "restrictions_on_use"
                ].Value,
                "copyright_details": None,
                "language": record_files[3]["language"].Value,
                "transferring_body": file.consignment.series.body.Name,
                "series": file.consignment.series.Name,
                "consignment_reference": file.consignment.ConsignmentReference,
                "end_date": None,
            }
        )

    def test_get_file_metadata_date_of_record_when_both_dates_are_none(
        self, client: FlaskClient, record_files
    ):
        """
        Given a file where both end_date and date_last_modified are None,
        When get_file_metadata is called,
        Then date_of_record should be None
        """
        from app.tests.factories import FileFactory

        # Create a file with both dates as None
        file = FileFactory(
            consignment=record_files[0]["file_object"].consignment,
            FileName="test_both_dates_none.txt",
            FileType="file",
        )

        result = get_file_metadata(file_id=file.FileId)
        assert result["date_of_record"] is None

    def test_get_file_metadata_date_of_record_when_only_date_last_modified_exists(
        self, client: FlaskClient, record_files
    ):
        """
        Given a file where end_date is None but date_last_modified has a value,
        When get_file_metadata is called,
        Then date_of_record should use the date_last_modified value
        """
        from datetime import date

        from app.tests.factories import FileFactory

        # Create a file with only date_last_modified (end_date is None)
        file = FileFactory(
            consignment=record_files[0]["file_object"].consignment,
            FileName="test_only_date_last_modified.txt",
            FileType="file",
            DateLastModified=date(2023, 3, 20),
        )

        result = get_file_metadata(file_id=file.FileId)
        assert result["date_of_record"] == "20/03/2023"

    def test_get_file_metadata_date_of_record_when_end_date_exists(
        self, client: FlaskClient, record_files
    ):
        """
        Given a file where both end_date and date_last_modified have values,
        When get_file_metadata is called,
        Then date_of_record should use end_date over date_last_modified
        """
        from datetime import date

        from app.tests.factories import FileFactory

        # Create a file with both dates (different values to test priority)
        file = FileFactory(
            consignment=record_files[0]["file_object"].consignment,
            FileName="test_end_date_priority.txt",
            FileType="file",
            EndDate=date(2023, 6, 15),
            DateLastModified=date(2023, 1, 10),
        )

        result = get_file_metadata(file_id=file.FileId)
        # Should use end_date (15/06/2023) over date_last_modified (10/01/2023)
        assert result["date_of_record"] == "15/06/2023"

    def test_get_file_metadata_uses_maximum_repeated_property_value(
        self, client: FlaskClient, record_files
    ):
        """
        Given a file with multiple values for the same metadata property,
        When get_file_metadata is called,
        Then the pivoted property returns the maximum value.
        """
        file = record_files[0]["file_object"]
        FileMetadataFactory(
            file=file,
            PropertyName="description",
            Value="first description",
        )
        FileMetadataFactory(
            file=file,
            PropertyName="description",
            Value="second description",
        )

        result = get_file_metadata(file_id=file.FileId)

        assert result["description"] == "second description"

    def test_get_file_metadata_uses_maximum_repeated_closure_start_date(
        self, client: FlaskClient, record_files
    ):
        """
        Given a file with multiple closure start dates,
        When get_file_metadata is called,
        Then the pivoted closure_start_date uses the latest date.
        """
        file = record_files[0]["file_object"]
        FileMetadataFactory(
            file=file,
            PropertyName="closure_start_date",
            Value="2023-01-15",
        )
        FileMetadataFactory(
            file=file,
            PropertyName="closure_start_date",
            Value="2024-06-20",
        )

        result = get_file_metadata(file_id=file.FileId)

        assert result["closure_start_date"] == "20/06/2024"

    def test_get_file_metadata_does_not_return_metadata_from_another_file(
        self, client: FlaskClient, record_files
    ):
        """
        Given metadata belonging to a different file,
        When get_file_metadata is called for a file without that property,
        Then the metadata is not leaked into the result.
        """
        from app.tests.factories import FileFactory

        file = FileFactory(
            consignment=record_files[0]["file_object"].consignment,
            FileName="test_metadata_isolation.txt",
            FileType="file",
        )
        other_file = record_files[1]["file_object"]
        FileMetadataFactory(
            file=other_file,
            PropertyName="restrictions_on_use",
            Value="Metadata for another file",
        )

        result = get_file_metadata(file_id=file.FileId)

        assert result["restrictions_on_use"] is None

    def test_get_file_metadata_returns_copyright_metadata_fields(
        self, client: FlaskClient, record_files
    ):
        file = record_files[1]["file_object"]
        FileMetadataFactory(
            file=file,
            PropertyName="copyright_details",
            Value="Additional copyright details",
        )

        result = get_file_metadata(file_id=file.FileId)

        assert (
            result["rights_copyright"]
            == record_files[1]["rights_copyright"].Value
        )
        assert (
            result["restrictions_on_use"]
            == record_files[1]["restrictions_on_use"].Value
        )
        assert result["copyright_details"] == "Additional copyright details"
