"""Which store a browser session reads and writes, and the statement import flow.

  Local, with data        view = upload = the database on disk
  Local, no data yet      view = a sample store in this session's memory;
                          upload = the database on disk (never mixed)
  Public (hosted)         view = upload = a store in this session's memory,
                          seeded with the sample, wiped on the first upload
"""

import io
from dataclasses import dataclass

import streamlit as st

from .. import config, demo, legacy, llm
from ..parsing import parse_statement
from ..store import Store, file_digest


@dataclass
class Session:
    view: Store            # what the screens show and edit
    upload: Store          # where new statements go
    public: bool
    claude: object | None  # an Anthropic client, or None

    @property
    def demo(self) -> bool:
        return demo.is_demo(self.view)


@st.cache_resource(show_spinner=False)
def _claude_client():
    return llm.make_client()


def _session_store() -> Store:
    if "session_store" not in st.session_state:
        st.session_state.session_store = demo.demo_store(config.DEMO_FILE,
                                                         config.DEMO_MERCHANTS_FILE)
    return st.session_state.session_store


def open_session() -> Session:
    if config.is_public():
        s = _session_store()
        return Session(view=s, upload=s, public=True, claude=None)

    real = Store.open(config.DB_FILE)
    legacy.migrate(real, config.LEGACY_DATA, config.LEGACY_OVERRIDES,
                   config.LEGACY_COMMITMENTS, config.DEMO_FILE)
    view = real if real.has_transactions() else _session_store()
    return Session(view=view, upload=real, public=False, claude=_claude_client())


# ── Messages that survive a rerun ─────────────────────────────────────────────

def flash(kind: str, text: str):
    st.session_state.setdefault("flash", []).append((kind, text))


def show_flash():
    for kind, text in st.session_state.pop("flash", []):
        getattr(st, kind)(text)


def editor_generation() -> int:
    """Bumped after a save so data editors drop their stale edit state."""
    return st.session_state.setdefault("editor_gen", 0)


def bump_editors():
    st.session_state["editor_gen"] = editor_generation() + 1


# ── Import ────────────────────────────────────────────────────────────────────

def import_files(session: Session, files):
    """Import uploaded statements once each and report what happened.

    The caller clears the uploader afterwards. The earlier version left the
    files in it and called st.rerun(), so every rerun imported them again, in
    an endless loop, and the success message was replaced by "no new
    transactions" before anyone could read it.
    """
    parsed = []
    for f in files:
        data = f.getvalue()
        parsed.append((f.name, data, parse_statement(io.BytesIO(data))))

    target = session.upload
    # A visitor's first statement replaces the sample rather than joining it.
    if demo.is_demo(target) and any(not df.empty for _, _, df in parsed):
        demo.clear_demo(target)

    new_descs = []
    for name, data, df in parsed:
        res = target.add_statement(df, name, file_digest(data))
        if res.unreadable:
            flash("error", f"**{name}**: couldn't find transactions in this file. "
                           "It should be the Excel export from the Bank Muscat card portal.")
        elif res.already_imported:
            flash("info", f"**{name}** was already imported on "
                          f"{res.already_imported[:10]}; nothing added.")
        elif res.added == 0:
            flash("info", f"**{name}**: all {res.rows_read} transactions were already stored.")
        else:
            dup = f" ({res.duplicates} already stored)" if res.duplicates else ""
            flash("success", f"**{name}**: {res.added} new transaction"
                             f"{'s' if res.added != 1 else ''} added{dup}.")
        new_descs += res.new_descriptions

    if new_descs and session.claude is not None:      # always None in public mode
        _categorise_new(target, session.claude, new_descs)
    bump_editors()


def _categorise_new(store: Store, client, descriptions):
    with st.spinner("Asking Claude about new merchants…"):
        saved, error = llm.categorise(store, client, descriptions)
    if saved:
        unsure = sum(s.confidence != "high" for s in saved)
        flash("success", f"Claude categorised {len(saved)} new merchant description"
                         f"{'s' if len(saved) != 1 else ''}"
                         + (f"; {unsure} need{'s' if unsure == 1 else ''} a look in ⚙️ Setup."
                            if unsure else "."))
    if error:
        flash("warning", f"{error} New merchants are categorised by keyword rules "
                         "until Claude can be reached; retry from ⚙️ Setup.")
