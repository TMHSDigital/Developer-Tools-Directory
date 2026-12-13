// Browser smoke test for the catalog page (#268): the tools table, search
// with the capability view, stack links, sorting, URL state, old-link
// mapping, row detail, empty state and reset, run against docs/index.html in
// headless Chromium. The page fetches nothing, so a file:// URL behaves like
// GitHub Pages.
//
// Run: npm install --prefix <dir> playwright@<version>; NODE_PATH=<dir>/node_modules
//      npx --prefix <dir> playwright install chromium; node tests/browser/catalog_smoke.cjs
"use strict";

const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("playwright");

const PAGE = pathToFileURL(path.resolve(__dirname, "..", "..", "docs", "index.html")).href;
const failures = [];

function check(cond, message) {
  if (!cond) failures.push(message);
  console.log(`${cond ? "ok  " : "FAIL"} ${message}`);
}

// The table rows a visitor can see, in order.
async function visibleRows(page) {
  if (!(await page.isVisible("#toolsView"))) return [];
  return page.$$eval("#toolRows tr.row", (rows) =>
    rows.filter((r) => !r.hidden).map((r) => ({
      slug: r.dataset.slug,
      kind: r.dataset.kind,
      category: r.dataset.category,
      mcp: Number(r.dataset.mcp),
      hint: (r.querySelector(".match-hint") || {}).textContent || "",
      hintHref: (r.querySelector(".match-hint a") || { getAttribute: () => "" }).getAttribute("href") || "",
    })),
  );
}

// The capability groups (one per tool) in the Capabilities view.
async function capGroups(page) {
  if (!(await page.isVisible("#capsView"))) return [];
  return page.$$eval("#capsView .grp", (groups) =>
    groups.map((g) => ({
      slug: g.dataset.slug,
      names: Array.from(g.querySelectorAll("ul.caps li")).map((li) => li.lastChild.textContent),
      hrefs: Array.from(g.querySelectorAll("ul.caps li a")).map((a) => a.getAttribute("href")),
      install: Array.from(g.querySelectorAll("details.inst pre")).map((p) => p.textContent),
    })),
  );
}

const search = (page) => new URL(page.url()).search;

