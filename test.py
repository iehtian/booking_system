import base64
import pickle
import re
from pathlib import Path
from urllib.parse import urljoin

import requests

# --- 配置 ---
TARGET_URL = "https://dygx1.cpu.edu.cn/lims/!equipments/equipment/index.630.reserv"
SSO_LOGIN_URL = "https://id.cpu.edu.cn/sso/login?service=https%3A%2F%2Fdygx1.cpu.edu.cn%2Fgateway%2Flogin%3Ffrom%3Dcpu%26redirect%3Dhttps%253A%252F%252Fdygx1.cpu.edu.cn%252Flims%252F%2521people%252Fcpu%252Flogin"
COOKIE_FILE = Path(__file__).parent / "cookies.pkl"
OUTPUT_FILE = Path(__file__).parent / "output.html"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}


# --- Cookie 持久化 ---
def load_cookies(session: requests.Session) -> None:
    if COOKIE_FILE.exists():
        try:
            with COOKIE_FILE.open("rb") as f:
                session.cookies.update(pickle.load(f))
            print(f"[INFO] 已加载本地Cookie: {COOKIE_FILE}")
        except (OSError, pickle.UnpicklingError, EOFError) as e:
            print(f"[WARN] Cookie加载失败: {e}")


def save_cookies(session: requests.Session) -> None:
    try:
        with COOKIE_FILE.open("wb") as f:
            pickle.dump(session.cookies, f)
    except OSError as e:
        print(f"[WARN] Cookie保存失败: {e}")


# --- HTTP 工具 ---
def create_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(HEADERS)
    load_cookies(session)
    return session


def log_redirects(resp: requests.Response) -> None:
    if resp.history:
        print(f"[INFO] 经过 {len(resp.history)} 次重定向:")
        for r in resp.history:
            print(f"  {r.status_code} -> {r.url}")


# --- 解析CAS登录表单 ---
def parse_cas_login_form(html: str) -> dict[str, str] | None:
    """
    从CAS登录页面HTML中提取form的action URL和所有hidden字段。
    CAS通常包含 execution, lt (login ticket) 等字段。
    """
    action_match = re.search(r'<form[^>]+action="([^"]*)"', html)
    if not action_match:
        # 有些CAS用相对路径或不同的action
        action_match = re.search(r'action=["\']([^"\']+)["\']', html)
        if not action_match:
            print("[ERROR] 未找到登录表单的action")
            return None

    action = action_match.group(1)

    # 提取所有 hidden input 字段
    fields = {}
    for m in re.finditer(
        r'<input[^>]+type=["\']hidden["\'][^>]+name=["\']([^"\']+)["\'][^>]+value=["\']([^"\']*)["\']',
        html,
    ):
        fields[m.group(1)] = m.group(2)

    # 也匹配 name/value 顺序相反的写法
    for m in re.finditer(
        r'<input[^>]+name=["\']([^"\']+)["\'][^>]+type=["\']hidden["\'][^>]+value=["\']([^"\']*)["\']',
        html,
    ):
        if m.group(1) not in fields:
            fields[m.group(1)] = m.group(2)

    fields["_action"] = action
    return fields


