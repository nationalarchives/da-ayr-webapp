from unittest.mock import Mock, patch

import pytest
from botocore.exceptions import ClientError
from flask import Flask

from app.main.util.presigned_url_util import (
    create_presigned_url,
    create_presigned_url_for_access_copy,
)

BOTO_CLIENT = "app.main.util.presigned_url_util.boto3.client"


@patch(BOTO_CLIENT)
def test_create_presigned_url(mock_boto_client):
    app = Flask(__name__)

    app.config["RECORD_BUCKET_NAME"] = "test_record_download_bucket"

    mock_file = Mock()
    mock_file.FileName = "test.pdf"
    mock_file.FileId = "file_id"
    mock_file.consignment.ConsignmentReference = "consignment_reference"

    mock_s3_client = mock_boto_client.return_value
    mock_s3_client.generate_presigned_url.return_value = "http://presigned.url"

    with app.app_context():
        url = create_presigned_url(mock_file)

    mock_s3_client.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={
            "Bucket": "test_record_download_bucket",
            "Key": "consignment_reference/file_id",
        },
        ExpiresIn=10,
    )
    assert url == "http://presigned.url"


@patch(BOTO_CLIENT)
def test_create_presigned_url_with_inline_content_type(mock_boto_client):
    app = Flask(__name__)
    app.config["RECORD_BUCKET_NAME"] = "test_record_download_bucket"
    mock_file = Mock()
    mock_file.FileId = "file_id"
    mock_file.consignment.ConsignmentReference = "consignment_reference"
    s3 = mock_boto_client.return_value

    with app.app_context():
        create_presigned_url(mock_file, content_type="image/png", expires_in=60)

    s3.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={
            "Bucket": "test_record_download_bucket",
            "Key": "consignment_reference/file_id",
            "ResponseContentType": "image/png",
            "ResponseContentDisposition": "inline",
        },
        ExpiresIn=60,
    )


@patch(BOTO_CLIENT)
def test_create_presigned_url_for_access_copy(mock_boto_client):
    app = Flask(__name__)
    app.config["ACCESS_COPY_BUCKET"] = "test_access_copy_bucket"

    mock_file = Mock()
    mock_file.FileId = "file_id"
    mock_file.consignment.ConsignmentReference = "consignment_reference"

    mock_s3_client = mock_boto_client.return_value
    mock_s3_client.generate_presigned_url.return_value = "http://presigned.url"

    with app.app_context():
        url = create_presigned_url_for_access_copy(mock_file)

    mock_boto_client.assert_called_once_with("s3")
    mock_s3_client.head_object.assert_called_once_with(
        Bucket="test_access_copy_bucket",
        Key="consignment_reference/file_id",
    )
    mock_s3_client.generate_presigned_url.assert_called_once_with(
        "get_object",
        Params={
            "Bucket": "test_access_copy_bucket",
            "Key": "consignment_reference/file_id",
        },
        ExpiresIn=10,
    )
    assert url == "http://presigned.url"


@patch(BOTO_CLIENT)
def test_create_presigned_url_for_access_copy_raises_for_missing_object(
    mock_boto_client,
):
    app = Flask(__name__)
    app.config["ACCESS_COPY_BUCKET"] = "test_access_copy_bucket"

    mock_file = Mock()
    mock_file.FileId = "file_id"
    mock_file.consignment.ConsignmentReference = "consignment_reference"

    mock_s3_client = mock_boto_client.return_value
    mock_s3_client.head_object.side_effect = ClientError(
        {"Error": {"Code": "404", "Message": "Not Found"}},
        "HeadObject",
    )

    with (
        app.app_context(),
        pytest.raises(
            Exception, match="No converted file in Access Copy bucket"
        ),
    ):
        create_presigned_url_for_access_copy(mock_file)

    mock_s3_client.generate_presigned_url.assert_not_called()
