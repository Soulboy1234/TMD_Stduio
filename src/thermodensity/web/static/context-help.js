/* One text-only surface outside the independently scrolling panels. Each button
   keeps its own accessible description, even before the first preview. */
(() => {
  "use strict";
  const tip = document.getElementById("context-help");
  let active = null;
  let pinned = false;
  let timer;

  const visibility = new IntersectionObserver(entries => {
    if (entries.some(entry => entry.target === active && !entry.isIntersecting)) close();
  });

  function close() {
    clearTimeout(timer);
    visibility.disconnect();
    active?.setAttribute("aria-pressed", "false");
    active = null;
    pinned = false;
    tip.hidden = true;
  }

  function position() {
    if (!active) return;
    const rect = active.getBoundingClientRect();
    const margin = 10, gap = 4;
    const above = rect.top - gap - margin, below = innerHeight - rect.bottom - gap - margin;
    tip.style.maxHeight = Math.max(above, below) + "px";
    // Most triggers sit just above an input. Leave that input visible when possible.
    const x = rect.left + rect.width / 2 - 28;
    const y = above >= tip.offsetHeight || above >= below
      ? rect.top - gap - tip.offsetHeight : rect.bottom + gap;
    tip.style.left = Math.max(margin, Math.min(x, innerWidth - tip.offsetWidth - margin)) + "px";
    tip.style.top = y + "px";
  }

  function show(button, pin = false) {
    close();
    if (!button.getClientRects().length) return;
    const text = button.getAttribute("aria-describedby").split(/\s+/)
      .map(id => document.getElementById(id)?.textContent.trim()).filter(Boolean).join("\n\n");
    if (!text) return;
    active = button;
    pinned = pin;
    button.setAttribute("aria-pressed", String(pin));
    tip.textContent = text;
    tip.hidden = false;
    tip.scrollTop = 0;
    position();
    visibility.observe(button);
  }

  // Allow the pointer to cross the small gap and select or scroll the text.
  document.addEventListener("pointerover", event => {
    if (event.pointerType === "touch" || pinned) return;
    if (tip.contains(event.target)) {
      clearTimeout(timer);
    } else if (event.target.matches(".help-trigger")) {
      clearTimeout(timer);
      if (event.target !== active) timer = setTimeout(() => show(event.target), 250);
    }
  });
  document.addEventListener("pointerout", event => {
    if (event.pointerType === "touch" || pinned) return;
    if (!event.target.matches(".help-trigger") && !tip.contains(event.target)) return;
    clearTimeout(timer);
    if (active && !active.matches(":focus-visible")) timer = setTimeout(close, 200);
  });
  document.addEventListener("focusin", event => {
    if (event.target.matches(".help-trigger:focus-visible")) show(event.target);
    else if (event.target !== active && !tip.contains(event.target)) close();
  });
  document.addEventListener("focusout", event => {
    if (event.target === active && !pinned && !tip.matches(":hover")) close();
  });
  document.addEventListener("pointerdown", event => {
    if (event.target !== active && !tip.contains(event.target)) close();
  }, true);
  document.addEventListener("click", event => {
    if (!event.target.matches(".help-trigger")) return;
    if (event.target === active && pinned) close();
    else show(event.target, true);
  });
  document.addEventListener("keydown", event => {
    if (event.key === "Escape") {
      if (active) event.stopPropagation();
      close();
    } else if (event.target === active && tip.scrollHeight > tip.clientHeight
        && ["PageUp", "PageDown"].includes(event.key)) {
      event.preventDefault();
      tip.scrollTop += (event.key === "PageUp" ? -1 : 1) * tip.clientHeight * 0.85;
    }
  }, true);
  document.addEventListener("scroll", position, true);
  window.addEventListener("resize", position);
  window.addEventListener("blur", close);
})();
