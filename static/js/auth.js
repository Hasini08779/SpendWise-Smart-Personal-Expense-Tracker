(() => {
  const root = document.documentElement;
  const storedTheme = window.localStorage.getItem("finsight-theme");
  const prefersDark = window.matchMedia?.("(prefers-color-scheme: dark)").matches;
  const initialTheme = storedTheme || (prefersDark ? "dark" : "light");
  const themeOptions = document.querySelectorAll("[data-theme-choice]");

  const applyTheme = (theme) => {
    root.dataset.theme = theme;
    themeOptions.forEach((option) => {
      const selected = option.dataset.themeChoice === theme;
      option.setAttribute("aria-pressed", String(selected));
      option.setAttribute("aria-label", `Use ${option.dataset.themeChoice} mode`);
    });
  };

  applyTheme(initialTheme);
  themeOptions.forEach((option) => {
    option.addEventListener("click", () => {
      const selectedTheme = option.dataset.themeChoice;
      window.localStorage.setItem("finsight-theme", selectedTheme);
      applyTheme(selectedTheme);
    });
  });

  document.querySelectorAll("[data-password-target]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.passwordTarget);
      if (!input) return;
      const reveal = input.type === "password";
      input.type = reveal ? "text" : "password";
      button.classList.toggle("is-visible", reveal);
      button.setAttribute("aria-pressed", String(reveal));
      button.setAttribute("aria-label", reveal ? "Hide password" : "Show password");
    });
  });
})();
