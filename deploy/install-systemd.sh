#!/usr/bin/env bash
#
# 安装 booking-backend 到 systemd（开机自启 + 崩溃自动重启）
#
# 用法：  sudo ./deploy/install-systemd.sh
# 覆盖：  APP_DIR=/srv/booking_system APP_USER=www-data sudo -E ./deploy/install-systemd.sh
#
# 幂等：可重复执行，仅确保服务已安装、已启用、已启动。
set -euo pipefail

SERVICE_NAME="${SERVICE_NAME:-booking-backend}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 项目根目录 = deploy/ 的上一级
APP_DIR="${APP_DIR:-$(cd "$SCRIPT_DIR/.." && pwd)}"

# 运行用户：优先环境变量，其次 sudo 场景取 SUDO_USER，最后当前用户
if [[ -n "${APP_USER:-}" ]]; then
    :
elif [[ -n "${SUDO_USER:-}" ]]; then
    APP_USER="$SUDO_USER"
else
    APP_USER="$(id -un)"
fi
APP_GROUP="$(id -gn "$APP_USER" 2>/dev/null || echo "$APP_USER")"

# 定位 gunicorn：优先 .venv，其次 venv
GUNICORN_BIN="${GUNICORN_BIN:-}"
if [[ -z "$GUNICORN_BIN" ]]; then
    if [[ -x "$APP_DIR/.venv/bin/gunicorn" ]]; then
        GUNICORN_BIN="$APP_DIR/.venv/bin/gunicorn"
    elif [[ -x "$APP_DIR/venv/bin/gunicorn" ]]; then
        GUNICORN_BIN="$APP_DIR/venv/bin/gunicorn"
    else
        echo "错误：在 .venv 或 venv 下都找不到 gunicorn，请先在项目目录运行 uv sync" >&2
        exit 1
    fi
fi

# 日志目录：gunicorn.conf.py 与 back_end/log_config.py 都写入这里
LOG_DIR="/var/log/order"

TEMPLATE="$SCRIPT_DIR/booking-backend.service"
UNIT_FILE="/etc/systemd/system/${SERVICE_NAME}.service"

if [[ "$EUID" -ne 0 ]]; then
    echo "错误：请用 sudo 运行本脚本（sudo ./deploy/install-systemd.sh）" >&2
    exit 1
fi
if [[ ! -f "$TEMPLATE" ]]; then
    echo "错误：找不到模板 $TEMPLATE" >&2
    exit 1
fi

echo "==> 安装 systemd 服务 ${SERVICE_NAME}"
echo "    APP_DIR  = $APP_DIR"
echo "    APP_USER = $APP_USER ($APP_GROUP)"
echo "    GUNICORN = $GUNICORN_BIN"

# 替换占位符生成真正的 unit
sed -e "s|@APP_DIR@|$APP_DIR|g" \
    -e "s|@APP_USER@|$APP_USER|g" \
    -e "s|@APP_GROUP@|$APP_GROUP|g" \
    -e "s|@GUNICORN_BIN@|$GUNICORN_BIN|g" \
    "$TEMPLATE" > "$UNIT_FILE"

# 确保日志目录存在且归运行用户所有（否则 gunicorn / loguru 写不进去）
mkdir -p "$LOG_DIR"
chown "$APP_USER:$APP_GROUP" "$LOG_DIR"

systemctl daemon-reload
systemctl enable --now "$SERVICE_NAME"

echo "==> 完成"
echo "    查看状态：systemctl status $SERVICE_NAME"
echo "    查看日志：journalctl -u $SERVICE_NAME -f"
