"""The weekly summary: a template edited in the web app, filled from the warehouse by rules
(no language model), rendered as an email and sent through Gmail."""

from app.summary.builder import SummaryBuilder
from app.summary.mail import GmailMailer, Mailer, recipients_from
from app.summary.render import (
    PALETTE,
    WORDS_PER_MINUTE,
    EmailPalette,
    Rendered,
    arrow,
    render,
    tone,
)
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
    PORTFOLIO_KINDS,
    Criteria,
    Profile,
    Section,
    SectionKind,
    Template,
    Threshold,
    default_template,
    profile_for,
    with_new_sections,
)

__all__ = [
    "PALETTE",
    "WORDS_PER_MINUTE",
    "EmailPalette",
    "arrow",
    "tone",
    "HORIZONS",
    "METRICS",
    "PORTFOLIO_KINDS",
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
    "with_new_sections",
]
