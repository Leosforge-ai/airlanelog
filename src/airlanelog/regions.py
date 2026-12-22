"""Diagnostic continent grouping. Never assign or replace an airport key."""

from dataclasses import dataclass
from pathlib import Path

import numpy as np
import polars as pl


def _unit(lat, lon):
    a, b = np.radians(lat), np.radians(lon)
    return np.column_stack((np.cos(a) * np.cos(b), np.cos(a) * np.sin(b), np.sin(a)))


@dataclass
class Regions:
    vectors: np.ndarray
    labels: np.ndarray

    @classmethod
    def from_airports(cls, path: Path):
        c = pl.col
        anchors = (
            pl.scan_csv(path, infer_schema_length=0)
            .filter(
                c("type").is_in(["large_airport", "medium_airport"]),
                c("icao_code").str.contains(r"^[A-Z0-9]{4}$"),
                c("continent").is_not_null(),
            )
            .select(
                "continent",
                "icao_code",
                c("latitude_deg", "longitude_deg").cast(pl.Float64, strict=False),
            )
            .filter(c("latitude_deg").abs() <= 90, c("longitude_deg").abs() <= 180)
            .sort("icao_code")
            .collect()
        )
        return cls(
            _unit(
                anchors["latitude_deg"].to_numpy(), anchors["longitude_deg"].to_numpy()
            ),
            anchors["continent"].to_numpy(),
        )

    def classify(self, lat, lon):
        """Maximize spherical cosine in bounded blocks. Only return continent."""
        if not len(self.labels):
            return ["UNKNOWN"] * len(lat)
        vectors = _unit(lat, lon)
        labels = []
        for start in range(0, len(vectors), 512):
            cosine = np.einsum("ij,kj->ik", vectors[start : start + 512], self.vectors)
            labels.extend(self.labels[cosine.argmax(axis=1)])
        return labels