(async () => {
  // CHROME_PATH lets a local run reuse an already-installed Chromium.
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const errors = [];
  page.on("pageerror", (err) => errors.push(String(err)));

  await page.goto(PAGE);
  const registry = await page.$eval("#registry-data", (el) => JSON.parse(el.textContent));
  const shown = registry.filter((t) => (t.status || "active") !== "archived");
  const homepages = Object.fromEntries(registry.map((t) => [t.slug, t.homepage || ""]));
  let rows = await visibleRows(page);
  check(rows.length === shown.length, `one row per shown tool (${rows.length} of ${shown.length})`);
  check(!(await page.isVisible("#viewTabs")), "no tabs without a query");
  check((await page.$$eval("#toolRows tr.detail", (d) => d.filter((x) => !x.hidden).length)) === 0, "detail rows start closed");

  // Row detail opens in place and carries the install text.
  await page.click("#tool-docker-developer-tools .rowbtn");
  check(await page.isVisible("#detail-docker-developer-tools"), "a row opens its detail");
  const steps = await page.$$eval("#detail-docker-developer-tools .step pre", (p) => p.map((x) => x.textContent));
  check(/^git clone https:\/\/github\.com\/.+ ~\/\.cursor\/plugins\/docker-developer-tools$/.test(steps[0] || ""), "plugin install clones into ~/.cursor/plugins");
  check(steps.length === 2 && JSON.parse(steps[1]).mcpServers, "plugin with an npm companion also gets the MCP config");
  check((await page.getAttribute("#tool-docker-developer-tools .rowbtn", "aria-expanded")) === "true", "aria-expanded follows the detail");

  // Sorting: a numeric column sorts descending first and is in the URL.
  await page.click('th[data-sort="mcp"] button');
  rows = await visibleRows(page);
  check(rows.every((r, i) => i === 0 || rows[i - 1].mcp >= r.mcp), "MCP tools column sorts descending");
  check(search(page) === "?sort=-mcp", "sort writes ?sort=-mcp");
  check((await page.getAttribute('th[data-sort="mcp"]', "aria-sort")) === "descending", "aria-sort is set");

  // Capability view: 'unity shader' finds the shader skill on Unity only.
  await page.goto(`${PAGE}?q=unity%20shader`);
  let groups = await capGroups(page);
  check(groups.length === 1 && groups[0].slug === "unity-developer-tools", "'unity shader' gives one Unity capability group");
  check(groups[0] && groups[0].names.some((n) => /Shader Development/.test(n)), "the group lists the Shader Development skill");
  // Unity's site is mkdocs, so its capability is plain text, not a link (#323).
  check(groups[0] && groups[0].hrefs.length === 0, "a non-fleet site's capability is not a link");
  check(groups[0] && groups[0].install.length > 0, "the group carries the install text");
  check(await page.isVisible("#viewTabs"), "tabs show with a query");

  // Tools tab: the filtered table with the match hint.
  await page.click("#tabTools");
  rows = await visibleRows(page);
  check(rows.length === 1 && rows[0].slug === "unity-developer-tools", "Tools tab shows only Unity");
  check(/Shader Development/.test(rows[0] ? rows[0].hint : ""), "row hint names the Shader Development skill");
  check(search(page) === "?q=unity+shader&view=tools", "Tools tab writes ?view=tools");

  // Tabs follow the WAI-ARIA keyboard pattern: Home/End and the arrows move
  // selection and focus together.
  await page.focus("#tabTools");
  await page.keyboard.press("Home");
  check(
    (await page.getAttribute("#tabCaps", "aria-selected")) === "true" &&
      (await page.evaluate(() => document.activeElement.id)) === "tabCaps",
    "Home selects and focuses the first tab",
  );
  await page.keyboard.press("ArrowRight");
  check((await page.getAttribute("#tabTools", "aria-selected")) === "true", "ArrowRight selects the Tools tab");
  check((await page.getAttribute("#tabCaps", "tabindex")) === "-1", "only the selected tab is in the Tab order");
  check(
    (await page.$$eval("#toolRows tr.row", (r) => r.every((x) => x.querySelector(':scope > th[scope="row"] .rowbtn')))),
    "each tool row is headed by its name cell",
  );

  // #323: a hit on a fleet site (pagesType static) links to the row's anchor.
  await page.goto(`${PAGE}?q=container%20logs`);
  groups = await capGroups(page);
  const linked = groups.filter((g) => g.hrefs.length);
  check(linked.length > 0, "'container logs' gives capabilities that link to a fleet site row");
  check(
    linked.every((g) => g.hrefs.every((h) => homepages[g.slug] && h.startsWith(homepages[g.slug] + "#") && /#(skill|rule|tool)-[a-z0-9_-]+$/.test(h))),
    "capability links are <homepage>#<kind>-<slug>",
  );

  // #335: the query is split like the index, so other identifier styles match.
  for (const q of ["container-logs", "container_logs", "lookup-native"]) {
    await page.goto(`${PAGE}?q=${encodeURIComponent(q)}`);
    check((await capGroups(page)).length + (await visibleRows(page)).length > 0, `'${q}' finds a tool`);
  }

  // Stack links filter, and are in the URL.
  await page.goto(PAGE);
  await page.click('#stacks a[data-stack="game-dev"]');
  rows = await visibleRows(page);
  const gameDev = shown.filter((t) => (t.category || "developer-tooling") === "game-dev").length;
  check(rows.length === gameDev && rows.every((r) => r.category === "game-dev"), "Game Dev stack shows only game-dev tools");
  check(search(page) === "?stack=game-dev", "stack link writes ?stack=game-dev");
  check((await page.getAttribute('#stacks a[data-stack="game-dev"]', "aria-current")) === "true", "the active stack is marked");

  // Old links: ?cat=<category> becomes ?stack=; a type becomes a Kind sort.
  await page.goto(`${PAGE}?cat=game-dev`);
  check((await visibleRows(page)).length === gameDev, "old ?cat=game-dev link filters the stack");
  check(search(page) === "?stack=game-dev", "old ?cat= link is rewritten to ?stack=");
  await page.goto(`${PAGE}?cat=mcp-server`);
  rows = await visibleRows(page);
  const mcpCount = shown.filter((t) => t.type === "mcp-server").length;
  check(rows.length === shown.length && rows.slice(0, mcpCount).every((r) => r.kind === "MCP server"), "old ?cat=mcp-server link lists MCP servers first");
  check(search(page) === "?sort=kind", "old type link is rewritten to ?sort=kind");
  await page.goto(`${PAGE}?type=cursor-plugin`);
  rows = await visibleRows(page);
  const pluginCount = shown.filter((t) => t.type === "cursor-plugin").length;
  check(rows.slice(0, pluginCount).every((r) => r.kind === "Plugin"), "old ?type=cursor-plugin link lists plugins first");

  // Empty state and reset.
  await page.goto(`${PAGE}?q=zzzz-no-such-tool&stack=game-dev`);
  check((await visibleRows(page)).length === 0 && (await capGroups(page)).length === 0, "nonsense query shows nothing");
  check(await page.isVisible("#emptyState"), "empty state is visible");
  check(await page.isVisible('#emptyState a[href="#build"]'), "empty state links to Build a tool");
  await page.click("#resetFilters");
  check((await visibleRows(page)).length === shown.length, "reset shows every row");
  check(search(page) === "", "reset clears the URL query");
  check(await page.evaluate(() => document.activeElement && document.activeElement.id === "toolSearch"), "reset focuses the search box");
  check(!(await page.isVisible("#emptyState")), "empty state hides after reset");

  // '/' focuses the search and Esc clears it.
  await page.click("h1");
  await page.keyboard.press("/");
  check(await page.evaluate(() => document.activeElement.id === "toolSearch"), "'/' focuses the search");
  await page.keyboard.type("docker");
  await page.keyboard.press("Escape");
  check((await page.inputValue("#toolSearch")) === "" && search(page) === "", "Esc clears the search");

  // Theme toggle flips data-theme.
  const before = await page.getAttribute("html", "data-theme");
  await page.click("#themeToggle");
  check((await page.getAttribute("html", "data-theme")) !== before, "theme toggle switches the theme");

  // No horizontal scroll on a phone.
  const phone = await browser.newPage({ viewport: { width: 390, height: 844 } });
  phone.on("pageerror", (err) => errors.push(String(err)));
  for (const q of ["", "?q=docker%20logs"]) {
    await phone.goto(PAGE + q);
    await phone.click("#toolRows tr.row:not([hidden]) .rowbtn").catch(() => {});
    const overflow = await phone.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check(overflow <= 0, `no horizontal scroll at 390px${q ? " with a query" : ""} (${overflow}px)`);
  }

  check(errors.length === 0, `no script errors${errors.length ? ": " + errors.join(" | ") : ""}`);
  await browser.close();
  if (failures.length) {
    console.error(`${failures.length} check(s) failed`);
    process.exit(1);
  }
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
