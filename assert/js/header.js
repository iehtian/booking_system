import Swal from "sweetalert2"

// 新版引导弹窗：目标站点与反馈站点
const SZG_URL = "https://szg.cpulab.cn/"
const FEEDBACK_URL = "https://feedback.cpulab.cn/"
const SZG_NOTICE_STORAGE_KEY = "szgNoticeShown"

// 供 index.js 等待：引导弹窗关闭后再弹公告，避免两个弹窗叠加
let resolveSzgNotice
export const szgNoticeClosed = new Promise((resolve) => {
  resolveSzgNotice = resolve
})

function computeHomeUrl() {
  const { pathname } = window.location
  if (pathname.includes("/pages/")) {
    const base = pathname.split("/pages/")[0]
    return base.endsWith("/") ? base + "index.html" : base + "/index.html"
  }
  const lastSlash = pathname.lastIndexOf("/")
  const dir = lastSlash >= 0 ? pathname.slice(0, lastSlash + 1) : "/"
  return dir + "index.html"
}

function wireLogoNavigation() {
  const logo = document.querySelector("header.navbar .logo")
  if (!logo) return

  logo.setAttribute("role", "link")
  logo.setAttribute("tabindex", "0")
  logo.setAttribute("title", "返回首页")

  const goHome = (ev) => {
    ev.preventDefault?.()
    const url = computeHomeUrl()
    window.location.href = url
  }

  logo.addEventListener("click", goHome)
  logo.addEventListener("keydown", (ev) => {
    if (ev.key === "Enter" || ev.key === " ") {
      goHome(ev)
    }
  })
}

function synchronizeNavHeightVar() {
  const header = document.querySelector("header.navbar")
  if (!header) return

  const apply = () => {
    const h = Math.round(header.getBoundingClientRect().height)
    if (h > 0) {
      document.documentElement.style.setProperty("--nav-h", `${h}px`)
    }
  }

  // 初次应用
  apply()
  // 窗口尺寸或缩放变化时也更新一次
  window.addEventListener("resize", apply)
}

// 构建时注入的维护模式配置（在 vite.config.mjs 中定义）
const MAINTENANCE = __MAINTENANCE__ === true

function checkMaintenance() {
  if (MAINTENANCE) {
    document.body.innerHTML = `
      <div style="
        display: flex;
        justify-content: center;
        align-items: center;
        height: 100vh;
        background: #f5f5f5;
      ">
        <div style="
          text-align: center;
          padding: 40px;
        ">
          <h1 style="color: #e74c3c; font-size: 32px; margin-bottom: 20px;">
            正在更新，暂不可用
          </h1>
          <p style="color: #666; font-size: 18px;">
            系统正在维护中，请稍后再试...
          </p>
        </div>
      </div>
    `
  }
  return Promise.resolve()
}

// 新版引导弹窗：每个会话弹一次，可关闭但不可永久静音
async function showSzgNotice() {
  // 维护模式下 checkMaintenance 已整体替换 body，不再弹
  if (MAINTENANCE) return resolveSzgNotice()

  // 先写标记再弹：点“前往新版”后回退到本站不会二次弹出
  try {
    if (sessionStorage.getItem(SZG_NOTICE_STORAGE_KEY)) {
      return resolveSzgNotice()
    }
    sessionStorage.setItem(SZG_NOTICE_STORAGE_KEY, "1")
  } catch (err) {
    console.warn("sessionStorage 不可用，本次仍弹出：", err)
  }

  const result = await Swal.fire({
    title: "新版实验平台已上线",
    html: `
      新版地址：<a href="${SZG_URL}">${SZG_URL}</a>
      <br /><br />
      目前仅适配移动端，推荐使用手机访问。
      <br /><br />
      有任何问题或建议，欢迎在
      <a href="${FEEDBACK_URL}" target="_blank" rel="noopener">${FEEDBACK_URL}</a>
      反馈。
    `,
    showCancelButton: true,
    confirmButtonText: "前往新版",
    cancelButtonText: "继续使用旧版",
  })

  // 前往新版 / 继续使用旧版 / ESC / 点遮罩 —— 四条路径都会走到这里
  resolveSzgNotice()
  if (result.isConfirmed) {
    window.location.href = SZG_URL
  }
}

function wireUserMenu() {
  const menu = document.querySelector(".user-menu")
  const trigger = menu?.querySelector(".user-menu-trigger")
  const panel = document.querySelector(".user-menu-panel")
  if (!menu || !panel) return

  const canHover = window.matchMedia(
    "(hover: hover) and (pointer: fine)"
  ).matches

  const syncExpanded = () => {
    const isExpanded =
      menu.classList.contains("is-pinned") ||
      (canHover && menu.matches(":hover"))
    trigger?.setAttribute("aria-expanded", isExpanded ? "true" : "false")
  }

  trigger?.addEventListener("click", () => {
    const isPinned = menu.classList.toggle("is-pinned")
    if (!isPinned) {
      trigger.blur()
    }
    syncExpanded()
  })

  if (canHover) {
    menu.addEventListener("mouseenter", syncExpanded)
    menu.addEventListener("mouseleave", syncExpanded)
  }

  menu.addEventListener("keydown", (ev) => {
    if (ev.key === "Escape") {
      menu.classList.remove("is-pinned")
      syncExpanded()
      trigger?.focus()
    }
  })

  document.addEventListener("click", (ev) => {
    if (!menu.contains(ev.target)) {
      menu.classList.remove("is-pinned")
      syncExpanded()
    }
  })

  syncExpanded()
}

document.addEventListener("DOMContentLoaded", async () => {
  const header = document.querySelector("header.navbar")
  if (!header) {
    console.warn("header.navbar not found; header behaviors skipped.")
    // 仍要放行，否则 index.js 里 await szgNoticeClosed 会永久挂起
    resolveSzgNotice()
    return
  }

  await checkMaintenance().catch(console.error)
  showSzgNotice().catch((err) => {
    console.error(err)
    resolveSzgNotice()
  })
  wireLogoNavigation()
  wireUserMenu()
  synchronizeNavHeightVar()
})
