"""Every kind of filled-in value, how it is flagged, and the checks that keep the flags honest.

Owner rule (2026-12-23): whenever missing information is filled in, say so in the documentation and
next to the value. The registry below is the single list. Gold carries ``fill_kinds`` (a list of
these codes) on each leg and a ``pct_fill_<code>`` column on each aggregate, each static file carries
a disclosure block with plain-language text and the share of legs per kind, and
``verify_gold`` refuses to export a Gold view that shows a derived value without its flag.
The texts are meant to be rendered by a site next to the values they qualify.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass

from .errors import SafeError
from .reference import iso14083


def _ocean_limit() -> float:
    """The share of the distance filled in over the ocean above which a leg is not comparable (seeds/regions.toml, [ocean_gap])."""
    import tomllib
    from importlib.resources import files

    return float(tomllib.loads(files("airlanelog").joinpath("seeds", "regions.toml").read_text())["ocean_gap"]["not_comparable_over_pct"])


OCEAN_NOT_COMPARABLE_OVER_PCT = _ocean_limit()


@dataclass(frozen=True)
class Kind:
    code: str
    title: str
    text: str  # plain language, shown to a reader
    sql: str  # boolean expression over the columns of silver_star.v_candidate


KINDS = (
    Kind(
        "INFERRED_AIRPORT",
        "Airport taken from a route table",
        "One end of this flight was not seen on the ground by the receivers. The airport comes from a public table of airline "
        "routes, matched to the callsign and checked against the flight path. It can be wrong.",
        "'CALLSIGN_ROUTE_TABLE' IN (origin_source, dest_source)",
    ),
    Kind(
        "PARTIAL_TRACK",
        "Fuel covers only the part of the flight we saw",
        "Take-off or landing was not observed, so the fuel counts only the observed part of the flight and is too low. "
        "These flights are never added to the totals of fully observed flights.",
        "NOT (origin_source = 'OBSERVED_SNAP' AND dest_source = 'OBSERVED_SNAP')",
    ),
    Kind(
        "SYNONYM_MODEL",
        "Fuel from a similar aircraft model",
        "No performance model exists for this exact aircraft type, so the model of a similar type chosen by the OpenAP library was used.",
        "fuel_model_class = 'SYNONYM'",
    ),
    Kind(
        "SURROGATE_MODEL",
        "Fuel from a reviewed substitute model",
        "No sound model exists for this aircraft type, so the model of a reviewed sibling type was used (with a cited ratio where the type is a newer version of it).",
        "fuel_model_class = 'SURROGATE'",
    ),
    Kind(
        "DISTANCE_FALLBACK",
        "Emissions from a distance factor",
        "No fuel estimate was possible, so emissions come from a published average per tonne-kilometre or passenger-kilometre.",
        "fuel_model_class = 'FALLBACK'",
    ),
    Kind(
        "INTERPOLATED_GAP",
        "Gaps in the track were bridged",
        "The receivers lost the aircraft for a while. The missing part was filled with a straight, level flight between the last and next position.",
        "coalesce(fe_gap_interpolated_pct, 0) > 0",
    ),
    Kind(
        "REPAIRED_POINTS",
        "Invalid position data was repaired",
        "Some speed, altitude or climb-rate readings were missing or impossible and were interpolated from their neighbours.",
        "coalesce(fe_bad_point_pct, 0) > 0",
    ),
    Kind(
        "GROUND_SPEED_AS_AIRSPEED",
        "Ground speed used as airspeed",
        "The aircraft did not broadcast its airspeed for all or part of the flight, so ground speed was used. Wind is not modelled, "
        "so headwinds and tailwinds change the real fuel burn.",
        "fe_tas_source IN ('GS_RAW', 'MIXED')",
    ),
    Kind(
        "DEFAULT_MASS",
        "Aircraft mass assumed",
        "Take-off mass is not known. The model assumes a payload and no extra reserve fuel: the flight's modelled passenger load factor applied to the payload capacity "
        "where one exists (fuel_load_source RESOLVED_LOAD_FACTOR), otherwise a typical 80 percent of capacity. "
        "The range between an empty and a full aircraft is shown as the low and high estimate.",
        # Also on legs whose fuel follows the resolved load factor: that payload is a prior, not a known mass.
        "fe_payload_prior_ref IS NULL OR fe_payload_prior_ref = 'OPENAP_DIAGNOSTIC'",
    ),
    Kind(
        "UNCONVERGED_OR_CAPPED",
        "Mass estimate did not settle",
        "The iteration that finds the take-off mass did not converge or hit the maximum take-off mass, so this fuel figure is less reliable.",
        "fe_mass0_converged IS NOT TRUE OR fe_is_payload_capped IS NOT FALSE",
    ),
    Kind(
        "ASSUMED_SEATS",
        "Seat count is an assumed figure",
        "No reported seats per flight exist for this aircraft type and operator. The seat count is the manufacturer's typical seating for the aircraft type "
        "(a standard cabin, not the operator's own layout; legacy runs: the former OpenAP maximum), a US average for the type used outside the United States, or an average for the aircraft class. "
        "Passenger numbers and per-passenger figures can be off.",
        "seat_basis IN ('TYPE_SEAT_PRIOR', 'OPENAP_MAX', 'BTS_T100:TYPE_ALL_CARRIERS_NON_US', 'BTS_T100:CLASS_DISTANCE_DEFAULT')",
    ),
    Kind(
        "DEFAULT_LOAD",
        "Load comes from an average, not from this operator or route",
        "No published load figure exists for this operator or route. The passenger load factor, cargo or payload is an average for the aircraft "
        "class and distance (or a national average). Per-passenger and per-tonne figures built on it are defaults.",
        "is_default_load",
    ),
    Kind(
        "MODELLED_LOAD",
        "Passengers and cargo are assumed",
        "Passenger and cargo numbers are typical values, not measurements. Any per-passenger or per-tonne-kilometre figure is modelled. "
        "Where a passenger load factor exists for the flight, the fuel estimate also uses it as the payload, so the fuel depends on this assumption.",
        "load_basis = 'PRIOR'",
    ),
    Kind(
        "LOAD_CELL_SKIPPED",
        "A narrower load figure was set aside",
        "The load figure for this operator and route came from too few flights, or its passenger load factor was implausibly low for "
        "scheduled service, so the next broader average was used instead. The flight's load source says which cell was skipped and why.",
        "load_cell_skipped IS TRUE",
    ),
    Kind(
        "FUEL_CALIBRATED",
        "Fuel scaled to published fuel statistics",
        "The fuel model of this aircraft type was compared with the fuel that US airlines report per flight hour, found too high or too low, and the "
        "fuel flow in cruise and descent (not in climb, not on the ground) is multiplied by the ratio found (shown in the data of the type); for a newer version of a "
        "type the model of the older type times a cited ratio is used. The ratio comes from US airlines' reports and is assumed to hold for other airlines.",
        "fe_fuel_scale IS NOT NULL",
    ),
    Kind(
        "NOT_COMPARABLE",
        "Fuel model not validated: keep out of comparisons",
        "The fuel model of this aircraft type could not be validated against published fuel statistics, or is the model of another aircraft, or "
        f"more than {OCEAN_NOT_COMPARABLE_OVER_PCT:g} percent of the flight over the ocean was filled in. The flight counts in totals with a wider uncertainty, and must not be ranked or compared.",
        f"fe_fuel_comparable IS FALSE OR coalesce(ocean_gap_share_pct, 0) > {OCEAN_NOT_COMPARABLE_OVER_PCT!r}",
    ),
    Kind(
        "OCEAN_GAP",
        "Part of the flight over the ocean was filled in",
        "No positions were received for part of this flight between Europe and North America (mostly over the ocean). That stretch is filled in "
        "with a straight great-circle flight at the speeds before and after it, without wind or the real routing. The share of the distance is given "
        "(ocean_gap_share_pct); the uncertainty grows with it, and above the limit stated in the data the flight is marked not comparable.",
        "coalesce(ocean_gap_share_pct, 0) > 0",
    ),
)
CODES = tuple(k.code for k in KINDS)
GENERAL_TEXT = (
    "Emissions are estimates in kg CO2e, well to wake, without radiative forcing, calculated from modelled fuel burn.",
    "Flights seen only in part, or with an airport taken from a table, are marked and never mixed into totals of fully observed flights.",
    "A flight whose reported speed stays under 80 knots more than 3,000 feet above a nearby airport (above sea level away from airports) for more than 5 percent of its readings looks like spoofed or jammed position data. It gets no fuel estimate and is not in the totals.",
)


GRADES = (
    ("A", "Nothing beyond the assumed mass and load was filled in: exact aircraft model, whole flight observed, no gaps."),
    ("B", "A similar aircraft model was used, or gaps or repaired readings were bridged."),
    ("C", "Part of the flight was not seen (an airport comes from a route table) or a large gap was bridged. The fuel is too low."),
    ("D", "No fuel estimate (distance factor) or the mass estimate did not settle."),
)
UNCERTAINTY_TEXT = (
    "The low and high figures are the envelope between an empty and a full aircraft. They are not a confidence interval.",
    (
        "The relative uncertainty combines only what could be measured or assumed, as independent errors: the load factor, a similar "
        "aircraft model, ground speed used as airspeed and bridged gaps. It does not contain the error of the fuel model itself, which "
        "has not been checked against measured fuel, and it does not contain the shortfall of a flight seen only in part."
    ),
    "The quality grade says what was filled in. It is not a measured accuracy.",
)


def intensity_text() -> list[str]:
    """What the intensity columns show and when they stay empty, with the numbers of seeds/intensity.toml."""
    from .emissions import intensity_rules

    r = intensity_rules()
    return [
        (
            "Per-passenger and per-tonne figures of one flight are shown only when the flight has a transport distance. "
            "intensity_null_reason says why one is empty: SAME_AIRPORT (the flight ends where it began), "
            f"BELOW_MIN_DISTANCE (first to last position under {r['min_distance_km']:g} km), "
            f"NOT_POINT_TO_POINT (the track is more than {r['max_track_to_gcd_ratio']:g} times the straight line, as after a hold or an air return) "
            "and OBSERVED_SEGMENT_ONLY (an airport of the flight was not observed)."
        ),
        "Such a flight keeps its fuel and emissions in every total in kilograms. It adds nothing to a per-passenger-km or per-tonne-km total.",
        (
            f"A flight whose per-passenger or per-tonne figure is above {r['limit_g_per_pkm']:g} g per passenger-km or {r['limit_g_per_tkm']:g} g per tonne-km "
            "is not plausible: its fuel, its load or its distance is wrong. It is withheld whole (intensity_null_reason does not apply, the flight is "
            "simply absent), so no figure of it is published and every total and intensity covers the same flights. "
            "The number withheld is given under withheld."
        ),
        (
            f"If more than {r['max_withheld_share_pct']:g} percent of the flights that would otherwise be published (1 in 1,000) are withheld in this way, "
            f"the day is not published. The same share applies to each open region alone once at least {r['min_withheld_legs_region']} of its flights are withheld, "
            "so that a group of such flights cannot hide in a small region while one or two flights do not stop a day."
        ),
    ]


def fill_kinds_sql(prefix: str = "") -> str:
    """The SQL list expression that builds ``fill_kinds`` for one leg."""
    items = ", ".join(f"IF({k.sql}, '{k.code}', NULL)" for k in KINDS)
    return f"list_filter([{items}], lambda x: x IS NOT NULL)"


def pct_columns(alias: str) -> str:
    """One ``pct_fill_<code>`` column per kind, for an aggregate over the alias's legs."""
    return ",\n       ".join(
        f"100.0 * count(*) FILTER (WHERE list_contains({alias}.fill_kinds, '{k.code}')) / count(*) AS pct_fill_{k.code.lower()}"
        for k in KINDS
    )


