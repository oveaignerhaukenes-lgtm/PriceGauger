from streamlit.testing.v1 import AppTest

import database
import paper_stream_control_v1 as control


def test_page_uses_operator_authenticated_form(monkeypatch):
    from pathlib import Path

    token = "a-valid-long-test-operator-token-1234"
    monkeypatch.setattr(database, "using_postgres", lambda: True)
    monkeypatch.setattr("instrument_registry_v2.list_subscribed_sources_v2", lambda **_: ())
    monkeypatch.setattr(control, "load_paper_stream_overrides", lambda: {})
    seen = []
    def fake_save(key, enabled, *, token):
        if not control.authorized_operator(token):
            raise PermissionError
        seen.append((key, enabled))
    monkeypatch.setattr(control, "save_paper_stream_override", fake_save)
    monkeypatch.delenv("PRICEGAUGER_STREAM_CONTROL_TOKEN", raising=False)
    path = Path(__file__).resolve().parents[1] / "pages" / "1_Datastrommer.py"
    view = AppTest.from_file(path).run()
    assert not view.exception
    assert view.title[0].value == "Datastrømmer"
    assert not view.button
    monkeypatch.setenv("PRICEGAUGER_STREAM_CONTROL_TOKEN", token)
    view = AppTest.from_file(path).run()
    view.selectbox[0].set_value("hyper")
    view.text_input[0].set_value("wrong")
    view.button[0].click().run()
    assert not view.exception and view.error and seen == []
    view.selectbox[0].set_value("hyper")
    view.text_input[0].set_value(token)
    view.button[0].click().run()
    assert not view.exception
    assert view.success
    assert seen == [("hyper", False)]
    assert not view.text_input[0].value
