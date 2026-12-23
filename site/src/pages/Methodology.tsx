import { WithDay } from '../DataContext.tsx'
import { link } from '../nav.tsx'
import { PRODUCT_NAME } from '../brand.ts'

/** Consistent with docs/METHODOLOGY.md and docs/DISCLOSURES.md, which are the full texts. Numbers are those measured on 2026-12-18. */
export default function Methodology() {
  return (
    <main className="doc">
      <h1>Methodology</h1>
      <p className="banner" role="note">
        This page is a plain-language summary. The full text is <code>docs/METHODOLOGY.md</code> and <code>docs/DISCLOSURES.md</code> of the project. Every number below that is a measurement was measured on one day (2026-12-18). None of it is a validation against measured fuel.
      </p>

      <h2 id="overview">From positions to emissions</h2>
      <ol>
        <li><strong>Filter before storing.</strong> Aircraft broadcast their positions openly (ADS-B). {PRODUCT_NAME} streams a day of them from adsb.lol and keeps only airline traffic: private and general aviation, military, state and police aircraft, ground vehicles and records without a known commercial type and airline designator are dropped before anything is written, and only counts of what was dropped are kept.</li>
        <li><strong>Rebuild each flight.</strong> Positions are cleaned (impossible jumps removed, rates and speeds repaired where few are invalid), resampled and cut into flights at long stops on the ground or at contradictions. A flight starts at its first airborne reading and ends at its last. Origin and destination are the airports within 15 km of its first and last positions.</li>
        <li><strong>Model the fuel.</strong> The OpenAP model integrates the fuel flow along the track: climb, cruise, descent and a taxi and take-off allowance. It runs for an empty, a default (80% of payload capacity) and a full aircraft; the range between empty and full is shown with every figure.</li>
        <li><strong>Turn fuel into emissions.</strong> Fuel is multiplied by factors for well to wake (production and combustion) of jet kerosene. Radiative forcing and other non-CO2 effects are not included.</li>
        <li><strong>Split between passengers and freight.</strong> Passenger flights share their emissions between passengers and belly cargo by equal mass (100 kg per passenger, ISO 14083 option for aviation). Freighters carry all of it as freight.</li>
        <li><strong>Check, then publish.</strong> Fourteen checks run on every day. A region is published only if at most 15% of its flights lack a known airport. A person approves each publication.</li>
      </ol>

      <h2 id="factors">Emission factors</h2>
      <p>The primary set is jet kerosene: combustion CO2 of 3.16 kg per kg of fuel, a life-cycle value of 89 g CO2e per MJ and a lower heating value of 43.1 MJ per kg (so the upstream part is the remainder). These constants were checked by the owner on 2026-12-23 and the record is shown on the {link('/disclosures#factors', 'disclosures page')} together with its caveats: ISO 14083 itself was not read (it is paywalled), other sources give a heating value between 42.7 and 44.1 MJ per kg, which moves the totals by up to about 2%. The GLEC Framework (Smart Freight Centre, version 3.3) is cited by document and page only, and none of its tables is reproduced here. A UK DESNZ factor set is calculated beside it as a comparison and never added to the main figures.</p>

      <h2 id="loads">Passengers, seats and cargo</h2>
      <p>No source publishes the passengers or cargo of a single flight, so loads are <em>priors</em>, taken in this order and never mixed for one number: the carrier, route and aircraft type from US statistics (BTS T-100, for flights with a US end); the route from Eurostat (2024); the carrier and type; a national average (Canada); the type over all carriers; the aircraft class and distance band; last the average of the UK government (DESNZ). Each flight carries which one was used. The seat count is the reported one where there is one, otherwise a US average (flagged outside the US) or OpenAP&rsquo;s maximum, which is on average 19.3% above reported seats. The passenger load factor also sets the payload in the fuel model. Freight and mail are the cargo carried per departure in the same statistics.</p>

      <h2 id="airports">Airports and routes</h2>
      <p>An airport not seen on the ground is taken from the public VRS callsign route table, but only if the route is unique for the callsign and the observed track agrees with it. Tested on flights whose airports are known, the table named the right airport 97.9% to 98.8% of the time; flights that really lack an airport are harder than the test, so the true precision is not known. These flights are flagged, and flights seen only in part are counted apart.</p>

      <h2 id="intensity">Emissions per passenger-km and per tonne-km</h2>
      <p>They divide the emissions of the passenger or freight share by the transport work (carried mass times distance). A flight has no such figure when it has no transport distance: it ends where it began (training, an air return), is shorter than 50 km, flies more than twice the straight line (a hold or a detour), or has an unknown airport. Its emissions stay in every total in kilograms. A value above 25,000 g per tonne-km or 2,500 g per passenger-km stops the release.</p>

      <h2 id="spoofing">Spoofed or jammed positions</h2>
      <p>Some regions broadcast false positions (a steady 54 knots at 8,000 ft with positions pinned within 3 km of an airport was seen on 2026-12-18). A flight whose reported speed stays under 80 knots more than 3,000 feet above a nearby airport for more than 5% of its readings gets no fuel estimate and is not in the totals. 253 of 39,512 legs (0.64%) were affected on the published day: 187 in Europe, 38 between regions and 28 in Asia. They are not in the figures.</p>

      <h2 id="accuracy">Accuracy, and what is not known</h2>
      <WithDay>{(data) => (
        <p>
          <strong>The fuel model has not been validated against measured fuel</strong>, because no measured fuel of airlines is available to the project. What was measured is how much each filling-in changes a result (see the {link('/disclosures', 'disclosures')}):
          swapping a type&rsquo;s model for a neighbour&rsquo;s changes a flight&rsquo;s fuel by 14.1% typically; the payload range from an empty to a full aircraft is a median 10.1% below to 2.9% above the middle value; bridging 10 to 40% of a flight changes fuel by 0.2% to 2.8%;
          using ground speed for airspeed (most points have no broadcast airspeed, so wind is not modelled) changes fuel by 5.8% on the 44 flights where it could be tested, and a linear extrapolation, which is an assumption and not a measurement, suggests about 11% if it applies to all points.
          The per-flight uncertainty combines four of these as independent errors (an assumption) and has a median of about 11% on this day ({int(data.legs.n)} flights). It does not contain the error of the model itself, and flights seen only in part are too low by an amount that is shown but not added.
        </p>
      )}</WithDay>
      <ul>
        <li>The range shown (low to high) is an empty to a full aircraft, not a confidence interval.</li>
        <li>Errors from loads and fuel are largely shared between flights of a type, so the uncertainty of a total does not shrink with the number of flights.</li>
        <li>The test on one day, the thin samples (44 flights for the airspeed test, 14 aircraft pairs for the model swap) and the biased hold-out for airports are limits, and are said next to the numbers.</li>
        <li>This is not a certified emissions report and not a statement under any regulation. Where a standard such as ISO 14083 is named, it is a reference for definitions, and certification is not claimed.</li>
      </ul>
    </main>
  )
}

function int(n: number) { return n.toLocaleString('en-GB') }
