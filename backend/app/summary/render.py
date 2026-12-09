"""Render a filled summary as an email: HTML with inline styles, plus a plain-text part."""

import pathlib
import re

import jinja2
import pydantic

from app import models
from app.summary import report, template

TEMPLATES = pathlib.Path(__file__).parent / "templates"
WORDS_PER_MINUTE = 200


class Rendered(pydantic.BaseModel):
    model_config = models.READ_CONFIG

    subject: str
    html: str
    text: str
    words: int
    minutes: float = pydantic.Field(description="Reading time at 200 words per minute")


def percent(value: float | None, digits: int = 1) -> str:
    if value is None:
        return "-"
    return f"{value * 100:+.{digits}f}%"


def number(value: float | None, digits: int = 2) -> str:
    if value is None:
        return "-"
    return f"{value:,.{digits}f}"


def compact(value: float | None) -> str:
    if value is None:
        return "-"
    for limit, suffix in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(value) >= limit:
            return f"{value / limit:.1f}{suffix}"
    return f"{value:.0f}"


def ratio(value: float | None, digits: int = 1) -> str:
    """A share of a whole: 0.123 -> 12.3%."""
    if value is None:
        return "-"
    return f"{value * 100:.{digits}f}%"


def points(value: float | None) -> str:
    """A difference of shares in percentage points: 0.06 -> +6.0 pp."""
    if value is None:
        return "-"
    return f"{value * 100:+.1f} pp"


class EmailPalette(pydantic.BaseModel):
    """The light-mode tokens of docs/visual-identity.md, as literal hex for inline email styles."""

    model_config = pydantic.ConfigDict(frozen=True)

    paper: str = "#f5f7f9"
    surface: str = "#ffffff"
    ink: str = "#14233a"
    ink_2: str = "#4b5b70"
    ink_3: str = "#5a697e"
    line: str = "#d5dde6"
    line_soft: str = "#e7ecf2"
    accent: str = "#1c5fa8"
    mark_up: str = "#7fb6ec"
    gain: str = "#0b6e52"
    loss: str = "#b23a22"
    font: str = "Inter,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"


PALETTE = EmailPalette()


def tone(value: float | None) -> str:
    if value is None or value == 0:
        return PALETTE.ink_2
    return PALETTE.gain if value > 0 else PALETTE.loss


def arrow(value: float | None) -> str:
    """An up or down triangle before a signed change, so its direction never rests on color."""
    if value is None or value == 0:
        return ""
    return "\u25b2 " if value > 0 else "\u25bc "


def check_text(result: report.CheckResult) -> str:
    sign = "<=" if result.comparison == "max" else ">="
    label = template.METRICS.get(result.metric, result.metric).split(" (")[0]
    return f"{label} {number(result.value)} ({sign} {number(result.threshold)})"


def environment() -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATES),
        autoescape=jinja2.select_autoescape(enabled_extensions=("html.jinja",)),
        trim_blocks=True,
        lstrip_blocks=True,
        undefined=jinja2.StrictUndefined,
    )
    env.filters |= {
        "percent": percent,
        "number": number,
        "compact": compact,
        "tone": tone,
        "arrow": arrow,
        "ratio": ratio,
        "points": points,
        "check_text": check_text,
    }
    return env


def render(summary: report.Summary) -> Rendered:
    env = environment()
    html = env.get_template("email.html.jinja").render(summary=summary, colors=PALETTE)
    text = env.get_template("email.txt.jinja").render(summary=summary)
    text = re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"
    words = len(text.split())
    return Rendered(
        subject=summary.subject,
        html=html,
        text=text,
        words=words,
        minutes=round(words / WORDS_PER_MINUTE, 1),
    )
