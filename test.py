import time
from pathlib import Path

from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

# --- 配置 ---
TARGET_URL = "https://dygx1.cpu.edu.cn/lims/!equipments/equipment/index.630.reserv"
SSO_LOGIN_URL = (
    "https://id.cpu.edu.cn/sso/login"
    "?service=https%3A%2F%2Fdygx1.cpu.edu.cn%2Fgateway%2Flogin"
    "%3Ffrom%3Dcpu%26redirect%3Dhttps%253A%252F%252Fdygx1.cpu.edu.cn"
    "%252Flims%252F%2521people%252Fcpu%252Flogin"
)
STORAGE_STATE_FILE = Path(__file__).parent / "playwright_state.json"
OUTPUT_FILE = Path(__file__).parent / "output_origin.html"
OUTPUT_CLICKED_FILE = Path(__file__).parent / "output_clicked.html"
OUTPUT_SCREENSHOT = Path(__file__).parent / "output_clicked.png"

TIMEOUT = 30_000  # 网络空闲等待超时（毫秒）
CLICK_TIMEOUT = 15_000  # 点击后等待弹窗超时（毫秒）

EXTRA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


# =============================================================================
# 页面日历结构说明
# =============================================================================
# 页面使用双层叠加布局实现仪器预约日历：
#
#   底层: <tbody class="hour_grid">
#         ├── 每行 = 半小时，每列 = 一周中的某天
#         ├── <td class="hour_cell R{row}C{col}"> 是空的，无 innerHTML
#         └── 这些 td 的白色背景透出来就是"可预约空块"
#
#   顶层: <div class="hour_components">
#         ├── 绝对定位的 <div class="block block_*"> 覆盖在底层格子上
#         ├── block_fixed  (class="block_7")  = 非工作时间（灰色，不可预约）
#         ├── block_default(class="block_0~5") = 已有预约（彩色，含用户信息）
#         ├── block_hover                      = 鼠标悬停时 JS 临时创建，离开即销毁
#         └── 没有被任何 block 覆盖的 hour_cell 区域 = 可预约时段（视觉上是白色空块）
#
#   关键认知:
#   - 可预约空块不是 DOM 元素！在 DevTools 里找不到它们
#   - 它们是底层 hour_cell 没有被顶层 block 遮住的"负空间"
#   - 鼠标悬停时 JS 根据坐标计算时段，临时插入 block_hover 显示高亮
#   - 点击/拖拽时 JS 根据坐标计算起止时间，弹出预约表单
#
#   模拟点击某时段的方法:
#   1. 定位到 hour_cell td（通过 class R{row}C{col}）
#   2. 获取其 bounding box
#   3. 在 box 内计算目标时间的 y 坐标（每半小时 = 1 row, 高度 = box.height）
#   4. page.mouse.click(x, y) 在该坐标点击
#   5. 等待弹出的预约表单出现
#
#   示例: 点击周一(今天) 10:00-10:30 的格子
#   cell = page.locator("td.hour_cell.today.R20C1")  # row 20 = 10:00
#   box = cell.bounding_box()
#   page.mouse.click(box.x + box.width/2, box.y + box.height/2)
# =============================================================================


def _needs_login(page_or_resp) -> bool:
    """判断是否需要登录：被重定向到 CAS 或返回 401。"""
    url = page_or_resp.url if hasattr(page_or_resp, "url") else page_or_resp
    return "id.cpu.edu.cn" in url or "/error/" in url


def _create_context(browser):
    """创建 browser context，如有 storage_state 则加载。"""
    kwargs = {
        "viewport": {"width": 1920, "height": 1080},
        "extra_http_headers": EXTRA_HEADERS,
    }
    if STORAGE_STATE_FILE.exists():
        try:
            kwargs["storage_state"] = str(STORAGE_STATE_FILE)
            print(f"[INFO] 已加载 storage_state: {STORAGE_STATE_FILE}")
        except (OSError, ValueError) as e:
            print(f"[WARN] storage_state 加载失败: {e}")
    return browser.new_context(**kwargs)


def _sso_login(page) -> bool:
    """在 headless 浏览器中完成 CAS SSO 登录，返回是否成功。"""
    import os

    username = os.environ.get("LIMS_USER", "")
    password = os.environ.get("LIMS_PASS", "")

    if not username:
        username = input("请输入用户名: ").strip()
    if not password:
        password = input("请输入密码: ").strip()

    if not username:
        print("[ERROR] 用户名为空")
        return False
    if not password:
        print("[ERROR] 密码为空")
        return False

    print("[步骤2] 正在打开登录页面...")
    page.goto(SSO_LOGIN_URL)
    page.wait_for_load_state("networkidle")

    page.fill("#username", username)
    page.fill("#password", password)

    print("[步骤2] 提交登录...")
    page.click("#submit")

    # 等待离开 CAS 域名（跟随重定向）
    try:
        page.wait_for_url(lambda u: "id.cpu.edu.cn" not in u, timeout=15_000)
    except PlaywrightTimeout:
        print("[ERROR] 登录超时，仍在 CAS 页面")
        print(f"  当前 URL: {page.url}")
        return False

    page.wait_for_load_state("networkidle")

    if "id.cpu.edu.cn" in page.url:
        print(f"[ERROR] 登录失败，当前 URL: {page.url}")
        return False

    print("[INFO] 登录成功")
    return True


