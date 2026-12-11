import assert from "node:assert/strict";
import test from "node:test";
import {
  DEFAULT_STOP_SITES,
  defaultStopSitesText,
  isStoppedUrl,
  parseStopSiteRules,
} from "../lib/stop-sites.ts";

test("the default stop-site preset is deduplicated and contains the project list", () => {
  assert.equal(new Set(DEFAULT_STOP_SITES).size, DEFAULT_STOP_SITES.length);
  for (const entry of [
    "avito.ru", "ozon.ru", "wildberries.ru", "yandex.ru", "market.yandex.ru",
    "vk.ru/market", "tbank.ru/business/ecommerce/shopping/", "geekjob.ru",
    "бесплатныеобъявления.рф",
  ]) {
    assert.ok(DEFAULT_STOP_SITES.includes(entry), `missing ${entry}`);
  }
  assert.equal(defaultStopSitesText().split("\n").length, DEFAULT_STOP_SITES.length);
});

test("stop-site rules normalize duplicates, paths and whitespace", () => {
  const rules = parseStopSiteRules(" Avito.ru,\nOZON.ru\nvk.ru/market/\nvk.ru/market\n");
  assert.equal(rules.length, 3);
  assert.deepEqual(rules.find((rule) => rule.host === "vk.ru"), { host: "vk.ru", path: "/market" });
  assert.deepEqual(parseStopSiteRules(""), []);
  assert.deepEqual(parseStopSiteRules(undefined), []);
});

test("stop-site matching handles subdomains, paths and lookalike hosts", () => {
  const rules = parseStopSiteRules("avito.ru\nvk.ru/market\ntbank.ru/business/ecommerce/shopping/\nyandex.ru");
  assert.equal(isStoppedUrl("https://www.avito.ru/moskva/telefony", rules), true);
  assert.equal(isStoppedUrl("https://m.avito.ru/item", rules), true);
  assert.equal(isStoppedUrl("https://notavito.ru/item", rules), false);
  assert.equal(isStoppedUrl("https://avito.ru.example.com/item", rules), false);
  assert.equal(isStoppedUrl("https://vk.ru/market/123", rules), true);
  assert.equal(isStoppedUrl("https://vk.ru/feed", rules), false);
  assert.equal(isStoppedUrl("https://tbank.ru/business/ecommerce/shopping/cart", rules), true);
  assert.equal(isStoppedUrl("https://tbank.ru/business", rules), false);
  assert.equal(isStoppedUrl("https://market.yandex.ru/search", rules), true);
  assert.equal(isStoppedUrl("https://go.yandex.ru/redirect", rules), true);
  assert.equal(isStoppedUrl("https://other.example/", rules), false);
  assert.equal(isStoppedUrl("https://other.example/", []), false);
});

test("a Cyrillic stop-site matches its punycode URL", () => {
  const rules = parseStopSiteRules("бесплатныеобъявления.рф");
  const url = new URL("https://бесплатныеобъявления.рф/item").toString();
  assert.match(url, /xn--/);
  assert.equal(isStoppedUrl(url, rules), true);
});
