#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Generate clean, CSS-animated pirate ship SVGs synchronized with Paris solar & lunar ephemeris.

Produces:
- pirate-icon.svg  (512x512 circular badge / logo / favicon)
- pirate-scene.svg (1920x1080 panoramic login background)

Pure Python stdlib (no external dependencies) so it can run either as a CLI
generator or directly as a tiny on-demand HTTP SVG server (`--serve`).
"""

from __future__ import annotations

import argparse
import datetime as dt
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import math
import os
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import parse_qs, urlparse

PARIS_LAT = 48.8566
PARIS_LON = 2.3522


# ---------------------------------------------------------------------------
# Color helpers
# ---------------------------------------------------------------------------

def hex_to_rgb(h: str) -> Tuple[int, int, int]:
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(rgb: Tuple[float, float, float]) -> str:
    r, g, b = (max(0, min(255, round(c))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def lerp_color(c1: str, c2: str, t: float) -> str:
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    return rgb_to_hex((lerp(r1, r2, t), lerp(g1, g2, t), lerp(b1, b2, t)))


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


# ---------------------------------------------------------------------------
# Astronomical calculations (NOAA Solar Equations + Perturbed Lunar Ephemeris)
# ---------------------------------------------------------------------------

def julian_day(dt_utc: dt.datetime) -> float:
    """Compute Julian Day from a timezone-aware or naive UTC datetime."""
    if dt_utc.tzinfo is not None:
        dt_utc = dt_utc.astimezone(dt.timezone.utc).replace(tzinfo=None)
    y = dt_utc.year
    m = dt_utc.month
    d = dt_utc.day + (
        dt_utc.hour + (dt_utc.minute + (dt_utc.second + dt_utc.microsecond / 1e6) / 60.0) / 60.0
    ) / 24.0
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + (a // 4)
    return math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + d + b - 1524.5


def _sun_apparent_longitude_deg(jd: float) -> float:
    """Apparent geocentric ecliptic longitude of the Sun in degrees [0, 360)."""
    t = (jd - 2451545.0) / 36525.0
    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    m_rad = math.radians(m)
    c = (
        math.sin(m_rad) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2.0 * m_rad) * (0.019993 - 0.000101 * t)
        + math.sin(3.0 * m_rad) * 0.000289
    )
    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    return (true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))) % 360.0


def solar_position(
    dt_utc: dt.datetime, lat: float = PARIS_LAT, lon: float = PARIS_LON
) -> Tuple[float, float]:
    """Return (altitude_deg, azimuth_deg) of the Sun for (lat, lon) at dt_utc.

    Azimuth is measured clockwise from true North:
      0° = North, 90° = East, 180° = South, 270° = West.
    """
    if dt_utc.tzinfo is not None:
        dt_utc = dt_utc.astimezone(dt.timezone.utc).replace(tzinfo=None)

    jd = julian_day(dt_utc)
    t = (jd - 2451545.0) / 36525.0

    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    m_rad = math.radians(m)

    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)

    c = (
        math.sin(m_rad) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2.0 * m_rad) * (0.019993 - 0.000101 * t)
        + math.sin(3.0 * m_rad) * 0.000289
    )

    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))

    eps0 = 23.0 + (26.0 + (21.448 - t * (46.8150 + t * (0.00059 - t * 0.001813))) / 60.0) / 60.0
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    eps_rad = math.radians(eps)
    app_rad = math.radians(app_long)

    sin_dec = math.sin(eps_rad) * math.sin(app_rad)
    dec_rad = math.asin(clamp(sin_dec, -1.0, 1.0))

    y = math.tan(eps_rad / 2.0) ** 2
    l0_rad = math.radians(l0)
    eot = 4.0 * math.degrees(
        y * math.sin(2.0 * l0_rad)
        - 2.0 * e * math.sin(m_rad)
        + 4.0 * e * y * math.sin(m_rad) * math.cos(2.0 * l0_rad)
        - 0.5 * y * y * math.sin(4.0 * l0_rad)
        - 1.25 * e * e * math.sin(2.0 * m_rad)
    )

    utc_minutes = (
        dt_utc.hour * 60.0
        + dt_utc.minute
        + (dt_utc.second + dt_utc.microsecond / 1e6) / 60.0
    )
    tst = (utc_minutes + eot + 4.0 * lon) % 1440.0
    hour_angle = tst / 4.0 - 180.0
    ha_rad = math.radians(hour_angle)
    lat_rad = math.radians(lat)

    cos_zenith = (
        math.sin(lat_rad) * math.sin(dec_rad)
        + math.cos(lat_rad) * math.cos(dec_rad) * math.cos(ha_rad)
    )
    cos_zenith = clamp(cos_zenith, -1.0, 1.0)
    zenith_rad = math.acos(cos_zenith)
    alt_deg = 90.0 - math.degrees(zenith_rad)

    if alt_deg > -0.83:
        alt_corr = alt_deg + 1.02 / math.tan(math.radians(max(alt_deg, 0.0) + 10.3 / (max(alt_deg, 0.0) + 5.11))) / 60.0
        if alt_deg > -0.5:
            alt_deg = alt_corr

    denom = math.cos(lat_rad) * math.sin(zenith_rad)
    if abs(denom) < 1e-9:
        az_deg = 180.0
    else:
        cos_az = clamp(
            (math.sin(lat_rad) * cos_zenith - math.sin(dec_rad)) / denom,
            -1.0,
            1.0,
        )
        az_base = math.degrees(math.acos(cos_az))
        if hour_angle > 0.0:
            az_deg = (az_base + 180.0) % 360.0
        else:
            az_deg = (540.0 - az_base) % 360.0

    return alt_deg, az_deg


def moon_position_and_phase(
    dt_utc: dt.datetime, lat: float = PARIS_LAT, lon: float = PARIS_LON
) -> Tuple[float, float, float]:
    """Lunar position (altitude_deg, azimuth_deg, phase_0_to_1) with main perturbations.

    phase_0_to_1 is computed from the real Sun-Moon ecliptic elongation:
      0.00 = Nouvelle Lune (New Moon)
      0.25 = Premier quartier (First Quarter)
      0.50 = Pleine Lune (Full Moon)
      0.75 = Dernier quartier (Last Quarter)
    """
    if dt_utc.tzinfo is not None:
        dt_utc = dt_utc.astimezone(dt.timezone.utc).replace(tzinfo=None)

    jd = julian_day(dt_utc)
    d = jd - 2451543.5  # days since 2000 Jan 0.0 UT

    n = math.radians((125.1228 - 0.0529538083 * d) % 360.0)
    i = math.radians(5.1454)
    w = math.radians((318.0634 + 0.1643573223 * d) % 360.0)
    a = 60.2666
    e = 0.054900
    m = math.radians((115.3654 + 13.0649929509 * d) % 360.0)

    e_anom = m + e * math.sin(m) * (1.0 + e * math.cos(m))
    e_anom = e_anom - (e_anom - e * math.sin(e_anom) - m) / (1.0 - e * math.cos(e_anom))

    xv = a * (math.cos(e_anom) - e)
    yv = a * (math.sqrt(1.0 - e * e) * math.sin(e_anom))
    v = math.atan2(yv, xv)
    r = math.hypot(xv, yv)

    xh = r * (math.cos(n) * math.cos(v + w) - math.sin(n) * math.sin(v + w) * math.cos(i))
    yh = r * (math.sin(n) * math.cos(v + w) + math.cos(n) * math.sin(v + w) * math.cos(i))
    zh = r * (math.sin(v + w) * math.sin(i))

    moon_lon_deg = math.degrees(math.atan2(yh, xh)) % 360.0
    moon_lat_deg = math.degrees(math.atan2(zh, math.hypot(xh, yh)))

    sun_lon_deg = _sun_apparent_longitude_deg(jd)
    ls = math.radians(sun_lon_deg)
    lm = math.radians(moon_lon_deg)
    ms = math.radians((356.0470 + 0.9856002585 * d) % 360.0)
    elong_mean = lm - ls
    arg_lat = lm - n

    moon_lon_deg = (
        moon_lon_deg
        - 1.274 * math.sin(m - 2.0 * elong_mean)          # Evection
        + 0.658 * math.sin(2.0 * elong_mean)              # Variation
        - 0.186 * math.sin(ms)                            # Yearly equation
        - 0.059 * math.sin(2.0 * m - 2.0 * elong_mean)
        - 0.057 * math.sin(m - 2.0 * elong_mean + ms)
        + 0.053 * math.sin(m + 2.0 * elong_mean)
        + 0.046 * math.sin(2.0 * elong_mean - ms)
        + 0.041 * math.sin(m - ms)
        - 0.035 * math.sin(elong_mean)                    # Parallactic equation
        - 0.031 * math.sin(m + ms)
        - 0.015 * math.sin(2.0 * arg_lat - 2.0 * elong_mean)
        + 0.011 * math.sin(m - 4.0 * elong_mean)
    ) % 360.0

    moon_lat_deg += (
        -0.173 * math.sin(arg_lat - 2.0 * elong_mean)
        - 0.055 * math.sin(m - arg_lat - 2.0 * elong_mean)
        - 0.046 * math.sin(m + arg_lat - 2.0 * elong_mean)
        + 0.033 * math.sin(arg_lat + 2.0 * elong_mean)
        + 0.017 * math.sin(2.0 * m + arg_lat)
    )

    lon_rad = math.radians(moon_lon_deg)
    lat_ecl_rad = math.radians(moon_lat_deg)
    ecl = math.radians(23.4393 - 3.563e-7 * d)

    xc = math.cos(lat_ecl_rad) * math.cos(lon_rad)
    yc = math.cos(lat_ecl_rad) * math.sin(lon_rad)
    zc = math.sin(lat_ecl_rad)

    xe = xc
    ye = yc * math.cos(ecl) - zc * math.sin(ecl)
    ze = yc * math.sin(ecl) + zc * math.cos(ecl)

    ra = math.atan2(ye, xe)
    dec = math.atan2(ze, math.hypot(xe, ye))

    gmst = (280.46061837 + 360.98564736629 * (jd - 2451545.0)) % 360.0
    lst = math.radians((gmst + lon) % 360.0)
    ha = lst - ra

    lat_rad = math.radians(lat)
    sin_alt = math.sin(lat_rad) * math.sin(dec) + math.cos(lat_rad) * math.cos(dec) * math.cos(ha)
    alt_deg = math.degrees(math.asin(clamp(sin_alt, -1.0, 1.0)))

    alt_deg -= math.degrees(math.asin(1.0 / r)) * math.cos(math.radians(max(alt_deg, 0.0)))

    az_rad = math.atan2(
        math.sin(ha),
        math.cos(ha) * math.sin(lat_rad) - math.tan(dec) * math.cos(lat_rad),
    )
    az_deg = (math.degrees(az_rad) + 180.0) % 360.0

    phase = ((moon_lon_deg - sun_lon_deg) % 360.0) / 360.0

    return alt_deg, az_deg, phase


def moon_illumination(phase: float) -> float:
    """Return illuminated fraction of the Moon's disc in [0.0, 1.0]."""
    return 0.5 * (1.0 - math.cos(2.0 * math.pi * (phase % 1.0)))


