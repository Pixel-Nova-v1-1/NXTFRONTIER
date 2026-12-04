(() => {
  const burger = document.querySelector(".burger");
  const overlay = document.getElementById("mobile-menu");
  const menuLinks = document.querySelectorAll(".menu-link, .menu-sign-in");

  function setMenuOpen(open) {
    if (!burger || !overlay) return;
    burger.setAttribute("aria-expanded", String(open));
    overlay.hidden = !open;
    document.body.classList.toggle("menu-open", open);
  }

  if (burger && overlay) {
    burger.addEventListener("click", () => {
      const isOpen = burger.getAttribute("aria-expanded") === "true";
      setMenuOpen(!isOpen);
    });

    overlay.addEventListener("click", (event) => {
      if (event.target === overlay) {
        setMenuOpen(false);
      }
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && !overlay.hidden) {
        setMenuOpen(false);
      }
    });

    menuLinks.forEach((link) => {
      link.addEventListener("click", () => setMenuOpen(false));
    });

    window.addEventListener("resize", () => {
      if (window.innerWidth > 720 && !overlay.hidden) {
        setMenuOpen(false);
      }
    });
  }

  // Stats count-up
  const statValues = document.querySelectorAll(".stat-value[data-target]");
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function formatValue(val, decimals, suffix) {
    return `${val.toFixed(decimals)}${suffix}`;
  }

  function animateStat(el, index) {
    const target = parseFloat(el.dataset.target || "0");
    const suffix = el.dataset.suffix || "";
    const decimals = parseInt(el.dataset.decimals || "0", 10);

    if (reduceMotion) {
      el.textContent = formatValue(target, decimals, suffix);
      return;
    }

    const duration = 1500 + index * 80;
    const startOffset = 480 + index * 90;
    let startTime = null;

    function tick(now) {
      if (startTime === null) startTime = now;
      const elapsed = now - startTime - startOffset;
      if (elapsed < 0) {
        requestAnimationFrame(tick);
        return;
      }
      const t = Math.min(1, elapsed / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      el.textContent = formatValue(target * eased, decimals, suffix);
      if (t < 1) {
        requestAnimationFrame(tick);
      } else {
        el.textContent = formatValue(target, decimals, suffix);
      }
    }

    requestAnimationFrame(tick);
  }

  if (statValues.length > 0) {
    const statsContainer = document.querySelector(".stats");
    let triggered = false;

    const triggerAll = () => {
      if (triggered) return;
      triggered = true;
      statValues.forEach((el, idx) => animateStat(el, idx));
    };

    if ("IntersectionObserver" in window && statsContainer) {
      const observer = new IntersectionObserver(
        (entries) => {
          if (entries.some((entry) => entry.isIntersecting)) {
            triggerAll();
            observer.disconnect();
          }
        },
        { threshold: 0.25 }
      );
      observer.observe(statsContainer);
    } else {
      triggerAll();
    }
  }
})();
