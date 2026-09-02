# 仪器预约人检索 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 在 `a_instrument.html` 增加「查询预约人」按钮，弹窗输入起止日期后，检索该仪器在该范围内预约过的去重人员名单（带色点）。

**Architecture:** 后端在 `pgsql_client.py` 新增 `search_booking_users_by_range`（`SELECT DISTINCT u.user_name, u.color` + `BETWEEN`），在 `app.py` 新增受 JWT 保护的 `GET /api/bookings/users`。前端在 `booking_api.js` 新增 `getBookersByRange` 封装，在 `a_instrument.html` 加按钮 + Bulma modal，在 `instrument.js` 接入交互（两个 flatpickr 默认本周一~周日，渲染色点名单）。

**Tech Stack:** Python 3.12 / Flask 3 / psycopg2 / flask-jwt-extended；原生 ES Module JS / Vite MPA 构建 / axios / flatpickr / sweetalert2 / Bulma。

**Spec:** `docs/superpowers/specs/2026-09-02-instrument-booker-search-design.md`

## Global Constraints

- Python `>=3.12`，Flask `>=3.1.3`（来自 `pyproject.toml`）。
- **不新增自动化测试**（仓库无测试基建），验证用 `python -m py_compile` 与 `npm run build`。
- 命名、中文注释、`logger` 风格与现有 `pgsql_client.py` / `app.py` / `instrument.js` 保持一致。
- 接口错误信息用英文（与 `app.py` 现有 `jsonify({"error": ...})` 一致），日志用中文。
- 前端所有新增 DOM 查询用 `?.` 守卫，避免影响无按钮的 `b/c_instrument` 页（三者共享 `instrument.js`）。
- 提交信息用中文 conventional commit（`feat(...):`），末尾附 `Co-Authored-By: Claude Code <noreply@anthropic.com>`。

---

### Task 1: 后端 DB 查询函数 `search_booking_users_by_range`

**Files:**
- Modify: `back_end/database/pgsql_client.py`（在 `search_booking_by_user_and_date` 之后、`delete_booking_by_id` 之前插入）
- Modify: `back_end/database/__init__.py`（import 块与 `__all__` 各加一行）

**Interfaces:**
- Produces:
  - `search_booking_users_by_range(instrument_id: str, start_date: str, end_date: str) -> list[dict]` — 返回 `[{"user_name": str, "color": str}]`，按 `user_name` 字母序，无结果返回 `[]`。
- Consumes: 已有 `BOOKING_TABLE`、`USER_TABLE`、`get_connection()` 常量/函数。

- [ ] **Step 1: 新增 DB 查询函数**

在 `back_end/database/pgsql_client.py` 的 `search_booking_by_user_and_date` 函数结束（约第 281 行 `    return [_row_to_booking(row) for row in rows]` 之后）插入：

```python
def search_booking_users_by_range(instrument_id, start_date, end_date):
    """查询某仪器在 [start_date, end_date]（含端点）内预约过的去重用户名与颜色，按用户名排序。"""
    sql = f"""
        SELECT DISTINCT u.user_name, u.color
        FROM {BOOKING_TABLE} b
        JOIN {USER_TABLE} u ON b.user_id = u.id
        WHERE b.instrument_id = %s
          AND b.booking_date BETWEEN %s AND %s
        ORDER BY u.user_name
    """
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(sql, (instrument_id, start_date, end_date))
        rows = cur.fetchall()

    return [{"user_name": row[0], "color": row[1]} for row in rows]
```

- [ ] **Step 2: 导出新函数**

在 `back_end/database/__init__.py` 两处各加一行：

1. import 块（第 6~21 行）在 `search_booking_by_user_and_date,` 之后加：

```python
    search_booking_users_by_range,
```

2. `__all__` 列表（第 45~59 行）在 `"search_booking_by_user_and_date",` 之后加：

```python
    "search_booking_users_by_range",
```

- [ ] **Step 3: 语法校验**

Run: `python -m py_compile back_end/database/pgsql_client.py back_end/database/__init__.py`
Expected: 无输出，退出码 0。

- [ ] **Step 4: Commit**