def moon_phase_label(phase: float) -> str:
    """Human-readable French name for the lunar phase."""
    p = phase % 1.0
    if p < 0.03 or p >= 0.97:
        return "Nouvelle Lune"
    if p < 0.22:
        return "Premier croissant"
    if p < 0.28:
        return "Premier quartier"
    if p < 0.47:
        return "Gibbeuse croissante"
    if p < 0.53:
        return "Pleine Lune"
    if p < 0.72:
        return "Gibbeuse décroissante"
    if p < 0.78:
        return "Dernier quartier"
    return "Dernier croissant"


def _altaz_to_enu(alt_deg: float, az_deg: float) -> Tuple[float, float, float]:
    """Convert (altitude, azimuth clockwise from North) to unit (East, North, Up) vector."""
    alt = math.radians(alt_deg)
    az = math.radians(az_deg)
    ca = math.cos(alt)
    return ca * math.sin(az), ca * math.cos(az), math.sin(alt)


def moon_bright_limb_angle(
    sun_alt: float,
    sun_az: float,
    moon_alt: float,
    moon_az: float,
    moon_phase: float,
) -> float:
    """Return SVG rotation angle (degrees clockwise from +x) pointing the lit limb toward the Sun."""
    sx, sy, sz = _altaz_to_enu(sun_alt, sun_az)
    maz = math.radians(moon_az)
    malt = math.radians(moon_alt)

    rx, ry, rz = math.cos(maz), -math.sin(maz), 0.0
    ux, uy, uz = (
        -math.sin(malt) * math.sin(maz),
        -math.sin(malt) * math.cos(maz),
        math.cos(malt),
    )

    s_right = sx * rx + sy * ry + sz * rz
    s_up = sx * ux + sy * uy + sz * uz

    if math.hypot(s_right, s_up) < 1e-6:
        return 0.0 if (moon_phase % 1.0) < 0.5 else 180.0
    return math.degrees(math.atan2(-s_up, s_right))


# ---------------------------------------------------------------------------
# Palette interpolation driven by solar altitude
# ---------------------------------------------------------------------------

PALETTE_STOPS: List[Tuple[float, Dict[str, object]]] = [
    (
        -12.0,
        {
            "sky_top": "#090c22",
            "sky_mid": "#151b42",
            "sky_horizon": "#242c62",
            "sun_color": "#ffd29b",
            "sun_glow": "#3a4f8f",
            "horizon_glow_opacity": 0.14,
            "star_color": "#fff7e6",
            "icon_star_color": "#fff7e6",
            "star_opacity": 0.95,
            "cloud_fill": "#1e2757",
            "cloud_opacity": 0.45,
            "water_base": "#0b2e42",
            "water_light": "#1f8599",
            "water_dark": "#0f475c",
            "foam": "#b2dbe6",
            "hull": "#8d5530",
            "hull_dark": "#6d3f22",
            "sail_light": "#8c93b0",
            "sail_shade": "#5e6585",
            "outline": "#160b29",
            "ambient_tint": "#10173d",
            "ambient_opacity": 0.28,
            "lantern_opacity": 0.95,
            "reflection_color": "#b8d4ff",
            "reflection_opacity": 0.28,
        },
    ),
    (
        -6.0,
        {
            "sky_top": "#1c1f4f",
            "sky_mid": "#5c366e",
            "sky_horizon": "#cf6f78",
            "sun_color": "#ff9e78",
            "sun_glow": "#ff6f69",
            "horizon_glow_opacity": 0.36,
            "star_color": "#fff7e6",
            "icon_star_color": "#ffe9d6",
            "star_opacity": 0.55,
            "cloud_fill": "#884e77",
            "cloud_opacity": 0.65,
            "water_base": "#14495e",
            "water_light": "#36a6ab",
            "water_dark": "#156378",
            "foam": "#dce9ef",
            "hull": "#b86b3a",
            "hull_dark": "#945229",
            "sail_light": "#cfc6d9",
            "sail_shade": "#9d92b3",
            "outline": "#23123d",
            "ambient_tint": "#3f225c",
            "ambient_opacity": 0.14,
            "lantern_opacity": 0.65,
            "reflection_color": "#ff9e85",
            "reflection_opacity": 0.36,
        },
    ),
    (
        2.0,
        {
            "sky_top": "#7669a3",
            "sky_mid": "#f0a095",
            "sky_horizon": "#ffc9bb",
            "sun_color": "#ffe8ad",
            "sun_glow": "#ff9c75",
            "horizon_glow_opacity": 0.45,
            "star_color": "#fff7e6",
            "icon_star_color": "#2b174a",
            "star_opacity": 0.22,
            "cloud_fill": "#ffe0d4",
            "cloud_opacity": 0.72,
            "water_base": "#187a8c",
            "water_light": "#72e9df",
            "water_dark": "#1a97a8",
            "foam": "#f8fafa",
            "hull": "#e58d45",
            "hull_dark": "#c57030",
            "sail_light": "#f2edf2",
            "sail_shade": "#c7bfd4",
            "outline": "#2b174a",
            "ambient_tint": "#ff9a76",
            "ambient_opacity": 0.05,
            "lantern_opacity": 0.18,
            "reflection_color": "#ffd099",
            "reflection_opacity": 0.55,
        },
    ),
    (
        15.0,
        {
            "sky_top": "#3e82cc",
            "sky_mid": "#85c2ec",
            "sky_horizon": "#ffebd4",
            "sun_color": "#fff3b8",
            "sun_glow": "#ffd480",
            "horizon_glow_opacity": 0.32,
            "star_color": "#fff7e6",
            "icon_star_color": "#2b174a",
            "star_opacity": 0.0,
            "cloud_fill": "#ffffff",
            "cloud_opacity": 0.80,
            "water_base": "#1a8fa3",
            "water_light": "#72e9df",
            "water_dark": "#1a97a8",
            "foam": "#f8fafa",
            "hull": "#e58d45",
            "hull_dark": "#c87434",
            "sail_light": "#eef2f7",
            "sail_shade": "#c2cde0",
            "outline": "#2b174a",
            "ambient_tint": "#ffffff",
            "ambient_opacity": 0.0,
            "lantern_opacity": 0.0,
            "reflection_color": "#fff0b3",
            "reflection_opacity": 0.42,
        },
    ),
    (
        40.0,
        {
            "sky_top": "#2371cb",
            "sky_mid": "#68b4f0",
            "sky_horizon": "#d6efff",
            "sun_color": "#fff9d2",
            "sun_glow": "#ffe599",
            "horizon_glow_opacity": 0.25,
            "star_color": "#fff7e6",
            "icon_star_color": "#2b174a",
            "star_opacity": 0.0,
            "cloud_fill": "#ffffff",
            "cloud_opacity": 0.88,
            "water_base": "#1592a8",
            "water_light": "#79f0e5",
            "water_dark": "#199cb0",
            "foam": "#ffffff",
            "hull": "#ec954b",
            "hull_dark": "#ce7836",
            "sail_light": "#f2f5f9",
            "sail_shade": "#c5d1e3",
            "outline": "#2b174a",
            "ambient_tint": "#ffffff",
            "ambient_opacity": 0.0,
            "lantern_opacity": 0.0,
            "reflection_color": "#fff8d6",
            "reflection_opacity": 0.35,
        },
    ),
]


def compute_palette(alt_deg: float) -> Dict[str, object]:
    """Interpolate all scene colors and opacities smoothly from solar altitude."""
    if alt_deg <= PALETTE_STOPS[0][0]:
        return dict(PALETTE_STOPS[0][1])
    if alt_deg >= PALETTE_STOPS[-1][0]:
        return dict(PALETTE_STOPS[-1][1])

    for idx in range(len(PALETTE_STOPS) - 1):
        a0, p0 = PALETTE_STOPS[idx]
        a1, p1 = PALETTE_STOPS[idx + 1]
        if a0 <= alt_deg <= a1:
            t = (alt_deg - a0) / (a1 - a0)
            out: Dict[str, object] = {}
            for k, v0 in p0.items():
                v1 = p1[k]
                if isinstance(v0, str) and v0.startswith("#"):
                    out[k] = lerp_color(v0, str(v1), t)
                else:
                    out[k] = round(lerp(float(v0), float(v1), t), 3)
            return out
    return dict(PALETTE_STOPS[-1][1])


def sample_sky_color(
    pal: Dict[str, object], y: float, sky_height: float, mid_stop: float = 0.58
) -> str:
    """Sample vertical sky gradient at coordinate y so the Moon's dark side blends naturally."""
    t = clamp(y / max(sky_height, 1.0), 0.0, 1.0)
    if t <= mid_stop:
        return lerp_color(str(pal["sky_top"]), str(pal["sky_mid"]), t / max(mid_stop, 1e-6))
    return lerp_color(
        str(pal["sky_mid"]),
        str(pal["sky_horizon"]),
        (t - mid_stop) / max(1.0 - mid_stop, 1e-6),
    )


# ---------------------------------------------------------------------------
# Coordinate mapping for celestial bodies
# ---------------------------------------------------------------------------

def map_azimuth_to_x(az_deg: float, x_left: float, x_right: float) -> float:
    """Map azimuth (East ~60-90° -> left, South 180° -> center, West ~270-300° -> right)."""
    offset = ((az_deg - 180.0 + 180.0) % 360.0) - 180.0
    norm = clamp(offset / 120.0, -1.0, 1.0)
    mid = (x_left + x_right) * 0.5
    half = (x_right - x_left) * 0.5
    return mid + norm * half


def map_altitude_to_y(alt_deg: float, y_horizon: float, y_zenith: float, max_alt: float = 65.0) -> float:
    """Map solar/lunar altitude (0° -> y_horizon, 65° -> y_zenith)."""
    frac = alt_deg / max_alt
    return y_horizon - frac * (y_horizon - y_zenith)


def resolve_moon_position(
    moon_alt: float, moon_x: float, moon_y: float, moon_r: float
) -> Tuple[float, float, bool]:
    """Return (mx, my, using_fallback) shared between moon rendering and sail lighting."""
    if moon_alt < 4.0:
        mx = 1480.0 if moon_r > 25 else 355.0
        my = 195.0 if moon_r > 25 else 155.0
        return mx, my, True
    return moon_x, moon_y, False


# ---------------------------------------------------------------------------
# 2D Dynamic Cartoon Sail Lighting (no complex 3D)
# ---------------------------------------------------------------------------

