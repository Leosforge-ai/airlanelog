import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createElement as h } from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { Context } from '../src/DataContext.tsx'
import { RouteBody } from '../src/pages/Route.tsx'
import { OverviewBody } from '../src/pages/Overview.tsx'
import { EntityBody } from '../src/pages/Entity.tsx'
import { RouteSearch } from '../src/pages/Home.tsx'
import { Sections } from '../src/pages/Coverage.tsx'
import Home from '../src/pages/Home.tsx'
import { dayRange, updatedAt } from '../src/lib/format.ts'
import { join } from 'node:path'
import { REPO, SITE, fixture, text } from './helpers.mjs'

const f = fixture()
const base = { status: 'ready', index: f.index, meta: f.meta, search: f.search }
const render = (element) => renderToStaticMarkup(h(Context.Provider, { value: base }, element))
const textOf = (html) => html.replace(/<[^>]+>/g, ' ').replace(/&#x27;|&rsquo;/g, "'").replace(/&amp;/g, '&').replace(/\s+/g, ' ')

test('the route page shows CO2e per passenger as an estimate with spread, uncertainty and the filled-in shares next to it', () => {
  const html = render(h(RouteBody, { route: f.route('EDDF-EGLL'), meta: f.meta }))
  const text = textOf(html)
  assert.match(text, /Frankfurt \(FRA\) . London \(LHR\)/)
  assert.match(text, /About \d+ kg CO2e per passenger \(an estimate\)/)
  assert.match(text, /the middle half of the flights lie between \d+ and \d+ kg/)
  assert.match(text, /uncertain by about ±11% for each flight, and that does not shrink with more flights/)
  assert.match(text, /48 flights on 4 days by \d+ different aircraft/)
  assert.match(text, /Filled in: \d+ kinds/)
  assert.match(text, /Passenger load: 100% the average of all airlines on the route \(Eurostat\)/)
  assert.match(text, /Fuel is modelled\. The model was checked against what US airlines report per flight hour, not against measured fuel of single flights/)
  assert.doesNotMatch(text, /Part of this route is modelled/)
})

test('on a route the aircraft types are the headline, grouped in words and symbols, and the airlines come second with the warning that the aircraft explain most of the difference', () => {
  const html = render(h(RouteBody, { route: f.route('EDDF-EGLL'), meta: f.meta }))
  const text = textOf(html)
  assert.ok(text.indexOf('By aircraft type') < text.indexOf('By airline (operated by)'))
  assert.match(text, /more than 15% away from the route median/)
  assert.match(text, /These are groups, not a ranking/)
  assert.match(html, /<section class="cmp-group" aria-label="About the same"><h3[^>]*><svg[^>]*aria-hidden="true"[^>]*><circle[^>]*><\/circle><\/svg><span[^>]*>About the same<\/span>/, 'a group is a drawn symbol and words')
  assert.match(html, /aria-label="Clearly lower"><h3[^>]*><svg[^>]*><path d="M1\.5 3h11L7 12\.5z"/, 'lower is a triangle pointing down')
  assert.match(text, /Operated by, from the lowest to the highest estimate/)
  assert.match(text, /about 96% of the difference between airlines came from the aircraft types they fly/)
  assert.match(text, /Deutsche Lufthansa AG/)
  assert.match(text, /which may not be the airline that sold the seat/)
  assert.match(html, /role="group" aria-label="CO2e per passenger by aircraft type, EDDF to EGLL"/)
  assert.match(html, /<svg[^>]*role="img"[^>]*aria-label="Airbus A320: median \d+ kg, middle half of the flights \d+ to \d+, method uncertainty ±11%, about the same\."/, 'every row of the chart says its numbers in words')
  assert.match(html, /Numbers behind this chart/)
})

test('a type that is not comparable is listed apart with its reason, has no group and no median, and is not in the chart', () => {
  const html = render(h(RouteBody, { route: f.route('EDDF-EGLL'), meta: f.meta }))
  const text = textOf(html)
  assert.match(text, /Types on this route that are not compared/)
  assert.match(text, /Airbus A320neo : 16 flights\. Runs on the A320 model with the ratio found for the A321neo; no airline report allows a check for this type\./)
  const chart = html.slice(html.indexOf('aria-label="CO2e per passenger by aircraft type'), html.indexOf('Numbers behind this chart'))
  assert.ok(chart.length > 200 && chart.includes('Airbus A320'), 'the chart is found')
  assert.doesNotMatch(chart, /A320neo/, 'not in the chart')
  const table = html.slice(html.indexOf('<table'), html.indexOf('</table>'))
  assert.doesNotMatch(table, /A320neo/, 'not in the comparison table')
  assert.doesNotMatch(table, /clearly (lower|higher)/)
})

test('a transatlantic route says how much of it is filled in over the ocean, and what that means', () => {
  const text = textOf(render(h(RouteBody, { route: f.route('EGLL-KJFK'), meta: f.meta })))
  assert.match(text, /Part of this route is modelled, not seen/)
  assert.match(text, /No positions were received for about \d+% of the distance/)
  assert.match(text, /without wind or the real ocean track/)
  assert.match(text, /A flight with more than 80% filled in is not compared/)
  assert.match(text, /Part of the distance filled in over the ocean/)
  assert.match(text, /Ocean_Gap 100\.0%/)
})

test('the other direction is its own tab with its own figures', () => {
  const east = textOf(render(h(RouteBody, { route: f.route('EDDF-EGLL'), meta: f.meta, initial: 0 })))
  const west = textOf(render(h(RouteBody, { route: f.route('EDDF-EGLL'), meta: f.meta, initial: 1 })))
  assert.match(east, /48 flights on 4 days/)
  assert.match(west, /16 flights on 4 days/)
  assert.match(west, /About \d+ kg CO2e per passenger/)
  assert.notEqual(east, west)
})

test('the type overview ranks only comparable types, lists the others apart with the reason and never ranks them', () => {
  const html = render(h(OverviewBody, { kind: 'type', file: f.types, meta: f.meta }))
  const [rankedPart, apart] = html.split('Listed apart, never ranked')
  const ranked = textOf(rankedPart)
  assert.match(ranked, /Airbus A320 \d+ g \(\d+–\d+\) per passenger-km/)
  assert.doesNotMatch(ranked, /A320neo/)
  assert.match(textOf(apart), /Airbus A320neo.*no airline report allows a check/)
  assert.match(ranked, /Differences under 15% are within what the method can tell apart/)
})

test('a type that is not ranked says so on its own page; an airline page shows the types it flies', () => {
  const type = textOf(render(h(EntityBody, { kind: 'type', file: f.type('A20N'), meta: f.meta })))
  assert.match(type, /Not ranked, and why/)
  assert.match(type, /never appear in a ranking/)
  assert.match(type, /No distance band has enough comparable flights for a figure/)
  const airline = textOf(render(h(EntityBody, { kind: 'airline', file: f.operator('DLH'), meta: f.meta })))
  assert.match(airline, /The aircraft it flies/)
  assert.match(airline, /Most of the difference between airlines is the aircraft they fly/)
  assert.match(airline, /Airbus A320neo Airbus A320 Routes/)  // the types it flies, without counts (a count per type could be differenced)
  assert.doesNotMatch(airline, /Airbus A320 : \d+ flights/)
})

test('the search box answers in words: a match, no match, and nothing for one letter', () => {
  const hit = textOf(render(h(RouteSearch, { search: f.search, initial: ['FRA', 'London'] })))
  assert.match(hit, /Frankfurt \(FRA\) ⇄ London \(LHR\)/)
  assert.match(hit, /64 flights seen on up to 4 days/)
  const none = textOf(render(h(RouteSearch, { search: f.search, initial: ['FRA', 'JFK'] })))
  assert.match(none, /No route with enough flights matches/)
  const quiet = textOf(render(h(RouteSearch, { search: f.search, initial: ['f', ''] })))
  assert.doesNotMatch(quiet, /No route with enough flights/)
  const html = render(h(RouteSearch, { search: f.search, initial: ['FRA', ''] }))
  assert.match(html, /href="\/route\/EDDF-EGLL"/)
})

test('the coverage page says which regions are covered on which day, with words and symbols, and what is filled in and not modelled', () => {
  const days = f.index.days.map((d) => f.day(d.day))
  const text = textOf(render(h(Sections, { days, meta: f.meta })))
  assert.match(text, /✔ covered/)
  assert.match(text, /✖ not covered/)
  assert.match(text, /Asia ✖ not covered.*Europe ✔ covered/)
  assert.match(text, /The same limit applies everywhere; nothing was loosened for any region/)
  assert.match(text, /The ratios come from US airlines[’'] reports and are assumed to hold for other airlines/)
  assert.match(text, /every airline on a route gets the same passenger load/)
  assert.match(text, /What is not modelled/)
  assert.match(text, /No wind is modelled/)
  assert.match(text, /real routing over the ocean/)
  assert.match(text, /Held back: \d+ routes/)
})

test('the methodology page states the group threshold of the seed, and no other', () => {
  const seed = text(join(REPO, 'src', 'airlanelog', 'seeds', 'route_window.toml'))
  const t = /^group_threshold_pct\s*=\s*([\d.]+)/m.exec(seed)[1].replace(/\.0$/, '')
  assert.equal(t, '15')
  const page = text(join(SITE, 'src', 'pages', 'Methodology.tsx'))
  assert.match(page, new RegExp(`more than ${t}% away is`))
  assert.doesNotMatch(page, /more than 25% away/)
  assert.equal(f.meta.window.group_threshold_pct, Number(t))
})

test('the search box lists only the routes that match what is typed, and says so when none does', () => {
  const search = {
    schema: 2,
    airports: [
      { icao: 'EDDF', iata: 'FRA', name: 'Frankfurt Airport', city: 'Frankfurt am Main', country: 'DE' },
      { icao: 'EGLL', iata: 'LHR', name: 'London Heathrow Airport', city: 'London', country: 'GB' },
      { icao: 'KSFO', iata: 'SFO', name: 'San Francisco International Airport', city: 'San Francisco', country: 'US' },
      { icao: 'KLAX', iata: 'LAX', name: 'Los Angeles International Airport', city: 'Los Angeles', country: 'US' },
    ],
    routes: [
      { key: 'EDDF-EGLL', origin: 'EDDF', dest: 'EGLL', flights: 40, days: 6, compared: true },
      { key: 'KLAX-KSFO', origin: 'KSFO', dest: 'KLAX', flights: 300, days: 6, compared: true },
    ],
  }
  const html = render(h(RouteSearch, { search, initial: ['FRA', ''] }))
  assert.match(html, /href="\/route\/EDDF-EGLL"/)
  assert.doesNotMatch(html, /KLAX-KSFO/, 'FRA does not list San Francisco')
  assert.match(textOf(render(h(RouteSearch, { search, initial: ['San Fran', ''] }))), /San Francisco \(SFO\) ⇄ Los Angeles \(LAX\)|Los Angeles \(LAX\) ⇄ San Francisco \(SFO\)/)
  assert.match(textOf(render(h(RouteSearch, { search, initial: ['FRA', 'LAX'] }))), /No route with enough flights matches/)
})

test('the region filter offers only the regions with figures, with the number of types or airlines each shows, and works in words', () => {
  const types = textOf(render(h(OverviewBody, { kind: 'type', file: f.types, meta: f.meta })))
  assert.match(types, /All regions.*Europe \(1\).*Intercontinental \(1\)/)
  assert.doesNotMatch(types, /Oceania|North America \(/, 'a region without figures is not offered')
  const airlines = textOf(render(h(OverviewBody, { kind: 'airline', file: f.operators, meta: f.meta })))
  assert.match(airlines, /Europe \(2\).*Intercontinental \(1\)/)
  assert.match(types, /A region is the continent of both airports of a route; intercontinental is a route whose two airports are on different continents/)
  const html = render(h(OverviewBody, { kind: 'type', file: f.types, meta: f.meta }))
  assert.match(html, /<button[^>]*aria-pressed="true"[^>]*>All regions<\/button>/, 'the choice is in aria-pressed, shown with a tick in the style sheet, not by colour alone')
  assert.match(text(join(SITE, 'src', 'styles.css')), /aria-pressed="true"\]::before \{ content: "\\2713/)
})

test('a region page shows that region only; an intercontinental figure says how much of the distance was filled in over the ocean', () => {
  const inter = textOf(render(h(OverviewBody, { kind: 'type', file: f.types, meta: f.meta, initialRegion: 'intercontinental' })))
  assert.match(inter, /Intercontinental/)
  // intercontinental flights are all long: the page opens the long band instead of saying the short band has nothing (review)
  assert.doesNotMatch(inter, /Nothing has enough flights in this band in Intercontinental/)
  assert.match(inter, /Boeing 777-300ER/)
  assert.match(inter, /Listed apart, never ranked.*Airbus A320neo/)
  const entity = textOf(render(h(EntityBody, { kind: 'type', file: f.type('B77W'), meta: f.meta, initialRegion: 'intercontinental' })))
  assert.match(entity, /of the distance filled in over the ocean/)
  const europe = textOf(render(h(EntityBody, { kind: 'type', file: f.type('B77W'), meta: f.meta, initialRegion: 'europe' })))
  assert.match(europe, /No distance band has enough comparable flights for a figure in Europe/)
})

test('the English Impressum does not repeat the operator address or email and points to the German one; the German one has them', async () => {
  const { default: Impressum } = await import('../src/pages/Impressum.tsx')
  const { operator } = await import('../src/operator.tsx')
  const html = render(h(Impressum))
  const cut = html.indexOf('lang="en"><h1>Impressum (legal notice), English version')
  assert.ok(cut > 0, 'the English version is its own block')
  const german = html.slice(0, cut)
  const english = html.slice(cut)
  assert.ok(german.includes(operator.street) && german.includes(operator.city) && german.includes('mailto:'), 'the German Impressum carries the address and the email')
  for (const value of [operator.street, operator.city, operator.name, 'mailto:']) assert.ok(!english.includes(value), `the English text repeats ${value}`)
  assert.match(textOf(english), /The name, address and email of the operator are those given above, in the German Impressum, which is the legally required text/)
  assert.match(textOf(english), /Liability for content/, 'the rest is translated')
})

test('every source is credited once, on the sources page, with the same words as in the published files, and the ODbL credit is complete', async () => {
  const { default: Sources, ENTRIES } = await import('../src/pages/Sources.tsx')
  const seed = text(join(REPO, 'src', 'airlanelog', 'seeds', 'attribution.toml'))
  const norm = (s) => s.replace(/[’‘]/g, "'").replace(/\s+/g, ' ').trim()
  const credits = ENTRIES.flatMap((g) => g.rows.map((r) => norm(r.credit)))
  const texts = [...seed.matchAll(/^text = "(.*)"$/gm)].map((m) => m[1].replace(/\\"/g, '"'))
  assert.ok(texts.length >= 12)
  for (const t of texts) assert.ok(credits.some((c) => c.includes(norm(t))), `credit missing on the sources page: ${t.slice(0, 60)}`)
  const html = render(h(Sources))
  const page = textOf(html)
  assert.doesNotMatch(page, /The credits of the published data/, 'no second list of credits')
  for (const t of texts) assert.equal(page.split(norm(t)).length - 1, 1, `credited twice: ${t.slice(0, 50)}`)
  assert.match(html, /href="https:\/\/github\.com\/adsblol\/globe_history_2026"/)
  assert.match(html, /<a href="https:\/\/opendatacommons\.org\/licenses\/odbl\/1-0\/"[^>]*>ODbL-1\.0<\/a>/, 'the licence is a link')
  assert.match(page, /Flight tracks derived from adsb\.lol, licensed under ODbL-1\.0 \(https:\/\/opendatacommons\.org\/licenses\/odbl\/1-0\/\)/)
  assert.match(page, /Form 41 Schedules P-5\.1 and P-5\.2/)
  assert.doesNotMatch(page, /OpenSky/i)
})

test('the home page and the coverage page state the date range, when the data was updated, and which days are left out and why', () => {
  const home = textOf(render(h(Home)))
  assert.match(home, /Data: 18 to 23 December 2026 \(4 of the last 6 days; 2 left out, see which and why ?\)\. Last updated 23 December 2026, 08:30 UTC\./)
  assert.match(home, /in the data of 18 to 23 December 2026/)
  const days = f.index.days.map((d) => f.day(d.day))
  const coverage = textOf(render(h(Sections, { days, meta: f.meta })))
  assert.match(coverage, /Which days are in the data/)
  assert.match(coverage, /18 to 23 December 2026, 4 of 6 days\. Last updated 23 December 2026, 08:30 UTC/)
  assert.match(coverage, /22 December 2026 ✖ left out its run passed the checks but has not been approved yet/)
  assert.match(coverage, /23 December 2026 ✖ left out its run failed a blocking quality check and was not published: gate 3 MASS_BALANCE_ALLOC/)
  assert.match(coverage, /18 December 2026 ✔ included/)
  assert.match(coverage, /A day that was not approved, or failed a check, is left out and does not hold the other days back/)
})

test('the date helpers write ranges in plain words', () => {
  assert.equal(dayRange('2026-12-18', '2026-12-23'), '18 to 23 December 2026')
  assert.equal(dayRange('2026-12-29', '2027-01-04'), '29 December 2026 to 4 January 2027')
  assert.equal(dayRange('2026-11-28', '2026-12-04'), '28 November to 4 December 2026')
  assert.equal(dayRange('2026-12-18', '2026-12-18'), '18 December 2026')
  assert.equal(updatedAt('2026-12-25T08:28:22.087137+00:00'), '25 December 2026, 08:28 UTC')
  assert.equal(updatedAt(null), 'not recorded')
})

test('the contact page offers only the email address without a Turnstile site key; the answer pages say plainly what happened and link on', async () => {
  const { Contact, ContactSent, ContactError } = await import('../src/pages/Contact.tsx')
  const none = textOf(render(h(Contact)))
  assert.match(none, /not switched on yet/)
  assert.match(none, /contact@leosforge\.xyz/)
  assert.doesNotMatch(render(h(Contact)), /<form|name="website"/)
  assert.match(textOf(render(h(ContactSent))), /Your message is on its way/)
  const error = render(h(ContactError))
  assert.match(textOf(error), /not sent and not stored/)
  assert.match(error, /href="\/contact"/)
})

test('with a site key the contact page has the labelled fields, the honeypot and the privacy link', async () => {
  const source = text(join(SITE, 'src', 'pages', 'Contact.tsx'))
  for (const field of ['name', 'reply_to', 'message', 'website']) assert.match(source, new RegExp(`name="${field}"`))
  for (const field of ['name', 'reply_to', 'message', 'website']) assert.match(source, new RegExp(`htmlFor="${field}"`), `${field} has a visible label`)
  assert.match(source, /method="post" action="\/api\/contact"/)
  assert.match(source, /href="\/datenschutz#contact-form"/)
  assert.match(source, /required/)
})
