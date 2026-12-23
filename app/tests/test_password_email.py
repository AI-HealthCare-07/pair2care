"""비밀번호 인증번호 메일의 글자 본문과 HTML 본문."""

from app.services.mail import build_message
from app.services.password import MAIL_BODY, MAIL_SUBJECT
from app.services.password_email import password_html


def test_code_with_leading_zero_is_same_everywhere_without_links() -> None:
    code = "012345"
    message = build_message(
        "a@example.com", MAIL_SUBJECT.format(code=code), MAIL_BODY.format(code=code), password_html(code)
    )
    plain = message.get_body(("plain",)).get_content()  # type: ignore[union-attr]
    html = message.get_body(("html",)).get_content()  # type: ignore[union-attr]
    assert code in str(message["Subject"]) and code in plain and code in html
    assert "10분 동안" in html and "무시해 주세요" in html and "비밀번호는 바뀌지 않아요" in html
    assert "<a " not in html
    assert "<b>" not in password_html("<b>")