def build_sail_lighting_defs(
    pal: Dict[str, object],
    sun_alt: float,
    sun_x: float,
    sun_y: float,
    moon_x: float,
    moon_y: float,
    moon_phase: float,
    sail_cx: float,
    sail_cy: float,
    soft_z: float,
) -> str:
    """Build cel-shaded radial gradients for main & aft sails tracking the Sun/Moon in 2D.

    - Smoothly blends Sun (day) -> sky ambient (twilight) -> Moon (night, scaled by phase).
    - Uses virtual depth damping (`soft_z`) so shadows shift smoothly when the Sun or Moon
      crosses directly above/behind the ship.
    - Clamps vertical direction so a setting Sun never lights the sails from underwater.
    - Slightly dims the aft (mizzen) sails when light comes from the left (behind main sails).
    """
    sun_weight = clamp((sun_alt + 5.0) / 7.0, 0.0, 1.0)
    night_factor = clamp((-0.5 - sun_alt) / 8.0, 0.0, 1.0)
    moon_illum = moon_illumination(moon_phase)
    moon_weight = (1.0 - sun_weight) * night_factor * (0.15 + 0.85 * moon_illum)

    # Vector from sails toward Sun (clamped vertically to prevent underwater lighting)
    sdx = sun_x - sail_cx
    sdy = min(sun_y - sail_cy, soft_z * 0.15)
    s_dist = math.sqrt(sdx * sdx + sdy * sdy + soft_z * soft_z)
    slx, sly = sdx / s_dist, sdy / s_dist

    # Vector from sails toward rendered Moon
    mdx = moon_x - sail_cx
    mdy = min(moon_y - sail_cy, soft_z * 0.15)
    m_dist = math.sqrt(mdx * mdx + mdy * mdy + soft_z * soft_z)
    mlx, mly = mdx / m_dist, mdy / m_dist

    # Gentle overhead sky ambient so twilight & New Moon remain shaded top-to-bottom
    ambient_weight = 0.28
    wx = slx * sun_weight + mlx * moon_weight
    wy = sly * sun_weight + mly * moon_weight - 1.0 * ambient_weight
    total_w = sun_weight + moon_weight + ambient_weight

    lx = clamp(wx / total_w, -1.0, 1.0)
    ly = clamp(wy / total_w, -1.0, 0.25)

    # Contrast scales with active light intensity (softer at twilight / New Moon)
    directional_strength = clamp(sun_weight + moon_weight * 0.85, 0.0, 1.0)
    low_sun_soften = clamp((sun_alt + 2.0) / 10.0, 0.55, 1.0) if sun_weight > 0.2 else 1.0
    contrast = clamp(0.30 + 0.70 * directional_strength * low_sun_soften, 0.30, 1.0)

    sail_light = str(pal["sail_light"])
    sail_shade = str(pal["sail_shade"])
    outline = str(pal["outline"])

    # Main mast sails
    main_lit = lerp_color(sail_shade, sail_light, 0.35 + 0.65 * contrast)
    main_mid = lerp_color(sail_shade, main_lit, 0.50)
    main_deep = lerp_color(sail_shade, outline, 0.09 * contrast)

    # Aft/mizzen sails: slightly more shaded when light comes from the left (behind main mast)
    aft_occlusion = 0.14 + 0.22 * clamp(-lx, 0.0, 1.0)
    aft_lit = lerp_color(main_lit, sail_shade, aft_occlusion)
    aft_mid = lerp_color(sail_shade, aft_lit, 0.50)
    aft_deep = lerp_color(sail_shade, outline, 0.13 * contrast)

    # Gradient center in objectBoundingBox [0..1] tracks the light direction smoothly
    cx = clamp(0.50 + lx * 0.42, 0.06, 0.94)
    cy = clamp(0.50 + ly * 0.42, 0.06, 0.72)

    return f"""    <radialGradient id="sail-grad-main" cx="{cx:.3f}" cy="{cy:.3f}" r="0.80">
      <stop offset="0%" stop-color="{main_lit}"/>
      <stop offset="46%" stop-color="{main_lit}"/>
      <stop offset="55%" stop-color="{main_mid}"/>
      <stop offset="63%" stop-color="{sail_shade}"/>
      <stop offset="100%" stop-color="{main_deep}"/>
    </radialGradient>
    <radialGradient id="sail-grad-aft" cx="{cx:.3f}" cy="{cy:.3f}" r="0.72">
      <stop offset="0%" stop-color="{aft_lit}"/>
      <stop offset="42%" stop-color="{aft_lit}"/>
      <stop offset="52%" stop-color="{aft_mid}"/>
      <stop offset="60%" stop-color="{sail_shade}"/>
      <stop offset="100%" stop-color="{aft_deep}"/>
    </radialGradient>"""


# ---------------------------------------------------------------------------
# Shared clean SVG geometry builders
# ---------------------------------------------------------------------------

def build_fox_emblem(cx: float, cy: float, size: float, tilt_deg: float = -4.0) -> str:
    """Clean vector pirate fox emblem (crossed cyan crystal swords, eyepatch, bandana).

    Authored in canonical 100x100 space centered at (50, 50), tilted slightly
    to follow the main sail's billow & yardarm angle.
    """
    ink = "#091e35"
    fur = "#fb7522"
    fur_dark = "#e25d15"
    white = "#ffffff"
    white_shade = "#c8d7e6"
    cyan_hi = "#7df8ff"
    cyan_mid = "#27d5ee"
    cyan_dark = "#13a7cc"
    gold = "#ffbf24"
    gold_hi = "#ffe375"
    gold_dark = "#d47d09"
    grip = "#8f3b26"
    gem = "#e6248b"
    bandana = "#d626a6"
    bandana_dark = "#9e1478"
    patch_bg = "#3b2836"
    patch_red = "#fe212c"

    def sword_half(mirror: bool = False) -> str:
        tx = ' transform="translate(100, 0) scale(-1, 1)"' if mirror else ""
        return f"""    <g{tx}>
      <!-- Upper cyan crystal blade -->
      <path d="M 5.5 14.2 L 19.5 17.8 L 43 40 L 34 49 L 9.2 29.2 Z"
            fill="{cyan_mid}" stroke="{ink}" stroke-width="2.7" stroke-linejoin="round"/>
      <path d="M 7.2 15.6 L 19 19 L 37 36.5 L 18 26.5 Z" fill="{cyan_hi}"/>
      <path d="M 10.2 28.4 L 18 26.5 L 39 43 L 34 47.5 Z" fill="{cyan_dark}"/>
      <path d="M 10.2 28.0 L 17.5 26.2 L 19.2 19.0 M 17.5 26.2 L 33 39"
            fill="none" stroke="#e9fdff" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round"/>

      <!-- Lower blade stub emerging behind the bandana -->
      <path d="M 30 62.5 L 38.5 70 L 28.5 78.5 L 22 71.5 Z"
            fill="{cyan_mid}" stroke="{ink}" stroke-width="2.5" stroke-linejoin="round"/>
      <path d="M 30.5 64 L 34.5 67.5 L 26 75.5 L 23.5 72 Z" fill="{cyan_hi}"/>

      <!-- Wrapped brown handle & golden pommel -->
      <path d="M 22 74 L 10.0 84.8" stroke="{ink}" stroke-width="8.2" stroke-linecap="round"/>
      <path d="M 22 74 L 10.0 84.8" stroke="{grip}" stroke-width="4.4" stroke-linecap="round"/>
      <line x1="17.8" y1="74.8" x2="20.8" y2="78.1" stroke="{ink}" stroke-width="1.5" stroke-linecap="round"/>
      <line x1="14.2" y1="78.1" x2="17.2" y2="81.4" stroke="{ink}" stroke-width="1.5" stroke-linecap="round"/>
      <circle cx="11.0" cy="84.8" r="3.6" fill="{gold}" stroke="{ink}" stroke-width="2.2"/>
      <circle cx="10.2" cy="83.9" r="1.2" fill="{gold_hi}"/>

      <!-- Golden crossguard wings & magenta gem medallion -->
      <path d="M 22.5 71 L 19.0 62.0 L 14.0 67.6 L 21.5 74 Z"
            fill="{gold}" stroke="{ink}" stroke-width="2.5" stroke-linejoin="round"/>
      <line x1="19.1" y1="64.8" x2="21.4" y2="70.8" stroke="{gold_dark}" stroke-width="1.2" stroke-linecap="round"/>
      <path d="M 25.5 75 L 34.6 80.5 L 28.5 85.4 L 23.5 77 Z"
            fill="{gold}" stroke="{ink}" stroke-width="2.5" stroke-linejoin="round"/>
      <line x1="25.8" y1="77.4" x2="31.6" y2="80.8" stroke="{gold_dark}" stroke-width="1.2" stroke-linecap="round"/>
      <circle cx="24.2" cy="74.4" r="5.0" fill="{gold}" stroke="{ink}" stroke-width="2.3"/>
      <circle cx="24.2" cy="74.4" r="2.5" fill="{gem}" stroke="{ink}" stroke-width="1.4"/>
      <circle cx="23.4" cy="73.6" r="0.85" fill="#ff9ad0"/>
    </g>"""

    scale = size / 100.0
    return f"""<g id="fox-emblem" transform="translate({cx:.2f}, {cy:.2f}) rotate({tilt_deg:.1f}) scale({scale:.4f}) translate(-50, -50)">
  <!-- 1. Crossed Crystal Swords -->
  <g id="fox-swords">
{sword_half(False)}
{sword_half(True)}
  </g>

  <!-- 2. Magenta Pirate Bandana -->
  <g id="fox-bandana">
    <path d="M 35 67 Q 50 75 65 67 C 68.5 70.5, 68 75, 65.5 78.5 Q 58 84 50 86.5 Q 42 84 34.5 78.5 C 32 75, 31.5 70.5, 35 67 Z"
          fill="{bandana}" stroke="{ink}" stroke-width="2.7" stroke-linejoin="round"/>
    <path d="M 35 67.5 Q 50 75 65 67.5 Q 67 71 65 73.5 Q 50 81.5 35 73.5 Q 33 71 35 67.5 Z"
          fill="{bandana_dark}" opacity="0.55"/>
    <path d="M 38 72.5 Q 50 77.5 62 72.5" fill="none" stroke="{ink}" stroke-width="1.8" stroke-linecap="round"/>
    <path d="M 41 79.5 Q 50 83 59 79.5" fill="none" stroke="{bandana_dark}" stroke-width="1.8" stroke-linecap="round"/>
    <path d="M 59 76.5 Q 64 74 66 71.5" fill="none" stroke="{ink}" stroke-width="1.8" stroke-linecap="round"/>
  </g>

  <!-- 3. Pirate Fox Head -->
  <g id="fox-head">
    <path d="M 29.5 18.8
             C 26.2 26.5, 25.5 37.0, 28.8 45.2
             L 23.6 50.8 L 26.8 53.6 L 23.8 55.2
             C 28.2 63.0, 38.2 68.5, 50.0 71.5
             C 61.8 68.5, 71.8 63.0, 76.2 55.2
             L 73.2 53.6 L 76.4 50.8 L 71.2 45.2
             C 74.5 37.0, 73.8 26.5, 70.5 18.8
             C 65.5 20.5, 59.5 25.5, 56.2 29.8
             L 56.8 24.5 C 51.8 26.5, 47.2 28.5, 44.5 30.8
             C 40.5 25.8, 34.8 20.8, 29.5 18.8 Z"
          fill="{fur}" stroke="{ink}" stroke-width="2.7" stroke-linejoin="round"/>
    <path d="M 26.2 52.8 Q 37 56.5 50 56.5 Q 63 56.5 73.8 52.8 L 76.0 50.8 L 71.0 46.5 Q 63 54 50 54 Q 37 54 29 46.5 L 24.0 50.8 Z"
          fill="{fur_dark}" opacity="0.55"/>

    <!-- White inner ears -->
    <path d="M 30.8 23.5 C 28.8 29.0, 29.0 36.2, 31.8 41.2 L 34.2 37.2 L 36.4 38.2 L 34.0 33.4 L 38.5 33.8 C 36.8 29.4, 34.0 25.6, 30.8 23.5 Z"
          fill="{white}"/>
    <path d="M 30.8 24.5 C 33.2 27.2, 35.6 30.8, 37.2 33.6 L 34.0 33.4 L 35.2 36.0 C 33.4 32.0, 32.2 28.0, 30.8 24.5 Z"
          fill="{white_shade}"/>
    <path d="M 31.8 41.2 L 34.2 37.2 L 36.4 38.2 L 34.0 33.4 L 38.5 33.8 C 36.8 29.4, 34.0 25.6, 30.8 23.5"
          fill="none" stroke="{ink}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>

    <path d="M 69.2 23.5 C 71.2 29.0, 71.0 36.2, 68.2 41.2 L 65.8 37.2 L 63.6 38.2 L 66.0 33.4 L 61.5 33.8 C 63.2 29.4, 66.0 25.6, 69.2 23.5 Z"
          fill="{white}"/>
    <path d="M 69.2 24.5 C 66.8 27.2, 64.4 30.8, 62.8 33.6 L 66.0 33.4 L 64.8 36.0 C 66.6 32.0, 67.8 28.0, 69.2 24.5 Z"
          fill="{white_shade}"/>
    <path d="M 68.2 41.2 L 65.8 37.2 L 63.6 38.2 L 66.0 33.4 L 61.5 33.8 C 63.2 29.4, 66.0 25.6, 69.2 23.5"
          fill="none" stroke="{ink}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>

    <!-- White cheeks & chin -->
    <path d="M 26.2 53.0 Q 37.5 56.5 46.5 55.2 Q 50.0 52.8 53.5 55.2 Q 62.5 56.5 73.8 53.0
             L 76.2 55.2 C 71.8 63.0, 61.8 68.5, 50.0 71.5 C 38.2 68.5, 28.2 63.0, 23.8 55.2 Z"
          fill="{white}"/>
    <path d="M 29.5 60.5 C 35.5 65.5, 42.5 68.5, 50.0 70.6 C 57.5 68.5, 64.5 65.5, 70.5 60.5
             C 64.5 64.2, 57.5 66.8, 50.0 67.8 C 42.5 66.8, 35.5 64.2, 29.5 60.5 Z"
          fill="{white_shade}"/>

    <!-- Re-stroke clean head perimeter -->
    <path d="M 29.5 18.8
             C 26.2 26.5, 25.5 37.0, 28.8 45.2
             L 23.6 50.8 L 26.8 53.6 L 23.8 55.2
             C 28.2 63.0, 38.2 68.5, 50.0 71.5
             C 61.8 68.5, 71.8 63.0, 76.2 55.2
             L 73.2 53.6 L 76.4 50.8 L 71.2 45.2
             C 74.5 37.0, 73.8 26.5, 70.5 18.8
             C 65.5 20.5, 59.5 25.5, 56.2 29.8
             L 56.8 24.5 C 51.8 26.5, 47.2 28.5, 44.5 30.8
             C 40.5 25.8, 34.8 20.8, 29.5 18.8 Z"
          fill="none" stroke="{ink}" stroke-width="2.7" stroke-linejoin="round"/>

    <!-- Forehead tuft -->
    <path d="M 44.0 31.8 C 44.5 28.2, 50.5 26.5, 56.8 24.5 C 56.4 27.6, 55.6 29.6, 54.8 30.8
             C 57.5 30.6, 60.4 30.4, 62.6 30.2 C 61.2 33.4, 59.4 35.4, 57.5 36.8
             C 59.6 37.4, 61.4 38.4, 62.4 39.2 C 58.6 41.2, 55.2 41.2, 52.4 39.8
             C 52.6 41.6, 53.0 43.0, 53.6 44.2 C 50.4 43.2, 47.4 41.0, 45.5 38.4"
          fill="{fur}" stroke="{ink}" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"/>

    <!-- Left eye, nose & smile -->
    <ellipse cx="40.6" cy="49.2" rx="3.1" ry="4.5" fill="{ink}"/>
    <circle cx="41.4" cy="47.5" r="1.25" fill="{white}"/>
    <path d="M 46.5 53.6 C 46.5 51.8, 53.5 51.8, 53.5 53.6 C 53.5 55.6, 51.4 57.2, 50.0 57.2 C 48.6 57.2, 46.5 55.6, 46.5 53.6 Z"
          fill="{ink}"/>
    <ellipse cx="50.0" cy="53.4" rx="1.7" ry="0.8" fill="#8b422d"/>
    <path d="M 50.0 56.8 L 50.0 59.5 M 44.5 58.6 C 45.4 61.5, 49.4 61.5, 50.0 59.2 C 50.6 61.5, 54.6 61.5, 55.5 58.6"
          fill="none" stroke="{ink}" stroke-width="2.1" stroke-linecap="round" stroke-linejoin="round"/>

    <!-- Pirate eyepatch & red symbol -->
    <path d="M 33.8 37.2 Q 46.5 39.8 56.5 45.2 M 69.8 47.2 L 74.0 46.2"
          fill="none" stroke="{ink}" stroke-width="2.5" stroke-linecap="round"/>
    <path d="M 56.2 44.5 C 59.8 42.8, 66.5 43.4, 70.0 46.4 C 71.2 51.5, 67.2 55.6, 62.5 55.4 C 57.6 55.2, 55.0 50.2, 56.2 44.5 Z"
          fill="{patch_bg}" stroke="{ink}" stroke-width="2.3" stroke-linejoin="round"/>
    <g stroke="{patch_red}" stroke-width="1.35" stroke-linecap="round" stroke-linejoin="round" fill="none">
      <line x1="59.0" y1="49.5" x2="66.5" y2="49.5"/>
      <path d="M 61.0 49.4 L 61.0 47.8 L 62.8 46.6 M 61.0 45.6 L 64.5 48.0 L 66.4 46.6 M 64.5 48.0 L 64.5 49.4"/>
      <path d="M 59.1 52.0 L 61.0 50.8 L 61.0 53.2 M 64.5 50.8 L 64.5 53.2"/>
    </g>
  </g>
</g>"""


