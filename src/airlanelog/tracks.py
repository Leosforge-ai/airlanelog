"""Bounded aircraft batches, sorted in event time across all three partitions."""

import numpy as np
import polars as pl

c = pl.col
KEY = "aircraft_sk"
T = "ts_epoch_ms"


def distance(lat, lon, b_lat, b_lon):
    """Spherical great-circle distance (km), vectorized and dateline safe."""
    a, b = np.radians(lat), np.radians(b_lat)
    h = (
        np.sin((a - b) / 2) ** 2
        + np.cos(a) * np.cos(b) * np.sin(np.radians(lon - b_lon) / 2) ** 2
    )
    return 12742 * np.arcsin(np.sqrt(np.clip(h, 0, 1)))


# Resampling cadence in milliseconds. The default is the reviewed behaviour. Variants exist only
# to measure the storage and fuel effect of thinning (docs, PROGRESS.md) and are never the default.
DEFAULT_CADENCE = {"cruise_ms": 30000, "other_ms": 5000, "low_cruise_ms": None, "low_alt_ft": 10000}


def clean(frame, cadence=None):
    cadence = {**DEFAULT_CADENCE, **(cadence or {})}
    rank = (
        c("src_type")
        .fill_null("")
        .str.to_lowercase()
        .str.slice(0, 4)
        .replace_strict({"adsb": 0, "mlat": 1, "tisb": 2}, default=3)
    )
    df = (
        frame.lazy()
        .filter(c("lat").abs() <= 90, c("lon").abs() <= 180)
        .sort([KEY, T, rank], maintain_order=True)
        .unique([KEY, T], keep="first", maintain_order=True)
        .collect(engine="streaming")
    )
    x, y, t, k = [df[s].to_numpy() for s in ("lat", "lon", T, KEY)]
    # Compare against the last accepted ping, so a spike cannot erase its successor.
    ok = np.ones(len(t), dtype=bool)

    def jump(i, j):
        return (
            (k[i] == k[j])
            & (t[j] - t[i] <= 2700000)
            & (distance(x[i], y[i], x[j], y[j]) * 3600000 > 700 * 1.852 * (t[j] - t[i]))
        )

    cursor = 0
    for j in np.flatnonzero(jump(slice(None, -1), slice(1, None))) + 1:
        if j <= cursor:
            continue
        i = j - 1
        while j < len(t) and jump(i, j):
            ok[j] = False
            j += 1
        cursor = j
    ground = c("is_on_ground").fill_null(False)
    v = c("vert_rate_fpm").fill_null(0)
    tas = c("tas").is_between(1, 700)
    mach = c("mach").is_between(0.01, 1.2) & c("oat").is_between(-100, 60)
    phase = (
        pl.when(ground)
        .then(pl.lit("GROUND"))
        .when(v > 250)
        .then(pl.lit("CLB"))
        .when(v < -250)
        .then(pl.lit("DES"))
        .otherwise(pl.lit("CRZ"))
    )
    df = df.filter(ok).with_columns(
        ground.alias("is_on_ground"),
        phase.alias("flight_phase"),
        pl.when(tas)
        .then(c("tas"))
        .when(mach)
        .then(c("mach") * (401.87 * (273.15 + c("oat"))).sqrt() / 0.514444)
        .otherwise(c("gs_kts"))
        .alias("tas_est_kts"),
        pl.when(tas)
        .then(pl.lit("MODE_S_TAS"))
        .when(mach)
        .then(pl.lit("MODE_S_MACH"))
        .otherwise(pl.lit("GS_RAW"))
        .alias("tas_source"),
    )
    low = cadence["low_cruise_ms"] or cadence["cruise_ms"]
    step = (
        pl.when(c("flight_phase") == "CRZ")
        .then(
            pl.when(c("alt_baro_ft") >= cadence["low_alt_ft"])
            .then(cadence["cruise_ms"])
            .otherwise(low)
        )
        .otherwise(cadence["other_ms"])
    )
    change = (c("flight_phase") != c("flight_phase").shift()).fill_null(True) | (
        c(KEY) != c(KEY).shift()
    ).fill_null(True)
    bucket = c(T) // step
    return df.filter(
        change | change.shift(-1, fill_value=True) | (bucket != bucket.shift())
    ).with_columns((c(T).diff().over(KEY) / 1000).alias("dt_s"))


