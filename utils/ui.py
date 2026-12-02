"""Visual theme and small UI primitives (blue / white / light-grey enterprise look)."""
from __future__ import annotations

from html import escape
from typing import Callable, TypeVar

import streamlit as st
from sqlalchemy.exc import SQLAlchemyError

from database.connection import error_text, session_scope
from services.exceptions import ServiceError

T = TypeVar("T")

NAVY, BLUE, MID_BLUE, LIGHT_BLUE = "#0B2A5B", "#1F4E9C", "#4A7BC8", "#DCE6F5"
CHART_COLORS = [BLUE, MID_BLUE, "#8FB0E3", "#0B2A5B", "#6C7A92", "#B9C4D8"]

STATUS_STYLE = {
    "Submitted": ("#E8EDF5", "#34415A"), "Acknowledged": ("#DCE6F5", "#1F4E9C"),
    "Assigned": ("#D2E0F7", "#173F82"), "In Progress": ("#FFF1D6", "#8A5A00"),
    "Resolved": ("#DDF2E3", "#1E6B3A"), "Closed": ("#E3E7EE", "#4A5568"),
    "Reopened": ("#FBE3DC", "#9B3A1E"), "Rejected": ("#F9DADA", "#9B1C1C"),
}
PRIORITY_STYLE = {
    "Low": ("#E8EDF5", "#4A5568"), "Medium": ("#DCE6F5", "#1F4E9C"),
    "High": ("#FFE6C7", "#9A5300"), "Critical": ("#F9DADA", "#9B1C1C"),
}

CSS = f"""
<style>
.block-container {{ padding-top: 1.6rem; max-width: 1400px; }}
#MainMenu, footer {{ visibility: hidden; }}
h1, h2, h3 {{ color: {NAVY}; letter-spacing: -0.01em; }}
.cm-header {{ background: {NAVY}; color: #fff; padding: 1.1rem 1.4rem; border-radius: 6px; margin-bottom: 1.2rem;
  border-left: 6px solid {MID_BLUE}; }}
.cm-header h1 {{ color: #fff; font-size: 1.55rem; margin: 0; padding: 0; }}
.cm-header p {{ color: #C9D6EE; margin: .25rem 0 0 0; font-size: .95rem; }}
.cm-kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: .8rem; margin-bottom: 1.2rem; }}
.cm-kpi {{ background: #fff; border: 1px solid #D9DFEA; border-top: 4px solid {BLUE}; border-radius: 6px; padding: .8rem 1rem; }}
.cm-kpi .v {{ font-size: 1.9rem; font-weight: 700; color: {NAVY}; line-height: 1.15; }}
.cm-kpi .l {{ font-size: .85rem; color: #4A5568; font-weight: 600; }}
.cm-kpi .c {{ font-size: .75rem; color: #6C7A92; margin-top: .15rem; }}
.cm-kpi.warn {{ border-top-color: #C77700; }} .cm-kpi.bad {{ border-top-color: #B42318; }} .cm-kpi.ok {{ border-top-color: #2E7D4F; }}
.cm-badge {{ display: inline-block; padding: .12rem .6rem; border-radius: 999px; font-size: .78rem; font-weight: 600; margin-right: .3rem; }}
.cm-text {{ white-space: pre-wrap; word-wrap: break-word; line-height: 1.55; }}
.cm-tl {{ border-left: 3px solid {LIGHT_BLUE}; margin-left: .4rem; padding-left: 1rem; }}
.cm-tl .item {{ margin-bottom: 1rem; position: relative; }}
.cm-tl .item::before {{ content: ""; position: absolute; left: -1.38rem; top: .35rem; width: 11px; height: 11px;
  background: {BLUE}; border-radius: 50%; border: 2px solid #fff; }}
.cm-tl .item.internal::before {{ background: #C77700; }}
.cm-tl .meta {{ color: #6C7A92; font-size: .8rem; }}
.cm-muted {{ color: #6C7A92; font-size: .85rem; }}
.cm-brand {{ font-weight: 700; color: {NAVY}; font-size: 1.05rem; line-height: 1.2; }}
</style>
"""


def inject_css() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def page_header(title: str, subtitle: str = "") -> None:
    sub = f"<p>{escape(subtitle)}</p>" if subtitle else ""
    st.markdown(f'<div class="cm-header"><h1>{escape(title)}</h1>{sub}</div>', unsafe_allow_html=True)


def kpi_row(items: list[tuple]) -> None:
    """items: (label, value, caption='', tone='')  tone in {'', 'warn', 'bad', 'ok'}"""
    cards = ""
    for item in items:
        label, value, caption, tone = (list(item) + ["", ""])[:4]
        cap = f'<div class="c">{escape(str(caption))}</div>' if caption else ""
        cards += f'<div class="cm-kpi {tone}"><div class="v">{escape(str(value))}</div><div class="l">{escape(label)}</div>{cap}</div>'
    st.markdown(f'<div class="cm-kpis">{cards}</div>', unsafe_allow_html=True)


def badge(text: str, style: dict) -> str:
    bg, fg = style.get(text, ("#E8EDF5", "#34415A"))
    return f'<span class="cm-badge" style="background:{bg};color:{fg}">{escape(text)}</span>'


def status_badge(s: str) -> str: return badge(s, STATUS_STYLE)
def priority_badge(p: str) -> str: return badge(p, PRIORITY_STYLE)


def text_block(text: str) -> None:
    """Render user-supplied text safely (escaped, line breaks kept)."""
    st.markdown(f'<div class="cm-text">{escape(text)}</div>', unsafe_allow_html=True)


def empty_state(message: str, icon: str = "📭") -> None:
    st.info(f"{icon}  {message}")


# ------------------------------------------------------------ action helpers
def flash(message: str, icon: str = "✅") -> None:
    st.session_state["_flash"] = (message, icon)


def show_flash() -> None:
    item = st.session_state.pop("_flash", None)
    if item:
        st.toast(item[0], icon=item[1])


def run(action: Callable, *, success: str | None = None, rerun: bool = False, spinner: str = "Working...") -> tuple[bool, object]:
    """Run `action(session)` in one transaction; show friendly errors. Returns (ok, result)."""
    result = None
    try:
        with st.spinner(spinner):
            with session_scope() as session:
                result = action(session)
    except ServiceError as exc:
        st.error(str(exc))
        return False, None
    except SQLAlchemyError as exc:
        st.error(f"A database error occurred: {error_text(exc)}")
        return False, None
    if success:
        flash(success)
    if rerun:
        st.rerun()
    return True, result


def load(action: Callable[[object], T], default: T, spinner: str = "Loading...") -> T:
    ok, result = run(action, spinner=spinner)
    return result if ok else default


def plotly_layout(fig, height: int = 340):
    fig.update_layout(
        height=height, margin=dict(l=10, r=10, t=40, b=10), paper_bgcolor="white", plot_bgcolor="white",
        font=dict(family="Segoe UI, Arial, sans-serif", color="#1B2430"), title_font=dict(size=15, color=NAVY),
        legend=dict(orientation="h", y=-0.2), colorway=CHART_COLORS,
    )
    fig.update_xaxes(gridcolor="#EEF1F6", zeroline=False)
    fig.update_yaxes(gridcolor="#EEF1F6", zeroline=False)
    return fig
