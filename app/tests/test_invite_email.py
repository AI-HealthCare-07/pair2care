"""짝꿍 초대 메일 HTML 본문."""

from app.services.invite_email import invite_html

URL = "https://example.com/invite#t=abc-_123"


def test_escapes_nickname_and_uses_same_link_twice() -> None:
    html = invite_html('<img src=x onerror="a">&', URL)
    assert "<img src=x" not in html
    assert "&lt;img src=x onerror=&quot;a&quot;&gt;&amp;" in html
    assert html.count(f'href="{URL}"') == 2
    assert "7일 동안" in html and "·" not in html
