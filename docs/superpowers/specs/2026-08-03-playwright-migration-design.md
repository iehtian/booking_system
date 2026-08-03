# Spec: test.py 迁移至 Playwright 浏览器自动化

## 背景

`test.py` 当前使用 `requests` 库抓取仪器预约系统页面（`https://dygx1.cpu.edu.cn/lims/!equipments/equipment/index.630.reserv`），但目标页面的预约日历数据是通过 JavaScript 异步加载到 `browser_wrapper` div 中的。`requests` 只能获取静态 HTML 外壳，无法拿到动态渲染的预约数据。

## 目标

将 `test.py` 从 `requests` 静态抓取迁移至 Playwright 浏览器自动化，等待 JavaScript 动态内容加载完成后再保存完整 HTML。

## 核心流程

```
启动
  → 检查 playwright_state.json 是否存在
    → 是: 加载为 storage_state 创建 browser context
    → 否: 创建干净的 browser context
  → page.goto(TARGET_URL)
  → 等待 networkidle（timeout=30s）
  → 检查是否被重定向到 CAS 登录页
    → 是: 进入登录流程
    → 否: 直接保存 HTML
  → 保存 output_origin.html

登录流程:
  → input() 获取用户名
  → input() 获取密码（不显示）
  → page.goto(SSO_LOGIN_URL)
  → page.fill() 填入用户名密码
  → page.click() 提交
  → 跟随重定向直到到达目标页
  → storage_state 保存到 playwright_state.json
  → 回到主流程
```

## 关键决策

| 决策点 | 选择 | 原因 |
|--------|------|------|
| Cookie 持久化 | Playwright `storage_state` JSON | 原生支持，无需手动转换 requests cookie jar |
| 浏览器 | Chromium headless | 无需显示 UI，与 requests 版本体验一致 |
| 登录方式 | `fill()` + `click()` 模拟用户操作 | 利用浏览器自动处理 CSS 表单编码逻辑 |
| 等待策略 | `networkidle` + 30s timeout 兜底 | 简单有效，无需关心具体 DOM 结构 |
| 凭据输入 | 终端 `input()` 交互式 | 密码不应写入文件 |

## 文件变更

- **`test.py`** — 重写。移除 `requests`/`pickle`/`re` 依赖，改用 `playwright.sync_api`
- **`playwright_state.json`** — 新增。由脚本自动管理，应加入 `.gitignore`
- **`cookies.pkl`** — 保留不动，不影响新实现

## 错误处理

- `storage_state` 文件损坏 → 忽略，走完整登录
- `networkidle` 超时 → 打印警告，保存当前状态
- 登录失败 → 打印错误，退出（同当前行为）
- CAS 表单找不到 → 打印页面标题/URL，退出

## 不做

- 不修改后端 Flask 应用或前端
- 不处理其他目标 URL（保持单页抓取）
- 不支持命令行参数