```bash
git add back_end/database/pgsql_client.py back_end/database/__init__.py
git commit -m "feat(back_end): 新增按日期范围查询预约用户的 DB 函数

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 2: 后端接口 `GET /api/bookings/users`

**Files:**
- Modify: `back_end/app.py`（顶部 import 加 `datetime`；在 `get_user_bookings` 之后、`/api/register` 之前新增路由）

**Interfaces:**
- Produces: `GET /api/bookings/users?instrument=&start=&end=`（`@jwt_required()`）→ `200 { "users": [{ "user_name", "color" }] }`；校验失败 → `400 { "error": "..." }`。
- Consumes: Task 1 的 `db_api.search_booking_users_by_range`；已有 `get_jwt_identity`、`jsonify`、`logger`。

- [ ] **Step 1: 引入 datetime**

在 `back_end/app.py` 顶部 `from pathlib import Path`（第 2 行）之后加：

```python
from datetime import datetime
```

- [ ] **Step 2: 新增路由**

在 `back_end/app.py` 的 `get_user_bookings` 函数结束（约第 373 行，`/api/register` 路由之前）插入：

```python
@app.route("/api/bookings/users", methods=["GET"])
@jwt_required()
def get_booking_users_by_range():
    """查询某仪器在日期范围内预约过的去重用户名与颜色。"""
    instrument = request.args.get("instrument") or "a_instrument"
    start = request.args.get("start")
    end = request.args.get("end")

    if not start or not end:
        logger.warning(
            "查询预约用户失败 - 缺少参数: start=%s, end=%s", start, end
        )
        return jsonify({"error": "start and end parameters are required"}), 400

    try:
        start_date = datetime.strptime(start, "%Y-%m-%d").date()
        end_date = datetime.strptime(end, "%Y-%m-%d").date()
    except ValueError:
        logger.warning("查询预约用户失败 - 日期格式错误: start=%s, end=%s", start, end)
        return jsonify({"error": "Invalid date format, expected YYYY-MM-DD"}), 400

    if start_date > end_date:
        logger.warning("查询预约用户失败 - start > end: %s > %s", start, end)
        return jsonify({"error": "start must not be later than end"}), 400

    if (end_date - start_date).days > 366:
        logger.warning("查询预约用户失败 - 跨度超限: %s ~ %s", start, end)
        return jsonify({"error": "Date range exceeds 366 days"}), 400

    users = db_api.search_booking_users_by_range(instrument, start, end)
    logger.debug(
        "查询预约用户 | 仪器: %s | 范围: %s~%s | 共 %d 人",
        instrument,
        start,
        end,
        len(users),
    )
    return jsonify({"users": users})
```

- [ ] **Step 3: 语法校验**

Run: `python -m py_compile back_end/app.py`
Expected: 无输出，退出码 0。

- [ ] **Step 4: Commit**

```bash
git add back_end/app.py
git commit -m "feat(back_end): 新增 /api/bookings/users 预约人检索接口

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 3: 前端 API 封装 `getBookersByRange`

**Files:**
- Modify: `assert/js/booking_api.js`（文件末尾新增函数并加入 export）

**Interfaces:**
- Produces: `getBookersByRange(instrument: string, start: string, end: string) -> Promise<Array<{user_name: string, color: string}>>` — 失败时 Swal 提示并返回 `[]`。
- Consumes: 已有 `host`、`axios`、`Swal` 导入。

- [ ] **Step 1: 新增封装函数**

在 `assert/js/booking_api.js` 的 `cancelBookings` 函数结束（第 143 行 `}`）之后、`export` 之前插入：

```js
async function getBookersByRange(instrument, start, end) {
  try {
    const token = localStorage.getItem("access_token")
    if (!token) {
      Swal.fire("请先登录", "", "warning")
      return []
    }
    const response = await axios.get(`${host}/api/bookings/users`, {
      params: { instrument, start, end },
      headers: {
        Authorization: `Bearer ${token}`,
      },
    })
    return response.data.users || []
  } catch (error) {
    if (error.response && error.response.status === 401) {
      Swal.fire("登录已过期", "请重新登录", "warning")
    } else if (
      error.response &&
      error.response.data &&
      error.response.data.error
    ) {
      Swal.fire("查询失败", error.response.data.error, "error")
    } else {
      Swal.fire("查询失败", "请重试", "error")
    }
    return []
  }
}
```

- [ ] **Step 2: 更新导出**

将 `assert/js/booking_api.js` 末尾（第 145 行）改为：

```js
export { getBookings, submitBookings, cancelBookings, getBookersByRange }
```

- [ ] **Step 3: Commit**

```bash
git add assert/js/booking_api.js
git commit -m "feat(booking_api): 新增 getBookersByRange 封装

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 4: 前端按钮 + 弹窗骨架 + 样式

**Files:**
- Modify: `pages/a_instrument.html`（卡片内加工具栏按钮 + body 末尾加 Bulma modal）
- Modify: `assert/css/instrument.css`（追加工具栏与色点名单样式）

**Interfaces:**
- Produces: DOM 节点 `#searchBookersBtn`、`#bookerSearchModal`、`#bookerSearchClose`、`#bookerStartInput`、`#bookerEndInput`、`#bookerSearchConfirm`、`#bookerSearchResult`，及 `.booker-dot` 样式。这些 id 供 Task 5 使用。
- Consumes: 无。

