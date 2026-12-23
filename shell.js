"use strict";
(() => {
  const sections = {
    overview: "Проекты", gateway: "JARVIS Gateway", watch: "JARVIS Watch", decisions: "Центр решений", setup: "Установка", telegram: "Telegram", agents: "Исполнители",
    deck: "Устройства", runs: "Журнал", workflow: "Система",
    efficiency: "Система", dify: "Система", resources: "Журнал"
  };
  const pages = {efficiency: "system", dify: "system", workflow: "system", resources: "runs", deck: "devices"};
  const pageFor = (hash) => pages[hash] || hash;
  const el = id => document.getElementById(id);
  function route() {
    const raw = location.hash.slice(1) || "overview";
    const target = Object.hasOwn(sections, raw) ? raw : "overview";
    const page = pageFor(target);
    document.body.dataset.page = page;
    document.querySelectorAll(".view-section").forEach(section => {
      let visible = section.dataset.view === page;
      if (visible && page === "system") {
        const pane = ["workflow", "efficiency", "dify"].includes(target) ? target : "workflow";
        if (section.matches(".system-tools, .efficiency-panel")) visible = pane === "efficiency";
        else if (section.id === "dify") visible = pane === "dify";
        else if (section.id === "workflow" || section.classList.contains("metrics")) visible = pane === "workflow";
      }
      section.classList.toggle("is-view-hidden", !visible);
    });
    document.querySelectorAll(".system-tabs a").forEach(link => {
      if (link.dataset.pane === target) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    el("shell-title").textContent = sections[target];
    document.querySelectorAll(".sidebar nav a").forEach(link => {
      const active = pageFor(link.hash.slice(1)) === page;
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    });
    window.scrollTo({top: 0, behavior: "instant"});
    if (target === "resources") {
      requestAnimationFrame(() => el(target)?.scrollIntoView({block: "start"}));
    }
    if (page === "system") requestAnimationFrame(() => {
      if (typeof fitGraph === "function") fitGraph();
    });
  }
  function clock() {
    el("shell-clock").textContent = new Intl.DateTimeFormat("ru", {
      timeZone: "Europe/Kyiv", hour: "2-digit", minute: "2-digit", hour12: false
    }).format(new Date()) + " · KYIV";
  }
  window.addEventListener("hashchange", route);
  route(); clock();
  setInterval(clock, 15000);
})();
