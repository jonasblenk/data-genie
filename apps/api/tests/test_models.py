from app.db.models import ChatSession, ChatMessage, User, AppSetting


def test_chat_history_and_model_options_remain_persisted():
    assert "selected_model_key" in ChatSession.__table__.columns
    assert "generation_usage_json" in ChatMessage.__table__.columns
    assert "external_subject" in User.__table__.columns
    assert "value_json" in AppSetting.__table__.columns