- [ ] **Step 1: 加工具栏按钮**

在 `pages/a_instrument.html` 的 `<div class="box booking-inner-card">`（第 23 行）之后、`<!-- 桌面端日期控制 -->` 注释（第 24 行）之前插入：

```html
        <!-- 查询预约人工具栏 -->
        <div class="booker-search-toolbar">
          <button class="button is-info is-light" id="searchBookersBtn">
            查询预约人
          </button>
        </div>
```

- [ ] **Step 2: 加 Bulma modal**

在 `pages/a_instrument.html` 的 `.container.booking-outer-card` 闭合 `</div>`（第 181 行）之后、`<script type="module" src="../assert/js/instrument.js"></script>`（第 183 行）之前插入：

```html
    <!-- 查询预约人弹窗 -->
    <div class="modal" id="bookerSearchModal">
      <div class="modal-background"></div>
      <div class="modal-card">
        <header class="modal-card-head">
          <p class="modal-card-title">查询预约人</p>
          <button
            class="delete"
            id="bookerSearchClose"
            aria-label="close"
          ></button>
        </header>
        <section class="modal-card-body">
          <div class="field is-grouped">
            <div class="control is-expanded">
              <input class="input" id="bookerStartInput" placeholder="开始日期" />
            </div>
            <div class="control is-expanded">
              <input class="input" id="bookerEndInput" placeholder="结束日期" />
            </div>
          </div>
          <div class="field">
            <div class="control">
              <button class="button is-info is-fullwidth" id="bookerSearchConfirm">
                查询
              </button>
            </div>
          </div>
          <div id="bookerSearchResult" class="booker-result"></div>
        </section>
      </div>
    </div>
```

- [ ] **Step 3: 追加样式**

在 `assert/css/instrument.css` 末尾追加：

```css
.booker-search-toolbar {
  display: flex;
  justify-content: flex-end;
  padding: 0.5rem 1rem 0;
}

.booker-result {
  margin-top: 1rem;
}

.booker-result ul {
  list-style: none;
  margin: 0;
  padding: 0;
}

.booker-result li {
  display: flex;
  align-items: center;
  gap: 0.5rem;
  padding: 0.35rem 0;
  border-bottom: 1px solid #f0f0f0;
}

.booker-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  flex: none;
}
```

- [ ] **Step 4: 构建校验**

Run: `npm run build`
Expected: 构建成功，`dist/pages/a_instrument.html` 更新。

- [ ] **Step 5: Commit**

```bash
git add pages/a_instrument.html assert/css/instrument.css
git commit -m "feat(a_instrument): 新增查询预约人按钮与弹窗骨架

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

### Task 5: 前端交互逻辑（instrument.js）

**Files:**
- Modify: `assert/js/instrument.js`（更新 import；新增函数；绑定事件）

**Interfaces:**
- Produces: 无新增对外接口（内部函数 `openBookerSearchModal` / `closeBookerSearchModal` / `runBookerSearch` / `renderBookerResult` / `initBookerSearchModal` / `getDefaultRange`）。
- Consumes: Task 3 的 `getBookersByRange`；Task 4 的 DOM id；已有 `State`、`isUserLoggedIn`、`getWeek`、`fmt`、`Swal`、`flatpickr`。

- [ ] **Step 1: 更新 import**

将 `assert/js/instrument.js` 第 3 行改为：

```js
import {
  getBookings,
  submitBookings,
  cancelBookings,
  getBookersByRange,
} from "./booking_api.js"
```

- [ ] **Step 2: 新增函数**

在 `assert/js/instrument.js` 的 `cancel` 函数结束（第 1042 行 `}`）之后、`// 日期切换` 注释（第 1044 行）之前插入：