def fuel_models(db, run_id) -> dict:
    """The type-level corrections of seeds/fuel_models.toml and how many published legs each touched."""
    rows = db.execute(
        """SELECT c.doc8643_typecode, c.scale, c.comparable, c.unc_pct, c.sibling_model, c.evidence, count(p.leg_key) AS legs
           FROM silver_star.dim_fuel_calibration c
           LEFT JOIN silver_star.v_publishable p ON p.doc8643_typecode = c.doc8643_typecode AND p.calc_run_id = ? AND p.is_default_rule
           GROUP BY ALL HAVING count(p.leg_key) > 0 ORDER BY 1""",
        [run_id],
    ).fetchall()
    return {
        "source": "seeds/fuel_models.toml",
        "types": [
            {"type": t, "scale": s, "comparable": bool(c), "uncertainty_pct": u, "sibling_model": m, "evidence": e, "legs": n}
            for t, s, c, u, m, e, n in rows
        ],
    }


def ocean_gap(db, run_id) -> dict:
    """The legs between paired continents (Europe and North America) that are published, and how much of them was filled in with no positions received."""
    n, filled, median, p95, over = db.execute(
        """SELECT count(*), count(*) FILTER (WHERE ocean_gap_share_pct > 0), median(ocean_gap_share_pct), quantile_cont(ocean_gap_share_pct, 0.95),
                  count(*) FILTER (WHERE ocean_gap_share_pct > ?)
           FROM silver_star.v_publishable WHERE calc_run_id = ? AND is_default_rule AND ocean_gap_share_pct IS NOT NULL""",
        [OCEAN_NOT_COMPARABLE_OVER_PCT, run_id],
    ).fetchone()
    return {
        "legs": n,
        "legs_with_gap": filled,
        "median_share_pct": None if median is None else round(median, 1),
        "p95_share_pct": None if p95 is None else round(p95, 1),
        "not_comparable_over_pct": OCEAN_NOT_COMPARABLE_OVER_PCT,
        "legs_not_comparable": over,
    }


