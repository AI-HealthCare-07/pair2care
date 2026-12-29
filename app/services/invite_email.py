"""짝꿍 초대 메일의 HTML 본문 (api.md 8-2). 기존 회원과 가입 전인 사람에게 같은 내용을 보냄 (가입 여부 비노출)."""

from html import escape

from app.services.mail_layout import mail_button, mail_html


def invite_html(nickname: str, url: str) -> str:
    """버튼과 복사용 주소는 글자 본문의 링크와 같음."""
    name, link = escape(nickname), escape(url)
    content = f"""<h1 class="title" style="margin:32px 0 12px;font-size:28px;font-weight:bold;line-height:39px;letter-spacing:-0.5px"><span style="color:#1e3bd6;word-break:break-all;overflow-wrap:anywhere">{name}</span>님이<br>짝꿍 초대를 보냈어요</h1>
<p style="margin:0 0 24px;font-size:16px;line-height:26px;color:#45526c">함께할 습관을 정하고 서로 응원해 보세요.<br>건강 수치와 검진 결과는 나만 볼 수 있어요.</p>
{mail_button("짝꿍 초대 확인하기", url)}
<p style="margin:10px 0 26px;text-align:center;font-size:13px;line-height:20px;color:#55617a">초대 링크는 보낸 날부터 <strong>7일 동안</strong> 쓸 수 있어요.</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"><tr>
<td bgcolor="#f3f6ff" style="padding:18px 20px;border-radius:14px;font-size:14px;line-height:23px;color:#405074">
<strong style="color:#1a315f">이미 쓰고 있다면</strong><br>이 메일을 받은 주소로 로그인하면 초대가 보여요.<br><br>
<strong style="color:#1a315f">처음이라면</strong><br>위 버튼으로 회원가입해 주세요.<br>건강 설문을 마치면 초대가 보여요.
</td></tr></table>
<p style="margin:24px 0 6px;font-size:13px;line-height:21px;color:#53607b">버튼이 열리지 않나요?<br>아래 주소를 복사해 브라우저에 붙여 넣어 주세요.</p>
<p style="margin:0;font-size:13px;line-height:20px;word-break:break-all;overflow-wrap:anywhere"><a href="{link}" target="_blank" rel="noopener noreferrer" style="color:#2646bc;word-break:break-all">{link}</a></p>
<p style="margin:24px 0 0;padding-top:18px;border-top:1px solid #e6eaf3;font-size:13px;line-height:21px;color:#606d83">초대 링크는 다른 사람에게 보내지 마세요.<br>모르는 사람이 보낸 초대라면 이 메일은 무시해 주세요.</p>"""
    return mail_html(
        label="짝꿍 초대", preheader="7일 안에 초대를 확인하고 함께할 습관을 정해 보세요.", content=content
    )