def main() -> None:
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)

        # --- 尝试复用 storage_state ---
        context = _create_context(browser)

        # 开启 Trace 记录（截屏 + DOM 快照）
        TRACE_FILE = Path(__file__).parent / "trace.zip"
        context.tracing.start(screenshots=True, snapshots=True)

        page = context.new_page()

        # 监听 JS 控制台输出和未捕获异常
        page.on("console", lambda msg: print(f"[CONSOLE {msg.type}] {msg.text}"))
        page.on("pageerror", lambda err: print(f"[PAGE ERROR] {err}"))

        print("[步骤1] 访问目标页面...")
        page.goto(TARGET_URL, wait_until="domcontentloaded")
        page.wait_for_load_state("networkidle")

        # --- 检查是否需要登录 ---
        if _needs_login(page):
            print("[INFO] 需要登录，storage_state 无效或已过期")
            context.close()

            # 用干净 context 登录
            context = browser.new_context(
                viewport={"width": 1920, "height": 1080},
                extra_http_headers=EXTRA_HEADERS,
            )
            page = context.new_page()

            if not _sso_login(page):
                browser.close()
                return

            # 访问目标页面
            print("[步骤3] 访问目标页面...")
            page.goto(TARGET_URL, wait_until="domcontentloaded")

            # 持久化 storage_state
            context.storage_state(path=str(STORAGE_STATE_FILE))
            print(f"[INFO] storage_state 已保存到 {STORAGE_STATE_FILE}")

        # --- 等待动态内容加载 ---
        print("[步骤4] 等待页面数据加载...")
        try:
            page.wait_for_load_state("networkidle")
        except PlaywrightTimeout:
            print("[WARN] networkidle 超时，使用当前页面内容")

        # --- 保存初始页面 ---
        print(f"[OK] 最终 URL: {page.url}")
        html = page.content()
        print(f"[OK] 内容长度: {len(html)} 字符")

        OUTPUT_FILE.write_text(html, encoding="utf-8")
        print(f"[OK] 已保存到 {OUTPUT_FILE}")

        # --- 模拟点击周三 10:00-11:00 ---
        print("[步骤5] 等待日历 JS 完全初始化...")
        # networkidle 后 Q.Calendar 可能还在通过 setTimeout/RAF 创建 block，
        # 等待 hour_components 容器内的 block 数量稳定
        try:
            page.wait_for_load_state("networkidle")
        except PlaywrightTimeout:
            pass
        page.wait_for_timeout(3_000)  # 给 JS 初始化留足时间

        # 周四 = C4, 10:00 = R20 (每行半小时, 20*0.5=10)
        target_selector = "td.hour_cell.R20C4"
        print(f"[步骤5] 定位周四 10:00 格子: {target_selector}")
        target_cell = page.locator(target_selector)
        box = target_cell.bounding_box()

        if box is None:
            print("[ERROR] 未找到目标格子，可能列映射有误")
        else:
            # 直接点击目标格子触发预约弹窗
            # target_cell.click()
            center_x = box["x"] + box["width"] / 2
            center_y = box["y"] + box["height"] / 2
            page.mouse.move(center_x, center_y)
            time.sleep(0.5)
            hover_block = page.locator(".block_hover")
            if hover_block.count() > 0:
                print("[步骤5] block_hover 已出现，执行长按")
                page.mouse.dblclick(center_x, center_y)
            else:
                print("[WARN] block_hover 未出现！")
                return

            # 等待弹窗出现（常见: dialog/modal/form/popup）
            print("[步骤5] 等待预约弹窗出现...")
            try:
                page.wait_for_selector(".dialog_border", timeout=10_000)
            except PlaywrightTimeout:
                print("[ERROR] 预约弹窗超时未出现")

            # --- 保存点击后结果 ---
            clicked_html = page.content()
            print(
                f"[OK] 点击后内容长度: {len(clicked_html)} 字符"
                f"（初始: {len(html)} 字符, "
                f"增量: {len(clicked_html) - len(html)} 字符）"
            )

            OUTPUT_CLICKED_FILE.write_text(clicked_html, encoding="utf-8")
            print(f"[OK] 点击后 HTML 已保存到 {OUTPUT_CLICKED_FILE}")

            page.screenshot(path=str(OUTPUT_SCREENSHOT), full_page=False)
            print(f"[OK] 截图已保存到 {OUTPUT_SCREENSHOT}")

        # --- 保存 Trace ---
        context.tracing.stop(path=str(TRACE_FILE))
        print(f"[OK] Trace 已保存到 {TRACE_FILE}")
        print(f"[INFO] 运行 npx playwright show-trace {TRACE_FILE} 查看回放")

        context.close()
        browser.close()


if __name__ == "__main__":
    main()