def snap(db, source_digest, path):
    """Snap a Parquet batch with lon/lat XY, avoiding a global Cartesian join."""
    return db.execute(
        """
        WITH a AS (SELECT *,floor(latitude_deg*5)::INT+offset_cell AS cell FROM silver_star.airport_snapshot CROSS JOIN range(-1,2) t(offset_cell) WHERE source_sha256=?),
        nearby AS (
          SELECT p.idx,a.airport_sk,a.icao_code,a.elev_ft,
                 ST_Distance_Sphere(ST_Point(p.lon,p.lat),ST_Point(a.longitude_deg,a.latitude_deg))/1000 AS km
          FROM read_parquet(?) p JOIN a ON floor(p.lat*5)::INT=a.cell AND abs(p.lat-a.latitude_deg)<=0.14
            AND (abs(p.lat)>80 OR abs(p.lon-a.longitude_deg)<=1 OR abs(p.lon-a.longitude_deg)>=359)
        )
        SELECT * FROM nearby WHERE km<=15
        QUALIFY row_number() OVER(PARTITION BY idx ORDER BY km,icao_code)=1
        """,
        [source_digest, str(path)],
    ).fetchnumpy()


# Conservative screening envelopes for long gaps, not performance models.
TURBOPROPS = (
    "AT43",
    "AT45",
    "AT46",
    "AT72",
    "AT75",
    "AT76",
    "DH8A",
    "DH8B",
    "DH8C",
    "DH8D",
    "DHC7",
    "E120",
    "F50",
    "JS41",
    "SB20",
    "SF34",
)


def continuity_issue(df):
    """Test adjacent observations. No assumptions about the geography of a gap."""
    lat, lon = [df[name].to_numpy() for name in ("lat", "lon")]
    km = pl.Series("km_between", distance(lat, lon, np.roll(lat, 1), np.roll(lon, 1)))
    speed = pl.lit(km) * 3600 / c("dt_s")
    prop = c("type").is_in(TURBOPROPS)
    feasible = (
        pl.when(prop)
        .then(speed.is_between(100, 750) & (c("dt_s") <= 8 * 3600))
        .otherwise(speed.is_between(150, 1150) & (c("dt_s") <= 18 * 3600))
    )
    # A missing snapshot at a UTC boundary is not a callsign change.
    flight = c("flight").str.strip_chars()
    same = (flight == flight.shift()).fill_null(True)
    airborne = ~c("stop") & (c("alt_baro_ft") >= 1000)
    return (
        pl.when(~(airborne & airborne.shift()).fill_null(False))
        .then(pl.lit("GROUND_OR_LOW"))
        .when(~same)
        .then(pl.lit("CALLSIGN_CHANGE"))
        .when(~feasible.fill_null(False))
        .then(pl.lit("IMPLAUSIBLE_TRANSIT"))
        .otherwise(None)
    )


def limit_chains(frame):
    """Undo the least plausible bridge when a chain exceeds the transit envelope.

    A ground turnaround or callsign change may itself be unobserved. Several
    credible individual gaps can then create a physically implausible flight.
    Never cut a continuous series or use surface waiting time as flight time.
    """
    air = (
        frame.filter(~c("is_on_ground"))
        .group_by("leg")
        .agg(
            c("idx").first().alias("start"),
            c("idx").last().alias("end"),
            c("type").first().is_in(TURBOPROPS).alias("prop"),
            (c(T).last() - c(T).first()).alias("span"),
        )
        .filter(c("span") > 8 * 3600000)
    )
    if not air.height:
        return frame
    t, dt, lat, lon = [frame[name].to_numpy() for name in (T, "dt_s", "lat", "lon")]
    undo = np.zeros(frame.height, dtype=bool)
    for _, start, end, prop, _ in air.iter_rows():
        limit = (8 if prop else 18) * 3600000
        pending = [(start, end)]
        while pending:
            a, b = pending.pop()
            if t[b] - t[a] <= limit:
                continue
            idx = a + 1 + np.flatnonzero(dt[a + 1 : b + 1] > 2700)
            if not len(idx):
                continue
            speeds = distance(lat[idx - 1], lon[idx - 1], lat[idx], lon[idx]) / dt[idx]
            cut = int(idx[speeds.argmin()])
            undo[cut] = True
            pending.extend([(a, cut - 1), (cut, b)])
    if not undo.any():
        return frame
    return frame.with_columns(
        (c("leg") + pl.Series(undo).cum_sum()).alias("leg"),
        pl.when(pl.Series(undo))
        .then(pl.lit("CHAIN_DURATION"))
        .otherwise(c("split_reason"))
        .alias("split_reason"),
    )


def short_turnaround(df, changed):
    """Nearby low arrival and departure across a short coverage hole."""
    rate = (
        c("vert_rate_fpm")
        if "vert_rate_fpm" in df.columns
        else pl.lit(None, dtype=pl.Float64)
    )
    low = c("is_on_ground") | (c("alt_baro_ft") < 5000)
    descent = c("is_on_ground").shift() | (rate.shift() < -250)
    climb = c("is_on_ground") | (rate > 250)
    lat, lon = [df[field].to_numpy() for field in ("lat", "lon")]
    km = pl.lit(pl.Series(distance(lat, lon, np.roll(lat, 1), np.roll(lon, 1))))
    # A callsign change alone in cruise is insufficient. A turnaround
    # should remain local and have either a reversal or changed service.
    local = (km <= 100) & (km * 3600 <= 300 * c("dt_s"))
    return (
        c("dt_s").is_between(300, 2700)
        & low
        & low.shift()
        & local
        & (
            (descent & climb & ~(c("is_on_ground") & c("is_on_ground").shift()))
            | (changed & (descent | climb))
        )
    ).fill_null(False)