def _lerp_pt(p0: Tuple[float, float], p1: Tuple[float, float], t: float) -> Tuple[float, float]:
    return (lerp(p0[0], p1[0], t), lerp(p0[1], p1[1], t))


def _bezier_split_right(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    t: float,
) -> Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float], Tuple[float, float]]:
    """Return cubic Bezier control points for segment [t, 1]."""
    q01 = _lerp_pt(p0, p1, t)
    q12 = _lerp_pt(p1, p2, t)
    q23 = _lerp_pt(p2, p3, t)
    r0 = _lerp_pt(q01, q12, t)
    r1 = _lerp_pt(q12, q23, t)
    s = _lerp_pt(r0, r1, t)
    return s, r1, q23, p3


def _bezier_split_left(
    p0: Tuple[float, float],
    p1: Tuple[float, float],
    p2: Tuple[float, float],
    p3: Tuple[float, float],
    t: float,
) -> Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float], Tuple[float, float]]:
    """Return cubic Bezier control points for segment [0, t]."""
    q01 = _lerp_pt(p0, p1, t)
    q12 = _lerp_pt(p1, p2, t)
    q23 = _lerp_pt(p2, p3, t)
    r0 = _lerp_pt(q01, q12, t)
    r1 = _lerp_pt(q12, q23, t)
    s = _lerp_pt(r0, r1, t)
    return p0, q01, r0, s


def build_periodic_wave(
    layer_id: str,
    base_y: float,
    period: float,
    amp: float,
    phase_x: float,
    fill_color: str,
    shadow_color: str,
    foam_color: str,
    outline_color: str,
    stroke_width: float,
    foam_thickness: float,
    heave_class: str,
    scroll_class: str,
    stroke_opacity: float = 1.0,
    foam_opacity: float = 0.92,
    streak_opacity: float = 0.50,
    shadow_opacity: float = 0.25,
    peak_ratio: float = 0.38,
) -> str:
    """Build a seamless horizontally-scrolling cartoon wave layer."""
    offset = phase_x % period
    start_x = offset - 2.0 * period
    y_trough = base_y + amp * 0.42
    y_peak = base_y - amp * 0.58

    top_cmds: List[str] = [f"M {start_x:.1f} {y_trough:.1f}"]
    foam_paths: List[str] = []
    streak_paths: List[str] = []
    shadow_cmds: List[str] = [f"M {start_x:.1f} {y_trough + foam_thickness * 2.4:.1f}"]

    x0 = start_x
    while x0 < 1920.0 + period:
        x_peak = x0 + peak_ratio * period
        x1 = x0 + period

        f0 = (x0, y_trough)
        f1 = (x0 + 0.17 * period, y_trough)
        f2 = (x_peak - 0.13 * period, y_peak)
        f3 = (x_peak, y_peak)

        b0 = (x_peak, y_peak)
        b1 = (x_peak + 0.20 * period, y_peak)
        b2 = (x1 - 0.22 * period, y_trough)
        b3 = (x1, y_trough)

        top_cmds.append(
            f"C {f1[0]:.1f} {f1[1]:.1f}, {f2[0]:.1f} {f2[1]:.1f}, {f3[0]:.1f} {f3[1]:.1f} "
            f"C {b1[0]:.1f} {b1[1]:.1f}, {b2[0]:.1f} {b2[1]:.1f}, {b3[0]:.1f} {b3[1]:.1f}"
        )

        sy_t = y_trough + foam_thickness * 2.4
        sy_p = y_peak + foam_thickness * 3.1
        shadow_cmds.append(
            f"C {f1[0]:.1f} {sy_t:.1f}, {f2[0]:.1f} {sy_p:.1f}, {f3[0]:.1f} {sy_p:.1f} "
            f"C {b1[0]:.1f} {sy_p:.1f}, {b2[0]:.1f} {sy_t:.1f}, {b3[0]:.1f} {sy_t:.1f}"
        )

        if foam_thickness > 0.5:
            fa = _bezier_split_right(f0, f1, f2, f3, 0.36)
            fb = _bezier_split_left(b0, b1, b2, b3, 0.58)
            p_start = fa[0]
            p_end = fb[3]
            mid_x = x_peak + 0.04 * period
            mid_y = y_peak + foam_thickness
            foam_d = (
                f"M {p_start[0]:.1f} {p_start[1] + 1.0:.1f} "
                f"C {fa[1][0]:.1f} {fa[1][1] + 1.0:.1f}, {fa[2][0]:.1f} {fa[2][1] + 1.0:.1f}, {fa[3][0]:.1f} {fa[3][1] + 1.0:.1f} "
                f"C {fb[1][0]:.1f} {fb[1][1] + 1.0:.1f}, {fb[2][0]:.1f} {fb[2][1] + 1.0:.1f}, {p_end[0]:.1f} {p_end[1] + 1.0:.1f} "
                f"Q {lerp(p_end[0], mid_x, 0.55):.1f} {lerp(p_end[1], mid_y, 0.72) + foam_thickness * 0.25:.1f} {mid_x:.1f} {mid_y:.1f} "
                f"Q {lerp(mid_x, p_start[0], 0.55):.1f} {lerp(mid_y, p_start[1], 0.72) + foam_thickness * 0.15:.1f} {p_start[0]:.1f} {p_start[1] + 1.0:.1f} Z"
            )
            foam_paths.append(f'<path d="{foam_d}" fill="{foam_color}" opacity="{foam_opacity:.2f}"/>')

        if streak_opacity > 0.02:
            sx1 = x_peak + 0.14 * period
            sy1 = y_peak + amp * 0.48 + foam_thickness * 0.9
            sx2 = x_peak + 0.36 * period
            sy2 = y_trough + foam_thickness * 0.65
            streak_paths.append(
                f'<path d="M {sx1:.1f} {sy1:.1f} Q {(sx1 + sx2) * 0.5:.1f} {sy1 + 5.0:.1f} {sx2:.1f} {sy2:.1f}" '
                f'fill="none" stroke="{foam_color}" stroke-width="3.2" stroke-linecap="round" opacity="{streak_opacity:.2f}"/>'
            )
            sx3 = x0 + 0.14 * period
            sy3 = y_trough + foam_thickness * 1.1
            sx4 = x0 + 0.26 * period
            sy4 = y_trough + foam_thickness * 0.5
            streak_paths.append(
                f'<path d="M {sx3:.1f} {sy3:.1f} Q {(sx3 + sx4) * 0.5:.1f} {sy3 - 3.0:.1f} {sx4:.1f} {sy4:.1f}" '
                f'fill="none" stroke="{foam_color}" stroke-width="2.6" stroke-linecap="round" opacity="{streak_opacity * 0.75:.2f}"/>'
            )

        x0 = x1

    end_x = x0
    top_str = " ".join(top_cmds)
    body_d = f"{top_str} L {end_x:.1f} 1120.0 L {start_x:.1f} 1120.0 Z"
    shadow_d = " ".join(shadow_cmds) + f" L {end_x:.1f} 1120.0 L {start_x:.1f} 1120.0 Z"

    return f"""<g id="{layer_id}" class="{heave_class}">
  <g class="{scroll_class}">
    <path d="{body_d}" fill="{fill_color}"/>
    <path d="{shadow_d}" fill="{shadow_color}" opacity="{shadow_opacity:.2f}"/>
    {' '.join(foam_paths)}
    {' '.join(streak_paths)}
    <path d="{top_str}" fill="none" stroke="{outline_color}" stroke-width="{stroke_width:.1f}"
          stroke-linecap="round" stroke-linejoin="round" opacity="{stroke_opacity:.2f}"/>
  </g>
</g>"""


