"""scripts/check_guide_links.py의 죽은 링크 판정 (네트워크 없이)."""

from scripts.check_guide_links import is_dead

VIEW = "https://health.kdca.go.kr/healthinfo/biz/health/gnrlzHealthInfo/gnrlzHealthInfo/gnrlzHealthInfoView.do?cntnts_sn=5305"


def test_article_is_alive() -> None:
    assert not is_dead(VIEW, "<title>당뇨병 | 국가건강정보포털 | 질병관리청</title>")


def test_redirect_to_portal_home_is_dead() -> None:
    assert is_dead("https://health.kdca.go.kr/healthinfo/", "<title>당뇨병 | 국가건강정보포털</title>")


def test_empty_title_is_dead() -> None:
    assert is_dead(VIEW, "<title> | 국가건강정보포털 | 질병관리청</title>")


def test_blank_title_is_dead() -> None:
    assert is_dead(VIEW, "<title>   </title>")
    assert is_dead(VIEW, "<html>제목 없음</html>")


def test_other_site_with_title_is_alive() -> None:
    assert not is_dead("https://www.nosmokeguide.go.kr/helpness/counsel", "<title>금연길라잡이</title>")