def withheld(db, run_id) -> dict:
    """Legs left out of Gold for an intensity above a plausibility limit: overall and per region, as counted by gate 8."""
    from .emissions import intensity_rules

    r = intensity_rules()
    rows = db.execute(
        "SELECT region, legs, withheld_legs FROM control.withheld_summary WHERE calc_run_id = ? ORDER BY region NULLS FIRST", [run_id]
    ).fetchall()
    overall = next((x for x in rows if x[0] is None), (None, 0, 0))
    return {
        "reason": "INTENSITY_OVER_LIMIT",
        "limit_g_per_tkm": r["limit_g_per_tkm"],
        "limit_g_per_pkm": r["limit_g_per_pkm"],
        "max_share_pct": r["max_withheld_share_pct"],
        "min_legs_region": r["min_withheld_legs_region"],
        "legs_considered": overall[1],
        "legs_withheld": overall[2],
        "regions": [{"region": x[0], "legs_considered": x[1], "legs_withheld": x[2]} for x in rows if x[0] is not None],
    }


def load_cell_rule(db, run_id) -> dict:
    """The rule that sets aside thin or implausible load cells, and how many legs of the run it moved to a broader layer."""
    from .loadpriors import cell_rule

    rows = db.execute(
        """SELECT lp.cell_skipped_reason, count(*) FROM silver_star.fact_leg_load_prior lp
           WHERE lp.calc_run_id = ? AND lp.cell_skipped_reason IS NOT NULL
             AND lp.leg_key IN (SELECT leg_key FROM silver_star.v_publishable WHERE calc_run_id = ? AND is_default_rule)
           GROUP BY 1 ORDER BY 1""",
        [run_id, run_id],
    ).fetchall()
    return {**cell_rule(), "legs_with_skipped_cell": sum(n for _, n in rows), "by_reason": {r: n for r, n in rows}}


