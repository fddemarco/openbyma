"""Load and save the summary template in the app database (SQLite locally, Neon in production)."""

import logging

import pydantic
import sqlmodel

from app import models
from app.summary import template

log = logging.getLogger(__name__)


class TemplateStore:
    def __init__(self, session: sqlmodel.Session, user_id: int) -> None:
        self.session = session
        self.user_id = user_id

    def row(self) -> models.SummaryTemplateRow | None:
        query = sqlmodel.select(models.SummaryTemplateRow).where(
            models.SummaryTemplateRow.user_id == self.user_id
        )
        return self.session.exec(query).first()

    def load(self) -> template.Template:
        """The saved template, or the defaults when none is saved or it no longer parses."""
        row = self.row()
        if row is None:
            return template.default_template()
        try:
            return template.with_new_sections(template.Template.model_validate(row.template))
        except pydantic.ValidationError as error:
            log.warning("The saved summary template is invalid, using the defaults: %s", error)
            return template.default_template()

    def save(self, spec: template.Template) -> template.Template:
        row = self.row() or models.SummaryTemplateRow(user_id=self.user_id)
        row.template = spec.model_dump(mode="json")
        row.updated_at = models.utcnow()
        self.session.add(row)
        self.session.commit()
        return spec

    def reset(self) -> template.Template:
        row = self.row()
        if row is not None:
            self.session.delete(row)
            self.session.commit()
        return template.default_template()
