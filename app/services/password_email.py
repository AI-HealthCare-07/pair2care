"""비밀번호 재설정 인증 메일 본문을 구성함."""

from html import escape

from app.services.mail_layout import mail_html


def password_html(code: str) -> str:
    """앞자리 0을 포함해 받은 번호를 그대로 표시함."""
    content = f"""<h1 class="title" style="margin:32px 0 12px;font-size:28px;line-height:39px;letter-spacing:-0.5px">비밀번호 재설정<br>인증번호예요</h1>
<p style="margin:0 0 24px;font-size:16px;line-height:26px;color:#45526c">비밀번호를 다시 정하려면<br>아래 인증번호를 앱에 입력해 주세요.</p>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"><tr>
<td align="center" bgcolor="#f3f6ff" style="padding:20px 0;border-radius:14px">
<strong style="display:block;font-size:36px;line-height:48px;letter-spacing:6px;padding-left:6px;color:#1e3bd6;white-space:nowrap">{escape(code)}</strong>
<p style="margin:6px 0 0;font-size:14px;line-height:23px;color:#405074">번호는 <strong>10분 동안</strong> 쓸 수 있어요.</p>
</td></tr></table>
<p style="margin:24px 0 0;padding-top:18px;border-top:1px solid #e6eaf3;font-size:14px;line-height:23px;color:#53607b">요청한 적이 없다면 이 메일은 무시해 주세요.<br>비밀번호는 바뀌지 않아요.</p>"""
    return mail_html(label="인증번호", preheader="비밀번호 재설정 인증번호는 10분 동안 쓸 수 있어요.", content=content)
