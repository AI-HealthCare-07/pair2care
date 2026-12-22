"""계정 삭제 완료 메일 본문을 구성함."""

from html import escape

from app.services.mail_layout import mail_html


def deletion_html(erased_on: str) -> str:
    """처리 서비스에서 한국 시간 기준으로 만든 날짜를 표시함."""
    content = f"""<p style="margin:30px 0 6px;font-size:15px;line-height:24px;color:#45526c">안녕하세요, Pair n Care예요.</p>
<h1 class="title" style="margin:0 0 12px;font-size:28px;line-height:39px;letter-spacing:-0.5px">요청하신 계정 삭제를<br>마쳤어요</h1>
<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0"><tr>
<td bgcolor="#f3f6ff" style="padding:16px;border-radius:14px;font-size:14px;line-height:24px;color:#405074">
지운 날짜　<strong style="color:#1e3bd6;white-space:nowrap">{escape(erased_on)}</strong><br>지운 기록은 되돌릴 수 없어요.</td></tr></table>
<h2 style="margin:24px 0 8px;font-size:18px;line-height:27px;color:#1e3bd6">지운 것</h2>
<ul style="margin:0;padding-left:19px;color:#405074;font-size:15px;line-height:24px">
<li style="margin-bottom:8px">이메일, 닉네임, 비밀번호, 생년월일, 지역, 방해 금지 시간<br><span style="font-size:13px;color:#53607b">(알아볼 수 없는 값으로 바꾼 것 포함)</span></li>
<li style="margin-bottom:8px">설문, 검진 수치, 관리 지수, 건강 기록, 식단 기록과 사진, 추천, 챗봇 대화</li>
<li>동의 기록, 알림 설정, 알림을 받을 브라우저 정보</li></ul>
<h2 style="margin:22px 0 8px;padding-top:20px;border-top:1px solid #e6eaf3;font-size:18px;line-height:27px">남는 것</h2>
<ul style="margin:0;padding-left:19px;color:#405074;font-size:15px;line-height:24px">
<li style="margin-bottom:8px">성별<br>이것만으로는 누구인지 알 수 없어요.</li>
<li style="margin-bottom:8px">챌린지 제목과 체크 기록<br>이름은 “탈퇴한 사용자”로 보여요.</li>
<li>AI 사용량 기록<br>질문 내용 없이 사용량과 비용만 남아요.</li></ul>
<p style="margin:24px 0 0;padding-top:18px;border-top:1px solid #e6eaf3;font-size:14px;line-height:24px;color:#45526c">같은 이메일로 언제든 다시 가입할 수 있어요.<br>그동안 함께해 주셔서 고마워요.</p>"""
    return mail_html(
        label="계정 삭제", preheader="계정 삭제를 마쳤어요. 지운 기록은 되돌릴 수 없어요.", content=content
    )
