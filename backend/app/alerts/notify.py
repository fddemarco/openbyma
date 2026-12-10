"""The email for alerts that fired: a short list, in the summary's palette."""

import html

from app import models, summary


def render(events: list[models.AlertEventRead], app_url: str | None = None) -> summary.Rendered:
    colors = summary.PALETTE
    count = len(events)
    subject = f"OpenBYMA: {count} new alert{'s' if count != 1 else ''}"
    link = f"{app_url.rstrip('/')}/alerts" if app_url else None
    lines = [f"- {event.message}" for event in events]
    text = "\n".join([subject, "", *lines, *(["", f"All alerts: {link}"] if link else [])]) + "\n"
    items = "".join(
        f'<li style="margin:4px 0"><b>{html.escape(event.symbol)}</b> '
        f"{html.escape(event.message)}</li>"
        for event in events
    )
    footer = (
        f'<p style="font-size:13px"><a style="color:{colors.accent}" href="{html.escape(link)}">'
        "All alerts</a></p>"
        if link
        else ""
    )
    body = (
        f'<div style="font-family:{colors.font};color:{colors.ink};background:{colors.surface};'
        f'padding:16px"><h2 style="font-size:16px;margin:0 0 8px">{html.escape(subject)}</h2>'
        f'<ul style="font-size:14px;padding-left:18px;margin:0">{items}</ul>{footer}</div>'
    )
    words = len(text.split())
    return summary.Rendered(
        subject=subject,
        html=body,
        text=text,
        words=words,
        minutes=round(words / summary.WORDS_PER_MINUTE, 1),
    )
