#!/usr/bin/env bash
#
# user_order 库（booking_system）instrument_id 迁移
#
#   a_instrument -> CellRoom
#   b_instrument -> Agilent
#   c_instrument -> Shimadzu
#
# time_slot_id 不需要改动：booking_system 一直使用「00:00 起算」的绝对槽位编号，
# 与 cpulab-vue 改造后的 48 槽轴（CellRoom: totalSlots=48, step=30min）一致。
#
# 流程：
#   1. pg_dump 导出全库为纯 SQL
#   2. 原始导出留存为备份，之后只读不改
#   3. 在副本上改写 instrument_id，并断言「被改的行数 == 库里待迁移的行数」
#      且「旧 id 只出现在 COPY 数据行」，任一不满足即中止
#   4. --apply 时：断开连接 -> DROP/CREATE DATABASE -> 回写 -> 逐项核对
#
# 用法：
#   ./migrate_instrument_ids.sh            # dry-run：导出/改写/校验，不动数据库
#   ./migrate_instrument_ids.sh --apply    # 实际执行（会 DROP DATABASE user_order）
#
# 依赖：docker（宿主无 pg_dump/psql，全部经 docker exec 调用容器内客户端）

set -euo pipefail

CONTAINER="user_order-db"
DB_NAME="user_order"
DB_USER="user_order_user"
SERVICE="booking-backend"
BACKUP_ROOT="${HOME}/db_backups"

OLD_IDS_RE='a_instrument|b_instrument|c_instrument'

TS="$(date +%Y%m%d_%H%M%S)"
WORK_DIR="${BACKUP_ROOT}/${DB_NAME}_${TS}"
PRISTINE="${WORK_DIR}/01_pristine.sql"   # 备份：原始导出，只读
MIGRATED="${WORK_DIR}/02_migrated.sql"   # 改写后，用于回写

APPLY=0
case "${1:-}" in
  --apply) APPLY=1 ;;
  "") ;;
  *) echo "未知参数: $1（只接受 --apply）" >&2; exit 2 ;;
esac