def build_ship_wake(foam_color: str, outline_color: str) -> str:
    """Delicate cartoon bow splash & trailing stern wake in ship-local coordinates."""
    return f"""<g id="ship-wake">
  <!-- Delicate bow wave curl (left waterline) -->
  <path d="M -90 44 Q -108 35 -118 45 Q -106 48 -88 53 Z" fill="{foam_color}" opacity="0.92"/>
  <path d="M -95 40 Q -110 35 -118 44" fill="none" stroke="{outline_color}" stroke-width="3.2" stroke-linecap="round" opacity="0.75"/>
  <!-- Small animated spray droplets at bow -->
  <circle class="spray-pop-a" cx="-122" cy="34" r="2.8" fill="{foam_color}"/>
  <circle class="spray-pop-b" cx="-113" cy="27" r="2.1" fill="{foam_color}"/>
  <circle class="spray-pop-a" cx="-130" cy="40" r="1.9" fill="{foam_color}"/>
  <!-- Trailing stern wake ribbons streaming right -->
  <g class="wake-flow">
    <path d="M 68 50 Q 118 47 166 52 Q 204 56 238 51 Q 198 61 152 57 Q 108 53 68 56 Z"
          fill="{foam_color}" opacity="0.72"/>
    <path d="M 102 43 Q 150 39 200 44 Q 154 46 102 48 Z"
          fill="{foam_color}" opacity="0.50"/>
  </g>
</g>"""


def build_pirate_ship(pal: Dict[str, object], lantern_opacity: float, include_wake: bool = False) -> str:
    """Clean geometric pirate ship in canonical local space centered around (0, 0).

    Sails use dynamic `#sail-grad-main` and `#sail-grad-aft` radial gradients
    generated in `<defs>` so shadows follow the Sun/Moon naturally.
    """
    outline = pal["outline"]
    hull = pal["hull"]
    hull_dark = pal["hull_dark"]

    emblem = build_fox_emblem(-18.0, -83.0, 74.0, tilt_deg=-4.0)
    wake_svg = build_ship_wake(str(pal["foam"]), str(outline)) if include_wake else ""

    return f"""<g id="pirate-ship" class="ship-bob">
  <!-- Bowsprit & Rigging -->
  <g id="rigging" stroke="{outline}" stroke-linecap="round" stroke-linejoin="round">
    <path d="M -84 14 L -142 -66 L -134 -71 L -76 8 Z" fill="{hull}" stroke-width="6"/>
    <line x1="-136" y1="-67" x2="-10" y2="-165" stroke-width="3.5"/>
    <line x1="-136" y1="-67" x2="-10" y2="-234" stroke-width="2.5" opacity="0.85"/>
    <line x1="-122" y1="-46" x2="-92" y2="18" stroke-width="3"/>
    <line x1="-4" y1="-230" x2="52" y2="-174" stroke-width="2.6" opacity="0.85"/>
    <line x1="54" y1="-174" x2="108" y2="-6" stroke-width="3"/>
  </g>

  <!-- Aft / Mizzen Mast & Sails (behind main mast) -->
  <g id="aft-mast">
    <rect x="46" y="-178" width="12" height="214" rx="4" fill="{hull_dark}" stroke="{outline}" stroke-width="6"/>
    <path d="M 18 -106 Q 62 -114 96 -118 Q 84 -78 96 -36 Q 58 -42 18 -34 Q 8 -70 18 -106 Z"
          fill="url(#sail-grad-aft)" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <path d="M 24 -168 Q 62 -175 94 -180 Q 82 -148 92 -120 Q 58 -124 24 -116 Q 15 -142 24 -168 Z"
          fill="url(#sail-grad-aft)" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <path d="M 10 -114 L 106 -128" stroke="{outline}" stroke-width="7" stroke-linecap="round"/>
    <path d="M 10 -114 L 106 -128" stroke="{hull}" stroke-width="3" stroke-linecap="round"/>
    <line x1="36" y1="-34" x2="36" y2="34" stroke="{outline}" stroke-width="4.5"/>
    <line x1="52" y1="-36" x2="52" y2="34" stroke="{outline}" stroke-width="4.5"/>
    <line x1="68" y1="-38" x2="68" y2="34" stroke="{outline}" stroke-width="4.5"/>
  </g>

  <!-- Main Mast, Flag & Sails -->
  <g id="main-mast">
    <line x1="-38" y1="-30" x2="-46" y2="28" stroke="{outline}" stroke-width="3.5" stroke-linecap="round"/>
    <line x1="14" y1="-32" x2="22" y2="30" stroke="{outline}" stroke-width="3.5" stroke-linecap="round"/>
    <rect x="-14" y="-250" width="14" height="275" rx="5" fill="{hull}" stroke="{outline}" stroke-width="6"/>

    <g transform="translate(-4, -242)">
      <g id="pirate-flag" class="flag-wave">
        <path d="M 0 0 C 18 -10, 34 6, 56 -3 C 70 -9, 80 -1, 90 -6 C 78 6, 86 14, 94 20 C 74 26, 54 16, 36 22 C 18 28, 8 18, 0 22 Z"
              fill="{outline}" stroke="{outline}" stroke-width="4" stroke-linejoin="round"/>
      </g>
    </g>

    <path d="M -52 -196 Q -4 -208 38 -216 Q 24 -176 34 -144 Q -10 -142 -50 -132 Q -66 -164 -52 -196 Z"
          fill="url(#sail-grad-main)" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>

    <path d="M -78 -134 L 46 -152" stroke="{outline}" stroke-width="8" stroke-linecap="round"/>
    <path d="M -78 -134 L 46 -152" stroke="{hull}" stroke-width="3.5" stroke-linecap="round"/>

    <path d="M -70 -126 Q -14 -140 38 -144 Q 26 -86 44 -28 Q -12 -36 -74 -26 Q -94 -78 -70 -126 Z"
          fill="url(#sail-grad-main)" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>

    {emblem}
  </g>

  <!-- Hull & Deck -->
  <g id="hull">
    <path d="M 62 -4 L 114 -12 L 106 32 L 58 38 Z"
          fill="{hull_dark}" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <path d="M -98 -6 C -80 4, -36 16, 42 22 C 62 24, 78 6, 98 4 L 118 2 C 110 46, 84 82, 48 92 C -4 106, -54 96, -74 74 C -92 52, -100 22, -98 -6 Z"
          fill="{hull}" stroke="{outline}" stroke-width="6.5" stroke-linejoin="round"/>
    <path d="M -84 44 C -40 58, 22 64, 88 52 C 78 72, 64 86, 44 91 C -4 102, -52 93, -72 72 C -78 64, -82 54, -84 44 Z"
          fill="{hull_dark}" opacity="0.55"/>
    <path d="M -92 22 C -42 36, 18 42, 108 32" fill="none" stroke="{outline}" stroke-width="4.5" stroke-linecap="round"/>
    <path d="M -85 44 C -36 56, 20 62, 98 52" fill="none" stroke="{outline}" stroke-width="4.5" stroke-linecap="round"/>
    <path d="M -73 64 C -30 76, 18 80, 78 72" fill="none" stroke="{outline}" stroke-width="4.5" stroke-linecap="round"/>
    <path d="M -98 -6 C -80 4, -36 16, 42 22 C 62 24, 78 6, 98 4 L 118 2 C 110 46, 84 82, 48 92 C -4 106, -54 96, -74 74 C -92 52, -100 22, -98 -6 Z"
          fill="none" stroke="{outline}" stroke-width="6.5" stroke-linejoin="round"/>

    <circle cx="-54" cy="14" r="6.5" fill="{outline}"/>
    <circle cx="-22" cy="22" r="6.5" fill="{outline}"/>
    <circle cx="12" cy="27" r="6.5" fill="{outline}"/>
    <circle cx="46" cy="30" r="6.5" fill="{outline}"/>
    <circle cx="90" cy="16" r="5.5" fill="{outline}"/>

    <g opacity="{lantern_opacity}">
      <circle cx="-54" cy="14" r="3.2" fill="#ffd97d"/>
      <circle cx="-22" cy="22" r="3.2" fill="#ffd97d"/>
      <circle cx="12" cy="27" r="3.2" fill="#ffd97d"/>
      <circle cx="46" cy="30" r="3.2" fill="#ffd97d"/>
      <circle cx="116" cy="-12" r="14" fill="#ffbe55" opacity="0.30"/>
      <circle cx="116" cy="-12" r="5.5" fill="#fff0a8" stroke="{outline}" stroke-width="3"/>
    </g>
  </g>
  {wake_svg}
</g>"""


