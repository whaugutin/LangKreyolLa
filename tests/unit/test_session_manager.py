from app.services.session_manager import SessionManager


def test_create_get_close():
    manager = SessionManager()
    first = manager.create()
    second = manager.create(user_language="fr", form_language="en")
    assert first.session_id != second.session_id
    assert first.user_language == "ht"
    assert second.form_language == "en"
    assert manager.get(first.session_id) is first
    assert len(manager) == 2
    manager.close(first.session_id)
    assert manager.get(first.session_id) is None
    assert len(manager) == 1