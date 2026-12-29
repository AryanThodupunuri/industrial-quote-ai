"""End-to-end UI test driving the real app in offline mode."""
import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest


def button(app, label):
    return next(b for b in app.button if b.label == label)


def script():
    import runpy
    import streamlit
    from types import SimpleNamespace
    # AppTest cannot switch function-based pages, so call the chosen page's function.
    real = streamlit.navigation

    def navigation(pages):
        real(pages)  # register the pages so page links resolve
        chosen = pages[streamlit.session_state.get("test_page", 0)]
        return SimpleNamespace(run=chosen._page)

    streamlit.navigation = navigation
    try:
        runpy.run_path("app.py", run_name="__main__")
    finally:
        streamlit.navigation = real


def test_ui_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path}/ui.db")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    st.cache_resource.clear()
    app = AppTest.from_function(script, default_timeout=30).run()
    assert not app.exception

    app.session_state["test_page"] = 1
    app.run()
    app.selectbox(key="sample").select_index(1).run()
    app.text_input[0].input("Acme").run()
    button(app, "Process RFQ").click().run()
    assert not app.exception and any("Matched" in s.value for s in app.subheader)

    app.session_state["test_page"] = 2
    app.run()
    app.text_input(key="reviewer_name").input("Pat").run()
    button(app, "Select top verified, in-stock candidate for each line").click().run()
    assert not app.exception

    app.session_state["test_page"] = 3
    app.run()
    app.slider[0].set_value(35).run()
    app.text_input(key="approver_name").input("Pat").run()
    button(app, "Approve quote").click().run()
    assert not app.exception and any("Approved by Pat" in s.value for s in app.success)

    app.session_state["test_page"] = 0
    app.run()
    assert [m.value for m in app.metric][:3] == ["1", "0", "1"]
    st.cache_resource.clear()
