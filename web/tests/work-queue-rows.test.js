// FF-5: the sidebar list's normal path goes through the work-queue host adapter, and each row it draws still carries everything the old card
// did: the pin button, the done count and progress bar, the repo name and, in Sort mode only, the drag handle. The page has one Sort control,
// links the module's stylesheet, and nothing in the list is wider than a 375 px phone.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const WEB = path.join(__dirname, '..');
const adapterApi = require(path.join(WEB, 'work-queue-adapter.js'));
const { featureCounts } = require(path.join(WEB, 'feature-counts.js'));
const html = fs.readFileSync(path.join(WEB, 'index.html'), 'utf8');
const adapterSrc = fs.readFileSync(path.join(WEB, 'work-queue-adapter.js'), 'utf8');
const vendorCss = fs.readFileSync(path.join(WEB, 'vendor', 'work-queue', 'list-view.css'), 'utf8');

const f = (slug, extra) => Object.assign({ slug, title: slug.toUpperCase(), status: 'Planned', ticked: 0, total: 2, repo: '' }, extra);
const FEATURES = [f('a', { ticked: 3, total: 5, repo: 'feature-forge' }), f('b', { status: 'Filed', repo: 'wikiforge' }), f('c')];

function adapterFor(sorting) {
  const state = { features: FEATURES.slice(), order: ['b', 'a'], rankSync: null, sorting };
  return adapterApi.createAdapter({
    get: () => state, set: (p) => Object.assign(state, p), loaded: () => true, filtered: () => state.features,
    api: async () => { throw new Error('no network'); }, post: async () => { throw new Error('no network'); },
    toast() {}, changed() {}, openFeature: async () => {}, openStall: async () => {}
  });
}

// The list exactly as the page draws it in drawAdapterList: fetchPage rows -> listHtml.
async function rendered(sorting, pinned) {
  const page = await adapterFor(sorting).fetchPage(null, 0, FEATURES.length + 1);
  return adapterApi.listHtml(page.rows, { sorting, current: null, pinned: (s) => (pinned || []).includes(s) });
}
function rowOf(list, slug) {
  const start = list.indexOf(`<div class="card`, list.indexOf(`data-s="${slug}"`) - 40);
  const next = list.indexOf('<div class="card', start + 1);
  const line = list.indexOf('<div class="sortline', start + 1);
  const ends = [next, line].filter((n) => n > 0);
  return list.slice(start, ends.length ? Math.min(...ends) : list.length);
}

test('a row has the pin button carrying its slug, pinned or not', async () => {
  const list = await rendered(false, ['b']);
  assert.match(rowOf(list, 'a'), /<button class="pinBtn" data-pin="a" title="Pin this feature">/);
  assert.match(rowOf(list, 'b'), /<button class="pinBtn on" data-pin="b" title="Unpin this feature">/);
});

test('a row has the done count and a progress bar of the same share', async () => {
  const row = rowOf(await rendered(false), 'a');
  assert.match(row, /<small>3\/5 done/);
  assert.match(row, /<div class="bar"><i style="width:60%"><\/i><\/div>/);
});

test('the pill counts the list answers are featureCounts of the features', async () => {
  const counts = await adapterFor(false).fetchCounts();
  const expect = featureCounts(FEATURES, ['Grilling', 'Planned', 'Filed', 'Building', 'Done']);
  for (const k of Object.keys(expect)) assert.strictEqual(counts.pills[k], expect[k], k);
});

test('a row shows its repo name', async () => {
  const list = await rendered(false);
  assert.match(rowOf(list, 'a'), /3\/5 done · feature-forge/);
  assert.match(rowOf(list, 'b'), /0\/2 done · wikiforge/);
  assert.doesNotMatch(rowOf(list, 'c'), / · /);
});

test('the drag handle is on every row in Sort mode only, with the Sort line between ranked and unranked', async () => {
  const plain = await rendered(false);
  assert.doesNotMatch(plain, /draggable="true"|class="grip"|id="sortLine"/);
  const sort = await rendered(true);
  for (const s of ['a', 'b', 'c']) {
    assert.match(rowOf(sort, s), /draggable="true"/, s);
    assert.match(rowOf(sort, s), /<span class="grip" title="Drag to rank">/, s);
  }
  assert.match(rowOf(sort, 'b'), /data-drag="placed"/);
  assert.match(rowOf(sort, 'c'), /data-drag="unplaced"/);
  assert.ok(sort.indexOf('data-s="a"') < sort.indexOf('id="sortLine"') && sort.indexOf('id="sortLine"') < sort.indexOf('data-s="c"'));
});