def block(db, run_id) -> dict:
    """The disclosure block of a run: plain text and the share of published legs per kind."""
    rows = dict(
        db.execute(
            """SELECT kind, count(*) FROM silver_star.v_publishable p, unnest(p.fill_kinds) u(kind)
               WHERE p.calc_run_id = ? AND p.is_default_rule GROUP BY 1""",
            [run_id],
        ).fetchall()
    )
    (legs,) = db.execute(
        "SELECT count(*) FROM silver_star.v_publishable WHERE calc_run_id = ? AND is_default_rule", [run_id]
    ).fetchone()
    grades = dict(
        db.execute(
            "SELECT fuel_quality_grade, count(*) FROM silver_star.v_publishable WHERE calc_run_id = ? AND is_default_rule GROUP BY 1",
            [run_id],
        ).fetchall()
    )
    notes = []
    sources = []
    for day, tag, requested, fallback, quality in db.execute(
        "SELECT day, release_tag, tag_requested, fallback, archive_quality::VARCHAR FROM bronze.ingestion_manifest ORDER BY day"
    ).fetchall():
        sources.append({"day": str(day), "release_tag": tag, "tag_requested": requested, "fallback": fallback})
        if fallback:
            notes.append(
                f"The raw flight data of {day} comes from the adsb.lol {fallback} release ({tag}) because the usual production release "
                f"({requested}) was not available or looked incomplete."
            )
        if quality:
            q = json.loads(quality)
            if q.get("ok") is False:
                notes.append(
                    f"The raw archive of {day} looked cut short ({', '.join(q.get('reasons', []))}) and was kept on request. "
                    "Flights of that day may be missing."
                )
    primary = db.execute(
        "SELECT f.standard_id FROM silver_star.dim_run_manifest m JOIN silver_star.dim_factor_set f ON f.factor_sk = m.primary_factor_sk WHERE m.run_id = ?",
        [run_id],
    ).fetchone()
    return {
        "version": "m8c-1",
        # Who verified the constants of the primary factor set, against which document and page, and what is still open.
        "factor_verification": iso14083.verification_record() if primary == (iso14083.STANDARD_ID_ISO,) else None,
        "sources": sources,
        "source_notes": notes,
        "legs": legs,
        "withheld": withheld(db, run_id),
        "load_cell_rule": load_cell_rule(db, run_id),
        "fuel_models": fuel_models(db, run_id),
        "ocean_gap": ocean_gap(db, run_id),
        "general": list(GENERAL_TEXT),
        "intensity_rules": intensity_text(),
        "uncertainty": {
            "text": list(UNCERTAINTY_TEXT),
            "grades": [
                {"grade": g, "meaning": m, "legs": grades.get(g, 0), "pct": round(100.0 * grades.get(g, 0) / legs, 2) if legs else None}
                for g, m in GRADES
            ],
        },
        "kinds": [
            {
                "code": k.code,
                "title": k.title,
                "text": k.text,
                "legs": rows.get(k.code, 0),
                "pct": round(100.0 * rows.get(k.code, 0) / legs, 2) if legs else None,
            }
            for k in KINDS
        ],
    }


