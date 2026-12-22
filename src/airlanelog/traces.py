"""Field projection and whole-trace admission. Nothing here performs I/O."""

import hashlib
import re
import tomllib
from functools import reduce
from importlib.resources import files
from operator import or_
from typing import Annotated

import msgspec
import polars as pl


def _seed(name, pattern):
    raw = files("airlanelog").joinpath("seeds", name + ".toml").read_bytes()
    seed = tomllib.loads(raw.decode())
    codes = seed["codes"]
    if not (
        seed["source"]
        and seed["version"]
        and isinstance(codes, list)
        and codes
        and len(set(codes)) == len(codes)
        and all(re.fullmatch(pattern, code) for code in codes)
    ):
        raise ValueError(f"invalid {name} seed")
    return tuple(codes), {
        "version": seed["version"],
        "sha256": hashlib.sha256(raw).hexdigest(),
    }


FILTER_VERSION = "2"
TYPES, TYPE_REF = _seed("types", r"[A-Z0-9]{2,4}")
DESIGNATORS, DESIGNATOR_REF = _seed("designators", r"[A-Z]{3}")


# Bound numeric fields before batching so one malformed record cannot
# overflow a Polars column or the conversion to epoch milliseconds.
FlagBits = Annotated[int, msgspec.Meta(ge=0, le=2**32 - 1)]
Seconds = Annotated[float, msgspec.Meta(ge=-1e12, le=1e12)]


class Info(msgspec.Struct):
    flight: str | None = None
    category: str | None = None
    dbFlags: FlagBits | None = None
    tas: float | None = None
    mach: float | None = None
    oat: float | None = None


class Point(msgspec.Struct, array_like=True):
    offset: Seconds
    lat: float
    lon: float
    alt: float | str | None
    gs: float | None
    track: float | None
    flags: FlagBits
    vs: float | None
    info: Info | None = None
    src: str | None = None


class Trace(msgspec.Struct):
    icao: str
    timestamp: Seconds
    trace: list[Point]
    r: str | None = None
    t: str | None = None
    dbFlags: FlagBits | None = None
    category: str | None = None


# Decode directly to typed fields. Unknown keys are skipped even inside points.
_decode = msgspec.json.Decoder(Trace).decode
# Walk object boundaries and entire quoted tokens in already validated JSON.
# Only key names are decoded. Escaped equivalents count as the same key.
_TOKEN = re.compile(rb'[{}]|("[^"\\]*+(?:\\.[^"\\]*+)*+")([ \t\r\n]*:)?')


def decode(payload: bytes | str) -> Trace:
    if isinstance(payload, str):
        payload = payload.encode()
    result = _decode(payload)
    objects: list[set[str]] = []
    for token in _TOKEN.finditer(payload):
        if token[2] is not None:
            key = msgspec.json.decode(token[1], type=str)
            if key in objects[-1]:
                raise msgspec.DecodeError("duplicate JSON key")
            objects[-1].add(key)
        elif payload[token.start()] == ord("{"):
            objects.append(set())
        elif payload[token.start()] == ord("}"):
            objects.pop()
    return result


def evidence(a: Trace):
    infos = [p.info for p in a.trace if p.info is not None]
    flags = [a.dbFlags, *(i.dbFlags for i in infos)]
    categories = [a.category, *(i.category for i in infos)]
    flights = {i.flight.strip() for i in infos if i.flight and i.flight.strip()}
    return (
        a.icao,
        reduce(or_, (x for x in flags if x is not None), 0),
        list({c for c in categories if c is not None}),
        a.t,
        a.dbFlags is not None and bool(a.r and a.r.strip()),
        list(flights),
    )


def decisions(batch: list[Trace]) -> list[str]:
    """One reason per trace. Sparse snapshots supplement the header, never override it."""
    c = pl.col
    e = pl.element()
    categories = c("categories")
    calls = c("calls")
    reason = (
        pl.when(~c("hex").str.contains(r"^[A-Fa-f0-9]{6}$"))
        .then(pl.lit("non_icao"))
        .when((c("flags") & 15) != 0)
        .then(pl.lit("flags"))
        .when(
            (categories.list.len() == 0)
            | categories.list.eval(~e.is_in(["A2", "A3", "A4", "A5"])).list.any()
        )
        .then(pl.lit("category"))
        .when(~c("type").is_in(TYPES).fill_null(False))
        .then(pl.lit("type"))
        .when(~c("metadata"))
        .then(pl.lit("metadata"))
        .when(
            (calls.list.len() == 0)
            | calls.list.eval(
                ~e.str.contains(r"^[A-Z]{3}[0-9][A-Z0-9]{0,4}$")
            ).list.any()
        )
        .then(pl.lit("callsign"))
        .when(calls.list.eval(~e.str.head(3).is_in(DESIGNATORS)).list.any())
        .then(pl.lit("designator"))
        .otherwise(pl.lit("kept"))
    )
    schema = {
        "hex": pl.String,
        "flags": pl.Int64,
        "categories": pl.List(pl.String),
        "type": pl.String,
        "metadata": pl.Boolean,
        "calls": pl.List(pl.String),
    }
    frame = pl.DataFrame([evidence(a) for a in batch], schema=schema, orient="row")
    return frame.lazy().select(reason).collect(engine="streaming").to_series().to_list()


def rows(a: Trace, aircraft_sk: int):
    flight = None
    for p in a.trace:
        i = p.info
        if i and i.flight and i.flight.strip():
            flight = i.flight.strip()
        yield (
            aircraft_sk,
            a.t,
            round((a.timestamp + p.offset) * 1000),
            p.lat,
            p.lon,
            None if p.alt is None else str(p.alt),
            p.gs,
            p.track,
            p.flags,
            p.vs,
            p.src,
            flight,
            i.tas if i else None,
            i.mach if i else None,
            i.oat if i else None,
        )


def points(records: list[tuple]) -> pl.DataFrame:
    schema = {
        "aircraft_sk": pl.Int64,
        "type": pl.String,
        "ts_epoch_ms": pl.Int64,
        "lat": pl.Float64,
        "lon": pl.Float64,
        "alt": pl.String,
        "gs_kts": pl.Float64,
        "track_deg": pl.Float64,
        "flags": pl.Int64,
        "vert_rate_fpm": pl.Float64,
        "src_type": pl.String,
        "flight": pl.String,
        "tas": pl.Float64,
        "mach": pl.Float64,
        "oat": pl.Float64,
    }
    alt = pl.col("alt")
    return (
        pl.DataFrame(records, schema=schema, orient="row")
        .lazy()
        .with_columns(
            (alt == "ground").alias("is_on_ground"),
            alt.cast(pl.Float64, strict=False).alias("alt_baro_ft"),
        )
        .drop("alt")
        .collect(engine="streaming")
    )
