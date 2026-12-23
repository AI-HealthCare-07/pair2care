from enum import StrEnum

from tortoise import fields, models


class Gender(StrEnum):
    MALE = "MALE"
    FEMALE = "FEMALE"


class Region(StrEnum):
    # 날씨·미세먼지용 시·도 (api.md 11-7). 에어코리아 sidoName과 같은 이름
    SEOUL = "서울"
    BUSAN = "부산"
    DAEGU = "대구"
    INCHEON = "인천"
    GWANGJU = "광주"
    DAEJEON = "대전"
    ULSAN = "울산"
    SEJONG = "세종"
    GYEONGGI = "경기"
    GANGWON = "강원"
    CHUNGBUK = "충북"
    CHUNGNAM = "충남"
    JEONBUK = "전북"
    JEONNAM = "전남"
    GYEONGBUK = "경북"
    GYEONGNAM = "경남"
    JEJU = "제주"


class AdminRole(StrEnum):
    """백오피스 역할 (api.md 14장, 12/17 권한 개편안). 일반 회원은 null. 총괄이 14-11로 지정하고, 총괄은 운영 DB에서만 바꿈 (operations.md)."""

    SUPER_ADMIN = "SUPER_ADMIN"  # 총괄 1명: 운영 전반, 역할 지정과 회수
    ADMIN = "ADMIN"  # 운영 관리자: 운영에 필요한 정보 조회와 허용된 수정 (사진 라벨링 포함)
    VIEWER = "VIEWER"  # 조회 관리자: 개인을 알 수 없는 집계만 (사진, 회원 상세 X)


class User(models.Model):
    id = fields.BigIntField(primary_key=True)
    email = fields.CharField(max_length=255, unique=True)
    hashed_password = fields.CharField(max_length=128)
    nickname = fields.CharField(max_length=50)
    gender = fields.CharEnumField(enum_type=Gender, null=True)  # 가입 때 필수, 계정 삭제 때만 비움 (api.md 2-8)
    birthday = fields.DateField()
    quiet_start = fields.TimeField(null=True)  # 방해 금지 시작, 안 쓰면 비어 있음
    quiet_end = fields.TimeField(null=True)  # 방해 금지 끝
    region = fields.CharEnumField(enum_type=Region, max_length=10, null=True)  # 날씨용 시·도, 안 고르면 비어 있음
    is_active = fields.BooleanField(default=True)
    admin_role = fields.CharEnumField(enum_type=AdminRole, max_length=20, null=True)  # 일반 회원은 null
    role_version = fields.IntField(default=0)  # admin_role이 바뀔 때마다 1씩 오름 (api.md 14-11 동시 변경 확인)
    # 안 씀. 배포 중 옛 서버와 되돌리기를 위해 남겨 두고 다음 배포에서 지움 (16번은 값만 admin_role로 옮김, #484 현지 리뷰)
    is_admin = fields.BooleanField(default=False)
    last_login = fields.DatetimeField(null=True)
    created_at = fields.DatetimeField(auto_now_add=True)
    updated_at = fields.DatetimeField(auto_now=True)

    class Meta:
        table = "users"