# Required flags per kind of derived column. A view without leg_key is an aggregate.
_AIRPORT = ("origin_airport_sk", "dest_airport_sk", "origin_icao", "dest_icao")
_FUEL_DERIVED = (
    "wtw_no_rf_kg",
    "wtw_full_leg_kg",
    "wtw_observed_segment_only_kg",
    "defra_wtw_no_rf_kg",
    "total_kg",
    "ttw_no_rf_kg",
    "wtt_no_rf_kg",
    "ttw_with_rf_kg",
    "wtt_with_rf_kg",
    "ttw_co2_kg",
)
# Amounts split by an assumed load: they need the load flags as well as the fuel flags.
_LOAD_DERIVED = ("pax_kg", "belly_kg", "freight_tkm", "pax_km", "pax_carried", "cargo_kg")


# No Gold column may name an aircraft, a registration or a callsign. aircraft_sk and leg_key are independent surrogates and are allowed.
_IDENTIFIER = re.compile(r"icao24|regist|callsign|ownop|^hex$|^desc$|^tail", re.IGNORECASE)


def verify_gold(db) -> list[str]:
    """Every Gold view that shows a filled-in or derived value must also show its flag."""
    problems = []
    views = [
        r[0]
        for r in db.execute(
            "SELECT view_name FROM duckdb_views() WHERE schema_name = 'gold' AND NOT internal ORDER BY 1"
        ).fetchall()
    ]
    for view in views:
        cols = {r[0] for r in db.execute(f"DESCRIBE gold.{view}").fetchall()}
        problems.extend(f"gold.{view}: identifier column {c}" for c in sorted(cols) if _IDENTIFIER.search(c))
        leg_level = "leg_key" in cols
        pct = {f"pct_fill_{c.lower()}" for c in CODES}

        def need(reason, required, view=view, cols=cols):
            missing = sorted(set(required) - cols)
            if missing:
                problems.append(f"gold.{view}: {reason} without {', '.join(missing)}")

        if cols & set(_AIRPORT):
            need("airport shown", ("origin_source", "dest_source") if leg_level else ("pct_fill_inferred_airport",))
        if cols & set(_LOAD_DERIVED):
            need("load-derived value shown", ("load_basis",) if leg_level else ("pct_fill_modelled_load",))
            need("load-derived value shown", ("fill_kinds",) if leg_level else ("pct_fill_default_mass",))
        if cols & set(_FUEL_DERIVED):
            need("fuel-derived value shown", ("fill_kinds", "fuel_track_coverage") if leg_level else (*pct, "legs_observed_segment_only"))
        if any(c.startswith("intensity_") for c in cols):
            need("intensity shown", ("load_basis", "intensity_null_reason") if leg_level else ("pct_fill_modelled_load",))
            problems.extend(_extreme_intensities(db, view, cols))
        if leg_level and "calc_run_id" in cols:
            problems.extend(_withheld_legs(db, view))
        if cols & {"wtw_low_kg", "wtw_high_kg", "wtw_full_leg_low_kg", "wtw_full_leg_high_kg", "fuel_rel_uncertainty_pct"}:
            need("uncertainty shown", ("fuel_quality_grade",) if leg_level else ("pct_grade_a", "pct_grade_b", "pct_grade_c", "pct_grade_d"))
    return problems


