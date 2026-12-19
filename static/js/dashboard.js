(() => {
  const sidebar = document.getElementById("sidebar");
  const backdrop = document.getElementById("mobile-backdrop");
  const menu = document.getElementById("mobile-menu");
  const closeMenu = () => {
    sidebar?.classList.remove("is-open");
    backdrop?.classList.remove("is-visible");
    document.body.classList.remove("menu-open");
    menu?.setAttribute("aria-expanded", "false");
    menu?.setAttribute("aria-label", "Open navigation");
  };
  const openMenu = () => {
    sidebar?.classList.add("is-open");
    backdrop?.classList.add("is-visible");
    document.body.classList.add("menu-open");
    menu?.setAttribute("aria-expanded", "true");
    menu?.setAttribute("aria-label", "Close navigation");
  };
  menu?.setAttribute("aria-expanded", "false");
  menu?.setAttribute("aria-controls", "sidebar");
  menu?.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (sidebar?.classList.contains("is-open")) closeMenu();
    else openMenu();
  });
  backdrop?.addEventListener("click", closeMenu);
  sidebar?.querySelectorAll(".side-link").forEach((link) => link.addEventListener("click", closeMenu));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeMenu();
  });
  window.addEventListener("resize", () => {
    if (window.innerWidth > 900) closeMenu();
  });

  const desktopMedia = window.matchMedia("(min-width: 901px)");
  desktopMedia.addEventListener?.("change", (event) => {
    if (event.matches) closeMenu();
  });

  const addDock = document.querySelector(".quick-add-dock");
  document.querySelectorAll('a[href="#quick-add"]').forEach((link) => {
    link.addEventListener("click", (event) => {
      if (!addDock) return;
      event.preventDefault();
      addDock.open = true;
      addDock.querySelector('input:not([type="hidden"]),select')?.focus({ preventScroll: true });
    });
  });
  document.querySelectorAll("[data-edit-target]").forEach((button) => {
    button.addEventListener("click", () => {
      const row = document.getElementById(button.dataset.editTarget);
      if (!row) return;
      row.hidden = !row.hidden;
      document.querySelectorAll(`[data-edit-target="${button.dataset.editTarget}"]`).forEach((control) => {
        if (control.matches(".row-action--edit")) {
          control.setAttribute("aria-expanded", String(!row.hidden));
        }
      });
    });
  });
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });
  document.addEventListener("click", (event) => {
    if (addDock?.open && !addDock.contains(event.target) && !event.target.closest('a[href="#quick-add"]')) {
      addDock.open = false;
    }
  });

  const notification = document.getElementById("notification-pop");
  document.querySelector("[data-notification-toggle]")?.addEventListener("click", () => {
    if (notification) notification.hidden = !notification.hidden;
  });

  document.querySelectorAll(".toast").forEach((toast) => {
    window.setTimeout(() => {
      toast.classList.add("toast--leaving");
      window.setTimeout(() => toast.remove(), 260);
    }, 4200);
  });

  document.querySelectorAll(".expense-form").forEach((form) => {
    form.addEventListener("submit", () => {
      const description = form.elements.namedItem("description");
      const merchant = form.elements.namedItem("merchant");
      const paymentMethod = form.elements.namedItem("payment_method");
      if (description && !description.value.trim()) description.value = "Expense";
      if (merchant && !merchant.value.trim()) merchant.value = "Not specified";
      if (paymentMethod && !paymentMethod.value && paymentMethod.options.length) {
        paymentMethod.value = paymentMethod.options[0].value;
      }
    });
  });
  document.querySelectorAll("[data-budget-category]").forEach((button) => {
    button.addEventListener("click", () => {
      const category = document.getElementById("budget-category");
      const amount = document.getElementById("budget-amount");
      const title = document.getElementById("budget-form-title");
      const submit = document.getElementById("budget-submit");
      if (category) category.value = button.dataset.budgetCategory;
      if (amount) {
        amount.value = button.dataset.budgetAmount || "";
        amount.focus();
      }
      if (title) title.textContent = `Edit ${button.dataset.budgetCategory} budget`;
      if (submit) submit.textContent = "Update budget";
      document.getElementById("budget-setup")?.scrollIntoView({ behavior: "smooth", block: "start" });
    });
  });
  const themeRoot = document.documentElement;
  const themeOptions = document.querySelectorAll("[data-theme-choice]");
  const savedTheme = localStorage.getItem("finsight-theme");
  const initialTheme = savedTheme === "dark" || savedTheme === "light" ? savedTheme : (themeRoot.dataset.theme || "light");

  const applyTheme = (theme) => {
    themeRoot.dataset.theme = theme;
    themeOptions.forEach((option) => {
      const selected = option.dataset.themeChoice === theme;
      option.setAttribute("aria-pressed", String(selected));
      option.classList.toggle("is-active", selected);
    });
    const currentTheme = document.getElementById("settings-current-theme");
    if (currentTheme) currentTheme.textContent = theme === "dark" ? "Dark" : "Light";
  };

  applyTheme(initialTheme);
  themeOptions.forEach((option) => {
    option.addEventListener("click", () => {
      const theme = option.dataset.themeChoice;
      if (theme !== "light" && theme !== "dark") return;
      applyTheme(theme);
      localStorage.setItem("finsight-theme", theme);
    });
  });
})();
