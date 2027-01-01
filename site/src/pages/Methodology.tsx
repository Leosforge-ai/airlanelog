import { link } from '../nav.tsx'
import { PRODUCT_NAME } from '../brand.ts'

/** Consistent with docs/METHODOLOGY.md and docs/DISCLOSURES.md, which are the full texts. Numbers are those measured on 2026-12-18. */
export default function Methodology() {
  return (
    <main className="doc">
      <h1>Methodology</h1>
      <p className="banner" role="note">
        This page is a plain-language summary. The full text is <code>docs/METHODOLOGY.md</code> and <code>docs/DISCLOSURES.md</code> of the project. Numbers that are measurements are named as such; none of them is a validation against measured fuel of single flights.
      </p>

      <h2 id="overview">From positions to emissions</h2>
      <ol>
        <li><strong>Filter before storing.</strong> Aircraft broadcast their positions openly (ADS-B). {PRODUCT_NAME} streams a day of them from adsb.lol and keeps only airline traffic: private and general aviation, military, state and police aircraft, ground vehicles and records without a known commercial type and airline designator are dropped before anything is written, and only counts of what was dropped are kept.</li>
        <li><strong>Rebuild each flight.</strong> Positions are cleaned (impossible jumps removed, rates and speeds repaired where few are invalid), resampled and cut into flights at long stops on the ground or at contradictions. A flight starts at its first airborne reading and ends at its last. Origin and destination are the airports within 15 km of its first and last positions.</li>
        <li><strong>Model the fuel.</strong> The OpenAP model integrates the fuel flow along the track: climb, cruise, descent and a taxi and take-off allowance. It runs for an empty, a default (80% of payload capacity) and a full aircraft; the range between empty and full is shown with every figure.</li>
        <li><strong>Turn fuel into emissions.</strong> Fuel is multiplied by factors for well to wake (production and combustion) of jet kerosene. Radiative forcing and other non-CO2 effects are not included.</li>
        <li><strong>Split between passengers and freight.</strong> Passenger flights share their emissions between passengers and belly cargo by equal mass (100 kg per passenger, ISO 14083 option for aviation). Freighters carry all of it as freight.</li>
        <li><strong>Check, then publish.</strong> Fourteen checks run on every day. A region is published only if at most 15% of its flights lack a known airport (flights between Europe and North America count as a region of their own). A person approves each publication.</li>
      </ol>

      <h2 id="factors">Emission factors</h2>
      <p>The primary set is jet kerosene: combustion CO2 of 3.16 kg per kg of fuel, a life-cycle value of 89 g CO2e per MJ and a lower heating value of 43.1 MJ per kg (so the upstream part is the remainder). These constants were checked by the owner on 2026-12-23 and the record is shown on the {link('/disclosures#factors', 'disclosures page')} together with its caveats: ISO 14083 itself was not read (it is paywalled), other sources give a heating value between 42.7 and 44.1 MJ per kg, which moves the totals by up to about 2%. The GLEC Framework (Smart Freight Centre, version 3.3) is cited by document and page only, and none of its tables is reproduced here. A UK DESNZ factor set is calculated beside it as a comparison and never added to the main figures.</p>

      <h2 id="loads">Passengers, seats and cargo</h2>
      <p>No source publishes the passengers or cargo of a single flight, so loads are <em>priors</em>, taken in this order and never mixed for one number: the carrier, route and aircraft type from US statistics (BTS T-100, for flights with a US end); the route from Eurostat (2024); the carrier and type; a national average (Canada); the type over all carriers; the aircraft class and distance band; last the average of the UK government (DESNZ). Each flight carries which one was used. The seat count is taken in this order: (1) the seats reported for the type in the US statistics (T-100; the average of other carriers is flagged outside the US); (2) the manufacturer&rsquo;s own published typical seating for the standard passenger cabin of the type, on one class basis per kind of aircraft: typical two-class for Airbus and Boeing jets (three-class only where Boeing publishes no two-class typical, as for the 747), typical single-class for Embraer jets and ATR turboprops, never a maximum, exit-limit, high-density or baseline figure, and none for a type without such a figure or for dedicated freighters; flagged as assumed seats; (3) the T-100 average of the aircraft class and distance band. Step 2 applies from the first day prepared after it was merged (change of 2027-01-01); days already published keep the seat count they were published with. The passenger load factor also sets the payload in the fuel model. Freight and mail are the cargo carried per departure in the same statistics.</p>

      <h2 id="airports">Airports and routes</h2>
      <p>An airport not seen on the ground is taken from the public VRS callsign route table, but only if the route is unique for the callsign and the observed track agrees with it. Tested on flights whose airports are known, the table named the right airport 97.9% to 98.8% of the time; flights that really lack an airport are harder than the test, so the true precision is not known. These flights are flagged, and flights seen only in part are counted apart.</p>

      <h2 id="intensity">Emissions per passenger-km and per tonne-km</h2>
      <p>They divide the emissions of the passenger or freight share by the transport work (carried mass times distance). A flight has no such figure when it has no transport distance: it ends where it began (training, an air return), is shorter than 50 km, flies more than twice the straight line (a hold or a detour), or has an unknown airport. Its emissions stay in every total in kilograms. A flight whose figure is above 25,000 g per tonne-km or 2,500 g per passenger-km is not plausible (its fuel, load or distance is wrong) and is withheld whole: it is in no total, and the number withheld is published. A day is stopped only when more than 1 in 1,000 flights are withheld.</p>

      <h2 id="spoofing">Spoofed or jammed positions</h2>
      <p>Some regions broadcast false positions (a steady 54 knots at 8,000 ft with positions pinned within 3 km of an airport was seen on 2026-12-18). A flight whose reported speed stays under 80 knots more than 3,000 feet above a nearby airport for more than 5% of its readings gets no fuel estimate and is not in the totals. About 0.6% of the legs of a day are affected. They are not in the figures.</p>

      <h2 id="fuel-check">How the fuel model was checked, and where it was not</h2>
      <p>
        The OpenAP fuel model was compared, aircraft type by aircraft type, with the fuel that US airlines report to their government per hour in the air (US DOT Form 41, October 2025 to September 2026). That comparison found the models of the Boeing 737 and Airbus A320 families within about 8%, the Airbus A321neo about 20% too low and the Boeing 777, 767, 757 and 787-9 between 18% and 47% too high, because OpenAP scales one generic fuel-flow curve by the engine&rsquo;s take-off fuel flow where it has no fitted curve.
        The estimates of those types are corrected with ratios taken from that comparison: the cruise and descent fuel flow of the large old types is scaled (climb is left alone), the A321neo runs on the A321 model times 0.84. <strong>The ratios come from US airlines&rsquo; reports and are assumed to hold for other airlines.</strong>
        Types that could not be checked, or run on another aircraft&rsquo;s model, are marked <em>not comparable</em>: they stay in the totals with a wider uncertainty and are never ranked or compared. See {link('/coverage#fuel-check', 'the list')}.
      </p>

      <h2 id="ocean">Europe to North America, and the ocean</h2>
      <p>
        Flights between Europe and North America are a region of their own with the same limit as every other region. On a transatlantic flight a median of about half of the distance has no received positions. That stretch is filled in with a straight flight at the speeds before and after it, without wind or the real ocean track.
        The share is shown for every such flight and route, the uncertainty grows with it (measured up to 40%, extrapolated beyond), and a flight with more than 80% filled in is not compared.
      </p>

      <h2 id="routes">Routes over several days, and what is shown</h2>
      <p>
        A figure is shown only when it rests on at least 10 flights on 3 different days flown by 2 different aircraft, in a window of consecutive published days. Smaller cells are not published, and nothing in the files allows one to be worked out. Each day comes from one approved run, and a window never mixes runs made with different methods.
        Medians and the middle half use the comparable, fully observed flights only. Flights seen in part, and not comparable flights, are in the totals and are counted in each figure&rsquo;s fill shares.
        On a route each aircraft type and each airline is compared with the route as a whole: more than 15% away is <em>clearly lower</em> or <em>clearly higher</em>, closer is <em>about the same</em>. These are groups, not rankings, and the uncertainty of the method is of that size.
      </p>

      <p>
        The pages of aircraft types and airlines can be limited to a region: the continent of both airports of a route, or <em>intercontinental</em> when the two airports are on different continents (today Europe to North America). Each region is worked out on its own from the flights of that region, never cut out of the global figure in the browser, and shown only with at least 10 flights on 3 different days flown by 2 different aircraft. When a region is held back, the flights left over outside the shown regions must meet the same rule, otherwise the smallest shown region is held back too, so that a hidden region cannot be computed as the global figure minus the shown ones. Types and airlines that are not compared stay unranked in every region, and intercontinental figures show how much of the distance was filled in over the ocean.
      </p>

      <h2 id="accuracy">Accuracy, and what is not known</h2>
      <ul>
        <li><strong>No measured fuel of single flights exists in this project.</strong> The check against US airlines&rsquo; fleet figures says how the average of a type per flight hour compares; it does not validate any one flight.</li>
        <li>Each figure has two bars that are never merged: the spread of the real flights (the middle half) and the uncertainty of the method. The second does not shrink with more flights, because most of it is shared by all flights of a type: the model, the load assumption, the missing wind.</li>
        <li>What was measured is how much each filling-in changes a result: swapping a type&rsquo;s model for a neighbour&rsquo;s changes a flight&rsquo;s fuel by 14% typically; the payload range from an empty to a full aircraft is a median 10% below to 3% above the middle value; ground speed in place of airspeed (no wind) is about 6% on the few flights where it could be tested.</li>
        <li>Per-passenger figures rest on loads that are priors from open statistics. In Europe all airlines on a route share the route&rsquo;s average load, and seats are the average of the type, so airline differences there come from the aircraft, not from how full they are.</li>
        <li>This is not a certified emissions report and not a statement under any regulation. Where a standard such as ISO 14083 is named, it is a reference for definitions, and certification is not claimed.</li>
      </ul>
    </main>
  )
}

