import pytest

from adaptive_questioning.evidence.answer_scope import (
    asks_for_answer, narrowing_reason, reveals_index, validate_sql_feedback,
)


def test_question_preserves_alternative_artifact():
    criterion = {"at_target": "Nêu đúng khái niệm và đưa ra ví dụ mã hoặc tình huống thực tế."}
    assert narrowing_reason(criterion, "Hãy giải thích đóng gói, kèm một đoạn mã ngắn minh họa.")
    assert not narrowing_reason(criterion, "Hãy giải thích đóng gói bằng ví dụ mã hoặc tình huống thực tế.")


def test_quoting_jd_does_not_excuse_requiring_both_paths():
    source = "Có kiến thức cơ bản về Quarkus hoặc đã tìm hiểu cách xây dựng RESTful API trên Quarkus."
    assert narrowing_reason({"at_target": source}, source + " Bạn giải thích Quarkus là gì và cách xây dựng API?")
    assert not narrowing_reason({"at_target": source}, "Bạn muốn giải thích Quarkus hoặc minh họa cách xây API?")


def test_sql_feedback_and_clarification():
    assert asks_for_answer("giúp mình trả lời câu này được không")
    assert reveals_index("Bạn đề xuất cải tiến nào?", "Ví dụ liên quan đến chỉ mục.")
    assert not reveals_index("Hãy chọn một chỉ mục", "Mô tả chỉ mục bạn chọn.")
    with pytest.raises(ValueError):
        validate_sql_feedback("Nhận diện được vấn đề SELECT * gây quét toàn bảng.")
    validate_sql_feedback("SELECT * không buộc PostgreSQL phải quét toàn bảng.")
