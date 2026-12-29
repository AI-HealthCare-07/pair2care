"""서비스 메일의 공통 HTML 틀 (로고, 흰 카드, 버튼). 메일마다 다른 내용은 각 기능 파일이 만들어서 넘김 (짝꿍 초대는 invite_email.py).

메일 앱마다 지원하는 CSS가 달라서 표와 인라인 스타일로만 짬. <style>은 지워져도 읽는 데 문제없는 폰 여백, 글자 크기만.
"""

from html import escape
from typing import Final

from app.services.pair_invite_url import frontend_base

FONT: Final = "Pretendard,'Apple SD Gothic Neo','Noto Sans KR','Malgun Gothic',sans-serif"


def mail_html(*, label: str, preheader: str, content: str) -> str:
    """label은 오른쪽 위 메일 종류, preheader는 받은 편지함 목록의 미리보기 글. content는 이스케이프를 마친 HTML."""
    # 그림을 막아 둔 메일 앱에서도 옆의 글자 로고가 보여서 alt는 비움
    logo = escape(f"{frontend_base()}/icon-192.png")
    return f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light only"><meta name="supported-color-schemes" content="light only">
<title>Pair n Care {escape(label)}</title>
<style>
@media only screen and (max-width:480px) {{
  .inner {{padding:24px 20px!important}}
  .title {{font-size:23px!important;line-height:33px!important}}
}}
</style></head>
<body style="margin:0;padding:0;background:#ffffff;color:#182447;font-family:{FONT};word-break:keep-all">
<div style="display:none;max-height:0;overflow:hidden;mso-hide:all">{escape(preheader)}</div>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" bgcolor="#ffffff"><tr>
<td align="center" style="padding:20px 10px">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" bgcolor="#ffffff" style="max-width:552px;border:1px solid #e1e6f1;border-radius:22px;border-collapse:separate">
<tr><td class="inner" align="left" style="padding:32px 36px;font-family:{FONT};color:#182447;word-break:keep-all">
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"><tr>
<td width="44" valign="middle"><img src="{logo}" width="36" height="36" alt="" style="display:block;border:0"></td>
<td valign="middle" style="font-family:{FONT};font-size:22px;font-weight:bold;letter-spacing:-0.5px;color:#1e3bd6;white-space:nowrap">Pair <span style="color:#6265ec">n</span> Care</td>
<td align="right" valign="middle" style="font-family:{FONT};font-size:13px;color:#52607b;white-space:nowrap">{escape(label)}</td>
</tr></table>
{content}
</td></tr></table>
</td></tr></table>
</body></html>"""


def mail_button(text: str, url: str) -> str:
    """꽉 찬 파란 버튼. 칸(td)에도 배경색을 줘서 a의 여백을 무시하는 메일 앱에서도 버튼으로 보임."""
    return f"""<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"><tr>
<td align="center" bgcolor="#1e3bd6" style="border-radius:12px;mso-padding-alt:16px 0">
<a href="{escape(url)}" target="_blank" rel="noopener noreferrer" style="display:block;padding:16px 0;font-family:{FONT};font-size:17px;font-weight:bold;line-height:22px;color:#ffffff;text-decoration:none">{escape(text)}</a>
</td></tr></table>"""