# --- CAS SSO 登录 ---
def sso_login(session: requests.Session, username: str, password: str) -> bool:

    # 不自动跟随重定向，手动控制流程
    resp = session.get(SSO_LOGIN_URL, timeout=30)

    # 现在应该在CAS登录页面
    login_page_html = resp.text

    # 解析登录表单
    form_data = parse_cas_login_form(login_page_html)
    if form_data is None:
        print(f"[SSO] 页面HTML(前1000字符):\n{login_page_html[:1000]}")
        return False

    print(f"login_url: {resp}")

    form_data["username"] = base64.b64encode(
        base64.b64encode(username.encode())
    ).decode()
    form_data["password"] = base64.b64encode(
        base64.b64encode(password.encode())
    ).decode()

    print(f"[SSO] 提交登录到: {resp}")
    print(f"[SSO] 表单字段: {[k for k in form_data if k not in ('password',)]}")

    # 提交登录，手动跟随重定向
    resp = session.post(resp.url, data=form_data, timeout=30, allow_redirects=False)
    print(f"[SSO] 登录响应: {resp.status_code}")

    redirect_count = 0
    while resp.status_code in (301, 302, 303, 307, 308) and redirect_count < 15:
        location = resp.headers.get("Location", "")
        if not location:
            break
        next_url = (
            urljoin(resp.url, location) if not location.startswith("http") else location
        )
        print(f"[SSO] → {resp.status_code}: {next_url}")
        resp = session.get(next_url, timeout=30, allow_redirects=False)
        redirect_count += 1

    save_cookies(session)
    final_url = resp.url or ""
    if "id.cpu.edu.cn" in final_url:
        # 还在CAS页面，可能登录失败
        print(f"[SSO] 登录可能失败，仍在CAS页面: {final_url}")
        error_match = re.search(
            r'<span[^>]*class="[^"]*error[^"]*"[^>]*>(.*?)</span>', resp.text
        )
        if error_match:
            print(f"[SSO] 错误信息: {error_match.group(1)}")
        error_match2 = re.search(
            r'<div[^>]*id="msg"[^>]*>(.*?)</div>', resp.text, re.DOTALL
        )
        if error_match2:
            print(f"[SSO] 消息: {error_match2.group(1).strip()}")
        return False

    print(f"[SSO] 登录后最终到达: {final_url}")
    return True


# --- 主流程 ---
def main() -> None:
    session = create_session()

    # 第一步：尝试用已有Cookie访问
    print("=" * 60)
    print("[步骤1] 尝试使用已有Cookie访问...")
    resp = session.get(TARGET_URL, timeout=30, allow_redirects=True)
    log_redirects(resp)

    # 检查是否被重定向到了CAS登录页（说明Cookie已过期或不存在）
    needs_login = resp.status_code == 401

    if needs_login:
        print("[INFO] Cookie无效或已过期，需要登录")
        print(f"[INFO] 用户请访问: {SSO_LOGIN_URL}")

        username = input("请输入用户名: ").strip()
        if not username:
            print("[ERROR] 用户名为空，退出")
            return
        password = input("请输入密码: ").strip()
        if not password:
            print("[ERROR] 密码为空，退出")
            return

        # 重新创建session（清除旧cookie）
        session = create_session()
        session.cookies.clear()

        if not sso_login(session, username, password):
            print("\n[ERROR] SSO登录失败，请检查用户名密码或手动访问网页")
            return

        # 登录成功后再次尝试访问目标URL
        print("\n[步骤2] 登录后再次访问目标URL...")
        resp = session.get(TARGET_URL, timeout=30, allow_redirects=True)
        log_redirects(resp)
        save_cookies(session)

    # 检查最终结果
    try:
        resp.raise_for_status()
    except requests.HTTPError as e:
        print(f"\n[HTTP错误] {e}")
        print(f"  最终URL: {resp.url}")
        print(f"  状态码: {resp.status_code}")
        print(f"  响应内容(前500字符):\n{resp.text[:500]}")
        return

    resp.encoding = resp.apparent_encoding
    print(f"\n[OK] 状态码: {resp.status_code}")
    print(f"[OK] 最终URL: {resp.url}")
    print(f"[OK] 内容长度: {len(resp.text)} 字符")

    # 保存网页内容到文件
    try:
        OUTPUT_FILE.write_text(resp.text, encoding="utf-8")
        print(f"[OK] 网页内容已保存到: {OUTPUT_FILE}")
    except OSError as e:
        print(f"[WARN] 文件保存失败: {e}")
        print("=" * 60)
        print(resp.text)


if __name__ == "__main__":
    main()