test('the page Sort button is the only Sort control: the list draws none and ListView is not mounted', async () => {
  for (const sorting of [false, true]) {
    const list = await rendered(sorting);
    assert.doesNotMatch(list, /sort-toggle|data-action="sort"|>Sort</);
  }
  assert.strictEqual((html.match(/>Sort<\/button>/g) || []).length, 1);
  assert.match(html, /<button id="bSort"/);
  assert.doesNotMatch(html, /createListView\(/);
  assert.match(html, /\$\('bSort'\)\.onclick=[^\n]*sorting=!sorting[^\n]*renderList\(\)/);
});

test('the normal path draws through the adapter; the legacy list stays as the fallback under the KEEP comment', () => {
  assert.match(html, /<script src="work-queue-adapter.js"><\/script>/);
  assert.match(html, /const listAdapter=workQueue&&window\.featureAdapter\?window\.featureAdapter\.createAdapter\(/);
  assert.match(html, /function renderList\(\)\{\n  disarmSearchAll\(\);\n  if\(listAdapter&&libraryLoaded\)return drawAdapterList\(\);/);
  const draw = html.slice(html.indexOf('function drawAdapterList(){'), html.indexOf('async function loadLibrary(){'));
  assert.match(draw, /listAdapter\.fetchPage\(/);
  assert.match(draw, /window\.featureAdapter\.listHtml\(page\.rows/);
  const keep = html.indexOf('// KEEP until work-queue module is stable');
  assert.ok(keep > 0);
  for (const name of ['function renderFilters', 'function cardHtml', 'function renderList', 'function renderSortList', "addEventListener('dragstart'"]) {
    assert.ok(html.indexOf(name) > keep, name + ' kept after the KEEP comment');
  }
});

test('the module stylesheet is linked', () => {
  assert.match(html, /<link rel="stylesheet" href="vendor\/work-queue\/list-view\.css">/);
});

// Every rule as [selector, body]; nested @media bodies are read rule by rule.
function rules(css) {
  const out = [];
  const re = /([^{}]+)\{([^{}]*)\}/g;
  let m;
  while ((m = re.exec(css.replace(/\/\*[\s\S]*?\*\//g, '')))) out.push([m[1].trim(), m[2]]);
  return out;
}
const pageCss = html.slice(html.indexOf('<style>') + 7, html.indexOf('</style>'));
const LIST = /(^|[\s,>])(\.card|\.row|#list|\.sortline|\.list-rows|\.bar|\.stall|\.pinBtn|\.chip)\b/;

test('at 375 px nothing in the list is wider than the phone and a row wraps', () => {
  const all = rules(vendorCss).concat(rules(pageCss).filter(([sel]) => LIST.test(sel)));
  assert.ok(all.length > 10);
  for (const [sel, body] of all) {
    const re = /(?:^|;|\s)(min-width|width)\s*:\s*(\d+(?:\.\d+)?)px/g;
    let m;
    while ((m = re.exec(body))) assert.ok(Number(m[2]) <= 375, `${sel} sets ${m[1]}:${m[2]}px`);
  }
  const row = rules(vendorCss).find(([sel, body]) => sel === '.row' && /display:\s*flex/.test(body));
  assert.match(row[1], /flex-wrap:\s*wrap/);
  assert.ok(rules(pageCss).some(([sel, body]) => /\.card \.t\b/.test(sel) && /flex-wrap:wrap/.test(body)), 'the card title line wraps');
});

test('feature-order.js, feature-counts.js and stall-view.js are loaded by the page and used by the adapter', () => {
  for (const f of ['feature-order.js', 'feature-counts.js', 'stall-view.js']) assert.match(html, new RegExp(`<script src="${f}"></script>`));
  assert.match(adapterSrc, /featureCounts\(features, STATUSES\)/);
  assert.match(adapterSrc, /featureOrder\.(rankMap|splitPlaced|sortDone|completedLabel)\(/);
  assert.match(adapterSrc, /stallView\.lineHtml\(f\)/);
  assert.match(adapterSrc, /stallView\.barClass\(f\)/);
});
