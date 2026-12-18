"""테스트용 가짜 시계 (서비스의 datetime.now(KST)를 바꿔 끼움). 여러 테스트 파일이 같이 씀."""

from datetime import datetime
from typing import Any


class FakeClock:
    """서비스의 datetime.now(KST)를 바꿔 끼움. 잠금을 얻는 동안 시계를 넘겨 '잠금 대기 중 시간이 흐름'을 만듦."""

    def __init__(self, start: datetime) -> None:
        self.current = start

    def datetime_class(self) -> type[datetime]:
        clock = self

        class FakeDatetime(datetime):
            @classmethod
            def now(cls, tz: Any = None) -> datetime:  # type: ignore[override]
                # 진짜 datetime으로 돌려줌 : DB 드라이버(asyncmy)는 정확히 datetime 타입만 시간대를 떼고 보내고,
                # 하위 클래스는 str()로 '+09:00'을 붙여 보내서 MySQL이 서버 시간대(CI는 UTC)로 바꿔 9시간 어긋남
                return datetime.fromtimestamp(clock.current.timestamp(), tz)

        return FakeDatetime
