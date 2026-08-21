# 实验室预约管理系统

基于 Flask + PostgreSQL + Redis + JWT 的预约管理后端，前端使用 Vite + 原生 JS 构建。

## 项目结构

```
booking_system/
├── back_end/              # Flask 后端
│   ├── app.py             # 主应用入口（路由、认证）
│   ├── log_config.py      # 日志配置
│   ├── verify_code.py     # 短信/邮件验证码服务
│   └── database/          # 数据库操作模块
│       ├── pgsql_client.py   # PostgreSQL 客户端
│       ├── redis_client.py   # Redis 客户端
│       └── mirgrate.py       # 数据库迁移
├── pages/                 # 前端多页面入口
│   ├── a_instrument.html
│   ├── b_instrument.html
│   └── daily_plan.html
├── index.html             # 前端主页面
├── vite.config.mjs        # Vite 构建配置
├── docker-compose.yml     # PostgreSQL 容器
├── gunicorn.conf.py       # Gunicorn 生产配置
└── pyproject.toml         # Python 项目配置（uv 管理）
```

## 运行前提

- Python 3.12+
- Node.js 18+（前端构建）
- PostgreSQL 16+（本地或 Docker）
- Redis 6+（本地或远程实例）
- [uv](https://docs.astral.sh/uv/)（Python 包管理）
- Linux bash（示例命令使用 bash）

## 准备 PostgreSQL

项目使用 PostgreSQL 作为主数据库（用户、预约、每日计划）。推荐使用 Docker Compose 启动：

```bash
docker compose up -d
```

这会在 `localhost:5434` 启动 PostgreSQL 实例（数据库 `user_order`，用户 `user_order_user`）。

如不使用 Docker，请自行安装 PostgreSQL 并创建对应数据库，然后通过环境变量配置连接信息（见下文“环境变量”）。

## 准备 Redis

验证码服务依赖 Redis。若你本机未安装 Redis，可按需安装并启动：

```bash
# Debian/Ubuntu
sudo apt update
sudo apt install -y redis-server
sudo systemctl enable --now redis-server

# 自检
redis-cli ping  # 预期输出：PONG
```

默认连接 `redis://localhost:6379/0`。

## 获取代码与安装依赖

```bash
# 进入项目根目录
cd /path/to/booking_system

# 创建虚拟环境并安装 Python 依赖（使用 uv）
uv sync

# 安装前端依赖
npm install
```

## 创建配置文件

项目需要一个 `back_end/config.py` 文件（已加入 `.gitignore`，需手动创建）：

```python
# back_end/config.py
import os

class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "change_me")
    JWT_SECRET_KEY = os.environ.get("JWT_SECRET_KEY", "change_me_too")

# 数据库配置（PostgreSQL）
DB_CONFIG = {
    "host": os.environ.get("DB_HOST", "localhost"),
    "port": int(os.environ.get("DB_PORT", "5434")),
    "database": os.environ.get("DB_NAME", "user_order"),
    "user": os.environ.get("DB_USER", "user_order_user"),
    "password": os.environ.get("DB_PASSWORD", "user_order_pass"),
}

# Redis 配置
REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

# 验证码服务配置（腾讯云）
spug_key = os.environ.get("SPUG_KEY", "")
TENCENTCLOUD_SECRET_ID = os.environ.get("TENCENTCLOUD_SECRET_ID", "")
TENCENTCLOUD_SECRET_KEY = os.environ.get("TENCENTCLOUD_SECRET_KEY", "")

# 跳过每日计划检查的用户名列表
SKIP_NAMES = []
```

## 开发模式启动

### 后端

```bash
# 激活虚拟环境
source .venv/bin/activate

# 启动 Flask 开发服务器（默认 0.0.0.0:5000，debug 模式）
python back_end/app.py
```

启动后访问：

```
http://127.0.0.1:5000/hello_world
```

预期返回：`{"message": "Hello, World!"}`。

### 前端

```bash
# 启动 Vite 开发服务器（默认 https://localhost:5173）
npm run dev
```

Vite 已配置代理，`/api` 和 `/hello_world` 请求会自动转发到后端 `http://127.0.0.1:5000`，避免跨域问题。

CORS 白名单（`back_end/app.py`）已允许以下来源：

- `http://localhost:5173`
- `http://127.0.0.1:5173`
- `https://localhost:5173`
- `https://127.0.0.1:5173`
- `http://localhost:5501`

## 生产模式启动

### 后端（Gunicorn）

```bash
gunicorn -c gunicorn.conf.py back_end.app:app
```

如需指定绑定地址或进程数：

```bash
gunicorn -w 4 -b 0.0.0.0:5000 -c gunicorn.conf.py back_end.app:app
```

### 前端

```bash
npm run build   # 构建到 dist/
npm run serve   # 预览构建产物（https）
```

## 生产环境自动启动（systemd）

后端可用 systemd 托管，实现开机自启 + 崩溃自动重启。首次在服务器上执行：

```bash
cd /path/to/booking_system
uv sync                          # 确保依赖（含 gunicorn）
sudo ./deploy/install-systemd.sh
```

脚本会自动完成：

- 生成并安装 `booking-backend.service` 到 `/etc/systemd/system/`；
- 创建日志目录 `/var/log/order/` 并授权给运行用户；
- `systemctl daemon-reload` + `enable --now booking-backend`。

常用命令：

```bash
systemctl status booking-backend     # 查看状态
systemctl restart booking-backend    # 重启
systemctl stop booking-backend       # 停止
journalctl -u booking-backend -f     # 实时查看日志
```

如需指定运行用户或项目目录，可用环境变量覆盖：

```bash
APP_USER=www-data APP_DIR=/srv/booking_system sudo -E ./deploy/install-systemd.sh
```

日常更新代码后重启：

```bash
git pull && uv sync && sudo systemctl restart booking-backend
```

> **注意（全新环境）**：建表逻辑 `initialize_database()` 仅在 `python back_end/app.py`（开发模式）启动时执行，gunicorn 不会自动建表。全新环境（数据库为空）需先手动初始化一次：
>
> ```bash
> .venv/bin/python -c "import sys; sys.path.insert(0, 'back_end'); import database; database.initialize_database()"
> ```

## 环境变量

| 变量 | 说明 | 默认值 |
|------|------|--------|
| `SECRET_KEY` | Flask 会话密钥 | `change_me` |
| `JWT_SECRET_KEY` | JWT 签名密钥（生产务必修改） | `change_me_too` |
| `DB_HOST` | PostgreSQL 主机 | `localhost` |
| `DB_PORT` | PostgreSQL 端口 | `5434` |
| `DB_NAME` | PostgreSQL 数据库名 | `user_order` |
| `DB_USER` | PostgreSQL 用户 | `user_order_user` |
| `DB_PASSWORD` | PostgreSQL 密码 | `user_order_pass` |
| `REDIS_URL` | Redis 连接串 | `redis://localhost:6379/0` |
| `SPUG_KEY` | Spug 推送密钥（短信服务） | — |
| `TENCENTCLOUD_SECRET_ID` | 腾讯云 SecretId（邮件服务） | — |
| `TENCENTCLOUD_SECRET_KEY` | 腾讯云 SecretKey（邮件服务） | — |

示例：

```bash
export SECRET_KEY="your_secret_key"
export JWT_SECRET_KEY="your_jwt_secret"
```

## 接口快速自检

- 健康检查：

```bash
curl -s http://127.0.0.1:5000/hello_world
```

- 注册新用户：

```bash
curl -s -X POST http://127.0.0.1:5000/api/register \
  -H 'Content-Type: application/json' \
  -d '{"user_name":"demo","password":"Passw0rd!"}'
```

响应中包含 `access_token`。可选字段：`email`、`phone`。

- 登录获取 token：

```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:5000/api/login \
  -H 'Content-Type: application/json' \
  -d '{"user_name":"demo","password":"Passw0rd!"}' | \
  python -c "import sys, json; print(json.load(sys.stdin)['access_token'])")

echo $TOKEN
```

- 携带 token 访问受保护接口：

```bash
curl -s http://127.0.0.1:5000/api/check-auth \
  -H "Authorization: Bearer $TOKEN"
```

- 查询指定日期的预约：

```bash
curl -s "http://127.0.0.1:5000/api/bookings?date=2026-01-01"
```

- 查询个人某日预约（需认证）：

```bash
curl -s "http://127.0.0.1:5000/api/bookings_user?date=2026-01-01&instrument=a_instrument" \
  -H "Authorization: Bearer $TOKEN"
```

## API 概览

| 方法 | 路径 | 说明 | 认证 |
|------|------|------|------|
| GET | `/hello_world` | 健康检查 | 否 |
| POST | `/api/register` | 用户注册 | 否 |
| POST | `/api/login` | 用户登录 | 否 |
| POST | `/api/logout` | 用户登出 | 是 |
| GET | `/api/check-auth` | 检查登录状态 | 是 |
| POST | `/api/refresh` | 刷新 JWT Token | 是 |
| POST | `/api/info_save` | 保存预约信息 | 是 |
| POST | `/api/cancel_booking` | 取消预约 | 是 |
| GET | `/api/bookings` | 查询某日预约 | 否 |
| GET | `/api/bookings_user` | 查询个人预约 | 是 |
| POST | `/api/daily_plan/update` | 更新每日计划 | 否 |
| GET | `/api/daily_plan/all` | 查询所有用户每日计划 | 否 |
| POST | `/api/update_profile` | 更新个人信息 | 是 |
| POST | `/api/send_reset_code` | 发送重置验证码 | 否 |
| GET | `/api/changelog` | 获取更新日志 | 否 |

## 常见问题

- **401 / Invalid token**：确认客户端携带了 `Authorization: Bearer <token>`，并确保 `JWT_SECRET_KEY` 与签发 token 时一致。
- **连接 PostgreSQL 失败**：确认 PostgreSQL 服务已启动（`docker compose up -d`），或检查 `DB_*` 环境变量配置。
- **连接 Redis 失败**：确认 Redis 服务已启动、网络可达，或设置正确的 `REDIS_URL`。
- **跨域问题**：确保前端来源在 `app.py` 的 CORS 白名单内，开发时推荐使用 Vite 代理。
- **验证码发送失败**：确认腾讯云服务已开通，`SPUG_KEY` / `TENCENTCLOUD_SECRET_ID` / `TENCENTCLOUD_SECRET_KEY` 配置正确。
- **`ModuleNotFoundError: No module named 'config'`**：确认已创建 `back_end/config.py`，内容参考上方“创建配置文件”部分。
