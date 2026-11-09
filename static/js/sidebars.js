/* global bootstrap: false */
(() => {
  'use strict'
  const tooltipTriggerList = Array.from(document.querySelectorAll('[data-bs-toggle="tooltip"]'))
  tooltipTriggerList.forEach(tooltipTriggerEl => {
    new bootstrap.Tooltip(tooltipTriggerEl)
  })

  const sidebarStorageKey = 'easytesting-sidebar-collapsed'
  const sidebar = document.getElementById('sidebarMenu')
  const collapseToggle = document.getElementById('sidebarCollapseToggle')
  const desktopQuery = window.matchMedia('(min-width: 768px)')
  let flyout = null
  let activeFlyoutTrigger = null

  function isSidebarCollapsed() {
    return document.documentElement.classList.contains('sidebar-collapsed') ||
      document.body.classList.contains('sidebar-collapsed')
  }

  function getReadableLabel(element) {
    return element.textContent.trim().replace(/\s+/g, ' ')
  }

  function closeSidebarFlyout() {
    if (!flyout) {
      return
    }

    flyout.hidden = true
    flyout.setAttribute('aria-hidden', 'true')
    flyout.querySelector('.sidebar-flyout-title').textContent = ''
    flyout.querySelector('.sidebar-flyout-list').replaceChildren()

    if (activeFlyoutTrigger) {
      activeFlyoutTrigger.classList.remove('sidebar-flyout-open')
      activeFlyoutTrigger.setAttribute('aria-expanded', 'false')
    }

    activeFlyoutTrigger = null
  }

  function ensureSidebarFlyout() {
    if (flyout) {
      return flyout
    }

    flyout = document.createElement('div')
    flyout.className = 'sidebar-flyout-menu'
    flyout.hidden = true
    flyout.setAttribute('role', 'menu')
    flyout.setAttribute('aria-hidden', 'true')
    flyout.innerHTML = '<div class="sidebar-flyout-title"></div><div class="sidebar-flyout-list"></div>'
    document.body.appendChild(flyout)

    flyout.addEventListener('click', event => {
      if (event.target.closest('a')) {
        closeSidebarFlyout()
      }
    })

    return flyout
  }

  function getFlyoutLinks(collapseEl) {
    return Array.from(collapseEl.querySelectorAll('.nav-link')).filter(link => {
      return link.getAttribute('href') && !link.classList.contains('disabled')
    })
  }

  function positionSidebarFlyout(trigger, flyoutEl) {
    const gap = 8
    const sidebarRect = sidebar.getBoundingClientRect()
    const triggerRect = trigger.getBoundingClientRect()

    flyoutEl.style.visibility = 'hidden'
    flyoutEl.hidden = false
    flyoutEl.style.left = '0px'
    flyoutEl.style.top = '0px'

    const flyoutRect = flyoutEl.getBoundingClientRect()
    const left = Math.min(
      Math.max(sidebarRect.right + gap, gap),
      window.innerWidth - flyoutRect.width - gap
    )
    const maxTop = window.innerHeight - flyoutRect.height - gap
    const top = Math.min(
      Math.max(triggerRect.top, gap),
      Math.max(maxTop, gap)
    )

    flyoutEl.style.left = `${Math.round(left)}px`
    flyoutEl.style.top = `${Math.round(top)}px`
    flyoutEl.style.visibility = ''
  }

  function openSidebarFlyout(trigger) {
    const targetSelector = trigger.getAttribute('data-bs-target')
    const collapseEl = targetSelector ? document.querySelector(targetSelector) : null

    if (!collapseEl) {
      closeSidebarFlyout()
      return
    }

    if (activeFlyoutTrigger === trigger && flyout && !flyout.hidden) {
      closeSidebarFlyout()
      return
    }

    const links = getFlyoutLinks(collapseEl)
    if (!links.length) {
      closeSidebarFlyout()
      return
    }

    closeSidebarFlyout()

    const flyoutEl = ensureSidebarFlyout()
    const titleEl = flyoutEl.querySelector('.sidebar-flyout-title')
    const listEl = flyoutEl.querySelector('.sidebar-flyout-list')
    const label = getReadableLabel(trigger)

    titleEl.textContent = label
    listEl.replaceChildren()

    links.forEach(link => {
      const item = link.cloneNode(true)
      item.removeAttribute('id')
      item.classList.add('sidebar-flyout-link')
      item.setAttribute('role', 'menuitem')
      item.removeAttribute('style')

      const subgroup = link.closest('.sidebar-subgroup')
      const groupLabel = subgroup ? subgroup.querySelector('.sidebar-subgroup-label') : null
      if (groupLabel) {
        const prefix = groupLabel.textContent.trim()
        const icon = item.querySelector('i')
        if (icon) {
          icon.insertAdjacentText('afterend', ` ${prefix}`)
        } else {
          item.insertAdjacentText('afterbegin', `${prefix} `)
        }
        const fullLabel = `${prefix} ${item.textContent.trim()}`
        item.setAttribute('title', fullLabel)
        item.setAttribute('aria-label', fullLabel)
      }

      listEl.appendChild(item)
    })

    activeFlyoutTrigger = trigger
    activeFlyoutTrigger.classList.add('sidebar-flyout-open')
    activeFlyoutTrigger.setAttribute('aria-expanded', 'true')
    flyoutEl.setAttribute('aria-hidden', 'false')
    positionSidebarFlyout(trigger, flyoutEl)
  }

  function setSidebarCollapsed(collapsed, persist = true) {
    document.documentElement.classList.toggle('sidebar-collapsed', collapsed)
    document.body.classList.toggle('sidebar-collapsed', collapsed)
    closeSidebarFlyout()

    if (collapseToggle) {
      collapseToggle.setAttribute('aria-expanded', collapsed ? 'false' : 'true')
      collapseToggle.setAttribute('aria-label', collapsed ? '展开侧边栏' : '收缩侧边栏')
      collapseToggle.setAttribute('title', collapsed ? '展开侧边栏' : '收缩侧边栏')
    }

    if (collapsed && sidebar && window.bootstrap) {
      sidebar.querySelectorAll('.collapse.show').forEach(collapseEl => {
        bootstrap.Collapse.getOrCreateInstance(collapseEl, { toggle: false }).hide()
        const trigger = sidebar.querySelector(`[data-bs-target="#${collapseEl.id}"]`)
        if (trigger) {
          trigger.setAttribute('aria-expanded', 'false')
        }
      })
    }

    if (persist) {
      try {
        localStorage.setItem(sidebarStorageKey, collapsed ? 'true' : 'false')
      } catch (error) {
        // Ignore storage failures.
      }
    }
  }

  function setupSidebarIconLabels() {
    if (!sidebar) {
      return
    }

    sidebar.querySelectorAll('.btn-toggle, .nav-link').forEach(item => {
      const label = item.textContent.trim().replace(/\s+/g, ' ')
      if (label && !item.getAttribute('title')) {
        item.setAttribute('title', label)
      }
      if (label && !item.getAttribute('aria-label')) {
        item.setAttribute('aria-label', label)
      }
      if (item.classList.contains('btn-toggle')) {
        item.setAttribute('aria-haspopup', 'menu')
      }
    })
  }

  function getStoredSidebarState() {
    try {
      return localStorage.getItem(sidebarStorageKey) === 'true'
    } catch (error) {
      return false
    }
  }

  function syncSidebarForViewport() {
    if (desktopQuery.matches) {
      setSidebarCollapsed(getStoredSidebarState(), false)
    } else {
      setSidebarCollapsed(false, false)
    }
  }

  if (collapseToggle) {
    collapseToggle.addEventListener('click', event => {
      event.preventDefault()
      event.stopPropagation()
      if (!desktopQuery.matches) {
        return
      }
      closeSidebarFlyout()
      setSidebarCollapsed(!isSidebarCollapsed())
    })
  }

  if (sidebar) {
    sidebar.querySelectorAll('.btn-toggle').forEach(button => {
      button.addEventListener('click', event => {
        if (!desktopQuery.matches || !isSidebarCollapsed()) {
          return
        }

        event.preventDefault()
        event.stopImmediatePropagation()
        openSidebarFlyout(button)
      })
    })
  }

  document.addEventListener('click', event => {
    if (!flyout || flyout.hidden) {
      return
    }

    if (flyout.contains(event.target) || (sidebar && sidebar.contains(event.target))) {
      return
    }

    closeSidebarFlyout()
  })

  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      closeSidebarFlyout()
    }
  })

  window.addEventListener('resize', closeSidebarFlyout)
  window.addEventListener('scroll', closeSidebarFlyout, true)

  setupSidebarIconLabels()
  syncSidebarForViewport()
  desktopQuery.addEventListener('change', syncSidebarForViewport)
})()