```js
let bookerStartPicker = null
let bookerEndPicker = null

function getDefaultRange() {
  const week = getWeek(new Date())
  return { start: fmt(week[0]), end: fmt(week[6]) }
}

function initBookerSearchModal() {
  const startInput = document.getElementById("bookerStartInput")
  const endInput = document.getElementById("bookerEndInput")
  if (!startInput || !endInput) return

  const { start, end } = getDefaultRange()
  bookerStartPicker = flatpickr(startInput, {
    locale: { ...flatpickr.l10ns.zh, firstDayOfWeek: 1 },
    dateFormat: "Y-m-d",
    defaultDate: start,
  })
  bookerEndPicker = flatpickr(endInput, {
    locale: { ...flatpickr.l10ns.zh, firstDayOfWeek: 1 },
    dateFormat: "Y-m-d",
    defaultDate: end,
  })
}

function openBookerSearchModal() {
  if (!isUserLoggedIn()) {
    Swal.fire("请先登录", "", "warning")
    return
  }
  if (!bookerStartPicker) initBookerSearchModal()
  const modal = document.getElementById("bookerSearchModal")
  if (modal) modal.classList.add("is-active")
}

function closeBookerSearchModal() {
  const modal = document.getElementById("bookerSearchModal")
  if (modal) modal.classList.remove("is-active")
}

async function runBookerSearch() {
  const start = bookerStartPicker?.selectedDates?.[0]
  const end = bookerEndPicker?.selectedDates?.[0]
  if (!start || !end) {
    Swal.fire("请选择起止日期", "", "warning")
    return
  }
  if (start > end) {
    Swal.fire("开始日期不能晚于结束日期", "", "warning")
    return
  }

  const confirmBtn = document.getElementById("bookerSearchConfirm")
  if (confirmBtn) {
    confirmBtn.disabled = true
    confirmBtn.textContent = "查询中…"
  }

  const instrument_id = State.get().instrument_id
  const users = await getBookersByRange(instrument_id, fmt(start), fmt(end))

  if (confirmBtn) {
    confirmBtn.disabled = false
    confirmBtn.textContent = "查询"
  }
  renderBookerResult(document.getElementById("bookerSearchResult"), users)
}

function renderBookerResult(resultEl, users) {
  if (!resultEl) return
  resultEl.innerHTML = ""
  if (!users || users.length === 0) {
    resultEl.textContent = "该时间段内无人预约"
    return
  }
  const ul = document.createElement("ul")
  users.forEach((u) => {
    const li = document.createElement("li")
    const dot = document.createElement("span")
    dot.className = "booker-dot"
    dot.style.background = u.color || "#dbdbdb"
    const name = document.createElement("span")
    name.textContent = u.user_name
    li.appendChild(dot)
    li.appendChild(name)
    ul.appendChild(li)
  })
  resultEl.appendChild(ul)
}
```

- [ ] **Step 3: 绑定事件**

在 `assert/js/instrument.js` 的 `document.getElementById("toggleLateBtn")?...` 事件绑定（第 1198~1204 行）之后、`document.addEventListener("DOMContentLoaded", ...)`（第 1206 行）之前插入：

```js
document.getElementById("searchBookersBtn")?.addEventListener("click", () => {
  try {
    openBookerSearchModal()
  } catch (err) {
    console.error("打开查询预约人弹窗失败:", err)
  }
})

document
  .getElementById("bookerSearchClose")
  ?.addEventListener("click", closeBookerSearchModal)

document
  .getElementById("bookerSearchModal")
  ?.querySelector(".modal-background")
  ?.addEventListener("click", closeBookerSearchModal)

document.getElementById("bookerSearchConfirm")?.addEventListener("click", () => {
  try {
    runBookerSearch()
  } catch (err) {
    console.error("查询预约人失败:", err)
    Swal.fire("查询失败", "请重试", "error")
  }
})
```

- [ ] **Step 4: 构建校验**

Run: `npm run build`
Expected: 构建成功，`dist/assets/instrument-*.js` 更新，无 `searchBookersBtn` 相关报错。

- [ ] **Step 5: Commit**

```bash
git add assert/js/instrument.js
git commit -m "feat(instrument): 接入查询预约人交互逻辑

Co-Authored-By: Claude Code <noreply@anthropic.com>"
```

---

## 手动验证（可选，需本地 Postgres + Flask）

1. 启动后端 `python back_end/app.py`（依赖 `localhost:5434` 的 `user_order` 库）。
2. 用登录接口拿到 `access_token`，然后：

```bash
curl -H "Authorization: Bearer <token>" \
  "http://127.0.0.1:5000/api/bookings/users?instrument=a_instrument&start=2026-08-31&end=2026-09-06"
```

Expected: `{"users":[{"user_name":"...","color":"#..."}]}` 或 `{"users":[]}`；缺参/格式错/跨度>366 天返回 400。

3. 前端 `npm run dev` 后访问 `https://localhost:5173/pages/a_instrument.html`，点「查询预约人」→ 选范围 → 查询，验证色点名单与空态。
