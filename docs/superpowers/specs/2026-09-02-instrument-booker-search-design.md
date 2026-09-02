# Spec: 仪器预约人检索（按日期范围）

## 背景

仪器预约页（`a_instrument.html` 细胞房，及共享 `instrument.js` 的 `b/c` 液相页）目前只能看到「某一天」的预约情况：周视图里每个已预约时间格上直接显示预约人姓名，但没有按「日期范围」跨天检索「谁预约过这台仪器」的能力。当需要核对一段时间内有哪些人来过、或找某段历史预约归属时，只能逐周翻看。

本需求在仪器页增加一个「查询预约人」按钮，弹出弹窗，输入起止日期后检索该仪器在该范围内预约过的**去重人员名单**。

## 目标

1. 前端在 `a_instrument.html` 卡片内顶部工具栏增加「查询预约人」按钮与 Bulma 弹窗，弹窗含两个日期输入（开始/结束，默认本周一~周日）与结果区。
2. 后端新增一条受 JWT 保护的接口，返回指定仪器在 `[start, end]`（含端点）内预约过的去重用户名+颜色，按 `user_name` 字母序。
3. 复用现有 `instrument.js` 的 `State.instrument_id`，使检索逻辑与具体仪器解耦；本次仅在 `a_instrument` 展示按钮。

## 核心流程

```
点击「查询预约人」按钮
  → 未登录 → Swal「请先登录」，返回
  → 打开 Bulma modal（两个 flatpickr 默认本周一~周日）
  → 点「查询」：前端校验 start<=end 且非空
  → getBookersByRange(instrument_id, start, end)
  → GET /api/bookings/users?instrument=&start=&end=（Bearer token）
  → 后端校验 → SELECT DISTINCT u.user_name, u.color
  → 返回 { users: [{user_name, color}] }
  → 前端在结果区渲染带色点名单（字母序）
  → 空结果显示「该时间段内无人预约」
```

## 关键决策

| 决策点 | 选择 | 原因 |
|--------|------|------|
| 结果内容 | 仅去重人员名单（带色点） | 用户明确要求「查谁预约了」，不要日期/时间段明细 |
| 访问控制 | 登录用户均可（`@jwt_required()`） | 当前无角色体系，沿用现有个人接口口径 |
| 接口路径 | `GET /api/bookings/users` | 与 `/api/bookings`、`/api/bookings_user` 命名一致 |
| 返回形状 | `{ "users": [{ "user_name", "color" }] }` | 与现有接口一致地返回对象包裹；color 用于色点 |
| 排序 | `user_name` 字母序 | 确定性、可读 |
| 默认范围 | 本周一~本周日 | 与页面周视图心智一致 |
| 日期控件 | 两个 flatpickr 输入 | 与页面现有 flatpickr 风格一致、默认值显式 |
| 跨度限制 | ≤366 天，否则 400 | 防止误设超大范围 |
| 401 处理 | Swal「登录已过期，请重新登录」，不自动刷新 | 与现有 submit/cancel 简单风格一致，不扩 scope |
| 按钮可见性 | 始终可见，未登录点击提示登录 | 与现有时间段点击未登录行为一致 |
| 作用范围 | 仅 `a_instrument.html`；JS 逻辑通用 | 用户要求；未来 b/c 加只需复制按钮标记 |

## 文件变更

- **`back_end/database/pgsql_client.py`**
  - 新增 `search_booking_users_by_range(instrument_id, start_date, end_date)`：
    `SELECT DISTINCT u.user_name, u.color FROM bookings b JOIN users u ON b.user_id=u.id WHERE b.instrument_id=%s AND b.booking_date BETWEEN %s AND %s ORDER BY u.user_name`，返回 `[{user_name, color}]`。
- **`back_end/database/__init__.py`**
  - 导出 `search_booking_users_by_range`。
- **`back_end/app.py`**
  - 新增 `GET /api/bookings/users`，`@jwt_required()`；读取 `instrument`（默认 `a_instrument`）、`start`、`end`；校验格式与跨度；调用新 DB 函数返回 `{ "users": [...] }`。
- **`assert/js/booking_api.js`**
  - 新增 `getBookersByRange(instrument, start, end)`：GET + Bearer，返回 `data.users`（无则 `[]`），错误走 Swal。
- **`pages/a_instrument.html`**
  - `#desktop-date-controls` 上方新增工具栏行，含「查询预约人」按钮。
  - 新增 Bulma modal 骨架：两个 flatpickr 输入、查询按钮、结果容器、关闭按钮。
- **`assert/js/instrument.js`**
  - 绑定按钮 → 打开弹窗（未登录提示）；初始化两个 flatpickr（默认本周一~周日）。
  - 「查询」点击 → 校验 → `getBookersByRange` → 渲染色点名单 / 空态 / 加载态。
  - 所有新增 DOM 查询用 `?.` 守卫，避免影响无按钮的 b/c 页。
- **`assert/css/instrument.css`**（可选）
  - 工具栏与结果名单（含色点）样式。

## 返回契约

```json
{
  "users": [
    { "user_name": "张三", "color": "#79CB9B" },
    { "user_name": "李四", "color": "#4292C5" }
  ]
}
```

- 无预约时返回 `{ "users": [] }`。
- 校验失败（缺参、格式错、`start>end`、跨度 >366 天）返回 400 `{ "error": "..." }`。

## 错误处理

- 未登录点按钮 → Swal「请先登录」。
- `start>end` 或空 → 前端直接 Swal 拦截，不发请求。
- 接口 400 → Swal 展示 `error` 文案。
- 接口 401 → Swal「登录已过期，请重新登录」。
- 接口 500 / 网络异常 → Swal「查询失败，请重试」。
- 查询中 → 禁用「查询」按钮并显示「查询中…」，防重复提交。

## 不做

- 不返回日期/时间段明细（仅去重名单）。
- 不在 b/c 页面加按钮（代码预留通用性，不改 HTML）。
- 不引入角色/管理员体系。
- 不做 JWT 自动刷新重试。
- 不新增自动化测试（仓库无测试基建）。