def build_stars_group(
    positions: List[Tuple[float, float, float, str]],
    color: str,
    opacity: float,
) -> str:
    """Build crisp 4-point diamond stars & dots."""
    if opacity <= 0.01:
        return '<g id="stars" opacity="0"></g>'
    items: List[str] = []
    for idx, (x, y, sz, kind) in enumerate(positions):
        cls = "star-twinkle-a" if idx % 2 == 0 else "star-twinkle-b"
        if kind == "star":
            r_in = sz * 0.28
            d = (
                f"M {x:.1f} {y - sz:.1f} "
                f"Q {x + r_in:.1f} {y - r_in:.1f} {x + sz:.1f} {y:.1f} "
                f"Q {x + r_in:.1f} {y + r_in:.1f} {x:.1f} {y + sz:.1f} "
                f"Q {x - r_in:.1f} {y + r_in:.1f} {x - sz:.1f} {y:.1f} "
                f"Q {x - r_in:.1f} {y - r_in:.1f} {x:.1f} {y - sz:.1f} Z"
            )
            items.append(f'  <path class="{cls}" d="{d}" fill="{color}"/>')
        else:
            items.append(f'  <circle class="{cls}" cx="{x:.1f}" cy="{y:.1f}" r="{sz:.1f}" fill="{color}"/>')
    return f'<g id="stars" opacity="{opacity:.3f}">\n' + "\n".join(items) + "\n</g>"


def build_moon_phase_path(r: float, phase: float) -> str:
    """Build exact SVG path for the illuminated part of a Moon of radius r centered at (0, 0)."""
    elong = 2.0 * math.pi * (phase % 1.0)
    c = math.cos(elong)
    illum = 0.5 * (1.0 - c)

    if illum <= 0.004:
        return ""
    if illum >= 0.996:
        return (
            f"M 0 {-r:.2f} "
            f"A {r:.2f} {r:.2f} 0 1 1 0 {r:.2f} "
            f"A {r:.2f} {r:.2f} 0 1 1 0 {-r:.2f} Z"
        )

    rx = abs(c) * r
    if rx < 0.05:
        return f"M 0 {-r:.2f} A {r:.2f} {r:.2f} 0 0 1 0 {r:.2f} L 0 {-r:.2f} Z"

    term_sweep = 0 if c > 0.0 else 1
    return (
        f"M 0 {-r:.2f} "
        f"A {r:.2f} {r:.2f} 0 0 1 0 {r:.2f} "
        f"A {rx:.2f} {r:.2f} 0 0 {term_sweep} 0 {-r:.2f} Z"
    )


def build_moon_svg(
    mx: float,
    my: float,
    moon_r: float,
    moon_phase: float,
    limb_angle_deg: float,
    night_factor: float,
    sky_bg_color: str,
) -> str:
    """Render the Moon with accurate astronomical phase, earthshine, maria & glow."""
    illum = moon_illumination(moon_phase)
    lit_path = build_moon_phase_path(moon_r, moon_phase)

    glow_scale = 0.12 + 0.88 * illum
    outer_glow_op = 0.14 * glow_scale
    inner_glow_op = 0.24 * glow_scale

    earthshine_op = round(0.05 + 0.07 * (1.0 - illum), 3)
    rim_op = round(0.10 + 0.14 * (1.0 - illum), 3)

    lit_elements = ""
    if lit_path:
        lit_elements = f"""      <clipPath id="moon-lit-clip">
        <path d="{lit_path}"/>
      </clipPath>
      <path d="{lit_path}" fill="#f5f8ff"/>
      <g clip-path="url(#moon-lit-clip)" fill="#c9d8f0" opacity="0.22">
        <circle cx="{moon_r * 0.26:.1f}" cy="{-moon_r * 0.22:.1f}" r="{moon_r * 0.22:.1f}"/>
        <circle cx="{-moon_r * 0.18:.1f}" cy="{moon_r * 0.14:.1f}" r="{moon_r * 0.28:.1f}"/>
        <circle cx="{moon_r * 0.16:.1f}" cy="{moon_r * 0.36:.1f}" r="{moon_r * 0.14:.1f}"/>
      </g>"""

    return f"""  <g id="moon" opacity="{night_factor:.3f}" transform="translate({mx:.1f}, {my:.1f})">
    <circle cx="0" cy="0" r="{moon_r * 2.4:.1f}" fill="#cfe2ff" opacity="{outer_glow_op:.3f}"/>
    <circle cx="0" cy="0" r="{moon_r * 1.5:.1f}" fill="#dcebff" opacity="{inner_glow_op:.3f}"/>
    <circle cx="0" cy="0" r="{moon_r:.1f}" fill="{sky_bg_color}"/>
    <circle cx="0" cy="0" r="{moon_r:.1f}" fill="#9eb8e8" opacity="{earthshine_op:.3f}"/>
    <circle cx="0" cy="0" r="{moon_r - 0.5:.1f}" fill="none" stroke="#c8dcff" stroke-width="1.0" opacity="{rim_op:.3f}"/>
    <g transform="rotate({limb_angle_deg:.1f})">
{lit_elements}
    </g>
  </g>"""


