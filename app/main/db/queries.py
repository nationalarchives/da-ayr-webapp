import uuid

from flask import current_app
from sqlalchemy import DATE, func

from app.main.db.models import Body, Consignment, File, FileMetadata, Series, db


def get_file_metadata(file_id: uuid.UUID):
    query = _get_file_metadata_query(file_id)
    row = query.first_or_404()
    return dict(row._mapping)


def _pivot_metadata(property_name: str, label: str | None = None, cast_to=None):
    value = FileMetadata.Value
    if cast_to is not None:
        value = func.cast(value, cast_to)

    return func.max(
        db.case((FileMetadata.PropertyName == property_name, value), else_=None)
    ).label(label or property_name)


def _get_file_metadata_query(file_id: uuid.UUID):
    select = db.session.query(
        File.FileId.label("file_id"),
        File.FileName.label("file_name"),
        File.FilePath.label("file_path"),
        File.FileReference.label("file_reference"),
        File.CiteableReference.label("citeable_reference"),
        # Changed: each max(case(...)) expression now comes from the helper
        _pivot_metadata("former_reference_department", "former_reference"),
        _pivot_metadata("title_alternate", "alternative_title"),
        _pivot_metadata("description"),
        _pivot_metadata("description_alternate", "alternative_description"),
        File.ClosureType.label("closure_type"),
        # The date cast happens inside the case, before max is applied
        _pivot_metadata("closure_start_date", cast_to=DATE),
        _pivot_metadata("closure_period"),
        File.OpeningDate.label("opening_date"),
        File.DateLastModified.label("date_last_modified"),
        File.EndDate.label("end_date"),
        _pivot_metadata("foi_exemption_code"),
        _pivot_metadata("file_name_translation"),
        _pivot_metadata("related_material"),
        _pivot_metadata("restrictions_on_use"),
        _pivot_metadata("note"),
        _pivot_metadata("held_by"),
        _pivot_metadata("legal_status"),
        _pivot_metadata("rights_copyright"),
        _pivot_metadata("language"),
        _pivot_metadata("evidence_provided_by"),
        _pivot_metadata("description_physical"),
    )
    filters = [
        File.FileId == file_id,
        func.lower(File.FileType) == "file",
    ]

    sub_query = (
        select.join(
            FileMetadata, File.FileId == FileMetadata.FileId, isouter=True
        )
        .filter(*filters)
        .group_by(File.FileId)
    ).subquery()

    query = (
        db.session.query(
            sub_query.c.file_id,
            sub_query.c.file_name,
            sub_query.c.file_path,
            sub_query.c.citeable_reference,
            sub_query.c.alternative_title,
            sub_query.c.description,
            sub_query.c.alternative_description,
            sub_query.c.closure_type,
            func.to_char(
                sub_query.c.closure_start_date,
                current_app.config["DEFAULT_DATE_FORMAT"],
            ).label("closure_start_date"),
            sub_query.c.closure_period,
            func.to_char(
                sub_query.c.opening_date,
                current_app.config["DEFAULT_DATE_FORMAT"],
            ).label("opening_date"),
            func.to_char(
                func.coalesce(
                    sub_query.c.end_date, sub_query.c.date_last_modified
                ),
                current_app.config["DEFAULT_DATE_FORMAT"],
            ).label("date_of_record"),
            func.to_char(
                sub_query.c.end_date,
                current_app.config["DEFAULT_DATE_FORMAT"],
            ).label("end_date"),
            sub_query.c.foi_exemption_code,
            sub_query.c.file_reference,
            sub_query.c.former_reference,
            sub_query.c.file_name_translation,
            sub_query.c.description_physical,
            sub_query.c.related_material,
            sub_query.c.restrictions_on_use,
            sub_query.c.note,
            sub_query.c.held_by,
            sub_query.c.legal_status,
            sub_query.c.rights_copyright,
            sub_query.c.language,
            sub_query.c.evidence_provided_by,
            Body.Name.label("transferring_body"),
            Series.Name.label("series"),
            Consignment.ConsignmentReference.label("consignment_reference"),
        )
        .join(File.consignment)
        .join(Consignment.series)
        .join(Series.body)
    ).where(sub_query.c.file_id == File.FileId)

    return query
