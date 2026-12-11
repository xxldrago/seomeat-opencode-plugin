/**
 * Stop sites excluded from competitor search and page fetching.
 *
 * The default list is the project preset of marketplaces, aggregators,
 * directories, review portals and other pages that are not useful as
 * competitors for a commercial or informational landing page. Entries may be
 * a domain (`avito.ru`), a domain with a path prefix (`vk.ru/market`) or a
 * partial host (`go.yandex`). Matching is case-insensitive and ignores `www`.
 */

export type StopSiteRule = { host: string; path?: string };

const RAW_DEFAULT_STOP_SITES = String.raw`
wildberries.ru
ozon.ru
market.yandex.ru
megamarket.ru
aliexpress.ru
lamoda.ru
market.pochta.ru
vk.ru/market
tbank.ru/business/ecommerce/shopping/
cdek.shopping
goldapple.ru
sportmaster.ru
stockmann.ru
detmir.ru
citilink.ru
mvideo.ru
vseinstrumenti.ru
sima-land.ru
hoff.ru
lemanapro.ru
holodilnik.ru
onlinetrade.ru
zdravcity.ru
litres.ru
livemaster.ru
flowwow.com
meshok.net
auction.ru
auction.conros.ru
kuper.ru
eda.yandex.ru
go.yandex
fasten.ru
drivee.com
taximaxim.ru
city-mobil.ru
taxovichkof.ru
gruzovichkof.ru
dostavista.ru
ati.su
apteka.ru
uteka.ru
megapteka.ru
asna.ru
profi.ru
youdo.com
uslugi.yandex.ru
remontnik.ru
work-zilla.com
fl.ru
kwork.ru
freelance.ru
freelance.habr.com
workspace.ru
sravni.ru
banki.ru
vbr.ru
finuslugi.ru
cherehapa.ru
aviasales.ru
tutu.ru
onetwotrip.com
kupibilet.ru
ostrovok.ru
travel.yandex.ru
sutochno.ru
tvil.ru
101hotels.com
bronevik.com
travelata.ru
sletat.ru
price.ru
edadeal.ru
skidkaonline.ru
biglion.ru
pulscen.ru
satom.ru
supl.biz
metaprom.ru
agroserver.ru
avito.ru
youla.ru
farpost.ru
irr.ru
barahla.net
kupiprodai.ru
gde.ru
ubu.ru
doski.ru
flado.ru
leboard.ru
unibo.ru
dorus.ru
бесплатныеобъявления.рф
cmlt.ru
moyareklama.ru
do.ngs.ru
sakh.com
hibiny.com
161.ru
drom.ru
auto.ru
cian.ru
domclick.ru
realty.yandex.ru
arenda.yandex.ru
n1.ru
mirkvartir.ru
move.ru
restate.ru
hh.ru
superjob.ru
rabota.ru
zarplata.ru
gorodrabot.ru
trudvsem.ru
career.habr.com
geekjob.ru
yandex.ru
ya.ru
2gis.ru
vk.com
youtube.com
wikipedia.org
dzen.ru
ok.ru
academic.ru
otzovik.com
irecommend.ru
t.me
dns-shop.ru
mail.ru
drive2.ru
google.com
zoon.ru
gosuslugi.ru
rambler.ru
gismeteo.ru
google.ru
pikabu.ru
prodoctorov.ru
yell.ru
rutube.ru
tripadvisor.ru
flamp.ru
spr.ru
yelp.com
tulp.ru
apoi.ru
vseotzyvy.ru
kupilskazal.ru
imho24.ru
otzyv.com
spasibovsem.ru
sites.reviews
tiu.ru
aport.ru
4geo.ru
rosfirm.ru
maxi-karta.ru
spravka.me
allinform.ru
spravker.ru
orgpage.ru
ypag.ru
foursquare.com
all.biz
altergeo.ru
gmstar.ru
toster.ru
ask.fm
twoo.com
thequestion.ru
genon.ru
`;

export const DEFAULT_STOP_SITES: readonly string[] = [
  ...new Set(
    RAW_DEFAULT_STOP_SITES.split(/\s+/)
      .map((entry) => entry.trim().toLowerCase())
      .filter(Boolean),
  ),
];

function normalizeEntry(entry: string): StopSiteRule | null {
  const value = entry.trim().toLowerCase().replace(/^https?:\/\//, "").replace(/^www\./, "").replace(/\/+$/, "");
  if (!value) return null;
  const slash = value.indexOf("/");
  const hostPart = slash >= 0 ? value.slice(0, slash) : value;
  const pathPart = slash >= 0 ? value.slice(slash).replace(/\/+$/, "") : "";
  if (!hostPart) return null;
  let host: string;
  try { host = new URL(`https://${hostPart}`).hostname.toLowerCase().replace(/^www\./, "").replace(/\.$/, ""); }
  catch { return null; }
  if (!host) return null;
  return { host, path: pathPart || undefined };
}

export function parseStopSiteRules(value: string | readonly string[] | null | undefined): StopSiteRule[] {
  const entries = Array.isArray(value) ? value : typeof value === "string" ? value.split(/[\s,]+/) : [];
  const rules = new Map<string, StopSiteRule>();
  for (const entry of entries) {
    const rule = normalizeEntry(String(entry));
    if (!rule) continue;
    rules.set(`${rule.host}${rule.path ?? ""}`, rule);
  }
  return [...rules.values()];
}

export function isStoppedUrl(rawUrl: string, rules: readonly StopSiteRule[]): boolean {
  if (!rules.length) return false;
  let url: URL;
  try { url = new URL(rawUrl); } catch { return false; }
  if (url.protocol !== "http:" && url.protocol !== "https:") return false;
  const host = url.hostname.toLowerCase().replace(/^www\./, "").replace(/\.$/, "");
  const path = url.pathname.replace(/\/+$/, "") || "/";
  return rules.some((rule) => {
    if (host !== rule.host && !host.endsWith(`.${rule.host}`)) return false;
    return !rule.path || path === rule.path || path.startsWith(`${rule.path}/`);
  });
}

export function defaultStopSitesText(): string {
  return DEFAULT_STOP_SITES.join("\n");
}