def build_celestial_body(
    sun_alt: float,
    sun_az: float,
    sun_x: float,
    sun_y: float,
    sun_r: float,
    moon_alt: float,
    moon_az: float,
    moon_x: float,
    moon_y: float,
    moon_r: float,
    moon_phase: float,
    pal: Dict[str, object],
    horizon_y: float,
    sky_height: float,
    sky_mid_stop: float = 0.58,
    phase_overridden: bool = False,
) -> str:
    """Render Sun (when above/near horizon) and accurately phased Moon (at twilight/night)."""
    parts: List[str] = ['<g id="celestial">']

    sun_vis = clamp((sun_alt + 5.0) / 6.0, 0.0, 1.0)
    if sun_vis > 0.01 and sun_y < horizon_y + sun_r * 1.4:
        parts.append(
            f"""  <g id="sun" opacity="{sun_vis:.3f}">
    <circle cx="{sun_x:.1f}" cy="{sun_y:.1f}" r="{sun_r * 3.1:.1f}" fill="{pal['sun_glow']}" opacity="0.16"/>
    <circle cx="{sun_x:.1f}" cy="{sun_y:.1f}" r="{sun_r * 2.0:.1f}" fill="{pal['sun_glow']}" opacity="0.28"/>
    <circle cx="{sun_x:.1f}" cy="{sun_y:.1f}" r="{sun_r * 1.35:.1f}" fill="{pal['sun_color']}" opacity="0.45"/>
    <circle cx="{sun_x:.1f}" cy="{sun_y:.1f}" r="{sun_r:.1f}" fill="{pal['sun_color']}"/>
  </g>"""
        )

    night_factor = clamp((-0.5 - sun_alt) / 8.0, 0.0, 1.0)
    if night_factor > 0.01:
        mx, my, using_fallback = resolve_moon_position(moon_alt, moon_x, moon_y, moon_r)
        if using_fallback or phase_overridden:
            limb_angle = 0.0 if (moon_phase % 1.0) < 0.5 else 180.0
        else:
            limb_angle = moon_bright_limb_angle(sun_alt, sun_az, moon_alt, moon_az, moon_phase)

        sky_bg = sample_sky_color(pal, my, sky_height, mid_stop=sky_mid_stop)
        parts.append(
            build_moon_svg(mx, my, moon_r, moon_phase, limb_angle, night_factor, sky_bg)
        )

    parts.append("</g>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 1. Circular Badge Icon (512x512)
# ---------------------------------------------------------------------------
def render_icon_svg() -> str:
    """Render the clean vector fox head favicon (512x512, transparent background)."""
    ink = "#0f2030"
    fur = "#fb7522"
    fur_dark = "#e35a15"
    white = "#ffffff"
    white_shade = "#c9d8e6"
    nose_hi = "#7e3d2b"
    bandana = "#d626a6"
    bandana_dark = "#9e1478"

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512"
     role="img" aria-label="Fox Favicon">
  <title>Fox Favicon</title>

  <!-- 1. Magenta Bandana / Scarf -->
  <g id="fox-bandana">
    <path d="M 152 350
             Q 256 402 360 350
             C 374 370, 372 396, 360 416
             C 332 448, 294 472, 256 488
             C 218 472, 180 448, 152 416
             C 140 396, 138 370, 152 350 Z"
          fill="{bandana}" stroke="{ink}" stroke-width="14" stroke-linejoin="round"/>
    <!-- Bandana shading & folds -->
    <path d="M 156 356 Q 256 404 356 356 C 364 370, 360 388, 348 398
             Q 256 442 164 398 C 152 388, 148 370, 156 356 Z"
          fill="{bandana_dark}" opacity="0.55"/>
    <path d="M 176 420 Q 256 456 336 420 Q 302 458 256 476 Q 210 458 176 420 Z"
          fill="{bandana_dark}" opacity="0.35"/>
    <path d="M 156 382 Q 178 402 204 410" fill="none" stroke="{ink}" stroke-width="10" stroke-linecap="round"/>
    <path d="M 216 398 Q 282 406 346 376" fill="none" stroke="{ink}" stroke-width="10" stroke-linecap="round"/>
    <path d="M 226 428 Q 286 436 344 402" fill="none" stroke="{bandana_dark}" stroke-width="9" stroke-linecap="round"/>
  </g>

  <!-- 2. Fox Head Base -->
  <g id="fox-head">
    <path d="M 102 28
             C 78 92, 74 168, 102 208
             L 62 246 L 84 266 L 64 276
             C 96 332, 166 372, 256 392
             C 346 372, 416 332, 448 276
             L 428 266 L 450 246 L 410 208
             C 438 168, 434 92, 410 28
             C 368 44, 326 84, 304 114
             L 308 66
             C 268 84, 230 100, 206 118
             C 180 82, 140 44, 102 28 Z"
          fill="{fur}" stroke="{ink}" stroke-width="14" stroke-linejoin="round"/>

    <!-- Subtle right-cheek orange shadow -->
    <path d="M 382 186 C 392 214, 404 236, 424 252 L 398 272 C 384 246, 376 218, 374 190 Z"
          fill="{fur_dark}" opacity="0.75"/>

    <!-- Left Inner Ear -->
    <path d="M 114 66
             C 98 106, 100 154, 120 184
             L 138 160 L 152 164 L 136 132 L 166 136
             C 152 106, 134 80, 114 66 Z"
          fill="{white}"/>
    <path d="M 114 66 C 132 82, 148 104, 160 128 L 138 126 C 130 104, 122 84, 114 66 Z"
          fill="{white_shade}"/>
    <path d="M 120 184 L 138 160 L 152 164 L 136 132 L 166 136 C 152 106, 134 80, 114 66"
          fill="none" stroke="{ink}" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>

    <!-- Right Inner Ear -->
    <path d="M 398 66
             C 414 106, 412 154, 392 184
             L 374 160 L 360 164 L 376 132 L 346 136
             C 360 106, 378 80, 398 66 Z"
          fill="{white}"/>
    <path d="M 398 66 C 380 82, 364 104, 352 128 L 374 126 C 382 104, 390 84, 398 66 Z"
          fill="{white_shade}"/>
    <path d="M 392 184 L 374 160 L 360 164 L 376 132 L 346 136 C 360 106, 378 80, 398 66"
          fill="none" stroke="{ink}" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>

    <!-- White Cheeks & Chin -->
    <path d="M 78 262
             Q 162 292 222 272
             Q 256 254 290 272
             Q 350 292 434 262
             L 448 276
             C 416 332, 346 372, 256 392
             C 166 372, 96 332, 64 276 Z"
          fill="{white}"/>
    <!-- Chin soft shadow -->
    <path d="M 110 318
             C 154 352, 204 374, 256 386
             C 308 374, 358 352, 402 318
             C 358 344, 308 362, 256 368
             C 204 362, 154 344, 110 318 Z"
          fill="{white_shade}"/>

    <!-- Re-stroke Clean Head Perimeter -->
    <path d="M 102 28
             C 78 92, 74 168, 102 208
             L 62 246 L 84 266 L 64 276
             C 96 332, 166 372, 256 392
             C 346 372, 416 332, 448 276
             L 428 266 L 450 246 L 410 208
             C 438 168, 434 92, 410 28
             C 368 44, 326 84, 304 114
             L 308 66
             C 268 84, 230 100, 206 118
             C 180 82, 140 44, 102 28 Z"
          fill="none" stroke="{ink}" stroke-width="14" stroke-linejoin="round"/>

    <!-- Forehead Tuft Shadow -->
    <path d="M 224 176
             C 242 202, 266 212, 280 208
             C 276 196, 274 186, 276 180
             C 298 188, 322 184, 340 168
             C 328 160, 316 154, 304 148
             C 318 136, 330 120, 334 102
             C 306 106, 286 112, 274 116
             L 224 176 Z"
          fill="{fur_dark}" opacity="0.85"/>

    <!-- Forehead Tuft -->
    <path d="M 202 122
             C 218 92, 262 78, 290 62
             C 296 80, 292 98, 282 108
             C 302 104, 318 102, 330 100
             C 326 122, 314 140, 298 150
             C 310 156, 322 162, 328 168
             C 308 184, 282 186, 260 176
             C 262 186, 264 194, 266 200
             C 244 196, 226 180, 214 162"
          fill="{fur}" stroke="{ink}" stroke-width="12" stroke-linecap="round" stroke-linejoin="round"/>

    <!-- Symmetrical Eyes -->
    <ellipse cx="180" cy="232" rx="20" ry="30" fill="{ink}"/>
    <circle cx="186" cy="220" r="6.5" fill="{white}"/>

    <ellipse cx="332" cy="232" rx="20" ry="30" fill="{ink}"/>
    <circle cx="338" cy="220" r="6.5" fill="{white}"/>

    <!-- Nose -->
    <path d="M 228 264 C 228 250, 284 250, 284 264 C 284 280, 266 292, 256 292 C 246 292, 228 280, 228 264 Z"
          fill="{ink}"/>
    <ellipse cx="250" cy="262" rx="9" ry="4.5" fill="{nose_hi}"/>

    <!-- Smile -->
    <path d="M 256 288 L 256 308
             M 214 300 C 222 322, 250 322, 256 304
             C 262 322, 290 322, 298 300"
          fill="none" stroke="{ink}" stroke-width="11" stroke-linecap="round" stroke-linejoin="round"/>
  </g>
</svg>
"""

# ---------------------------------------------------------------------------
# 2. Panoramic Login Scene (1920x1080)
# ---------------------------------------------------------------------------

def render_scene_svg(
    dt_utc: dt.datetime,
    ship_x: float = 960.0,
    moon_phase_override: Optional[float] = None,
) -> str:
    sun_alt, sun_az = solar_position(dt_utc)
    moon_alt, moon_az, real_phase = moon_position_and_phase(dt_utc)
    moon_phase = (moon_phase_override % 1.0) if moon_phase_override is not None else real_phase
    pal = compute_palette(sun_alt)

    horizon_y = 650.0
    sun_x = map_azimuth_to_x(sun_az, 180.0, 1740.0)
    sun_y = map_altitude_to_y(sun_alt, horizon_y, 130.0, max_alt=65.0)
    moon_x = map_azimuth_to_x(moon_az, 220.0, 1700.0)
    moon_y = map_altitude_to_y(moon_alt, horizon_y - 30.0, 145.0, max_alt=65.0)
    eff_moon_x, eff_moon_y, _ = resolve_moon_position(moon_alt, moon_x, moon_y, 40.0)

    sail_defs = build_sail_lighting_defs(
        pal,
        sun_alt,
        sun_x,
        sun_y,
        eff_moon_x,
        eff_moon_y,
        moon_phase,
        sail_cx=ship_x,
        sail_cy=624.0,
        soft_z=220.0,
    )

    illum = moon_illumination(moon_phase)
    refl_x = sun_x if sun_alt > -4.0 else eff_moon_x
    refl_opacity = float(pal["reflection_opacity"])
    if sun_alt <= -4.0:
        refl_opacity = round(refl_opacity * (0.15 + 0.85 * illum), 3)

    scene_stars: List[Tuple[float, float, float, str]] = [
        (185, 135, 12, "star"),
        (340, 240, 8, "star"),
        (510, 115, 10, "star"),
        (690, 210, 13, "star"),
        (860, 105, 8, "star"),
        (1090, 145, 12, "star"),
        (1270, 95, 10, "star"),
        (1465, 220, 13, "star"),
        (1640, 130, 11, "star"),
        (1785, 260, 9, "star"),
        (120, 310, 4.0, "dot"),
        (260, 180, 3.5, "dot"),
        (425, 290, 4.0, "dot"),
        (595, 170, 3.5, "dot"),
        (760, 130, 3.5, "dot"),
        (945, 185, 4.0, "dot"),
        (1165, 220, 3.5, "dot"),
        (1345, 175, 4.0, "dot"),
        (1555, 140, 3.5, "dot"),
        (1715, 195, 4.0, "dot"),
        (1830, 145, 3.5, "dot"),
        (230, 380, 3.0, "dot"),
        (1620, 355, 3.0, "dot"),
    ]
    stars_svg = build_stars_group(scene_stars, "#fff7e6", float(pal["star_opacity"]))

    celestial_svg = build_celestial_body(
        sun_alt, sun_az, sun_x, sun_y, 58.0,
        moon_alt, moon_az, moon_x, moon_y, 40.0, moon_phase,
        pal, horizon_y=horizon_y, sky_height=horizon_y, sky_mid_stop=0.58,
        phase_overridden=(moon_phase_override is not None),
    )
    ship_svg = build_pirate_ship(pal, float(pal["lantern_opacity"]), include_wake=True)

    outline = pal["outline"]
    water_base = pal["water_base"]
    water_light = pal["water_light"]
    water_dark = pal["water_dark"]
    foam = pal["foam"]
    water_mid = lerp_color(str(water_base), str(water_light), 0.45)

    waves_far = build_periodic_wave(
        layer_id="waves-far",
        base_y=692.0,
        period=480.0,
        amp=11.0,
        phase_x=40.0,
        fill_color=str(water_base),
        shadow_color=str(water_dark),
        foam_color=str(foam),
        outline_color=str(outline),
        stroke_width=3.5,
        foam_thickness=3.5,
        heave_class="heave-far",
        scroll_class="scroll-480",
        stroke_opacity=0.45,
        foam_opacity=0.35,
        streak_opacity=0.18,
        shadow_opacity=0.22,
        peak_ratio=0.42,
    )
    waves_mid_back = build_periodic_wave(
        layer_id="waves-mid-back",
        base_y=772.0,
        period=640.0,
        amp=16.0,
        phase_x=290.0,
        fill_color=water_mid,
        shadow_color=str(water_dark),
        foam_color=str(foam),
        outline_color=str(outline),
        stroke_width=5.5,
        foam_thickness=7.0,
        heave_class="heave-mid-back",
        scroll_class="scroll-640-slow",
        stroke_opacity=0.85,
        foam_opacity=0.82,
        streak_opacity=0.42,
        shadow_opacity=0.28,
        peak_ratio=0.38,
    )
    waves_mid_front = build_periodic_wave(
        layer_id="waves-mid-front",
        base_y=816.0,
        period=640.0,
        amp=20.0,
        phase_x=60.0,
        fill_color=str(water_light),
        shadow_color=str(water_dark),
        foam_color=str(foam),
        outline_color=str(outline),
        stroke_width=6.5,
        foam_thickness=9.5,
        heave_class="heave-mid-front",
        scroll_class="scroll-640-fast",
        stroke_opacity=1.0,
        foam_opacity=0.95,
        streak_opacity=0.58,
        shadow_opacity=0.38,
        peak_ratio=0.36,
    )
    waves_front = build_periodic_wave(
        layer_id="waves-front",
        base_y=942.0,
        period=960.0,
        amp=34.0,
        phase_x=420.0,
        fill_color=str(water_dark),
        shadow_color=str(outline),
        foam_color=str(foam),
        outline_color=str(outline),
        stroke_width=7.0,
        foam_thickness=12.0,
        heave_class="heave-front",
        scroll_class="scroll-960",
        stroke_opacity=1.0,
        foam_opacity=0.92,
        streak_opacity=0.48,
        shadow_opacity=0.28,
        peak_ratio=0.35,
    )

    phase_txt = f"{moon_phase_label(moon_phase)}, {illum * 100:.0f}%"

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" width="1920" height="1080"
     preserveAspectRatio="xMidYMid slice" role="img" aria-label="Authentik Pirate Ship Panorama">
  <title>Authentik Pirate Scene — Paris ({dt_utc.strftime('%Y-%m-%d %H:%M UTC')}, Sun alt={sun_alt:.1f}°, az={sun_az:.1f}°, Lune : {phase_txt})</title>
  <defs>
    <linearGradient id="sky-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{pal['sky_top']}"/>
      <stop offset="58%" stop-color="{pal['sky_mid']}"/>
      <stop offset="100%" stop-color="{pal['sky_horizon']}"/>
    </linearGradient>
    <linearGradient id="ocean-grad" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{water_base}"/>
      <stop offset="55%" stop-color="{water_dark}"/>
      <stop offset="100%" stop-color="{outline}"/>
    </linearGradient>
    <radialGradient id="horizon-glow" cx="{sun_x / 1920.0:.3f}" cy="1" r="0.55">
      <stop offset="0%" stop-color="{pal['sun_glow']}" stop-opacity="{pal['horizon_glow_opacity']}"/>
      <stop offset="100%" stop-color="{pal['sun_glow']}" stop-opacity="0"/>
    </radialGradient>
{sail_defs}
    <clipPath id="sky-clip">
      <rect x="0" y="0" width="1920" height="{horizon_y:.0f}"/>
    </clipPath>
    <style>
      .ship-bob {{
        transform-box: fill-box;
        transform-origin: 50% 75%;
        animation: shipBob 6.5s ease-in-out infinite;
      }}
      .flag-wave {{
        transform-box: fill-box;
        transform-origin: 0% 50%;
        animation: flagWave 2.8s ease-in-out infinite;
      }}
      .cloud-drift-a {{ animation: cloudDrift 48s ease-in-out infinite; }}
      .cloud-drift-b {{ animation: cloudDrift 62s ease-in-out -18s infinite; }}

      .heave-far       {{ animation: heaveFar 7.0s ease-in-out infinite; }}
      .heave-mid-back  {{ animation: heaveMid 5.8s ease-in-out -1.5s infinite; }}
      .heave-mid-front {{ animation: heaveMid 4.9s ease-in-out -0.6s infinite; }}
      .heave-front     {{ animation: heaveFront 4.4s ease-in-out -2.2s infinite; }}

      .scroll-480      {{ animation: scroll480 22s linear infinite; }}
      .scroll-640-slow {{ animation: scroll640 14s linear infinite; }}
      .scroll-640-fast {{ animation: scroll640 9.0s linear infinite; }}
      .scroll-960      {{ animation: scroll960 6.8s linear infinite; }}

      .shimmer {{ animation: shimmer 4.2s ease-in-out infinite; }}
      .spray-pop-a {{ animation: sprayPop 2.4s ease-out infinite; }}
      .spray-pop-b {{ animation: sprayPop 2.4s ease-out 1.1s infinite; }}
      .wake-flow {{
        transform-box: fill-box;
        transform-origin: 0% 50%;
        animation: wakeFlow 3.2s ease-in-out infinite;
      }}
      .star-twinkle-a {{ animation: twinkle 4.5s ease-in-out infinite; }}
      .star-twinkle-b {{ animation: twinkle 6.0s ease-in-out 1.5s infinite; }}

      @keyframes shipBob {{
        0%, 100% {{ transform: translateY(3px) rotate(-1.8deg); }}
        50%      {{ transform: translateY(-5px) rotate(2.0deg); }}
      }}
      @keyframes flagWave {{
        0%, 100% {{ transform: scaleX(1) skewY(0deg); }}
        50%      {{ transform: scaleX(0.91) skewY(-4.5deg); }}
      }}
      @keyframes cloudDrift {{
        0%, 100% {{ transform: translateX(-18px); }}
        50%      {{ transform: translateX(22px); }}
      }}
      @keyframes heaveFar   {{ 0%, 100% {{ transform: translateY(-2px); }} 50% {{ transform: translateY(3px); }} }}
      @keyframes heaveMid   {{ 0%, 100% {{ transform: translateY(-3px); }} 50% {{ transform: translateY(3px); }} }}
      @keyframes heaveFront {{ 0%, 100% {{ transform: translateY(-5px); }} 50% {{ transform: translateY(5px); }} }}
      @keyframes scroll480  {{ from {{ transform: translateX(0px); }} to {{ transform: translateX(480px); }} }}
      @keyframes scroll640  {{ from {{ transform: translateX(0px); }} to {{ transform: translateX(640px); }} }}
      @keyframes scroll960  {{ from {{ transform: translateX(0px); }} to {{ transform: translateX(960px); }} }}
      @keyframes shimmer    {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.65; }} }}
      @keyframes sprayPop {{
        0%   {{ transform: translate(0px, 2px) scale(0.7); opacity: 0; }}
        35%  {{ opacity: 0.9; }}
        100% {{ transform: translate(10px, -9px) scale(1.05); opacity: 0; }}
      }}
      @keyframes wakeFlow {{
        0%, 100% {{ transform: scaleX(0.96) translateY(0px); opacity: 0.85; }}
        50%      {{ transform: scaleX(1.05) translateY(1.5px); opacity: 1; }}
      }}
      @keyframes twinkle {{
        0%, 100% {{ opacity: 1; }}
        50%      {{ opacity: 0.42; }}
      }}
      @media (prefers-reduced-motion: reduce) {{
        * {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <!-- 1. Sky & Horizon Glow -->
  <g id="sky" clip-path="url(#sky-clip)">
    <rect x="0" y="0" width="1920" height="{horizon_y:.0f}" fill="url(#sky-grad)"/>
    <rect x="0" y="0" width="1920" height="{horizon_y:.0f}" fill="url(#horizon-glow)"/>
    {stars_svg}
    {celestial_svg}
    <!-- Stylized Cartoon Clouds -->
    <g id="clouds" fill="{pal['cloud_fill']}" opacity="{pal['cloud_opacity']}">
      <g class="cloud-drift-a">
        <path d="M 180 280 Q 210 245 255 252 Q 285 215 340 228 Q 385 218 410 255 Q 445 258 455 280 Z"/>
        <path d="M 1340 230 Q 1370 198 1418 205 Q 1455 170 1510 185 Q 1560 180 1585 212 Q 1620 214 1630 230 Z"/>
      </g>
      <g class="cloud-drift-b">
        <path d="M 650 355 Q 675 330 715 336 Q 742 308 788 320 Q 825 322 840 355 Z" opacity="0.72"/>
        <path d="M 1110 330 Q 1140 298 1190 306 Q 1225 278 1272 292 Q 1305 298 1318 330 Z" opacity="0.78"/>
      </g>
    </g>
  </g>

  <!-- 2. Ocean Base & Celestial Reflection -->
  <g id="ocean-base">
    <rect x="0" y="{horizon_y:.0f}" width="1920" height="{1080 - horizon_y:.0f}" fill="url(#ocean-grad)"/>
    <line x1="0" y1="{horizon_y:.0f}" x2="1920" y2="{horizon_y:.0f}" stroke="{outline}" stroke-width="4" opacity="0.40"/>
    <g id="water-reflection" fill="{pal['reflection_color']}" opacity="{refl_opacity}">
      <g class="shimmer">
        <ellipse cx="{refl_x:.1f}" cy="668" rx="135" ry="6"/>
        <ellipse cx="{refl_x + 8:.1f}" cy="692" rx="102" ry="5"/>
        <ellipse cx="{refl_x - 10:.1f}" cy="718" rx="76" ry="4.5"/>
        <ellipse cx="{refl_x + 6:.1f}" cy="744" rx="52" ry="3.8"/>
      </g>
    </g>
  </g>

  <!-- 3. Far & Mid-Back Parallax Swell -->
  {waves_far}
  {waves_mid_back}

  <!-- 4. Pirate Ship & Waterline Wake (submerged hull hidden behind waves-mid-front) -->
  <g transform="translate({ship_x:.1f}, 758) scale(1.22)">
    {ship_svg}
  </g>

  <!-- 5. Foreground Parallax Swell -->
  {waves_mid_front}
  {waves_front}

  <!-- 6. Subtle Atmospheric Ambient Tint -->
  <rect id="ambient-tint" x="0" y="0" width="1920" height="1080"
        fill="{pal['ambient_tint']}" opacity="{pal['ambient_opacity']}" pointer-events="none"/>
</svg>
"""


# ---------------------------------------------------------------------------
# Atomic write & CLI
# ---------------------------------------------------------------------------

def atomic_write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def parse_utc_datetime(value: str | None) -> dt.datetime:
    if not value:
        return dt.datetime.now(dt.timezone.utc)
    normalized = value.strip().replace("Z", "+00:00")
    parsed = dt.datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _build_http_server(default_ship_x: float) -> type[BaseHTTPRequestHandler]:
    class PirateSvgHandler(BaseHTTPRequestHandler):
        def _handle_request(self, send_body: bool) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path == "/healthz":
                body = b"ok\n"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if send_body:
                    self.wfile.write(body)
                return

            qs = parse_qs(parsed.query)
            dt_param = qs.get("datetime", [None])[0]
            try:
                dt_utc = parse_utc_datetime(dt_param)
            except ValueError:
                self.send_error(400, "Invalid datetime parameter")
                return

            ship_x_raw = qs.get("ship_x", [None])[0]
            try:
                ship_x = float(ship_x_raw) if ship_x_raw is not None else default_ship_x
            except ValueError:
                self.send_error(400, "Invalid ship_x parameter")
                return

            moon_phase_raw = qs.get("moon_phase", [None])[0]
            try:
                moon_phase_override = float(moon_phase_raw) if moon_phase_raw is not None else None
            except ValueError:
                self.send_error(400, "Invalid moon_phase parameter")
                return

            if path in ("/pirate-assets/pirate-scene.svg", "/pirate-scene.svg"):
                svg = render_scene_svg(dt_utc, ship_x=ship_x, moon_phase_override=moon_phase_override)
            elif path in ("/pirate-assets/pirate-icon.svg", "/pirate-icon.svg"):
                svg = render_icon_svg(dt_utc, moon_phase_override=moon_phase_override)
            else:
                self.send_error(404, "Not Found")
                return

            payload = svg.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
            self.send_header("Pragma", "no-cache")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if send_body:
                self.wfile.write(payload)

        def do_GET(self) -> None:  # noqa: N802
            self._handle_request(send_body=True)

        def do_HEAD(self) -> None:  # noqa: N802
            self._handle_request(send_body=False)

        def log_message(self, format: str, *args: object) -> None:
            if self.path == "/healthz":
                return
            super().log_message(format, *args)

    return PirateSvgHandler


class _ReusableHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve_http(host: str, port: int, default_ship_x: float) -> None:
    handler = _build_http_server(default_ship_x)
    server = _ReusableHTTPServer((host, port), handler)
    print(f"Serving Paris solar/lunar pirate SVGs on http://{host}:{port}/pirate-assets/ (ship_x={default_ship_x})")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main() -> None:
    env_ship_x = float(os.environ.get("SHIP_X", "960"))
    parser = argparse.ArgumentParser(
        description="Render Paris-synchronized pirate ship SVGs for Authentik."
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Run a lightweight HTTP server rendering SVGs on demand instead of writing files",
    )
    parser.add_argument(
        "--host",
        default="0.0.0.0",
        help="Bind host for --serve mode (default: 0.0.0.0)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("PORT", "8080")),
        help="Bind port for --serve mode (default: 8080)",
    )
    parser.add_argument(
        "--datetime",
        dest="dt_iso",
        default=None,
        help="ISO-8601 UTC timestamp (default: now UTC), e.g. 2026-12-24T01:28:00Z",
    )
    parser.add_argument(
        "--moon-phase",
        dest="moon_phase",
        type=float,
        default=None,
        help="Optional override for lunar phase in [0.0, 1.0) (0=New, 0.25=1st Qtr, 0.5=Full, 0.75=Last Qtr)",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "generated",
        help="Output directory for generated SVGs",
    )
    parser.add_argument(
        "--mode",
        choices=("all", "icon", "scene"),
        default="all",
        help="Which SVG asset(s) to generate",
    )
    parser.add_argument(
        "--ship-x",
        type=float,
        default=env_ship_x,
        help="Horizontal center of the ship in pirate-scene.svg (default 960; use ~1180 for sidebar_left)",
    )
    parser.add_argument(
        "--icon-name",
        default="pirate-icon.svg",
        help="Filename for icon SVG (default: pirate-icon.svg)",
    )
    parser.add_argument(
        "--scene-name",
        default="pirate-scene.svg",
        help="Filename for scene SVG (default: pirate-scene.svg)",
    )
    args = parser.parse_args()

    if args.serve:
        serve_http(args.host, args.port, args.ship_x)
        return

    dt_utc = parse_utc_datetime(args.dt_iso)
    alt, az = solar_position(dt_utc)
    m_alt, m_az, m_phase = moon_position_and_phase(dt_utc)
    eff_phase = (args.moon_phase % 1.0) if args.moon_phase is not None else m_phase

    if args.mode in ("all", "icon"):
        atomic_write(args.out_dir / args.icon_name, render_icon_svg(dt_utc, moon_phase_override=args.moon_phase))
    if args.mode in ("all", "scene"):
        atomic_write(
            args.out_dir / args.scene_name,
            render_scene_svg(dt_utc, ship_x=args.ship_x, moon_phase_override=args.moon_phase),
        )

    print(
        f"Rendered ({args.mode}) for Paris @ {dt_utc.strftime('%Y-%m-%d %H:%M:%S UTC')} "
        f"-> solar alt={alt:.2f}°, az={az:.2f}° | "
        f"lunar alt={m_alt:.2f}°, az={m_az:.2f}°, phase={eff_phase:.3f} "
        f"({moon_phase_label(eff_phase)}, {moon_illumination(eff_phase) * 100:.0f}%) "
        f"-> {args.out_dir}"
    )


if __name__ == "__main__":
    main()