log() { printf '%s\n' "$*"; }
run_psql() { docker exec "$CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -tAc "$1"; }

on_error() {
  local line=$1
  cat >&2 <<EOF

✗ 迁移在第 ${line} 行失败。

原始备份完整保留在：
  ${PRISTINE}

如需从备份恢复（会再次 DROP DATABASE）：
  docker exec -i ${CONTAINER} psql -U ${DB_USER} -d postgres \\
    -c "DROP DATABASE IF EXISTS ${DB_NAME}"
  docker exec -i ${CONTAINER} psql -U ${DB_USER} -d postgres \\
    -c "CREATE DATABASE ${DB_NAME} OWNER ${DB_USER}"
  docker exec -i ${CONTAINER} psql -U ${DB_USER} -d ${DB_NAME} -v ON_ERROR_STOP=1 \\
    < ${PRISTINE}
EOF
}
trap 'on_error $LINENO' ERR

# ---------------------------------------------------------------- 前置检查

log "== 前置检查 =="

docker inspect -f '{{.State.Running}}' "$CONTAINER" 2>/dev/null | grep -q true \
  || { echo "✗ 容器 ${CONTAINER} 未在运行" >&2; exit 1; }
log "  容器 ${CONTAINER} 运行中"

docker exec "$CONTAINER" pg_dump --version >/dev/null
log "  $(docker exec "$CONTAINER" pg_dump --version)"

if systemctl is-active "$SERVICE" >/dev/null 2>&1; then
  echo "✗ 服务 ${SERVICE} 正在运行，回写会 DROP DATABASE。请先：" >&2
  echo "    sudo systemctl stop ${SERVICE}" >&2
  exit 1
fi
log "  服务 ${SERVICE} 未运行"

conns="$(docker exec "$CONTAINER" psql -U "$DB_USER" -d postgres -tAc \
  "SELECT count(*) FROM pg_stat_activity WHERE datname='${DB_NAME}' AND pid <> pg_backend_pid()")"
log "  活动连接数: ${conns}"

expected="$(run_psql "SELECT count(*) FROM bookings WHERE instrument_id ~ '${OLD_IDS_RE}'")"
if [ "$expected" -eq 0 ]; then
  log "  库里没有 a/b/c_instrument 记录，无需迁移。"
  exit 0
fi
log "  待迁移 bookings 行数: ${expected}"

mkdir -p "$WORK_DIR"
chmod 700 "$WORK_DIR"
log "  工作目录: ${WORK_DIR}"

# ---------------------------------------------------------------- 1. 导出

log ""
log "== 1. 导出全库 =="
docker exec "$CONTAINER" pg_dump -U "$DB_USER" --dbname="$DB_NAME" --format=p > "$PRISTINE"
chmod 444 "$PRISTINE"
log "  ${PRISTINE} ($(wc -l < "$PRISTINE") 行, $(du -h "$PRISTINE" | cut -f1))"

# ---------------------------------------------------------------- 2. 备份

log ""
log "== 2. 备份 =="
log "  原始导出已置为只读（chmod 444），后续步骤只读它、不改它。"
log "  这是本次操作唯一的回滚点。"

# ---------------------------------------------------------------- 3. 改写 + 校验

log ""
log "== 3. 改写 instrument_id =="

# 结构断言：旧 id 只允许出现在 COPY 数据行（形如 "1\t3\ta_instrument\t..."）
unexpected="$(grep -E "$OLD_IDS_RE" "$PRISTINE" | grep -vcE $'^[0-9]+\t' || true)"
if [ "$unexpected" -ne 0 ]; then
  echo "✗ 有 ${unexpected} 处旧 id 不在 bookings 的 COPY 数据行中，拒绝自动改写。" >&2
  echo "  请人工检查 ${PRISTINE}：" >&2
  grep -nE "$OLD_IDS_RE" "$PRISTINE" | grep -vE $'^[0-9]+:[0-9]+\t' >&2 || true
  exit 1
fi
log "  结构断言通过：旧 id 仅出现在 COPY 数据行"

sed -E \
  -e 's/\ba_instrument\b/CellRoom/g' \
  -e 's/\bb_instrument\b/Agilent/g' \
  -e 's/\bc_instrument\b/Shimadzu/g' \
  "$PRISTINE" > "$MIGRATED"

changed="$(diff "$PRISTINE" "$MIGRATED" | grep -c '^<' || true)"
log "  改写行数: ${changed}（预期 ${expected}）"
if [ "$changed" -ne "$expected" ]; then
  echo "✗ 改写行数与预期不符，中止。差异见下：" >&2
  diff -u "$PRISTINE" "$MIGRATED" >&2 || true
  exit 1
fi

log "  改动内容："
diff "$PRISTINE" "$MIGRATED" | sed 's/^/    /' || true

leftover="$(grep -cE "$OLD_IDS_RE" "$MIGRATED" || true)"
if [ "$leftover" -ne 0 ]; then
  echo "✗ 改写后仍残留 ${leftover} 处旧 id，中止。" >&2
  exit 1
fi
log "  改写后无旧 id 残留"

# 逐 id 核对出现次数：上面的行数断言只看「改了几行」，看不出替换值是否畸形
for pair in "a_instrument:CellRoom" "b_instrument:Agilent" "c_instrument:Shimadzu"; do
  old="${pair%%:*}"; new="${pair#*:}"
  n_old="$(grep -o -- "$old" "$PRISTINE" | wc -l || true)"
  n_new="$(grep -o -- "$new" "$MIGRATED" | wc -l || true)"
  if [ "$n_old" != "$n_new" ]; then
    echo "✗ ${old} -> ${new} 次数不符: 原 ${n_old} 处, 新 ${n_new} 处" >&2
    exit 1
  fi
  log "  ✓ ${old} -> ${new}: ${n_new} 处"
done

# ---------------------------------------------------------------- dry-run 出口

if [ "$APPLY" -ne 1 ]; then
  cat <<EOF

== dry-run 完成，数据库未改动 ==

  备份:   ${PRISTINE}
  改写后: ${MIGRATED}

确认无误后执行：
  $0 --apply
EOF
  exit 0
fi

# ---------------------------------------------------------------- 4. 回写

log ""
log "== 4. 回写 =="

pre_users="$(run_psql 'SELECT count(*) FROM users')"
pre_bookings="$(run_psql 'SELECT count(*) FROM bookings')"
pre_plans="$(run_psql 'SELECT count(*) FROM date_plans')"
log "  迁移前: users=${pre_users} bookings=${pre_bookings} date_plans=${pre_plans}"

log "  断开活动连接..."
docker exec "$CONTAINER" psql -U "$DB_USER" -d postgres -tAc \
  "SELECT pg_terminate_backend(pid) FROM pg_stat_activity
    WHERE datname='${DB_NAME}' AND pid <> pg_backend_pid()" >/dev/null

log "  DROP DATABASE ${DB_NAME}..."
docker exec "$CONTAINER" psql -U "$DB_USER" -d postgres -c \
  "DROP DATABASE IF EXISTS ${DB_NAME}"

log "  CREATE DATABASE ${DB_NAME}..."
docker exec "$CONTAINER" psql -U "$DB_USER" -d postgres -c \
  "CREATE DATABASE ${DB_NAME} OWNER ${DB_USER}"

log "  回写 ${MIGRATED} ..."
docker exec -i "$CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -v ON_ERROR_STOP=1 \
  < "$MIGRATED" > "${WORK_DIR}/restore.log" 2>&1
log "  回写完成（日志: ${WORK_DIR}/restore.log）"

# ---------------------------------------------------------------- 5. 核对

log ""
log "== 5. 核对 =="

post_users="$(run_psql 'SELECT count(*) FROM users')"
post_bookings="$(run_psql 'SELECT count(*) FROM bookings')"
post_plans="$(run_psql 'SELECT count(*) FROM date_plans')"
log "  迁移后: users=${post_users} bookings=${post_bookings} date_plans=${post_plans}"

fail=0
for pair in "users:${pre_users}:${post_users}" \
            "bookings:${pre_bookings}:${post_bookings}" \
            "date_plans:${pre_plans}:${post_plans}"; do
  name="${pair%%:*}"; rest="${pair#*:}"; a="${rest%%:*}"; b="${rest#*:}"
  if [ "$a" != "$b" ]; then
    echo "  ✗ ${name} 行数不一致: ${a} -> ${b}" >&2
    fail=1
  else
    log "  ✓ ${name} 行数一致 (${a})"
  fi
done

residual="$(run_psql "SELECT count(*) FROM bookings WHERE instrument_id ~ '${OLD_IDS_RE}'")"
if [ "$residual" -ne 0 ]; then
  echo "  ✗ 库中仍残留 ${residual} 行旧 instrument_id" >&2
  fail=1
else
  log "  ✓ 库中无旧 instrument_id 残留"
fi

# 序列必须跟上，否则新注册/新预约会撞主键
for seq in users_id_seq bookings_id_seq date_plans_id_seq; do
  seqinfo="$(run_psql "SELECT last_value || ' (is_called=' || is_called || ')' FROM ${seq}" 2>/dev/null || echo '不存在')"
  log "  序列 ${seq}: ${seqinfo}"
done

log ""
log "  instrument_id 分布："
docker exec "$CONTAINER" psql -U "$DB_USER" -d "$DB_NAME" -c \
  "SELECT instrument_id, count(*) AS rows,
          min(time_slot_id) AS min_slot, max(time_slot_id) AS max_slot,
          min(booking_date) AS first_day, max(booking_date) AS last_day
   FROM bookings GROUP BY instrument_id ORDER BY instrument_id" | sed 's/^/    /'

if [ "$fail" -ne 0 ]; then
  echo "" >&2
  echo "✗ 核对未全部通过。备份在 ${PRISTINE}" >&2
  exit 1
fi

cat <<EOF

== 迁移完成 ==

  备份保留在: ${WORK_DIR}
  确认新系统读写正常后可自行删除。

后续：
  1. 启动老系统后端:  sudo systemctl start ${SERVICE}
  2. 老系统前端需重新构建（dist/ 已 gitignore，部署的是构建产物）:
       cd ~/booking_system && npm run build
EOF
