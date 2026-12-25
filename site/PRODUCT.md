# Product

<!-- impeccable:product-schema 1 -->

Written by a dispatched design worker on 2026-12-25 from the owner's brief and the repository; no interview was possible in this headless run. Facts marked *(inferred)* come from the brief or the code and are not confirmed by the owner.

## Platform

web

## Users

- People choosing or reflecting on a flight who want to know how much CO2e a flight on their route causes, and whether the aircraft type makes a difference. *(from the brief)*
- Journalists and the curious public who want a figure they can quote with its caveats. *(from the brief)*
- Readers arrive on a phone as often as on a desktop. *(inferred)*

## Product Purpose

AirLaneLog rebuilds airline flights from the positions aircraft broadcast openly (ADS-B via adsb.lol), models fuel with OpenAP, and turns it into well-to-wake CO2e estimates. The site answers one question per page: on this route, how much CO2e per passenger, and which aircraft types are clearly lower, about the same, or clearly higher. Success: a reader gets the answer in seconds and can see, without hunting, how much of it is filled in and how uncertain it is.

## Positioning

Every figure is an estimate from observed flights, and every filled-in value is declared next to the figure with its share. Comparisons are groups with a 15% threshold, not a league table, because the method's uncertainty is of that size.

## Operating Context

Static site (React 19, Vite 7, Tailwind 4, TypeScript, hand-written SVG charts) behind a strict CSP (default-src 'self'); no third-party requests, no CDN fonts. Public at airlanelog.leosforge.xyz; the pages.dev addresses stay behind Cloudflare Access for the operator. Light, dark or system theme, chosen with a switch in the header and remembered in localStorage only.

## Capabilities and Constraints

- Pages: start (route search, day totals as context), route, aircraft type and airline overviews and pages, data quality and coverage, method, sources, disclosures, Impressum, Datenschutz.
- Only cells passing display rule A are published; not-comparable types are listed apart with a reason, never ranked.
- Language: plain English; estimates are always called estimates. Banned wording: "carbon-neutral", "climate-neutral", "green flight", "DIN EN ISO 14083 certified".
- Licence PolyForm Noncommercial 1.0.0, never "open source". adsb.lol data under ODbL-1.0. OpenSky is not a source or partner.
- AI-drafted texts carry an EU AI Act Art. 50 marker.

## Brand Commitments

- Name: AirLaneLog. Logo, favicons and social image from the Leosforge brand kit (site/DESIGN.md).
- Voice: plain, careful, honest about limits; no hype.

## Evidence on Hand

Published route window (six days, 18 to 23 December 2026) under site/public/data in the main checkout; synthetic fixtures under site/tests/fixtures. No testimonials, press or partners: do not invent any.

## Product Principles

1. One clear answer per page, with the detail below it.
2. Uncertainty and filled-in shares stay visible next to the figure, never only in a footnote.
3. Groups, not rankings, where the method cannot tell figures apart.
4. Nothing identifies an aircraft, a person or a single flight.

## Accessibility & Inclusion

- The owner is colourblind: no meaning carried by colour alone; groups use words, symbols and position as well.
- WCAG 2.2 AA contrast at least; keyboard reachable; 44px touch targets.
