(() => {
  const panels = new Map(Array.from(document.querySelectorAll(".table-panel"), (panel) => [
    panel.id,
    {
      panel,
      rows: Array.from(panel.querySelectorAll(".record")),
      sort: null,
    },
  ]));
  const tabs = Array.from(document.querySelectorAll("[data-tab]"));
  const plotDecks = document.querySelectorAll("[data-plots]");
  const toolbar = document.querySelector("#toolbar");
  const search = document.querySelector("#model-search");
  const status = document.querySelector("#status-filter");
  const mode = document.querySelector("#mode-filter");
  const modeLabel = document.querySelector("#mode-label");
  const mobileSort = document.querySelector("#sort-mobile");
  const clear = document.querySelector("#reset-filters");
  const count = document.querySelector("#row-count");
  const empty = document.querySelector("#no-results");
  const language = document.documentElement.lang;
  const collator = new Intl.Collator(language, { numeric: true });
  const normalize = (value) => value.normalize("NFKC").toLocaleLowerCase(language).trim();
  let active = "generation";

  function applyFilters() {
    const tokens = normalize(search.value).split(/\s+/).filter(Boolean);
    const statusValue = status.value;
    const modeValue = modeLabel.hidden ? "" : mode.value;
    const view = panels.get(active);
    let visible = 0;

    for (const row of view.rows) {
      const rowText = normalize(row.dataset.search);
      const show = (!statusValue || row.dataset.status === statusValue)
        && (!modeValue || row.dataset.mode === modeValue)
        && tokens.every((token) => rowText.includes(token));
      const details = row.nextElementSibling;
      const button = row.querySelector(".model-toggle");
      row.hidden = !show;
      details.hidden = !show || button.getAttribute("aria-expanded") !== "true";
      visible += Number(show);
    }

    clear.hidden = tokens.length === 0 && !statusValue && !modeValue;
    empty.hidden = visible > 0;
    count.textContent = visible + " / " + view.rows.length;
  }

  function setMobileOptions(view) {
    const options = [new Option(mobileSort.dataset.defaultLabel, "")];
    for (const button of view.panel.querySelectorAll(".sort-button")) {
      const column = button.dataset.column;
      if (!["model", "warm", "tps", "ttft", "ratio", "loading", "ram", "vram", "weights", "total"].includes(column)) {
        continue;
      }
      const label = button.textContent;
      options.push(new Option(label + " ↑", column + ":ascending"));
      options.push(new Option(label + " ↓", column + ":descending"));
    }
    mobileSort.replaceChildren(...options);
    mobileSort.value = view.sort ? view.sort.column + ":" + view.sort.direction : "";
  }

  function activate(id) {
    if (!panels.has(id)) return;
    active = id;
    for (const [key, view] of panels) view.panel.hidden = key !== id;
    for (const deck of plotDecks) deck.hidden = deck.dataset.plots !== id;
    for (const tab of tabs) {
      if (tab.dataset.tab === id) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    }
    modeLabel.hidden = id !== "generation" && id !== "editing";
    setMobileOptions(panels.get(active));
    applyFilters();
  }

  function sortRows(column, direction) {
    const view = panels.get(active);
    const table = view.panel.querySelector("table");
    const header = column && table.querySelector(".col-" + column);
    const ordered = view.rows.slice();

    for (const cell of table.querySelectorAll("th[aria-sort]")) cell.removeAttribute("aria-sort");

    if (header) {
      header.setAttribute("aria-sort", direction);
      const factor = direction === "ascending" ? 1 : -1;
      const numeric = header.dataset.kind === "num";
      ordered.sort((left, right) => {
        const a = left.querySelector(".col-" + column).dataset.value;
        const b = right.querySelector(".col-" + column).dataset.value;
        if (a === "" || b === "") return Number(a === "") - Number(b === "");
        return factor * (numeric ? Number(a) - Number(b) : collator.compare(a, b));
      });
    }

    const fragment = document.createDocumentFragment();
    const focused = document.activeElement;
    const restoreFocus = focused instanceof HTMLElement && focused.closest("tbody") === table.tBodies[0];
    for (const row of ordered) {
      const details = document.getElementById("detail-" + row.id);
      fragment.append(row, details);
    }
    table.tBodies[0].append(fragment);
    if (restoreFocus) focused.focus({ preventScroll: true });
    view.sort = header ? { column, direction } : null;
    setMobileOptions(view);
  }

  function resetFilters() {
    search.value = "";
    status.value = "";
    mode.value = "";
    applyFilters();
    search.focus();
  }

  function openRow(row) {
    const view = row.closest(".table-panel");
    activate(view.id);
    if (row.hidden) resetFilters();
    const button = row.querySelector(".model-toggle");
    button.setAttribute("aria-expanded", "true");
    row.nextElementSibling.hidden = false;
    row.scrollIntoView({ block: "start" });
    button.focus({ preventScroll: true });
  }

  document.addEventListener("click", (event) => {
    const rowLink = event.target.closest("[data-row]");
    const navLink = event.target.closest("[data-tab], [data-jump]");
    const plainClick = event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
    if (rowLink && plainClick) {
      event.preventDefault();
      const id = rowLink.dataset.row;
      if (location.hash !== "#" + id) history.pushState(null, "", "#" + id);
      openRow(document.getElementById(id));
      return;
    }
    if (navLink && plainClick) {
      event.preventDefault();
      const section = navLink.dataset.tab || navLink.dataset.jump;
      activate(section);
      if (location.hash !== "#" + section) history.pushState(null, "", "#" + section);
      if (navLink.dataset.jump) document.querySelector("#tables").scrollIntoView();
      return;
    }

    const modelButton = event.target.closest(".model-toggle");
    if (modelButton) {
      const details = document.getElementById(modelButton.getAttribute("aria-controls"));
      const opening = modelButton.getAttribute("aria-expanded") !== "true";
      modelButton.setAttribute("aria-expanded", String(opening));
      details.hidden = !opening;
      return;
    }

    const sortButton = event.target.closest(".sort-button");
    if (sortButton) {
      const column = sortButton.dataset.column;
      const header = sortButton.parentElement;
      const current = header.getAttribute("aria-sort");
      const descendingFirst = ["tps", "ratio"].includes(column);
      const direction = current
        ? (current === "ascending" ? "descending" : "ascending")
        : (descendingFirst ? "descending" : "ascending");
      sortRows(column, direction);
    }
  });

  mobileSort.addEventListener("change", () => {
    const [column, direction] = mobileSort.value.split(":");
    sortRows(column, direction);
  });
  search.addEventListener("input", applyFilters);
  status.addEventListener("change", applyFilters);
  mode.addEventListener("change", applyFilters);
  clear.addEventListener("click", resetFilters);
  document.querySelector("#reset-empty").addEventListener("click", resetFilters);

  function syncHash() {
    const id = location.hash.slice(1);
    const row = document.getElementById(id);
    if (!id || panels.has(id)) activate(id || "generation");
    else if (row?.classList.contains("record")) openRow(row);
  }

  window.addEventListener("popstate", syncHash);
  window.addEventListener("hashchange", syncHash);
  document.documentElement.classList.add("has-js");
  toolbar.hidden = false;
  activate("generation");
  syncHash();
})();