# A run of readings without the ground flag that is at most this long, between ground readings of the same aircraft, is a
# flicker of the flag and not a flight (measured on 2026-12-18: the 286 same-airport legs under a minute had a median of
# 5 airborne readings over 21 seconds, the longest over 59 seconds). The gaps either side must be short too, so that a
# real take-off and landing with an unobserved flight in between is never bridged.
DEBOUNCE_MAX_S = 60
DEBOUNCE_MAX_GAP_S = 120
# A flight has to climb above this height over the nearest airport (or fly away from every airport) at least once.
# Readings that stay below it near an airport are ground movements with a wrong ground flag.
MIN_FLYING_HEIGHT_FT = 1000
# A flight that ends at the airport where it began needs at least this long in the air. Training circuits and air returns
# take minutes (the shortest of 88 such legs over 20 minutes on 2026-12-18 was above 20 minutes); anything under a minute
# is an altitude or position spike between ground readings (32 legs left after debouncing, median 4 readings over 8 seconds).
MIN_SAME_AIRPORT_S = 60


def debounce_ground(df, max_s=DEBOUNCE_MAX_S, max_gap_s=DEBOUNCE_MAX_GAP_S):
    """Mark a short run of 'not on ground' readings between ground readings as ground. Adds ``ground_debounced``."""
    g = c("is_on_ground")
    changed = ((g != g.shift()) | (c(KEY) != c(KEY).shift())).fill_null(True)
    df = df.with_columns(changed.cum_sum().alias("_run"))
    runs = df.group_by("_run", maintain_order=True).agg(
        c(KEY).first().alias("_key"),
        g.first().alias("_g"),
        c(T).min().alias("_t0"),
        c(T).max().alias("_t1"),
        c("dt_s").first().alias("_lead"),
    )
    runs = runs.with_columns(
        (
            ~c("_g")
            & c("_g").shift().fill_null(False)
            & c("_g").shift(-1).fill_null(False)
            & (c("_key") == c("_key").shift()).fill_null(False)
            & (c("_key") == c("_key").shift(-1)).fill_null(False)
            & ((c("_t1") - c("_t0")) <= max_s * 1000)
            & (c("_lead") <= max_gap_s).fill_null(False)
            & (c("_lead").shift(-1) <= max_gap_s).fill_null(False)
        ).alias("ground_debounced")
    )
    df = df.join(runs.select("_run", "ground_debounced"), on="_run", how="left", maintain_order="left").drop("_run")
    return df.with_columns((g | c("ground_debounced")).alias("is_on_ground"))


