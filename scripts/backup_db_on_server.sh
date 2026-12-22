#!/bin/bash
# 운영 DB를 백업하고 25일 지난 백업을 지움 (EC2에서 cron으로 하루 한 번). 켜는 법과 되돌리는 법은 docs/infra-architecture.md "DB 백업"
#  - 약관 v1.2 : 백업은 최대 30일 보관. 실패한 날은 옛 백업도 안 지우니, 며칠 이어서 실패해도 안 넘기게 25일부터 지움 (#584 성은)
#  - 배포 전에 손으로 받은 백업(pre-*.sql.gz)도 같은 폴더라 같이 지워짐
#  - 백업이 실패하거나 끝까지 안 받아졌으면 옛 백업을 지우지 않고 멈춤
# shortcut: 백업이 같은 서버에 있어 EC2가 고장 나면 같이 사라짐, 데모 뒤에도 운영하면 EBS 스냅샷이나 다른 저장소로
set -euo pipefail
umask 077 # 개인정보가 들어 있어 서버 계정만 읽게

BACKUP_DIR=${BACKUP_DIR:-$HOME/backups}
MYSQL_CONTAINER=${MYSQL_CONTAINER:-mysql} # docker-compose.prod.yml container_name
DELETE_FROM_DAY=25

log() { echo "$(TZ=Asia/Seoul date '+%F %T') $*"; }

mkdir -p "$BACKUP_DIR"
file="$BACKUP_DIR/daily-$(TZ=Asia/Seoul date +%Y%m%d-%H%M).sql.gz"
part="$file.part"
trap 'rm -f "$part"' EXIT
trap 'log "실패 : 백업을 못 받음, 옛 백업은 그대로 둠"' ERR

# 비밀번호는 컨테이너 안에서만 읽음 (서버 명령줄과 로그에 안 남음)
docker exec "$MYSQL_CONTAINER" sh -c \
  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -uroot --single-transaction --routines --triggers "$MYSQL_DATABASE"' |
  gzip >"$part"
gzip -dc "$part" | tail -n 1 | grep -q 'Dump completed'
mv "$part" "$file"

deleted=$(find "$BACKUP_DIR" -maxdepth 1 -type f -name '*.sql.gz' -mtime "+$((DELETE_FROM_DAY - 1))" -print -delete | wc -l | tr -d ' ')
log "완료 : $(basename "$file") ($(du -h "$file" | cut -f1)), 지운 옛 백업 ${deleted}개"
