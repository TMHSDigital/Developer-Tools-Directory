// Browser smoke test for the catalog page (#268): search, filters, URL state,
// empty state and reset, run against docs/index.html in headless Chromium.
// The page fetches nothing, so a file:// URL behaves like GitHub Pages.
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

async function visibleCards(page) {
  return page.$$eval(".tool-card", (cards) =>
    cards.filter((c) => !c.classList.contains("hidden-card")).map((c) => ({
      slug: c.dataset.slug,
      type: c.dataset.type,
      category: c.dataset.category,
      hint: (c.querySelector(".match-hint") || {}).textContent || "",
    })),
  );
}

(async () => {
  // CHROME_PATH lets a local run reuse an already-installed Chromium.
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  const page = await browser.newPage();
  const errors = [];
  page.on("pageerror", (err) => errors.push(String(err)));

  await page.goto(PAGE);
  const registry = await page.$eval("#registry-data", (el) => JSON.parse(el.textContent));
  const shown = registry.filter((t) => (t.status || "active") !== "archived");
  const all = await visibleCards(page);
  check(all.length === shown.length, `one card per shown tool (${all.length} of ${shown.length})`);

  await page.goto(`${PAGE}?q=unity%20shader`);
  let cards = await visibleCards(page);
  check(cards.length === 1 && cards[0].slug === "unity-developer-tools", "'unity shader' shows only Unity");
  check(/Shader Development/.test(cards[0] ? cards[0].hint : ""), "hint names the Shader Development skill");

  // #335: the query is split like the index, so other identifier styles match.
  for (const q of ["container-logs", "container_logs", "lookup-native"]) {
    await page.goto(`${PAGE}?q=${encodeURIComponent(q)}`);
    check((await visibleCards(page)).length > 0, `'${q}' finds a tool`);
  }

  await page.goto(PAGE);
  await page.selectOption("#typeFilter", "mcp-server");
  cards = await visibleCards(page);
  const mcpCount = shown.filter((t) => t.type === "mcp-server").length;
  check(cards.length === mcpCount && cards.every((c) => c.type === "mcp-server"), "MCP Servers type shows only mcp-servers");
  check(new URL(page.url()).search === "?type=mcp-server", "type select writes ?type=mcp-server");

  // #319: type and category combine.
  await page.click('.filter-btn[data-filter="game-dev"]');
  cards = await visibleCards(page);
  const gameMcp = shown.filter((t) => t.type === "mcp-server" && (t.category || "developer-tooling") === "game-dev").length;
  check(cards.length === gameMcp && cards.every((c) => c.type === "mcp-server" && c.category === "game-dev"), "type and category combine");
  check(new URL(page.url()).search === "?type=mcp-server&cat=game-dev", "both filters are in the URL");

  // Links from before #319 carried the type in ?cat=.
  await page.goto(`${PAGE}?cat=cursor-plugin`);
  cards = await visibleCards(page);
  const pluginCount = shown.filter((t) => t.type === "cursor-plugin").length;
  check(cards.length === pluginCount && cards.every((c) => c.type === "cursor-plugin"), "old ?cat=cursor-plugin link still filters by type");
  check(new URL(page.url()).search === "?type=cursor-plugin", "old link is rewritten to ?type=");

  await page.goto(`${PAGE}?q=zzzz-no-such-tool`);
  check((await visibleCards(page)).length === 0, "nonsense query shows no cards");
  check(await page.isVisible("#emptyState"), "empty state is visible");
  await page.click("#resetFilters");
  check((await visibleCards(page)).length === shown.length, "reset shows every card");
  check(new URL(page.url()).search === "", "reset clears the URL query");
  check(await page.evaluate(() => document.activeElement && document.activeElement.id === "toolSearch"), "reset focuses the search box");
  check(!(await page.isVisible("#emptyState")), "empty state hides after reset");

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