def _extreme_intensities(db, view: str, cols: set[str]) -> list[str]:
    """No Gold view may show an intensity above the plausibility limits, whatever its flags say."""
    from .emissions import intensity_rules

    rules = intensity_rules()
    problems = []
    for col in sorted(c for c in cols if c.startswith("intensity_g_per_")):
        limit = rules["limit_g_per_pkm"] if "pkm" in col else rules["limit_g_per_tkm"]
        (n,) = db.execute(f"SELECT count(*) FROM gold.{view} WHERE {col} > ? OR {col} < 0", [limit]).fetchone()
        if n:
            problems.append(f"gold.{view}: {n} rows with {col} above {limit:g} or negative")
    return problems


def _withheld_legs(db, view: str) -> list[str]:
    """No Gold view may carry a leg that was withheld for an intensity above a plausibility limit, with or without a figure."""
    (n,) = db.execute(
        f"SELECT count(*) FROM gold.{view} g WHERE EXISTS (SELECT 1 FROM silver_star.v_candidate c"
        " WHERE c.calc_run_id = g.calc_run_id AND c.leg_key = g.leg_key AND c.withheld_reason IS NOT NULL)"
    ).fetchone()
    return [f"gold.{view}: {n} legs withheld for an intensity above a plausibility limit"] if n else []


def assert_gold_flags(db) -> None:
    problems = verify_gold(db)
    if problems:
        raise SafeError("Gold shows values without their disclosure flags: " + "; ".join(problems))


STATIC_ROW_KEYS = (
    "legs",
    "legs_observed_segment_only",
    "wtw_full_leg_low_kg",
    "wtw_full_leg_high_kg",
    "pct_grade_a",
    "pct_grade_b",
    "pct_grade_c",
    "pct_grade_d",
    *(f"pct_fill_{c.lower()}" for c in CODES),
)


def verify_static(files: dict) -> None:
    """Every row of a static file must carry the flag columns, and every file the disclosure block."""
    for name, data in files.items():
        if "disclosure" not in data:
            raise SafeError(f"static file {name} has no disclosure block")
        for row in data.get("rows", []):
            missing = [k for k in STATIC_ROW_KEYS if k not in row]
            if missing:
                raise SafeError(f"static file {name} has a row without {', '.join(missing)}")
