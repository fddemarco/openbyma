"""The weekly summary: a template edited in the web app, filled from the warehouse by rules
(no language model), rendered as an email and sent through Gmail."""

from app.summary.builder import SummaryBuilder
from app.summary.mail import GmailMailer, Mailer, recipients_from
from app.summary.render import Rendered, render
from app.summary.report import (
    AssetGroup,
    AssetLine,
    CheckResult,
    Divergence,
    EarningsLine,
    FundamentalLine,
    SectionReport,
    SpreadsBlock,
    Summary,
)
from app.summary.store import TemplateStore
from app.summary.template import (
    HORIZONS,
    METRICS,
    Criteria,
    Profile,
    Section,
    SectionKind,
    Template,
    Threshold,
    default_template,
    profile_for,
)

__all__ = [
    "HORIZONS",
    "METRICS",
    "AssetGroup",
    "AssetLine",
    "CheckResult",
    "Criteria",
    "Divergence",
    "EarningsLine",
    "FundamentalLine",
    "GmailMailer",
    "Mailer",
    "Profile",
    "Rendered",
    "Section",
    "SectionKind",
    "SectionReport",
    "SpreadsBlock",
    "Summary",
    "SummaryBuilder",
    "Template",
    "TemplateStore",
    "Threshold",
    "default_template",
    "profile_for",
    "recipients_from",
    "render",
]
