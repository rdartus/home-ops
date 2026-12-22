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
    """Convert a #RRGGBB hex color string to an (r, g, b) integer tuple."""
    h = h.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def rgb_to_hex(rgb: Tuple[float, float, float]) -> str:
    """Convert an (r, g, b) float tuple to a clamped #RRGGBB hex string."""
    r, g, b = (max(0, min(255, round(c))) for c in rgb)
    return f"#{r:02x}{g:02x}{b:02x}"


def lerp(a: float, b: float, t: float) -> float:
    """Linearly interpolate between a and b using factor t."""
    return a + (b - a) * t


def lerp_color(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate between two hex colors."""
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    return rgb_to_hex((lerp(r1, r2, t), lerp(g1, g2, t), lerp(b1, b2, t)))


def clamp(v: float, lo: float, hi: float) -> float:
    """Clamp numeric value v within [lo, hi]."""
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
        alt_corr = alt_deg + 1.02 / math.tan(
            math.radians(max(alt_deg, 0.0) + 10.3 / (max(alt_deg, 0.0) + 5.11))
        ) / 60.0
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
    """Interpolate a 2D point linearly between p0 and p1."""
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


def build_ship_wake_stern(foam_color: str, outline_color: str) -> str:
    """Trailing stern wake with a left-to-right scrolling foam ribbon behind the hull."""
    period = 96.0
    start_u = 4.0
    ribbon_cmds: List[str] = [f"M {start_u:.1f} 66.0"]
    top_cmds: List[str] = [f"M {start_u:.1f} 60.0"]
    streak_paths: List[str] = []

    u0 = start_u
    for _ in range(4):
        u_mid = u0 + 0.42 * period
        u1 = u0 + period
        ribbon_cmds.append(
            f"C {u0 + 0.16 * period:.1f} 66.0, {u_mid - 0.14 * period:.1f} 57.5, {u_mid:.1f} 57.5 "
            f"C {u_mid + 0.18 * period:.1f} 57.5, {u1 - 0.18 * period:.1f} 66.0, {u1:.1f} 66.0"
        )
        top_cmds.append(
            f"C {u0 + 0.18 * period:.1f} 60.5, {u_mid - 0.14 * period:.1f} 54.5, {u_mid:.1f} 54.5 "
            f"C {u_mid + 0.20 * period:.1f} 54.5, {u1 - 0.20 * period:.1f} 60.5, {u1:.1f} 60.5"
        )
        streak_paths.append(
            f'<path d="M {u_mid - 8.0:.1f} 65.5 Q {u_mid + 16.0:.1f} 62.0 {u_mid + 42.0:.1f} 65.0" '
            f'fill="none" stroke="{foam_color}" stroke-width="2.6" stroke-linecap="round" opacity="0.65"/>'
        )
        u0 = u1

    end_u = u0
    ribbon_d = " ".join(ribbon_cmds) + f" L {end_u:.1f} 78.0 L {start_u:.1f} 78.0 Z"
    top_d = " ".join(top_cmds)

    return f"""<g id="ship-wake-stern" class="wake-flow">
  <linearGradient id="stern-fade-grad" gradientUnits="userSpaceOnUse" x1="100" y1="0" x2="288" y2="0">
    <stop offset="0%" stop-color="#ffffff" stop-opacity="1"/>
    <stop offset="62%" stop-color="#ffffff" stop-opacity="0.92"/>
    <stop offset="100%" stop-color="#ffffff" stop-opacity="0"/>
  </linearGradient>
  <mask id="stern-wake-mask" maskUnits="userSpaceOnUse" x="96" y="48" width="200" height="34">
    <path d="M 100 54 C 154 50, 224 52, 286 56 L 286 78 L 98 78 Z" fill="url(#stern-fade-grad)"/>
  </mask>
  <g mask="url(#stern-wake-mask)">
    <g class="bow-scroll">
      <path d="{ribbon_d}" fill="{foam_color}" opacity="0.72"/>
      <path d="{top_d}" fill="none" stroke="{foam_color}" stroke-width="3.2" stroke-linecap="round" opacity="0.55"/>
      <path d="{top_d}" fill="none" stroke="{outline_color}" stroke-width="2.0" stroke-linecap="round" opacity="0.30"/>
      {' '.join(streak_paths)}
    </g>
  </g>
</g>"""


def _catmull_rom_segments(pts: List[Tuple[float, float]]) -> str:
    """Convert an ordered list of (x, y) points into smooth cubic Bezier `C` commands."""
    n = len(pts)
    cmds: List[str] = []
    for i in range(n - 1):
        p0 = pts[i - 1] if i > 0 else pts[0]
        p1 = pts[i]
        p2 = pts[i + 1]
        p3 = pts[i + 2] if i + 2 < n else pts[n - 1]
        c1x = p1[0] + (p2[0] - p0[0]) / 6.0
        c1y = p1[1] + (p2[1] - p0[1]) / 6.0
        c2x = p2[0] - (p3[0] - p1[0]) / 6.0
        c2y = p2[1] - (p3[1] - p1[1]) / 6.0
        cmds.append(
            f"C {c1x:.2f} {c1y:.2f}, {c2x:.2f} {c2y:.2f}, {p2[0]:.2f} {p2[1]:.2f}"
        )
    return " ".join(cmds)


def _teardrop_spine_y(x: float) -> float:
    """C2-smooth teardrop spine: plump at hull-water contact (x ≈ -83), sleek fine tail toward stern."""
    y_line = 61.0 + 0.140 * (x + 46.0)
    bulb = -11.8 * math.exp(-(((x + 83.0) / 16.5) ** 2))
    front_drop = 30.0 * (max(0.0, (-87.0 - x) / 31.0) ** 2.2)
    return y_line + bulb + front_drop


def build_ship_bow_wave(
    water_light: str,
    water_dark: str,
    foam_color: str,
    outline_color: str,
    offset_x: float = 0.0,
) -> str:
    """Seamless single-path teardrop bow wave animated with a continuous left-to-right traveling swell.

    - Zero piecewise clip strips or skewY seams: body, shadow, foam cap, and cartoon outline
      are each ONE unbroken smooth cubic Bezier path across the entire teardrop.
    - Cross-browser SMIL `<animate attributeName="d">` morphs 12 phase-matched keyframe curves
      over 1.65 s (period 96 px, matching `waves-mid-front` horizontal speed) so every crest
      glides smoothly from the bow-waterline contact down the fine tail.
    """
    period = 96.0
    x_start = -118.0
    x_end = 74.0
    num_samples = 19  # 18 uniform cubic Bezier segments (~10.7 px each)
    num_frames = 12   # 30° phase steps, closed loop (frame 12 == frame 0)
    bottom_y = 90.0

    xs = [x_start + (x_end - x_start) * i / (num_samples - 1) for i in range(num_samples)]

    body_frames: List[str] = []
    shadow_frames: List[str] = []
    foam_frames: List[str] = []
    outline_frames: List[str] = []

    for frame_idx in range(num_frames + 1):
        phi = 2.0 * math.pi * (frame_idx % num_frames) / num_frames
        top_pts: List[Tuple[float, float]] = []
        foam_bot_pts: List[Tuple[float, float]] = []
        shadow_pts: List[Tuple[float, float]] = []

        for x in xs:
            base_y = _teardrop_spine_y(x)
            bulb_w = math.exp(-(((x + 82.0) / 26.0) ** 2))
            amp = 2.0 + 1.1 * math.exp(-(((x + 80.0) / 34.0) ** 2))

            theta = 2.0 * math.pi * (x - x_start) / period - phi
            # Asymmetric swell (sharper crest, broader trough) traveling strictly left -> right
            wave = -math.cos(theta) - 0.16 * math.sin(2.0 * theta)

            y_top = base_y + amp * wave
            foam_thick = (4.0 + 3.2 * bulb_w) - (1.0 + 0.9 * bulb_w) * wave
            y_foam = y_top + foam_thick
            y_shadow = y_foam + 5.2 + 1.4 * bulb_w

            top_pts.append((x, y_top))
            foam_bot_pts.append((x, y_foam))
            shadow_pts.append((x, y_shadow))

        top_open = f"M {top_pts[0][0]:.2f} {top_pts[0][1]:.2f} {_catmull_rom_segments(top_pts)}"
        body_d = f"{top_open} L {x_end:.1f} {bottom_y:.1f} L {x_start:.1f} {bottom_y:.1f} Z"

        sh_open = f"M {shadow_pts[0][0]:.2f} {shadow_pts[0][1]:.2f} {_catmull_rom_segments(shadow_pts)}"
        shadow_d = f"{sh_open} L {x_end:.1f} {bottom_y:.1f} L {x_start:.1f} {bottom_y:.1f} Z"

        foam_rev = list(reversed(foam_bot_pts))
        foam_d = (
            f"{top_open} L {foam_rev[0][0]:.2f} {foam_rev[0][1]:.2f} "
            f"{_catmull_rom_segments(foam_rev)} Z"
        )

        body_frames.append(body_d)
        shadow_frames.append(shadow_d)
        foam_frames.append(foam_d)
        outline_frames.append(top_open)

    # Single seamless interior clip strictly inside the water body (tucked beneath the animated foam cap)
    inner_pts = [(x, _teardrop_spine_y(x) + 6.0) for x in xs]
    inner_clip_d = (
        f"M {inner_pts[0][0]:.2f} {inner_pts[0][1]:.2f} {_catmull_rom_segments(inner_pts)} "
        f"L {x_end:.1f} {bottom_y:.1f} L {x_start:.1f} {bottom_y:.1f} Z"
    )

    # Subtle scrolling streaks & foam bubbles inside the turquoise swell (same 96 px / 1.65 s speed)
    streak_items: List[str] = []
    u0 = -240.0
    for _ in range(4):
        sx1 = u0 + 14.0
        sx2 = u0 + 44.0
        streak_items.append(
            f'<path d="M {sx1:.1f} 61.5 Q {(sx1 + sx2) * 0.5:.1f} 63.6 {sx2:.1f} 61.8" '
            f'fill="none" stroke="{foam_color}" stroke-width="2.2" stroke-linecap="round" opacity="0.65"/>'
        )
        streak_items.append(
            f'<circle cx="{u0 + 58.0:.1f}" cy="60.4" r="1.9" fill="{foam_color}" opacity="0.70"/>'
        )
        streak_items.append(
            f'<circle cx="{u0 + 82.0:.1f}" cy="64.0" r="1.5" fill="{foam_color}" opacity="0.55"/>'
        )
        u0 += period

    return f"""<g id="ship-bow-wave" transform="translate({offset_x:.1f}, 0)">
  <defs>
    <clipPath id="bow-inner-clip">
      <path d="{inner_clip_d}"/>
    </clipPath>
  </defs>
  <g class="bow-heave">
    <!-- 1. Seamless teardrop water body -->
    <path d="{body_frames[0]}" fill="{water_light}">
      <animate attributeName="d" dur="1.65s" repeatCount="indefinite" values="{';'.join(body_frames)}"/>
    </path>
    <!-- 2. Seamless internal depth shading -->
    <path d="{shadow_frames[0]}" fill="{water_dark}" opacity="0.24">
      <animate attributeName="d" dur="1.65s" repeatCount="indefinite" values="{';'.join(shadow_frames)}"/>
    </path>
    <!-- 3. Scrolling foam streaks & bubbles tucked smoothly beneath the foam cap -->
    <g clip-path="url(#bow-inner-clip)">
      <g transform="translate(-83, 56) rotate(8.5) translate(83, -56)">
        <g class="bow-scroll">
          {' '.join(streak_items)}
        </g>
      </g>
    </g>
    <!-- 4. Seamless animated white foam cap (lush on bulb, refined on tail) -->
    <path d="{foam_frames[0]}" fill="{foam_color}" opacity="0.95">
      <animate attributeName="d" dur="1.65s" repeatCount="indefinite" values="{';'.join(foam_frames)}"/>
    </path>
    <!-- 5. Single unbroken crisp cartoon outline -->
    <path d="{outline_frames[0]}" fill="none" stroke="{outline_color}" stroke-width="4.2"
          stroke-linecap="round" stroke-linejoin="round">
      <animate attributeName="d" dur="1.65s" repeatCount="indefinite" values="{';'.join(outline_frames)}"/>
    </path>
  </g>
  <!-- Bow spray droplets launching off the hull-water contact bulb -->
  <circle class="spray-pop-a" cx="-104" cy="52" r="2.3" fill="{foam_color}"/>
  <circle class="spray-pop-b" cx="-96" cy="42" r="2.0" fill="{foam_color}"/>
  <circle class="spray-pop-c" cx="-108" cy="60" r="1.8" fill="{foam_color}"/>
  <circle class="spray-pop-a" cx="-86" cy="39" r="1.7" fill="{foam_color}"/>
</g>"""


def build_pirate_ship(
    pal: Dict[str, object],
    lantern_opacity: float,
    include_wake: bool = False,
    bow_offset_x: float = 0.0,
) -> str:
    """Clean geometric pirate ship in canonical local space centered around (0, 0).

    - Sails use dynamic `#sail-grad-main` and `#sail-grad-aft` radial gradients.
    - When `include_wake=True`, the stern wake renders behind `#hull` and the
      hull-hugging bow wave + spray render on top of `#hull`, while the entire
      ship remains behind `waves-mid-front` for a clean waterline cut.
    """
    outline = str(pal["outline"])
    hull = str(pal["hull"])
    hull_dark = str(pal["hull_dark"])

    # Outlines noirs renforcés + teinte de bois simplifiée uniforme (`hull`)
    ink = "#000000"
    iron = str(pal.get("iron", "#7B8494"))
    iron_dark = str(pal.get("iron_dark", "#3C424F"))
    flag_col = str(pal.get("flag", "#333142"))
    lantern_glow = str(pal.get("lantern", "#FFE07A"))
    lantern_op = max(0.0, min(1.0, float(lantern_opacity)))
    halo_op = lantern_op * 0.42

    # Apparition des lanternes suspendues uniquement la nuit
    night_lantern_op = clamp((lantern_op - 0.25) / 0.70, 0.0, 1.0)

    def _hanging_lantern(
        x: float,
        y: float,
        rope_len: float = 10.0,
        scale: float = 0.80,
        flicker_cls: str = "lantern-flicker-a",
        inertia_cls: str = "lantern-inertia-short",
        bracket_dx: float = 0.0,
        include_halo: bool = True,
        include_body: bool = True,
    ) -> str:
        """Lanterne suspendue au bout d'un fil, nivelée sur l'horizon avec léger balancement d'inertie.

        Permet de dissocier le halo lumineux (`include_halo=True, include_body=False`)
        du corps de la lanterne (`include_halo=False, include_body=True`) tout en
        conservant exactement le même pivot et les mêmes animations synchronisées.
        """
        body_y = rope_len
        glow_cy = body_y + 6.5 * scale
        bracket_svg = ""
        if include_body and abs(bracket_dx) > 0.1:
            bracket_svg = (
                f'<path d="M {bracket_dx:.1f},0 L 0,0 M {bracket_dx:.1f},3.2 L {bracket_dx * 0.35:.1f},0" '
                f'fill="none" stroke="{ink}" stroke-width="2.0" stroke-linecap="round" stroke-linejoin="round"/>'
            )

        inner_parts: List[str] = []
        if include_halo:
            inner_parts.append(
                f'<circle class="{flicker_cls}" cx="0" cy="{glow_cy:.1f}" r="{15.0 * scale:.1f}" '
                f'fill="{lantern_glow}" fill-opacity="{0.38 * night_lantern_op:.3f}" stroke="none"/>'
            )
            inner_parts.append(
                f'<circle class="{flicker_cls}" cx="0" cy="{glow_cy:.1f}" r="{8.0 * scale:.1f}" '
                f'fill="{lantern_glow}" fill-opacity="{0.56 * night_lantern_op:.3f}" stroke="none"/>'
            )

        if include_body:
            inner_parts.append(
                f'<line x1="0" y1="0" x2="0" y2="{body_y:.1f}" stroke="{ink}" stroke-width="1.6" stroke-linecap="round"/>'
            )
            inner_parts.append(
                f"""<g transform="translate(0, {body_y:.1f}) scale({scale:.2f})" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
            <!-- Corps vitré trapézoïdal (évasé en haut comme le fanal de poupe) -->
            <polygon points="-5.0,1.8 5.0,1.8 3.9,11.2 -3.9,11.2" fill="#463E33" stroke-width="1.9"/>
            <polygon points="-5.0,1.8 5.0,1.8 3.9,11.2 -3.9,11.2" fill="{lantern_glow}" fill-opacity="{lantern_op:.3f}" stroke="none"/>
            <line x1="0" y1="1.8" x2="0" y2="11.2" stroke-width="1.3"/>
            <polygon points="-5.0,1.8 5.0,1.8 3.9,11.2 -3.9,11.2" fill="none" stroke-width="1.9"/>
            <!-- Chapeau & socle en métal identique au fanal de poupe (iron_dark) -->
            <path d="M -6.4,1.8 L 0,-3.4 L 6.4,1.8 Z" fill="{iron_dark}" stroke-width="1.9"/>
            <rect x="-4.5" y="11.2" width="9.0" height="2.8" rx="0.9" fill="{iron_dark}" stroke-width="1.8"/>
          </g>"""
            )

        inner_svg = "\n          ".join(inner_parts)
        return f"""    <g transform="translate({x:.1f}, {y:.1f})">
      {bracket_svg}
      <g class="lantern-level">
        <g class="{inertia_cls}">
          {inner_svg}
        </g>
      </g>
    </g>"""

    if night_lantern_op > 0.01:
        # Halos des lanternes avant (misaine) et arrière (artimon) placés ENTRE
        # les balustrades tribord (#hull-interior) et bâbord (#forecastle-railing-near / #hull)
        between_railings_halos_svg = (
            f'<g id="night-lantern-halos-mid" opacity="{night_lantern_op:.3f}">\n'
            + "\n".join([
                # Halo lanterne avant (mât de misaine, entre #forecastle-far et #forecastle-railing-near)
                _hanging_lantern(
                    -132.5, -40.5, rope_len=4.0, scale=0.76,
                    flicker_cls="lantern-flicker-b", inertia_cls="lantern-inertia-short",
                    include_halo=True, include_body=False,
                ),
                # Halo lanterne arrière (mât d'artimon, entre #deck-far-perspective et #hull)
                _hanging_lantern(
                    91.0, -30.0, rope_len=4.5, scale=0.76,
                    flicker_cls="lantern-flicker-a", inertia_cls="lantern-inertia-short",
                    include_halo=True, include_body=False,
                ),
            ])
            + "\n  </g>"
        )
        hanging_lanterns_svg = (
            f'<g id="night-lanterns" opacity="{night_lantern_op:.3f}">\n'
            + "\n".join([
                # 1. Bout du beaupré (fil long : inertie un peu plus ample)
                _hanging_lantern(-287.0, -68.0, rope_len=14.0, scale=0.86, flicker_cls="lantern-flicker-a", inertia_cls="lantern-inertia-long"),
                # 2. Mât de misaine (corps seul : son halo est rendu dans #night-lantern-halos-mid entre les deux balustrades)
                _hanging_lantern(-132.5, -40.5, rope_len=4.0, scale=0.76, flicker_cls="lantern-flicker-b", inertia_cls="lantern-inertia-short", bracket_dx=3.5, include_halo=False),
                # 3. Grande hune (au-dessus du bord de la hune, contre le grand-mât)
                _hanging_lantern(-7.5, -174.5, rope_len=3.5, scale=0.74, flicker_cls="lantern-flicker-a", inertia_cls="lantern-inertia-short", bracket_dx=2.5),
                # 4. Grand-mât bas (au niveau du collier métallique sur le pont principal)
                _hanging_lantern(-14.5, -19.5, rope_len=4.5, scale=0.78, flicker_cls="lantern-flicker-b", inertia_cls="lantern-inertia-short", bracket_dx=3.5),
                # 5. Mât d'artimon (corps seul : son halo est rendu dans #night-lantern-halos-mid entre les deux balustrades)
                _hanging_lantern(91.0, -30.0, rope_len=4.5, scale=0.76, flicker_cls="lantern-flicker-a", inertia_cls="lantern-inertia-short", bracket_dx=3.0, include_halo=False),
            ])
            + "\n  </g>"
        )
    else:
        between_railings_halos_svg = ""
        hanging_lanterns_svg = ""

    emblem = build_fox_emblem(-18.0, -83.0, 74.0, tilt_deg=-4.0)
    wake_stern_svg = build_ship_wake_stern(str(pal["foam"]), outline) if include_wake else ""
    bow_wave_svg = (
        build_ship_bow_wave(
            str(pal["water_light"]),
            str(pal["water_dark"]),
            str(pal["foam"]),
            outline,
            offset_x=bow_offset_x,
        )
        if include_wake
        else ""
    )

    def _shroud_ladder(
        x_bl: float, y_bl: float, x_br: float, y_br: float,
        x_tl: float, y_tl: float, x_tr: float, y_tr: float,
        strands: int = 3,
        rungs: int = 9,
        deadeyes: bool = False,
    ) -> str:
        """Hauban en échelle de corde (côté lointain / tribord)."""
        parts = []
        for s in range(strands):
            u = s / max(1, strands - 1)
            xb = x_bl + (x_br - x_bl) * u
            yb = y_bl + (y_br - y_bl) * u
            xt = x_tl + (x_tr - x_tl) * u
            yt = y_tl + (y_tr - y_tl) * u
            parts.append(f'<line x1="{xb:.1f}" y1="{yb:.1f}" x2="{xt:.1f}" y2="{yt:.1f}"/>')
        for i in range(1, rungs):
            t = i / rungs
            lx = x_bl + (x_tl - x_bl) * t
            ly = y_bl + (y_tl - y_bl) * t
            rx = x_br + (x_tr - x_br) * t
            ry = y_br + (y_tr - y_br) * t
            parts.append(f'<line x1="{lx:.1f}" y1="{ly:.1f}" x2="{rx:.1f}" y2="{ry:.1f}"/>')
        if deadeyes:
            for s in range(strands):
                u = s / max(1, strands - 1)
                dx = x_bl + (x_br - x_bl) * u
                dy = y_bl + (y_br - y_bl) * u
                parts.append(
                    f'<ellipse cx="{dx:.1f}" cy="{dy:.1f}" rx="2.3" ry="3.0" '
                    f'fill="{hull}" stroke="{ink}" stroke-width="1.8"/>'
                )
        return "\n      ".join(parts)

    def _near_shroud_channel(
        x_tl: float, y_tl: float, x_tr: float, y_tr: float,
        x_bl: float, y_bl: float, x_br: float, y_br: float,
        strands: int = 4,
        rungs: int = 11,
        rung_stop_t: float = 0.14,
    ) -> str:
        """Hauban bâbord complet : échelle à 4 cordages descendant devant le pavois,
        terminant dans 4 paires de caps-de-mouton + rides sur porte-hauban & cadènes.
        """
        parts = []
        parts.append(f'<g fill="none" stroke="{ink}" stroke-width="1.9" stroke-linecap="round">')
        for s in range(strands):
            u = s / max(1, strands - 1)
            xt = x_tl + (x_tr - x_tl) * u
            yt = y_tl + (y_tr - y_tl) * u
            xb = x_bl + (x_br - x_bl) * u
            yb = y_bl + (y_br - y_bl) * u
            parts.append(f'<line x1="{xt:.1f}" y1="{yt:.1f}" x2="{xb:.1f}" y2="{yb:.1f}"/>')
        parts.append("</g>")

        parts.append(f'<g fill="none" stroke="{ink}" stroke-width="1.5" stroke-linecap="round">')
        for i in range(rungs):
            t = rung_stop_t + (0.94 - rung_stop_t) * (i / max(1, rungs - 1))
            lx = x_bl + (x_tl - x_bl) * t
            ly = y_bl + (y_tl - y_bl) * t
            rx = x_br + (x_tr - x_br) * t
            ry = y_br + (y_tr - y_br) * t
            mx = (lx + rx) / 2.0
            my = (ly + ry) / 2.0 + 1.0
            parts.append(f'<path d="M {lx:.1f},{ly:.1f} Q {mx:.1f},{my:.1f} {rx:.1f},{ry:.1f}"/>')
        parts.append("</g>")

        lanyard_h = 6.2
        plank_h = 3.8
        cadene_h = 4.4
        dx_dir = x_br - x_bl
        dy_dir = y_br - y_bl
        pad_x = 5.6
        pad_y = pad_x * (dy_dir / max(1.0, abs(dx_dir)))
        px0, py0 = x_bl - pad_x, y_bl + lanyard_h - pad_y
        px1, py1 = x_br + pad_x, y_br + lanyard_h + pad_y

        parts.append(f'<g stroke="{ink}" stroke-width="2.0" stroke-linecap="round" stroke-linejoin="round">')
        for s in range(strands):
            u = s / max(1, strands - 1)
            cx = x_bl + (x_br - x_bl) * u
            cy = y_bl + (y_br - y_bl) * u + lanyard_h + plank_h
            parts.append(
                f'<line x1="{cx:.1f}" y1="{cy - 0.5:.1f}" x2="{cx:.1f}" y2="{cy + cadene_h:.1f}" '
                f'stroke="{ink}" stroke-width="2.6"/>'
            )
            parts.append(
                f'<line x1="{cx:.1f}" y1="{cy - 0.5:.1f}" x2="{cx:.1f}" y2="{cy + cadene_h:.1f}" '
                f'stroke="{hull}" stroke-width="0.9"/>'
            )
        parts.append(
            f'<path d="M {px0:.1f},{py0:.1f} L {px1:.1f},{py1:.1f} '
            f'A {plank_h / 2:.1f},{plank_h / 2:.1f} 0 0,1 {px1:.1f},{py1 + plank_h:.1f} '
            f'L {px0:.1f},{py0 + plank_h:.1f} '
            f'A {plank_h / 2:.1f},{plank_h / 2:.1f} 0 0,1 {px0:.1f},{py0:.1f} Z" '
            f'fill="{hull}" stroke="{ink}" stroke-width="2.2"/>'
        )
        for s in range(strands):
            u = s / max(1, strands - 1)
            cx = x_bl + (x_br - x_bl) * u
            cy_top = y_bl + (y_br - y_bl) * u
            cy_bot = cy_top + lanyard_h
            parts.append(
                f'<line x1="{cx - 1.2:.1f}" y1="{cy_top + 1.8:.1f}" '
                f'x2="{cx - 1.2:.1f}" y2="{cy_bot - 0.8:.1f}" stroke="{ink}" stroke-width="1.5"/>'
            )
            parts.append(
                f'<line x1="{cx + 1.2:.1f}" y1="{cy_top + 1.8:.1f}" '
                f'x2="{cx + 1.2:.1f}" y2="{cy_bot - 0.8:.1f}" stroke="{ink}" stroke-width="1.5"/>'
            )
            parts.append(
                f'<circle cx="{cx:.1f}" cy="{cy_bot - 1.0:.1f}" r="2.0" '
                f'fill="{hull}" stroke="{ink}" stroke-width="1.7"/>'
            )
            parts.append(
                f'<ellipse cx="{cx:.1f}" cy="{cy_top:.1f}" rx="2.3" ry="2.8" '
                f'fill="{hull}" stroke="{ink}" stroke-width="1.9"/>'
            )
        parts.append("</g>")
        return "\n      ".join(parts)

    def _turned_baluster(cx: float, y_bot: float, height: float, half_w: float = 2.0) -> str:
        """Balustre tourné (forme galbée en fuseau pour le gaillard d'avant)."""
        y_top = y_bot - height
        y1 = y_top + height * 0.22
        y2 = y_bot - height * 0.28
        nw = half_w * 0.52
        return (
            f'<path d="M {cx - nw:.1f},{y_top:.1f} L {cx + nw:.1f},{y_top:.1f} '
            f'C {cx + nw:.1f},{y1:.1f} {cx + half_w:.1f},{y1:.1f} {cx + half_w:.1f},{y2:.1f} '
            f'C {cx + half_w:.1f},{y_bot - 1.2:.1f} {cx + nw:.1f},{y_bot:.1f} {cx + nw:.1f},{y_bot:.1f} '
            f'L {cx - nw:.1f},{y_bot:.1f} '
            f'C {cx - nw:.1f},{y_bot:.1f} {cx - half_w:.1f},{y_bot - 1.2:.1f} {cx - half_w:.1f},{y2:.1f} '
            f'C {cx - half_w:.1f},{y1:.1f} {cx - nw:.1f},{y1:.1f} {cx - nw:.1f},{y_top:.1f} Z" '
            f'fill="{hull}" stroke="{ink}" stroke-width="1.8" stroke-linejoin="round"/>'
        )

    def _bowsprit_hoop(
        t: float,
        half_len: float = 2.6,
        x0: float = -158.0, y0: float = 6.0, r0: float = 6.5,
        x1: float = -288.0, y1: float = -68.0, r1: float = 3.1,
    ) -> str:
        """Cerceau métallique épousant exactement le cône du beaupré."""
        dx, dy = x1 - x0, y1 - y0
        length = (dx * dx + dy * dy) ** 0.5
        ux, uy = dx / length, dy / length
        nx, ny = -uy, ux
        ta = max(0.0, t - half_len / length)
        tb = min(1.0, t + half_len / length)
        ra = r0 + (r1 - r0) * ta + 0.4
        rb = r0 + (r1 - r0) * tb + 0.4
        xa, ya = x0 + dx * ta, y0 + dy * ta
        xb, yb = x0 + dx * tb, y0 + dy * tb
        p1 = (xa + nx * ra, ya + ny * ra)
        p2 = (xb + nx * rb, yb + ny * rb)
        p3 = (xb - nx * rb, yb - ny * rb)
        p4 = (xa - nx * ra, ya - ny * ra)
        return (
            f'<polygon points="{p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f} '
            f'{p3[0]:.1f},{p3[1]:.1f} {p4[0]:.1f},{p4[1]:.1f}" '
            f'fill="{iron}" stroke="{ink}" stroke-width="2.4" stroke-linejoin="round"/>'
        )

    def _baluster_run(
        x0: float, y0: float, x1: float, y1: float,
        count: int, height: float, post_w: float = 3.2, mid_bar: bool = False,
    ) -> str:
        """Poteaux de balustrade droits en bois uniforme avec contour noir."""
        parts = []
        if mid_bar:
            ym0 = y0 - height * 0.48
            ym1 = y1 - height * 0.48
            parts.append(
                f'<line x1="{x0:.1f}" y1="{ym0:.1f}" x2="{x1:.1f}" y2="{ym1:.1f}" '
                f'stroke="{ink}" stroke-width="2.4"/>'
            )
        for i in range(count):
            t = i / max(1, count - 1)
            px = x0 + (x1 - x0) * t
            py = y0 + (y1 - y0) * t
            parts.append(
                f'<rect x="{px - post_w / 2:.1f}" y="{py - height:.1f}" '
                f'width="{post_w:.1f}" height="{height:.1f}" '
                f'fill="{hull}" stroke="{ink}" stroke-width="1.9"/>'
            )
        return "\n      ".join(parts)

    def _cannon_port(cx: float, cy: float) -> str:
        return (
            f"<g>"
            f'<path d="M {cx - 8.5:.1f},{cy - 6.8:.1f} L {cx + 8.5:.1f},{cy - 6.8:.1f} '
            f'L {cx + 11.0:.1f},{cy - 13.0:.1f} L {cx - 6.0:.1f},{cy - 13.0:.1f} Z" '
            f'fill="{hull}" stroke="{ink}" stroke-width="2.4" stroke-linejoin="round"/>'
            f'<rect x="{cx - 8.0:.1f}" y="{cy - 6.8:.1f}" width="16.0" height="13.8" rx="1.5" '
            f'fill="{hull_dark}" stroke="{ink}" stroke-width="2.6"/>'
            f'<circle cx="{cx - 0.5:.1f}" cy="{cy + 0.5:.1f}" r="5.1" '
            f'fill="{iron_dark}" stroke="{ink}" stroke-width="2.2"/>'
            f'<circle cx="{cx + 1.0:.1f}" cy="{cy + 0.5:.1f}" r="2.3" '
            f'fill="{ink}" stroke="{iron}" stroke-width="1.0"/>'
            f"</g>"
        )

    def _stern_window(cx: float, cy: float, w: float, h: float, tilt: float = -8.0) -> str:
        hw, hh = w / 2.0, h / 2.0
        arch_d = (
            f"M {-hw:.1f},{hh:.1f} L {-hw:.1f},{-hh * 0.25:.1f} "
            f"A {hw:.1f},{hw:.1f} 0 0,1 {hw:.1f},{-hh * 0.25:.1f} "
            f"L {hw:.1f},{hh:.1f} Z"
        )
        return (
            f'<g transform="translate({cx:.1f},{cy:.1f}) skewY({tilt:.1f})">'
            f'<path d="{arch_d}" fill="#3A332A" stroke="{ink}" stroke-width="2.6" stroke-linejoin="round"/>'
            f'<path d="{arch_d}" fill="{lantern_glow}" fill-opacity="{lantern_op:.3f}" stroke="none"/>'
            f'<line x1="0" y1="{-hh:.1f}" x2="0" y2="{hh:.1f}" stroke="{ink}" stroke-width="2.0"/>'
            f'<line x1="{-hw:.1f}" y1="{-hh * 0.08:.1f}" x2="{hw:.1f}" y2="{-hh * 0.08:.1f}" stroke="{ink}" stroke-width="2.0"/>'
            f'<line x1="{-hw:.1f}" y1="{hh * 0.46:.1f}" x2="{hw:.1f}" y2="{hh * 0.46:.1f}" stroke="{ink}" stroke-width="2.0"/>'
            f'<path d="{arch_d}" fill="none" stroke="{ink}" stroke-width="2.6" stroke-linejoin="round"/>'
            f"</g>"
        )

    # Haubans côté lointain (tribord)
    shrouds_far_svg = "\n      ".join([
        _shroud_ladder(-151, -21, -135, -20, -136, -138, -128, -138, strands=3, rungs=8),
        _shroud_ladder(-35, 3.5, -19, 4.0, -17, -142, -9, -142, strands=3, rungs=10, deadeyes=True),
        _shroud_ladder(74, -22, 85, -24, 92, -116, 97, -116, strands=3, rungs=8),
    ])

    # Haubans côté proche (bâbord, descendant devant la balustrade courbe et le plat-bord)
    shrouds_near_svg = "\n      ".join([
        _near_shroud_channel(-122, -138, -106, -138, -103, 4.5, -75, 6.5, strands=4, rungs=11, rung_stop_t=0.14),
        _near_shroud_channel(-2, -142, 16, -142, 16, 12.2, 44, 12.2, strands=4, rungs=11, rung_stop_t=0.12),
    ])
    shroud_mizzen_near_svg = _shroud_ladder(110, -34, 123, -38, 98, -116, 104, -116, strands=3, rungs=9)

    # Balustres tournés du gaillard d'avant en fer à cheval (3/4) :
    fc_far_balusters = "\n      ".join([
        _turned_baluster(x, y, 12.2, half_w=1.7)
        for x, y in [
            (-172.0, -20.5), (-161.0, -21.2), (-150.0, -21.2), (-139.0, -21.0),
            (-114.5, -20.2), (-104.5, -19.8),
        ]
    ])
    fc_near_balusters = "\n      ".join([
        _turned_baluster(x, y, h, half_w=hw)
        for x, y, h, hw in [
            (-181.5, -17.2, 11.4, 1.5),
            (-175.5, -13.8, 11.8, 1.8),
            (-168.0, -11.7, 12.0, 1.9),
            (-159.0, -10.5, 12.0, 2.0),
            (-149.0, -9.8,  12.0, 2.0),
            (-139.0, -9.1,  12.0, 2.0),
            (-128.5, -8.4,  12.0, 2.0),
            (-118.0, -7.7,  12.0, 2.0),
            (-107.5, -7.0,  12.0, 2.0),
            (-97.0,  -6.3,  12.0, 2.0),
            (-86.5,  -5.6,  12.0, 2.0),
            (-76.0,  -4.8,  12.0, 2.0),
        ]
    ])

    # 4 cerceaux métalliques répartis le long du beaupré
    bowsprit_hoops_svg = "\n      ".join([
        _bowsprit_hoop(0.24, half_len=2.8),
        _bowsprit_hoop(0.49, half_len=2.7),
        _bowsprit_hoop(0.71, half_len=2.5),
        _bowsprit_hoop(0.91, half_len=2.2),
    ])

    # 7 sabords bien dégagés sous les cadènes
    cannon_positions = [
        (-86.0, 38.5),
        (-55.0, 41.0),
        (-24.0, 42.5),
        (7.0, 42.5),
        (38.0, 41.5),
        (69.0, 38.0),
        (100.0, 34.0),
    ]
    cannons_svg = "\n      ".join(_cannon_port(cx, cy) for cx, cy in cannon_positions)

    # Barre à roue en 3/4
    wheel_cx, wheel_cy = 74.0, -21.5
    wheel_rx, wheel_ry = 9.4, 12.2
    wheel_spokes = "\n      ".join(
        f'<line x1="{wheel_cx:.1f}" y1="{wheel_cy:.1f}" '
        f'x2="{wheel_cx + (wheel_rx + 4.2) * c:.1f}" y2="{wheel_cy + (wheel_ry + 4.2) * s:.1f}"/>'
        for c, s in [
            (1.0, 0.0), (0.707, 0.707), (0.0, 1.0), (-0.707, 0.707),
            (-1.0, 0.0), (-0.707, -0.707), (0.0, -1.0), (0.707, -0.707),
        ]
    )

    qdeck_front_posts = _baluster_run(47, -1, 69, 2, count=5, height=10.5, post_w=2.8)
    poop_far_posts = _baluster_run(104, -40, 157, -52.5, count=7, height=10.5, post_w=3.0)
    poop_near_posts = _baluster_run(117, -23, 176, -38, count=8, height=10.5, post_w=3.0, mid_bar=True)

    windows_svg = "\n      ".join([
        _stern_window(131.0, 4.0, 13.5, 22.0, tilt=-8.0),
        _stern_window(149.0, 1.0, 13.5, 22.0, tilt=-8.0),
        _stern_window(167.0, -2.0, 12.5, 21.0, tilt=-8.0),
    ])

    return f"""<g id="pirate-ship">
  {wake_stern_svg}

  <!-- Gréement arrière, étais, balancines hautes & haubans tribord -->
  <g id="rigging-back" fill="none" stroke="{ink}" stroke-linecap="round" stroke-linejoin="round">
    <g stroke-width="1.6" opacity="0.92">
      {shrouds_far_svg}
    </g>
    <g stroke-width="2.0">
      <!-- Étais avant amurés sur le bord supérieur des cerceaux 4 et 3 -->
      <line x1="-274.4" y1="-64.6" x2="-126" y2="-238"/>
      <line x1="-248.1" y1="-50.4" x2="-126" y2="-198"/>
      <!-- Sous-barbe partant du bord inférieur du cerceau extérieur et contournant le museau/menton -->
      <path d="M -278.2,-58.0 C -264,-22 -242,14 -198,25"/>
      <!-- Étais inter-mâts -->
      <line x1="-126" y1="-238" x2="-6" y2="-288"/>
      <line x1="-126" y1="-210" x2="-6" y2="-156"/>
      <line x1="-126" y1="-152" x2="-6" y2="-220"/>
      <line x1="-6" y1="-288" x2="96" y2="-218"/>
      <line x1="-6" y1="-220" x2="96" y2="-182"/>
      <line x1="-6" y1="-156" x2="96" y2="-212"/>
      <!-- Drisse de pic de la brigantine (séparée de la balancine du hunier d'artimon) & pataras -->
      <line x1="96" y1="-204" x2="162" y2="-176"/>
      <line x1="96" y1="-218" x2="178" y2="-56"/>
      <line x1="162" y1="-176" x2="172" y2="-54"/>
    </g>
    <!-- Balancines hautes (derrière les mâts et les hunes) -->
    <g stroke-width="1.9">
      <!-- Hunier de misaine -->
      <line x1="-161" y1="-204" x2="-126" y2="-238"/>
      <line x1="-90" y1="-217" x2="-126" y2="-238"/>
      <!-- Perroquet & hunier de grand-mât -->
      <line x1="-40" y1="-261" x2="-6" y2="-288"/>
      <line x1="25" y1="-272" x2="-6" y2="-288"/>
      <line x1="-55" y1="-214" x2="-6" y2="-262"/>
      <line x1="39" y1="-227" x2="-6" y2="-262"/>
      <!-- Hunier d'artimon (tête de mât distincte de la drisse de pic) -->
      <line x1="59" y1="-182" x2="96" y2="-224"/>
      <line x1="129" y1="-193" x2="96" y2="-224"/>
    </g>
  </g>

  <!-- Coque intérieure & gaillard tribord (derrière les mâts) -->
  <g id="hull-interior" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
    <g id="forecastle-far">
      <path d="M -182,-16
               C -182,-20 -164,-21.5 -140,-21
               L -98,-19.5
               L -72,-5.5
               L -172,-7.5 Z"
            fill="{hull}" stroke-width="2.6"/>
      {fc_far_balusters}
      <path d="M -170,-34.8
               C -160,-35.6 -148,-35.4 -136,-34.8
               L -100,-33.0
               A 2.2,2.2 0 0,1 -100,-28.6
               L -136,-30.4
               C -148,-31.0 -160,-31.2 -170,-30.4 Z"
            fill="{hull}" stroke-width="2.6"/>
    </g>

    <path d="M -68,3
             C -20,6 24,6 49,3
             L 56,18
             L -68,18 Z"
          fill="{hull}" stroke-width="2.8"/>
    <path d="M -66,10 C -20,12 22,12 49,10" fill="none" stroke-width="2.0"/>
    <path d="M -68,3 C -20,6 24,6 49,3 L 49,7 C 24,10 -20,10 -68,7 Z"
          fill="{hull}" stroke-width="2.4"/>

    <g id="deck-far-perspective">
      <path d="M 81,-18 C 88,-24 94,-35 103,-39 L 179,-57 L 180,-34 L 78,-6 Z"
            fill="{hull}" stroke-width="2.8"/>
      <path d="M 101,-40 L 160,-54 L 160,-44 L 101,-30 Z"
            fill="{hull_dark}" stroke-width="2.2"/>
      <g>{poop_far_posts}</g>
      <path d="M 155,-47 C 160,-68 178,-68 184,-50 L 155,-44 Z"
            fill="{hull}" stroke-width="2.8"/>
      <path d="M 158,-51 C 164,-63 175,-63 180,-50" fill="none" stroke-width="2.2"/>
      <path d="M 79,-17
               C 87,-23 93,-38 103,-49
               L 158,-61.5
               L 159,-56.5
               L 105,-44
               C 96,-34 90,-19 83,-13 Z"
            fill="{hull}" stroke-width="2.8"/>
    </g>
  </g>

  <!-- Mâts, hunes & pavillons (entre coque intérieure et extérieure) -->
  <g id="masts" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
    <polygon points="-131,-6 -121,-6 -123.5,-246 -128.5,-246" fill="{hull}" stroke-width="3.2"/>
    <polygon points="-12,18 0,18 -3.2,-296 -8.8,-296" fill="{hull}" stroke-width="3.4"/>
    <rect x="-12.2" y="-13" width="12.4" height="7.5" rx="1.2" fill="{iron}" stroke-width="2.4"/>
    <polygon points="92,-14 101,-14 98.5,-228 94.5,-228" fill="{hull}" stroke-width="3.2"/>

    <path d="M -126,-244 C -112,-250 -102,-234 -84,-242 C -94,-230 -108,-228 -126,-228 Z"
          fill="{flag_col}" stroke-width="2.6"/>
    <path d="M -6,-294 C 12,-302 22,-282 44,-290 C 32,-276 14,-274 -6,-276 Z"
          fill="{flag_col}" stroke-width="2.8"/>
    <path d="M 96,-226 C 110,-232 118,-218 136,-224 C 126,-212 112,-210 96,-212 Z"
          fill="{flag_col}" stroke-width="2.6"/>

    <g id="crows-nest-fore">
      <path d="M -144,-158 L -108,-161 L -113,-141 L -139,-139 Z" fill="{hull}" stroke-width="3.0"/>
      <line x1="-142" y1="-149" x2="-110" y2="-151" stroke-width="2.2"/>
      <line x1="-132" y1="-158" x2="-131" y2="-140" stroke-width="1.8"/>
      <line x1="-120" y1="-159" x2="-121" y2="-141" stroke-width="1.8"/>
    </g>

    <g id="crows-nest-main">
      <path d="M -26,-162 L 14,-165 L 9,-143 L -21,-141 Z" fill="{hull}" stroke-width="3.2"/>
      <line x1="-24" y1="-152" x2="12" y2="-154" stroke-width="2.2"/>
      <line x1="-13" y1="-162" x2="-12" y2="-142" stroke-width="1.8"/>
      <line x1="1" y1="-163" x2="0" y2="-143" stroke-width="1.8"/>
    </g>

    <rect x="87" y="-131" width="19" height="8" rx="2" fill="{hull}" stroke-width="2.6"/>
  </g>

  <!-- Halos des lanternes avant (misaine) et arrière (artimon) placés entre les balustrades tribord et bâbord -->
  {between_railings_halos_svg}

  <!-- Gaillard avant courbe (devant le mât de misaine), oreille arrière & beaupré -->
  <g id="forecastle-near-and-bowsprit" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
    <path d="M -185,-16
             C -187,-5 -188,2 -192,8
             L -152,8
             L -152,-10
             C -168,-11 -181,-13 -185,-16 Z"
          fill="{hull}" stroke-width="3.0"/>
    <path d="M -181,-11 C -182,-5 -183,0 -185,5" fill="none" stroke-width="2.2"/>

    <g id="forecastle-railing-near">
      <path d="M -185,-18.5
               C -183,-13.5 -170,-11.5 -150,-10.2
               L -72,-5.0
               L -72,-1.0
               L -152,-6.5
               C -172,-7.8 -186,-10.5 -187,-16.5 Z"
            fill="{hull}" stroke-width="2.4"/>
      {fc_near_balusters}
      <path d="M -170,-34.8
               C -180,-34.2 -186,-32.2 -186,-28.5
               C -186,-22.5 -168,-21.2 -148,-19.8
               L -72,-14.6
               A 2.4,2.4 0 0,0 -72,-19.4
               L -148,-24.6
               C -166,-25.8 -179,-26.8 -179.5,-29.2
               C -179.8,-30.6 -175,-31.0 -170,-30.4"
            fill="{hull}" stroke="{ink}" stroke-width="2.6"/>
      <rect x="-171.6" y="-33.6" width="3.8" height="2.4" fill="{hull}" stroke="none"/>
    </g>

    <!-- Oreille arrière du renard isolée derrière le beaupré -->
    <g id="figurehead-back-ear">
      <polygon points="-210,-14 -201,-29 -197,-11" fill="{hull}" stroke-width="3.0"/>
    </g>

    <g id="bowsprit">
      <path d="M -154.8,0.4
               L -286.4,-70.6
               A 3.1,3.1 0 1,0 -289.6,-65.4
               L -161.2,11.6 Z"
            fill="{hull}" stroke-width="3.4"/>
      {bowsprit_hoops_svg}
    </g>
  </g>

  <!-- Demi-pont (barre à roue 3/4, cloison avec porte cintrée & garde-corps) -->
  <g id="quarterdeck-structure" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
    <g id="ships-wheel">
      <path d="M 70,-20 L 78,-20 L 80,-5 L 68,-5 Z" fill="{hull}" stroke-width="2.6"/>
      <g fill="none" stroke-width="2.6">{wheel_spokes}</g>
      <ellipse cx="{wheel_cx:.1f}" cy="{wheel_cy:.1f}" rx="{wheel_rx:.1f}" ry="{wheel_ry:.1f}"
               fill="none" stroke="{ink}" stroke-width="5.6"/>
      <ellipse cx="{wheel_cx:.1f}" cy="{wheel_cy:.1f}" rx="{wheel_rx:.1f}" ry="{wheel_ry:.1f}"
               fill="none" stroke="{hull}" stroke-width="2.2"/>
      <ellipse cx="{wheel_cx:.1f}" cy="{wheel_cy:.1f}" rx="3.0" ry="3.6"
               fill="{hull}" stroke="{ink}" stroke-width="2.2"/>
    </g>

    <path d="M 44,16 L 44,-2 L 73,2 L 73,16 Z" fill="{hull}" stroke-width="2.8"/>
    <path d="M 49,15 L 49,5.5 A 4.5,5.0 0 0,1 58,5.5 L 58,15 Z" fill="{hull_dark}" stroke-width="2.4"/>

    <g>{qdeck_front_posts}</g>
    <path d="M 43,-12.5 L 72,-9.5 L 72,-4.5 L 43,-7.5 Z" fill="{hull}" stroke-width="2.6"/>
  </g>

  <!-- Fanal de poupe -->
  <g id="stern-lantern" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
    <circle cx="188" cy="-71" r="14.5" fill="{lantern_glow}" fill-opacity="{halo_op:.3f}" stroke="none"/>
    <path d="M 181,-57 L 187,-62" fill="none" stroke-width="2.8"/>
    <polygon points="183,-64 193,-64 195,-77 181,-77" fill="#463E33" stroke-width="2.4"/>
    <polygon points="183,-64 193,-64 195,-77 181,-77" fill="{lantern_glow}" fill-opacity="{lantern_op:.3f}" stroke="none"/>
    <line x1="188" y1="-77" x2="188" y2="-64" stroke-width="1.8"/>
    <polygon points="183,-64 193,-64 195,-77 181,-77" fill="none" stroke-width="2.4"/>
    <path d="M 179,-77 L 188,-84 L 197,-77 Z" fill="{iron_dark}" stroke-width="2.4"/>
    <rect x="182" y="-64" width="12" height="3.5" rx="1" fill="{iron_dark}" stroke-width="2.2"/>
  </g>

  <!-- Coque extérieure (#hull) -->
  <g id="hull" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
    <g id="rudder">
      <path d="M 140,36 L 154,32 L 160,74 Q 158,82 146,82 L 136,82 Z"
            fill="{hull}" stroke-width="3.6"/>
      <rect x="137" y="47" width="19" height="4.5" rx="1" fill="{iron_dark}" stroke-width="2.2"/>
      <rect x="135" y="64" width="22" height="4.5" rx="1" fill="{iron_dark}" stroke-width="2.2"/>
    </g>

    <path d="M -212,-6
             C -194,8 -176,10 -164,1
             C -158,-3 -154,-8 -151,-9
             L -70,-2
             C -64,7 -60,15 -52,15
             L 55,15
             C 62,15 65,6 70,-4
             C 73,-9 79,-10 92,-12
             C 103,-14 108,-21 114,-35
             L 183,-51
             L 186,-42
             L 174,16
             C 167,24 156,28 150,42
             C 144,58 140,74 134,82
             L -126,82
             C -152,82 -172,62 -184,38
             C -194,18 -204,6 -212,-6 Z"
          fill="{hull}" stroke-width="4.2"/>

    <g id="poop-near-railing">
      <path d="M 115,-23 L 179,-39 L 181,-48 L 117,-33 Z" fill="{hull_dark}" stroke-width="2.4"/>
      {poop_near_posts}
    </g>

    <path d="M -166,10 C -96,26 30,28 118,18" fill="none" stroke-width="2.2"/>
    <path d="M -182,42 C -100,56 36,56 148,37" fill="none" stroke-width="2.8"/>
    <path d="M -172,56 C -94,69 40,69 142,55" fill="none" stroke-width="2.6"/>
    <path d="M -158,68 C -82,78 44,78 136,68" fill="none" stroke-width="2.0"/>

    <g id="bow-rails">
      <rect x="-199" y="2" width="4.4" height="14" fill="{hull}" stroke-width="2.2"/>
      <rect x="-187" y="7" width="4.6" height="15" fill="{hull}" stroke-width="2.2"/>
      <rect x="-175" y="9" width="4.6" height="16" fill="{hull}" stroke-width="2.2"/>
      <path d="M -206,10
               C -190,20 -172,25 -150,27
               A 2.6,2.6 0 0,1 -150,32.2
               C -173,30.2 -192,24.8 -208,14.8 Z"
            fill="{hull}" stroke-width="2.8"/>
    </g>

    <path d="M -213,-8
             C -194,7 -174,8 -161,-4
             C -157,-8 -154,-11 -151,-11
             L -68,-3
             C -62,6 -58,14 -51,14
             L 54,14
             C 60,14 63,6 68,-5
             C 71,-11 78,-12 91,-14
             C 101,-16 106,-23 113,-37
             L 185,-54
             L 186,-48
             L 116,-31
             C 110,-18 103,-10 92,-8
             C 80,-6 75,-5 72,1
             C 67,12 63,20 53,20
             L -52,20
             C -62,20 -66,11 -72,3
             L -148,-4.5
             C -152,0 -156,5 -162,9
             C -177,17 -198,13 -215,-2 Z"
          fill="{hull}" stroke-width="2.8"/>

    <path d="M 118,18 L 173,10 L 168,21 L 122,25 Z"
          fill="{hull_dark}" stroke-width="2.4"/>

    <!-- Tête et oreille avant du renard (devant le beaupré) -->
    <g id="figurehead">
      <path d="M -215,12
               C -215,24 -203,35 -189,33
               C -194,25 -199,18 -201,8 Z"
            fill="{hull}" stroke-width="3.2"/>
      <path d="M -237,-14
               L -220,-17
               L -208,-30
               L -202,-11
               C -196,-5 -196,6 -202,14
               L -217,15
               L -212,5
               L -224,1
               L -235,-7 Z"
            fill="{hull}" stroke-width="3.4"/>
      <path d="M -224,-3 Q -214,-2 -206,-6" fill="none" stroke-width="2.2"/>
      <path d="M -221,-11 L -215,-12" fill="none" stroke-width="2.4"/>
      <circle cx="-235.5" cy="-13.5" r="2.2" fill="{ink}" stroke="none"/>
    </g>

    <g id="anchor" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
      <circle cx="-126" cy="5.0" r="6.2" fill="{hull}" stroke-width="2.6"/>
      <circle cx="-126" cy="5.0" r="3.0" fill="{hull_dark}" stroke-width="2.0"/>
      <line x1="-126" y1="6.0" x2="-126" y2="14.0" stroke="{ink}" stroke-width="5.2"/>
      <line x1="-126" y1="6.0" x2="-126" y2="14.0" stroke="{hull}" stroke-width="1.8"/>
      <circle cx="-126" cy="15.8" r="3.8" fill="none" stroke="{ink}" stroke-width="4.4"/>
      <circle cx="-126" cy="15.8" r="3.8" fill="none" stroke="{iron}" stroke-width="1.8"/>
      <path d="M -126,19 L -126,46
               M -135,24.5 L -117,24.5
               M -140,34 C -139,43 -131,47 -126,49 C -121,47 -113,43 -112,34"
            fill="none" stroke="{ink}" stroke-width="6.8"/>
      <path d="M -126,19 L -126,46
               M -135,24.5 L -117,24.5
               M -140,34 C -139,43 -131,47 -126,49 C -121,47 -113,43 -112,34"
            fill="none" stroke="{iron}" stroke-width="2.8"/>
      <circle cx="-135.5" cy="24.5" r="2.3" fill="{iron}" stroke="{ink}" stroke-width="2.0"/>
      <circle cx="-116.5" cy="24.5" r="2.3" fill="{iron}" stroke="{ink}" stroke-width="2.0"/>
      <polygon points="-145,36 -140,29 -136,37" fill="{iron}" stroke-width="2.2"/>
      <polygon points="-107,36 -112,29 -116,37" fill="{iron}" stroke-width="2.2"/>
    </g>

    <g id="cannons">
      {cannons_svg}
    </g>

    <g id="porthole">
      <circle cx="96" cy="3" r="6.5" fill="{hull}" stroke-width="2.6"/>
      <circle cx="96" cy="3" r="3.4" fill="{hull_dark}" stroke-width="2.2"/>
    </g>

    <g id="stern-cabin">
      <path d="M 118,-14 L 179,-27 L 175,13 L 114,21 Z"
            fill="{hull}" stroke-width="3.4"/>
      <path d="M 117,-15
               C 119,-23 125,-26 134,-28
               L 181,-38
               L 182,-27
               L 117,-14 Z"
            fill="{hull}" stroke-width="3.0"/>
      <path d="M 114,-11 L 183,-25 L 182,-29 L 114,-15 Z"
            fill="{hull}" stroke-width="2.4"/>
      <path d="M 112,18 L 177,10 L 176,16 L 112,24 Z"
            fill="{hull}" stroke-width="2.8"/>
      {windows_svg}
    </g>
  </g>

  <!-- Haubans bâbord + porte-haubans, caps-de-mouton & cadènes -->
  <g id="shrouds-near">
    {shrouds_near_svg}
  </g>

  <!-- Cordages d'attache des voiles (écoutes & amures nettoyées) -->
  <g id="sail-rigging" fill="none" stroke="{ink}" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round">
    <!-- Écoutes des focs -->
    <line x1="-194" y1="-58" x2="-165" y2="-28"/>
    <line x1="-172" y1="-38" x2="-148" y2="-24"/>

    <!-- Misaine : écoutes basses & écoutes du hunier recalées aux bouts de la basse vergue -->
    <line x1="-174" y1="-34" x2="-164" y2="-25"/>
    <line x1="-80" y1="-38" x2="-52" y2="14"/>
    <line x1="-162" y1="-158" x2="-180.5" y2="-124.5"/>
    <line x1="-92" y1="-162" x2="-77.5" y2="-138.5"/>

    <!-- Grand-mât : écoutes basses & écoutes supérieures recalées aux bouts des vergues inférieures -->
    <path d="M -64,-24 Q -46,1 -14,13"/>
    <path d="M 46,-28 Q 56,-14 68,-7"/>
    <line x1="-52" y1="-160" x2="-73.5" y2="-133.5"/>
    <line x1="38" y1="-166" x2="51.5" y2="-142.5"/>
    <line x1="-38" y1="-222" x2="-55.5" y2="-214.0"/>
    <line x1="24" y1="-228" x2="38.5" y2="-227.0"/>

    <!-- Artimon : écoutes basses & écoutes du hunier recalées aux bouts de la vergue barrée -->
    <path d="M 52,-52 Q 72,-40 92,-26"/>
    <line x1="128" y1="-58" x2="144" y2="-45"/>
    <line x1="60" y1="-134" x2="50.5" y2="-112.0"/>
    <line x1="128" y1="-140" x2="136.5" y2="-120.0"/>

    <!-- Brigantine : balancine & écoute de bôme -->
    <line x1="98" y1="-148" x2="168" y2="-71"/>
    <line x1="168" y1="-71" x2="174" y2="-54"/>
  </g>

  <!-- Voile arrière aurique (brigantine + corne + bôme) -->
  <g id="sail-spanker" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
    <path d="M 98,-122
             L 161,-175
             Q 152,-120 166,-71
             Q 132,-68 98,-65 Z"
          fill="url(#sail-grad-aft)" stroke-width="3.6"/>
    <path d="M 96,-121 L 164,-178" fill="none" stroke="{ink}" stroke-width="7.0"/>
    <path d="M 96,-121 L 164,-178" fill="none" stroke="{hull}" stroke-width="2.4"/>
    <path d="M 96,-65 L 170,-71" fill="none" stroke="{ink}" stroke-width="7.0"/>
    <path d="M 96,-65 L 170,-71" fill="none" stroke="{hull}" stroke-width="2.4"/>
    <g fill="none" stroke="{ink}" stroke-width="1.6">
      {shroud_mizzen_near_svg}
    </g>
  </g>

  <!-- Voiles d'avant (focs amurés sur les cerceaux 4 et 3, guindants alignés sur les étais) -->
  <g id="sails-jib" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
    <path d="M -167.6,-189.4
             L -274.4,-64.6
             Q -232,-64 -194,-58
             Q -190,-122 -167.6,-189.4 Z"
          fill="url(#sail-grad-main)" stroke-width="3.6"/>
    <path d="M -168.7,-146.3
             L -248.1,-50.4
             Q -208,-48 -172,-38
             Q -172,-92 -168.7,-146.3 Z"
          fill="url(#sail-grad-main)" stroke-width="3.6"/>
  </g>

  <!-- Voiles carrées -->
  <g id="sails-square" stroke="{ink}" stroke-linejoin="round" stroke-linecap="round">
    <path d="M -154,-204
             L -96,-215
             Q -106,-188 -92,-162
             Q -126,-172 -162,-158
             Q -172,-182 -154,-204 Z"
          fill="url(#sail-grad-main)" stroke-width="3.6"/>
    <path d="M -132,-208 Q -144,-184 -138,-164" fill="none" stroke-width="1.6" stroke-opacity="0.45"/>
    <path d="M -112,-212 Q -122,-186 -114,-166" fill="none" stroke-width="1.6" stroke-opacity="0.45"/>
    <path d="M -161,-201 L -90,-214 L -91,-220 L -162,-207 Z" fill="{hull}" stroke-width="2.8"/>

    <path d="M -172,-124
             L -84,-136
             Q -98,-88 -80,-38
             Q -126,-50 -174,-34
             Q -190,-78 -172,-124 Z"
          fill="url(#sail-grad-main)" stroke-width="3.8"/>
    <path d="M -144,-128 Q -158,-82 -146,-40" fill="none" stroke-width="1.7" stroke-opacity="0.45"/>
    <path d="M -112,-132 Q -126,-84 -112,-42" fill="none" stroke-width="1.7" stroke-opacity="0.45"/>
    <path d="M -180,-121 L -77,-135 L -78,-142 L -181,-128 Z" fill="{hull}" stroke-width="3.0"/>

    <path d="M -34,-262
             L 20,-271
             Q 12,-248 24,-228
             Q -6,-236 -38,-222
             Q -46,-244 -34,-262 Z"
          fill="url(#sail-grad-main)" stroke-width="3.4"/>
    <path d="M -10,-266 Q -18,-246 -12,-230" fill="none" stroke-width="1.5" stroke-opacity="0.45"/>
    <path d="M -40,-259 L 25,-270 L 24,-275 L -41,-264 Z" fill="{hull}" stroke-width="2.6"/>

    <path d="M -48,-214
             L 32,-225
             Q 20,-194 38,-166
             Q -8,-178 -52,-160
             Q -64,-188 -48,-214 Z"
          fill="url(#sail-grad-main)" stroke-width="3.6"/>
    <path d="M -22,-218 Q -34,-190 -24,-166" fill="none" stroke-width="1.6" stroke-opacity="0.45"/>
    <path d="M 8,-222 Q -4,-194 8,-170" fill="none" stroke-width="1.6" stroke-opacity="0.45"/>
    <path d="M -55,-211 L 39,-224 L 38,-230 L -56,-217 Z" fill="{hull}" stroke-width="2.8"/>

    <path d="M -64,-133
             L 44,-141
             Q 28,-88 46,-28
             Q -10,-42 -64,-24
             Q -82,-78 -64,-133 Z"
          fill="url(#sail-grad-main)" stroke-width="4.0"/>
    <path d="M -36,-135 Q -50,-82 -36,-30" fill="none" stroke-width="1.6" stroke-opacity="0.38"/>
    <path d="M 10,-139 Q -4,-84 12,-33" fill="none" stroke-width="1.6" stroke-opacity="0.38"/>
    {emblem}
    <path d="M -73,-130 L 52,-139 L 51,-146 L -74,-137 Z" fill="{hull}" stroke-width="3.2"/>

    <path d="M 66,-182
             L 124,-191
             Q 114,-164 128,-140
             Q 96,-148 60,-134
             Q 50,-158 66,-182 Z"
          fill="url(#sail-grad-aft)" stroke-width="3.6"/>
    <path d="M 94,-186 Q 84,-162 92,-142" fill="none" stroke-width="1.6" stroke-opacity="0.45"/>
    <path d="M 59,-179 L 130,-190 L 129,-196 L 58,-185 Z" fill="{hull}" stroke-width="2.8"/>

    <path d="M 58,-112
             L 130,-119
             Q 118,-88 128,-58
             Q 90,-66 52,-52
             Q 42,-82 58,-112 Z"
          fill="url(#sail-grad-aft)" stroke-width="3.6"/>
    <path d="M 86,-115 Q 76,-86 84,-59" fill="none" stroke-width="1.6" stroke-opacity="0.42"/>
    <path d="M 108,-117 Q 100,-88 106,-60" fill="none" stroke-width="1.6" stroke-opacity="0.42"/>
    <path d="M 51,-109 L 137,-117 L 136,-123 L 50,-115 Z" fill="{hull}" stroke-width="2.8"/>
  </g>

  {hanging_lanterns_svg}
  {bow_wave_svg}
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
    bow_offset_x: float = 0.0,
) -> str:
    """Render the full 1920x1080 animated pirate ship scene synchronized with Paris ephemeris."""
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
        sail_cy=595.0,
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
    ship_svg = build_pirate_ship(
        pal,
        float(pal["lantern_opacity"]),
        include_wake=True,
        bow_offset_x=bow_offset_x,
    )

    outline = str(pal["outline"])
    water_base = str(pal["water_base"])
    water_light = str(pal["water_light"])
    water_dark = str(pal["water_dark"])
    foam = str(pal["foam"])
    water_mid = lerp_color(water_base, water_light, 0.45)

    waves_far = build_periodic_wave(
        layer_id="waves-far",
        base_y=692.0,
        period=480.0,
        amp=11.0,
        phase_x=40.0,
        fill_color=water_base,
        shadow_color=water_dark,
        foam_color=foam,
        outline_color=outline,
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
        base_y=782.0,
        period=640.0,
        amp=14.0,
        phase_x=290.0,
        fill_color=water_mid,
        shadow_color=water_dark,
        foam_color=foam,
        outline_color=outline,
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
        base_y=818.0,
        period=640.0,
        amp=16.0,
        phase_x=60.0,
        fill_color=water_light,
        shadow_color=water_dark,
        foam_color=foam,
        outline_color=outline,
        stroke_width=6.5,
        foam_thickness=9.0,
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
        fill_color=water_dark,
        shadow_color=outline,
        foam_color=foam,
        outline_color=outline,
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
        transform-box: view-box;
        transform-origin: 0px 0px;
        animation: shipBob 6.5s ease-in-out infinite;
      }}
      .flag-wave {{
        transform-box: fill-box;
        transform-origin: 0% 50%;
        animation: flagWave 2.8s ease-in-out infinite;
      }}
      .lantern-level {{
        transform-box: view-box;
        transform-origin: 0px 0px;
        animation: lanternLevel 6.5s ease-in-out infinite;
      }}
      .lantern-inertia-long {{
        transform-box: view-box;
        transform-origin: 0px 0px;
        animation: lanternInertiaLong 6.5s ease-in-out -5.3s infinite;
      }}
      .lantern-inertia-short {{
        transform-box: view-box;
        transform-origin: 0px 0px;
        animation: lanternInertiaShort 6.5s ease-in-out -5.6s infinite;
      }}
      .lantern-flicker-a {{
        animation: lanternFlicker 2.6s ease-in-out infinite;
      }}
      .lantern-flicker-b {{
        animation: lanternFlicker 3.1s ease-in-out -1.1s infinite;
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

      .bow-heave {{
        animation: bowHeave 6.5s ease-in-out infinite;
      }}
      .bow-scroll {{
        animation: bowScroll96 1.65s linear infinite;
      }}
      .wake-flow {{
        animation: wakeHeave 4.2s ease-in-out infinite;
      }}
      .spray-pop-a {{
        transform-box: fill-box;
        transform-origin: center;
        animation: sprayArc 1.9s ease-out infinite;
      }}
      .spray-pop-b {{
        transform-box: fill-box;
        transform-origin: center;
        animation: sprayArc 2.1s ease-out -0.7s infinite;
      }}
      .spray-pop-c {{
        transform-box: fill-box;
        transform-origin: center;
        animation: sprayArc 1.75s ease-out -1.2s infinite;
      }}
      .shimmer {{ animation: shimmer 4.2s ease-in-out infinite; }}
      .star-twinkle-a {{ animation: twinkle 4.5s ease-in-out infinite; }}
      .star-twinkle-b {{ animation: twinkle 6.0s ease-in-out 1.5s infinite; }}

      @keyframes shipBob {{
        0%, 100% {{ transform: translateY(3px) rotate(-1.8deg); }}
        50%      {{ transform: translateY(-4px) rotate(1.9deg); }}
      }}
      @keyframes lanternLevel {{
        0%, 100% {{ transform: rotate(1.8deg); }}
        50%      {{ transform: rotate(-1.9deg); }}
      }}
      @keyframes lanternInertiaLong {{
        0%, 100% {{ transform: rotate(1.6deg); }}
        50%      {{ transform: rotate(-1.6deg); }}
      }}
      @keyframes lanternInertiaShort {{
        0%, 100% {{ transform: rotate(0.85deg); }}
        50%      {{ transform: rotate(-0.85deg); }}
      }}
      @keyframes lanternFlicker {{
        0%, 100% {{ opacity: 1; }}
        35%      {{ opacity: 0.78; }}
        68%      {{ opacity: 0.94; }}
        82%      {{ opacity: 0.72; }}
      }}
      @keyframes bowHeave {{
        0%, 100% {{ transform: translateY(-0.8px); }}
        30%      {{ transform: translateY(-1.8px); }}
        70%      {{ transform: translateY(1.4px); }}
      }}
      @keyframes bowScroll96 {{
        from {{ transform: translateX(0px); }}
        to   {{ transform: translateX(96px); }}
      }}
      @keyframes wakeHeave {{
        0%, 100% {{ transform: translateY(0px); opacity: 0.90; }}
        50%      {{ transform: translateY(1.2px); opacity: 1; }}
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
      @keyframes sprayArc {{
        0%   {{ transform: translate(0px, 2px) scale(0.55); opacity: 0; }}
        25%  {{ transform: translate(3px, -5px) scale(1.00); opacity: 0.88; }}
        65%  {{ transform: translate(12px, -6px) scale(0.80); opacity: 0.55; }}
        100% {{ transform: translate(22px, 1px) scale(0.35); opacity: 0; }}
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

  <!-- 4. Pirate Ship + Stern Wake + Hull-Hugging Bow Wave (waterline clipped behind waves-mid-front) -->
  <g transform="translate({ship_x:.1f}, 815.3) scale(1.22)">
    <g class="ship-bob">
      <g transform="translate(0, -65)">
        {ship_svg}
      </g>
    </g>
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
    """Write content atomically via a temporary sibling file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(content, encoding="utf-8")
    os.replace(tmp, path)


def parse_utc_datetime(value: str | None) -> dt.datetime:
    """Parse an ISO-8601 timestamp string into a timezone-aware UTC datetime."""
    if not value:
        return dt.datetime.now(dt.timezone.utc)
    normalized = value.strip().replace("Z", "+00:00").replace("z", "+00:00")
    parsed = dt.datetime.fromisoformat(normalized)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _build_http_server(default_ship_x: float) -> type[BaseHTTPRequestHandler]:
    """Build an HTTP request handler serving live-rendered SVGs."""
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

            bow_offset_raw = qs.get("bow_offset_x", [None])[0]
            try:
                bow_offset_x = float(bow_offset_raw) if bow_offset_raw is not None else -60
            except ValueError:
                self.send_error(400, "Invalid bow_offset_x parameter")
                return

            if path in ("/pirate-assets/pirate-scene.svg", "/pirate-scene.svg"):
                svg = render_scene_svg(
                    dt_utc,
                    ship_x=ship_x,
                    moon_phase_override=moon_phase_override,
                    bow_offset_x=bow_offset_x,
                )
            elif path in ("/pirate-assets/pirate-icon.svg", "/pirate-icon.svg"):
                svg = render_icon_svg()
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
    """Start the lightweight threaded HTTP server for on-demand SVG rendering."""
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
    """CLI entry point for file generation or HTTP serving."""
    try:
        env_ship_x = float(os.environ.get("SHIP_X") or "960")
    except ValueError:
        env_ship_x = 960.0
    try:
        env_port = int(os.environ.get("PORT") or "8080")
    except ValueError:
        env_port = 8080

    default_base_dir = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()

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
        default=env_port,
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
        default=default_base_dir / "generated",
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
        "--bow-offset-x",
        type=float,
        default=0.0,
        help="Horizontal fine-tuning offset for the bow wave in ship-local pixels (default: 0.0)",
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

    try:
        dt_utc = parse_utc_datetime(args.dt_iso)
    except ValueError as exc:
        raise SystemExit(f"Paramètre --datetime invalide ({args.dt_iso!r}): {exc}") from exc

    alt, az = solar_position(dt_utc)
    m_alt, m_az, m_phase = moon_position_and_phase(dt_utc)
    eff_phase = (args.moon_phase % 1.0) if args.moon_phase is not None else m_phase

    try:
        if args.mode in ("all", "icon"):
            atomic_write(args.out_dir / args.icon_name, render_icon_svg())
        if args.mode in ("all", "scene"):
            atomic_write(
                args.out_dir / args.scene_name,
                render_scene_svg(
                    dt_utc,
                    ship_x=args.ship_x,
                    moon_phase_override=args.moon_phase,
                    bow_offset_x=args.bow_offset_x,
                ),
            )
    except OSError as exc:
        raise SystemExit(f"Erreur lors de l'écriture des SVGs dans {args.out_dir}: {exc}") from exc

    print(
        f"Rendered ({args.mode}) for Paris @ {dt_utc.strftime('%Y-%m-%d %H:%M:%S UTC')} "
        f"-> solar alt={alt:.2f}°, az={az:.2f}° | "
        f"lunar alt={m_alt:.2f}°, az={m_az:.2f}°, phase={eff_phase:.3f} "
        f"({moon_phase_label(eff_phase)}, {moon_illumination(eff_phase) * 100:.0f}%) "
        f"-> {args.out_dir}"
    )


if __name__ == "__main__":
    main()
