(function () {
  const enabledKey = "easytesting-cursor-sprite-enabled";
  const coarsePointer = window.matchMedia && window.matchMedia("(pointer: coarse)").matches;
  const reduceMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (coarsePointer || reduceMotion) {
    return;
  }

  try {
    if (localStorage.getItem(enabledKey) === "false") {
      return;
    }
  } catch (error) {
    // Continue when storage is unavailable.
  }

  const interactiveSelector = [
    "a",
    "button",
    "input",
    "textarea",
    "select",
    "[role='button']",
    ".btn",
    ".nav-link",
    ".dropdown-item",
    ".form-check-input",
  ].join(",");

  let sprite;
  let currentX = -120;
  let currentY = -120;
  let targetX = currentX;
  let targetY = currentY;
  let lastMoveAt = Date.now();
  let visible = false;
  let rafId = 0;
  let pressTimer = 0;

  function clamp(value, min, max) {
    return Math.min(Math.max(value, min), max);
  }

  function createSprite() {
    const el = document.createElement("div");
    el.className = "cursor-sprite";
    el.setAttribute("aria-hidden", "true");
    el.innerHTML = [
      '<span class="cursor-sprite__halo"></span>',
      '<span class="cursor-sprite__wing cursor-sprite__wing-left"></span>',
      '<span class="cursor-sprite__wing cursor-sprite__wing-right"></span>',
      '<span class="cursor-sprite__body"><i class="bi bi-stars"></i></span>',
      '<span class="cursor-sprite__spark cursor-sprite__spark-one"></span>',
      '<span class="cursor-sprite__spark cursor-sprite__spark-two"></span>',
      '<span class="cursor-sprite__spark cursor-sprite__spark-three"></span>',
    ].join("");
    document.body.appendChild(el);
    return el;
  }

  function moveTarget(clientX, clientY, eventTarget) {
    const offsetX = 18;
    const offsetY = 20;
    targetX = clamp(clientX + offsetX, 10, window.innerWidth - 58);
    targetY = clamp(clientY + offsetY, 58, window.innerHeight - 62);
    lastMoveAt = Date.now();

    if (!visible) {
      visible = true;
      currentX = targetX;
      currentY = targetY;
      sprite.classList.add("is-visible");
    }

    const isInteractive = Boolean(eventTarget && eventTarget.closest && eventTarget.closest(interactiveSelector));
    sprite.classList.toggle("is-focused", isInteractive);
    sprite.classList.remove("is-idle");
  }

  function animate() {
    currentX += (targetX - currentX) * 0.16;
    currentY += (targetY - currentY) * 0.16;

    const tilt = clamp((targetX - currentX) * 0.12, -10, 10);
    sprite.style.setProperty("--sprite-tilt", `${tilt.toFixed(2)}deg`);
    sprite.style.transform = `translate3d(${currentX.toFixed(2)}px, ${currentY.toFixed(2)}px, 0) rotate(var(--sprite-tilt))`;

    if (visible && Date.now() - lastMoveAt > 2800) {
      sprite.classList.add("is-idle");
    }

    rafId = window.requestAnimationFrame(animate);
  }

  function bindEvents() {
    document.addEventListener(
      "pointermove",
      (event) => {
        if (event.pointerType && event.pointerType !== "mouse") {
          return;
        }
        moveTarget(event.clientX, event.clientY, event.target);
      },
      { passive: true }
    );

    document.addEventListener(
      "pointerdown",
      (event) => {
        if (!visible || (event.pointerType && event.pointerType !== "mouse")) {
          return;
        }
        window.clearTimeout(pressTimer);
        sprite.classList.add("is-pressing");
        pressTimer = window.setTimeout(() => {
          sprite.classList.remove("is-pressing");
        }, 180);
      },
      { passive: true }
    );

    window.addEventListener(
      "blur",
      () => {
        sprite.classList.remove("is-focused", "is-pressing");
      },
      { passive: true }
    );

    window.addEventListener(
      "resize",
      () => {
        targetX = clamp(targetX, 10, window.innerWidth - 58);
        targetY = clamp(targetY, 58, window.innerHeight - 62);
      },
      { passive: true }
    );
  }

  function init() {
    if (!document.body || document.querySelector(".cursor-sprite")) {
      return;
    }
    sprite = createSprite();
    bindEvents();
    rafId = window.requestAnimationFrame(animate);

    window.EasyTestingCursorSprite = {
      disable: () => {
        try {
          localStorage.setItem(enabledKey, "false");
        } catch (error) {
          // Ignore storage failures.
        }
        if (rafId) {
          window.cancelAnimationFrame(rafId);
        }
        sprite.remove();
      },
    };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init, { once: true });
  } else {
    init();
  }
})();