def split(df, db, digest, path):
    """Cut on extended stops or when adjacent observations contradict continuity."""
    df = debounce_ground(df)
    df = df.with_row_index("idx")
    df.select("idx", "lat", "lon").write_parquet(path)
    hits = pl.DataFrame(snap(db, digest, path))
    df = df.join(hits, on="idx", how="left", maintain_order="left")
    stop = c("is_on_ground") | (
        (c("alt_baro_ft") - c("elev_ft") < 1000) & c("km").is_not_null()
    ).fill_null(False)
    df = df.with_columns(stop.alias("stop"))
    long_gap = c("dt_s") > 2700
    # Bronze forward-fills sparse callsigns. A first post-gap value may
    # still belong to the previous flight until the first new snapshot.
    df = df.with_columns((c("dt_s") >= 300).fill_null(True).cum_sum().alias("piece"))
    resumed = (
        c("flight")
        .filter(c(T) <= c(T).first() + 300000)
        .drop_nulls()
        .last()
        .over("piece")
    )
    changed = (resumed != c("flight").shift()).fill_null(False)
    reason = (
        pl.when(c("dt_s").is_null())
        .then(pl.lit("WINDOW_START"))
        .when(c("type") != c("type").shift())
        .then(pl.lit("TYPE_CHANGE"))
        .when(short_turnaround(df, changed))
        .then(pl.lit("SHORT_TURNAROUND"))
        .when(long_gap)
        .then(
            pl.coalesce(
                continuity_issue(df), pl.when(changed).then(pl.lit("CALLSIGN_CHANGE"))
            )
        )
        .otherwise(None)
    )
    df = df.with_columns(reason.alias("boundary")).with_columns(
        c("boundary").is_not_null().alias("gap")
    )
    df = df.with_columns(
        (c("gap") | (c("stop") != c("stop").shift())).cum_sum().alias("block")
    )
    t = c(T)
    first = t.min().over("block")
    last = t.max().over("block")
    df = df.with_columns(
        (c("stop") & (last - first > 600000) & (t > first + (last - first) // 2)).alias(
            "later"
        )
    )
    cut = c("gap") | (c("later") & ~c("later").shift(fill_value=False))
    return limit_chains(
        df.with_columns(
            cut.cum_sum().alias("leg"),
            pl.when(cut)
            .then(c("boundary").fill_null("AIRPORT_DWELL"))
            .otherwise(None)
            .alias("split_reason"),
        )
    )


def fill_short_holes(df):
    """Bracket missing TAS with observations in the same airborne segment only."""
    t = c(T)
    speed = c("tas_est_kts")
    observed = pl.when((speed > 0) & speed.is_finite() & ~c("is_on_ground")).then(t)
    keys = ["leg", "block"]
    left = observed.forward_fill().over(keys)
    right = observed.backward_fill().over(keys)
    fill = (~c("is_on_ground")) & speed.is_null() & ((right - left) <= 120000)
    return df.with_columns(
        pl.when(fill)
        .then(speed.interpolate_by(t).over(keys))
        .otherwise(speed)
        .alias("tas_est_kts"),
        pl.when(fill)
        .then(pl.lit("INTERPOLATED"))
        .otherwise(c("tas_source"))
        .alias("tas_source"),
    )


def summarize(df, day):
    """Use first/last airborne observations for departure and arrival."""
    air = ~c("is_on_ground")
    t = c(T)
    airborne = df.filter(air)
    lat, lon = airborne["lat"].to_numpy(), airborne["lon"].to_numpy()
    step = distance(lat, lon, np.roll(lat, 1), np.roll(lon, 1))
    airborne = airborne.with_columns(pl.Series("km_step", step))
    legs = (
        airborne.group_by("leg", maintain_order=True)
        .agg(
            c(KEY).first(),
            c("type").first(),
            pl.coalesce(
                c("flight").filter(t >= t.first() + 300000).drop_nulls().first(),
                c("flight").drop_nulls().last(),
            ).alias("flight"),
            t.first().alias("departure"),
            t.last().alias("arrival"),
            c("km_step").slice(1).sum().alias("track_dist_km"),
            c("dt_s").slice(1).max().alias("max_gap_s"),
            (c("dt_s").slice(1) > 300).sum().alias("gap_count"),
            # Distance flown between two positions more than 300 s apart: the stretch with no positions received, bridged on a great circle.
            c("km_step").slice(1).filter(c("dt_s").slice(1) > 300).sum().alias("gap_km"),
            c("dt_s")
            .slice(1)
            .filter(c("dt_s").slice(1) > 300)
            .alias("gap_durations_s"),
            c("lat").first().alias("x"),
            c("lon").first().alias("y"),
            c("lat").last().alias("u"),
            c("lon").last().alias("v"),
            (~c("stop")).any().alias("flew") if "stop" in df.columns else pl.lit(True).alias("flew"),
            pl.when(c("tas_source").n_unique() == 1)
            .then(c("tas_source").first())
            .otherwise(pl.lit("MIXED"))
            .alias("tas_source"),
        )
        .filter(
            c("arrival") > c("departure"),
            c("flew"),
            pl.from_epoch("departure", time_unit="ms").dt.date() == day,
        )
        .drop("flew")
    )
    ends = df.group_by("leg").agg(
        *[
            expr
            for side, method in [("origin", "first"), ("dest", "last")]
            for name, field in [
                ("lat", "lat"),
                ("lon", "lon"),
                ("airport_sk", "airport_sk"),
                ("icao", "icao_code"),
                ("snap_dist_km", "km"),
            ]
            for expr in [getattr(c(field), method)().alias(side + "_" + name)]
        ],
        c("split_reason").first(),
        t.first().alias("first_ping"),
        t.last().alias("last_ping"),
        c("is_on_ground").first().alias("ground_start"),
        c("is_on_ground").last().alias("ground_end"),
        pl.when(c("is_on_ground") & c("is_on_ground").shift())
        .then(c("dt_s").clip(0, 120))
        .otherwise(0)
        .sum()
        .clip(0, 1200)
        .alias("taxi_s"),
    )
    out = legs.join(ends, on="leg", maintain_order="left").with_columns(
        pl.Series("gcd_km", distance(*(legs[k].to_numpy() for k in "xyuv"))),
        c("origin_airport_sk").fill_null(-1),
        c("dest_airport_sk").fill_null(-1),
    )
    spike = (c("origin_airport_sk") == c("dest_airport_sk")) & (c("origin_airport_sk") != -1) & ((c("arrival") - c("departure")) < MIN_SAME_AIRPORT_S * 1000)
    return out.filter(~spike)
