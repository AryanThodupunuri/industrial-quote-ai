"""Shared presentation components. Every dynamic value is escaped before it reaches HTML."""
import re
from html import escape

import streamlit as st

STATUS_TONES = {
    "Received": "slate", "Extracted": "blue", "Matched": "blue", "Draft quote": "violet",
    "Requires review": "amber", "Approved": "green", "Rejected": "red",
    "Exact match": "green", "Compatible candidate": "blue", "Incompatible": "red"}
TONE_COLORS = {  # (text, background)
    "slate": ("#475467", "#f2f4f7"), "blue": ("#175cd3", "#eff6ff"),
    "violet": ("#5925dc", "#f4f3ff"), "amber": ("#93540a", "#fff6e5"),
    "green": ("#067647", "#ecfdf3"), "red": ("#b42318", "#fef3f2")}
STEPS = ["Received", "Extracted", "Matched", "Draft quote", "Approved"]

CSS = """
<style>
.block-container {max-width: 1280px; padding-top: 3.5rem; padding-bottom: 4rem;}
[data-testid="stMetric"] {background:#fff; box-shadow:0 1px 2px rgba(16,24,40,.05);}
[data-testid="stMetricLabel"] p {color:#667085; font-size:.8rem; font-weight:600;}
[data-testid="stMetricValue"] {font-variant-numeric:tabular-nums;}
.iq-eyebrow {color:#1d4ed8; font-size:.75rem; font-weight:700; letter-spacing:.08em;
  text-transform:uppercase;}
.iq-title {font-size:1.85rem; font-weight:700; color:#101828; line-height:1.25;}
.iq-sub {color:#667085; margin:.15rem 0 .5rem;}
.iq-pill {display:inline-block; padding:.12rem .6rem; border-radius:999px; font-size:.76rem;
  font-weight:600; white-space:nowrap; margin:0 .3rem .3rem 0;}
.iq-quote {color:#344054; border-left:3px solid #d0d5dd; padding:.15rem .75rem;
  overflow-wrap:anywhere;}
.iq-steps {display:flex; flex-wrap:wrap; gap:.4rem; margin:.25rem 0 .5rem;}
.iq-step {flex:1 1 110px; border-top:3px solid #e4e7ec; padding-top:.35rem; font-size:.8rem;
  font-weight:600; color:#98a2b3;}
.iq-step.done {border-color:#1d4ed8; color:#101828;}
.iq-step.warn {border-color:#dc8b09; color:#93540a;}
.iq-step.stop {border-color:#d92d20; color:#b42318;}
.iq-grid {display:grid; grid-template-columns:repeat(auto-fill,minmax(150px,1fr)); gap:.75rem;}
.iq-k {color:#667085; font-size:.72rem; font-weight:600; text-transform:uppercase;}
.iq-v {color:#101828; font-weight:600; overflow-wrap:anywhere;}
.iq-brand {font-weight:700; font-size:1.05rem;}
.iq-brand small {display:block; font-weight:400; font-size:.75rem; opacity:.65;}
</style>
"""


def inject_css():
    st.html(CSS)


def label(name: str) -> str:
    return name.replace("_", " ")


def plain(text: str) -> str:
    """Escape Markdown so untrusted text cannot render links, images or formatting."""
    return re.sub(r"([\\`*_{}\[\]()<>#+\-.!|~$:])", r"\\\1", str(text))


def pill(text: str, tone: str | None = None) -> str:
    color, background = TONE_COLORS[tone or STATUS_TONES.get(text, "slate")]
    return (f'<span class="iq-pill" style="color:{color};background:{background}">'
            f"{escape(str(text))}</span>")


def header(eyebrow: str, title: str, subtitle: str):
    st.html(f'<div class="iq-eyebrow">{escape(eyebrow)}</div>'
            f'<div class="iq-title">{escape(title)}</div>'
            f'<div class="iq-sub">{escape(subtitle)}</div>')


def stepper(status: str):
    reached = {"Requires review": 2, "Rejected": 4}.get(
        status, STEPS.index(status) if status in STEPS else 0)
    parts = []
    for index, step in enumerate(STEPS):
        css = "done" if index <= reached else ""
        if index == reached and status in ("Requires review", "Rejected"):
            css, step = ("warn" if status == "Requires review" else "stop"), status
        parts.append(f'<div class="iq-step {css}">{escape(step)}</div>')
    st.html(f'<div class="iq-steps">{"".join(parts)}</div>')


def source(text: str):
    st.html(f'<div class="iq-quote">{escape(text)}</div>')


def attributes(values: dict):
    cells = "".join(
        f'<div><div class="iq-k">{escape(label(k))}</div>'
        f'<div class="iq-v">{escape(label(str(v)))}</div></div>' for k, v in values.items())
    st.html(f'<div class="iq-grid">{cells}</div>')


def chips(title: str, names: list[str], tone: str):
    body = "".join(pill(label(n), tone) for n in names) or pill("none", "slate")
    st.html(f'<div class="iq-k">{escape(title)}</div><div>{body}</div>')


def status_style(value: str) -> str:
    """Cell style for status columns in dataframes."""
    if value not in STATUS_TONES:
        return ""
    color, background = TONE_COLORS[STATUS_TONES[value]]
    return f"color:{color};background-color:{background};font-weight:600"
