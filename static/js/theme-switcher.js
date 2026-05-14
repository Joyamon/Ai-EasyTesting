(function () {
  const storageKey = "easytesting-theme";
  const defaultTheme = "light";
  const themes = {
    light: { icon: "bi-sun", label: "浅色" },
    dark: { icon: "bi-moon-stars", label: "深色" },
    slate: { icon: "bi-circle-half", label: "蓝灰" },
  };

  function getStoredTheme() {
    try {
      return localStorage.getItem(storageKey);
    } catch (error) {
      return null;
    }
  }

  function storeTheme(theme) {
    try {
      localStorage.setItem(storageKey, theme);
    } catch (error) {
      // Ignore storage failures in private browsing or restricted contexts.
    }
  }

  function normalizeTheme(theme) {
    return Object.prototype.hasOwnProperty.call(themes, theme) ? theme : defaultTheme;
  }

  function applyTheme(theme, persist) {
    const nextTheme = normalizeTheme(theme);
    document.documentElement.setAttribute("data-theme", nextTheme);
    document.documentElement.style.colorScheme = nextTheme === "dark" ? "dark" : "light";
    if (persist) {
      storeTheme(nextTheme);
    }
    syncControls(nextTheme);
  }

  function syncControls(theme) {
    const config = themes[theme] || themes[defaultTheme];
    document.querySelectorAll("[data-theme-current-label]").forEach((el) => {
      el.textContent = config.label;
    });
    document.querySelectorAll("[data-theme-current-icon]").forEach((el) => {
      el.className = `bi ${config.icon}`;
    });
    document.querySelectorAll("[data-theme-value]").forEach((el) => {
      const active = el.getAttribute("data-theme-value") === theme;
      el.classList.toggle("active", active);
      el.setAttribute("aria-pressed", active ? "true" : "false");
    });
  }

  function bindControls() {
    document.querySelectorAll("[data-theme-value]").forEach((el) => {
      el.addEventListener("click", (event) => {
        event.preventDefault();
        applyTheme(el.getAttribute("data-theme-value"), true);
      });
    });
    syncControls(normalizeTheme(document.documentElement.getAttribute("data-theme")));
  }

  applyTheme(getStoredTheme(), false);

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", bindControls);
  } else {
    bindControls();
  }

  window.EasyTestingTheme = {
    apply: (theme) => applyTheme(theme, true),
    current: () => normalizeTheme(document.documentElement.getAttribute("data-theme")),
  };
})();
