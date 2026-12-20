#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = []
# ///
"""Generate clean, CSS-animated pirate ship SVGs synchronized with Paris solar ephemeris.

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
from typing import Dict, List, Tuple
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
# Astronomical calculations (NOAA Solar Equations + Approximate Moon)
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

    # Mean geometric longitude and anomaly (degrees)
    l0 = (280.46646 + t * (36000.76983 + 0.0003032 * t)) % 360.0
    m = 357.52911 + t * (35999.05029 - 0.0001537 * t)
    m_rad = math.radians(m)

    # Eccentricity of Earth's orbit
    e = 0.016708634 - t * (0.000042037 + 0.0000001267 * t)

    # Sun's equation of center
    c = (
        math.sin(m_rad) * (1.914602 - t * (0.004817 + 0.000014 * t))
        + math.sin(2.0 * m_rad) * (0.019993 - 0.000101 * t)
        + math.sin(3.0 * m_rad) * 0.000289
    )

    true_long = l0 + c
    omega = 125.04 - 1934.136 * t
    app_long = true_long - 0.00569 - 0.00478 * math.sin(math.radians(omega))

    # Mean and corrected obliquity of the ecliptic
    eps0 = 23.0 + (26.0 + (21.448 - t * (46.8150 + t * (0.00059 - t * 0.001813))) / 60.0) / 60.0
    eps = eps0 + 0.00256 * math.cos(math.radians(omega))
    eps_rad = math.radians(eps)
    app_rad = math.radians(app_long)

    # Solar declination
    sin_dec = math.sin(eps_rad) * math.sin(app_rad)
    dec_rad = math.asin(clamp(sin_dec, -1.0, 1.0))

    # Equation of time (minutes)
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

    # Atmospheric refraction correction near/above horizon
    if alt_deg > -0.83:
        alt_corr = alt_deg + 1.02 / math.tan(math.radians(max(alt_deg, 0.0) + 10.3 / (max(alt_deg, 0.0) + 5.11))) / 60.0
        if alt_deg > -0.5:
            alt_deg = alt_corr

    # Azimuth clockwise from North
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
    """Low-precision lunar position (altitude_deg, azimuth_deg, phase_0_to_1).

    Good to ~1-2° for decorative night sky rendering.
    """
    if dt_utc.tzinfo is not None:
        dt_utc = dt_utc.astimezone(dt.timezone.utc).replace(tzinfo=None)

    jd = julian_day(dt_utc)
    d = jd - 2451543.5  # days since 2000 Jan 0.0 UT

    # Moon orbital elements
    n = math.radians((125.1228 - 0.0529538083 * d) % 360.0)
    i = math.radians(5.1454)
    w = math.radians((318.0634 + 0.1643573223 * d) % 360.0)
    a = 60.2666  # Earth radii
    e = 0.054900
    m = math.radians((115.3654 + 13.0649929509 * d) % 360.0)

    # Eccentric anomaly
    e_anom = m + e * math.sin(m) * (1.0 + e * math.cos(m))
    e_anom = e_anom - (e_anom - e * math.sin(e_anom) - m) / (1.0 - e * math.cos(e_anom))

    xv = a * (math.cos(e_anom) - e)
    yv = a * (math.sqrt(1.0 - e * e) * math.sin(e_anom))
    v = math.atan2(yv, xv)
    r = math.hypot(xv, yv)

    xh = r * (math.cos(n) * math.cos(v + w) - math.sin(n) * math.sin(v + w) * math.cos(i))
    yh = r * (math.sin(n) * math.cos(v + w) + math.cos(n) * math.sin(v + w) * math.cos(i))
    zh = r * (math.sin(v + w) * math.sin(i))

    # Obliquity of ecliptic
    ecl = math.radians(23.4393 - 3.563e-7 * d)
    xe = xh
    ye = yh * math.cos(ecl) - zh * math.sin(ecl)
    ze = yh * math.sin(ecl) + zh * math.cos(ecl)

    ra = math.atan2(ye, xe)
    dec = math.atan2(ze, math.hypot(xe, ye))

    # Greenwich Mean Sidereal Time (degrees)
    ut_hours = dt_utc.hour + dt_utc.minute / 60.0 + dt_utc.second / 3600.0
    gmst = (280.46061837 + 360.98564736629 * (jd - 2451545.0)) % 360.0
    lst = math.radians((gmst + lon) % 360.0)
    ha = lst - ra

    lat_rad = math.radians(lat)
    sin_alt = math.sin(lat_rad) * math.sin(dec) + math.cos(lat_rad) * math.cos(dec) * math.cos(ha)
    alt_deg = math.degrees(math.asin(clamp(sin_alt, -1.0, 1.0)))

    # Topocentric parallax correction (~0.95° max)
    alt_deg -= math.degrees(math.asin(1.0 / r)) * math.cos(math.radians(max(alt_deg, 0.0)))

    az_rad = math.atan2(
        math.sin(ha),
        math.cos(ha) * math.sin(lat_rad) - math.tan(dec) * math.cos(lat_rad),
    )
    az_deg = (math.degrees(az_rad) + 180.0) % 360.0

    # Lunar phase (synodic month from known new moon JD 2451550.1)
    synodic = 29.530588853
    phase = ((jd - 2451550.1) / synodic) % 1.0

    return alt_deg, az_deg, phase


# ---------------------------------------------------------------------------
# Palette interpolation driven by solar altitude
# ---------------------------------------------------------------------------

# Each stop: (solar_altitude_deg, palette_dict)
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
            "sail_light": "#938ca6",
            "sail_shade": "#6d6685",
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
            "sail_light": "#e3c5be",
            "sail_shade": "#c49495",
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
            "sail_light": "#fdedbc",
            "sail_shade": "#f2bd80",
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
            "sail_light": "#fdf1c6",
            "sail_shade": "#f2c185",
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
            "sail_light": "#fff7d9",
            "sail_shade": "#f5c88c",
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


# ---------------------------------------------------------------------------
# Coordinate mapping for celestial bodies
# ---------------------------------------------------------------------------

def map_azimuth_to_x(az_deg: float, x_left: float, x_right: float) -> float:
    """Map azimuth (East ~60-90° -> left, South 180° -> center, West ~270-300° -> right)."""
    # Normalize around South=180° into [-180, +180]
    offset = ((az_deg - 180.0 + 180.0) % 360.0) - 180.0
    # Clamp visible horizontal arc to [-130°, +130°] around South
    norm = clamp(offset / 120.0, -1.0, 1.0)
    mid = (x_left + x_right) * 0.5
    half = (x_right - x_left) * 0.5
    return mid + norm * half


def map_altitude_to_y(alt_deg: float, y_horizon: float, y_zenith: float, max_alt: float = 65.0) -> float:
    """Map solar/lunar altitude (0° -> y_horizon, 65° -> y_zenith)."""
    frac = alt_deg / max_alt
    return y_horizon - frac * (y_horizon - y_zenith)


# ---------------------------------------------------------------------------
# Shared clean SVG geometry builders
# ---------------------------------------------------------------------------

def build_ship_Wheel(cx: float, cy: float, r: float, stroke_color: str) -> str:
    """Clean 8-spoke pirate ship helm wheel centered at (cx, cy)."""
    spokes: List[str] = []
    for i in range(8):
        ang = math.radians(i * 45.0)
        x1 = cx + math.cos(ang) * (r * 0.28)
        y1 = cy + math.sin(ang) * (r * 0.28)
        x2 = cx + math.cos(ang) * (r * 1.24)
        y2 = cy + math.sin(ang) * (r * 1.24)
        spokes.append(
            f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
            f'stroke="{stroke_color}" stroke-width="3.6" stroke-linecap="round"/>'
        )
        hx = cx + math.cos(ang) * (r * 1.30)
        hy = cy + math.sin(ang) * (r * 1.30)
        spokes.append(
            f'<circle cx="{hx:.1f}" cy="{hy:.1f}" r="2.3" fill="{stroke_color}"/>'
        )

    return "\n".join(
        [
            f'<g id="helm-emblem">',
            *spokes,
            f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" fill="none" stroke="{stroke_color}" stroke-width="4.5"/>',
            f'  <circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r * 0.32:.1f}" fill="none" stroke="{stroke_color}" stroke-width="3.6"/>',
            f"</g>",
        ]
    )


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
    """Build a seamless horizontally-scrolling cartoon wave layer.

    Covers x from <= -period to >= 1920 + period so a linear CSS animation
    translating from 0 to +period loops invisibly with zero edge gaps.
    Foam ribbons hug the crests cleanly with NO heavy black bottom border.
    """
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

        # Front slope (trough -> peak) & back slope (peak -> trough) with horizontal tangents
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

        # Shadow contour offset downward inside the wave body
        sy_t = y_trough + foam_thickness * 2.4
        sy_p = y_peak + foam_thickness * 3.1
        shadow_cmds.append(
            f"C {f1[0]:.1f} {sy_t:.1f}, {f2[0]:.1f} {sy_p:.1f}, {f3[0]:.1f} {sy_p:.1f} "
            f"C {b1[0]:.1f} {sy_p:.1f}, {b2[0]:.1f} {sy_t:.1f}, {b3[0]:.1f} {sy_t:.1f}"
        )

        # Tapered crest foam ribbon hugging the upper curve (no black bottom outline!)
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

        # Minimal Wind-Waker style water/foam streaks on the slope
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

    Local bounding box roughly: x in [-160, 150], y in [-270, 95], waterline around y=40.
    Matches the uploaded icon's silhouette: three-quarter view facing left,
    bowsprit up-left, main mast + aft mast, billowing two-tone sails with helm wheel,
    waving pirate pennant flag, curved planked wooden hull with 4 dark portholes.
    """
    outline = pal["outline"]
    hull = pal["hull"]
    hull_dark = pal["hull_dark"]
    sail_light = pal["sail_light"]
    sail_shade = pal["sail_shade"]

    wheel = build_ship_Wheel(-14.0, -76.0, 19.0, str(outline))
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
    <!-- Mast pole -->
    <rect x="46" y="-178" width="12" height="214" rx="4" fill="{hull_dark}" stroke="{outline}" stroke-width="6"/>
    <!-- Lower aft sail -->
    <path d="M 18 -106 Q 62 -114 96 -118 Q 84 -78 96 -36 Q 58 -42 18 -34 Q 8 -70 18 -106 Z"
          fill="{sail_shade}" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <path d="M 22 -103 Q 56 -110 88 -114 Q 68 -86 24 -76 Q 17 -90 22 -103 Z"
          fill="{sail_light}"/>
    <path d="M 18 -106 Q 62 -114 96 -118 Q 84 -78 96 -36 Q 58 -42 18 -34 Q 8 -70 18 -106 Z"
          fill="none" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <!-- Upper aft sail -->
    <path d="M 24 -168 Q 62 -175 94 -180 Q 82 -148 92 -120 Q 58 -124 24 -116 Q 15 -142 24 -168 Z"
          fill="{sail_shade}" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <path d="M 27 -164 Q 58 -170 86 -175 Q 68 -150 28 -142 Q 22 -154 27 -164 Z"
          fill="{sail_light}"/>
    <path d="M 24 -168 Q 62 -175 94 -180 Q 82 -148 92 -120 Q 58 -124 24 -116 Q 15 -142 24 -168 Z"
          fill="none" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <!-- Aft yardarm -->
    <path d="M 10 -114 L 106 -128" stroke="{outline}" stroke-width="7" stroke-linecap="round"/>
    <path d="M 10 -114 L 106 -128" stroke="{hull}" stroke-width="3" stroke-linecap="round"/>
    <!-- Vertical shroud lines -->
    <line x1="36" y1="-34" x2="36" y2="34" stroke="{outline}" stroke-width="4.5"/>
    <line x1="52" y1="-36" x2="52" y2="34" stroke="{outline}" stroke-width="4.5"/>
    <line x1="68" y1="-38" x2="68" y2="34" stroke="{outline}" stroke-width="4.5"/>
  </g>

  <!-- Main Mast, Flag & Sails -->
  <g id="main-mast">
    <!-- Main mast shrouds anchored behind gunwale -->
    <line x1="-38" y1="-30" x2="-46" y2="28" stroke="{outline}" stroke-width="3.5" stroke-linecap="round"/>
    <line x1="14" y1="-32" x2="22" y2="30" stroke="{outline}" stroke-width="3.5" stroke-linecap="round"/>
    <!-- Main mast pole -->
    <rect x="-14" y="-250" width="14" height="275" rx="5" fill="{hull}" stroke="{outline}" stroke-width="6"/>

    <!-- Pirate pennant flag waving in the breeze (outer translate kept separate from CSS animation transform) -->
    <g transform="translate(-4, -242)">
      <g id="pirate-flag" class="flag-wave">
        <path d="M 0 0 C 18 -10, 34 6, 56 -3 C 70 -9, 80 -1, 90 -6 C 78 6, 86 14, 94 20 C 74 26, 54 16, 36 22 C 18 28, 8 18, 0 22 Z"
              fill="{outline}" stroke="{outline}" stroke-width="4" stroke-linejoin="round"/>
      </g>
    </g>

    <!-- Upper Main Topsail -->
    <path d="M -52 -196 Q -4 -208 38 -216 Q 24 -176 34 -144 Q -10 -142 -50 -132 Q -66 -164 -52 -196 Z"
          fill="{sail_shade}" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <path d="M -48 -192 Q -8 -202 30 -210 Q 12 -178 -44 -162 Q -58 -178 -48 -192 Z"
          fill="{sail_light}"/>
    <path d="M -52 -196 Q -4 -208 38 -216 Q 24 -176 34 -144 Q -10 -142 -50 -132 Q -66 -164 -52 -196 Z"
          fill="none" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>

    <!-- Main Yardarm -->
    <path d="M -78 -134 L 46 -152" stroke="{outline}" stroke-width="8" stroke-linecap="round"/>
    <path d="M -78 -134 L 46 -152" stroke="{hull}" stroke-width="3.5" stroke-linecap="round"/>

    <!-- Main Lower Square Sail (with Helm Emblem) -->
    <path d="M -70 -126 Q -14 -140 38 -144 Q 26 -86 44 -28 Q -12 -36 -74 -26 Q -94 -78 -70 -126 Z"
          fill="{sail_shade}" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <path d="M -66 -122 Q -18 -134 26 -139 Q 8 -86 -6 -36 Q -40 -40 -69 -32 Q -86 -78 -66 -122 Z"
          fill="{sail_light}"/>
    <path d="M -70 -126 Q -14 -140 38 -144 Q 26 -86 44 -28 Q -12 -36 -74 -26 Q -94 -78 -70 -126 Z"
          fill="none" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>

    <!-- Helm Wheel on Main Sail -->
    {wheel}
  </g>

  <!-- Hull & Deck -->
  <g id="hull">
    <!-- Stern castle rail -->
    <path d="M 62 -4 L 114 -12 L 106 32 L 58 38 Z"
          fill="{hull_dark}" stroke="{outline}" stroke-width="6" stroke-linejoin="round"/>
    <!-- Main curved hull -->
    <path d="M -98 -6 C -80 4, -36 16, 42 22 C 62 24, 78 6, 98 4 L 118 2 C 110 46, 84 82, 48 92 C -4 106, -54 96, -74 74 C -92 52, -100 22, -98 -6 Z"
          fill="{hull}" stroke="{outline}" stroke-width="6.5" stroke-linejoin="round"/>
    <!-- Lower hull shadow -->
    <path d="M -84 44 C -40 58, 22 64, 88 52 C 78 72, 64 86, 44 91 C -4 102, -52 93, -72 72 C -78 64, -82 54, -84 44 Z"
          fill="{hull_dark}" opacity="0.55"/>
    <!-- Plank strakes -->
    <path d="M -92 22 C -42 36, 18 42, 108 32" fill="none" stroke="{outline}" stroke-width="4.5" stroke-linecap="round"/>
    <path d="M -85 44 C -36 56, 20 62, 98 52" fill="none" stroke="{outline}" stroke-width="4.5" stroke-linecap="round"/>
    <path d="M -73 64 C -30 76, 18 80, 78 72" fill="none" stroke="{outline}" stroke-width="4.5" stroke-linecap="round"/>
    <!-- Re-stroke hull outline cleanly -->
    <path d="M -98 -6 C -80 4, -36 16, 42 22 C 62 24, 78 6, 98 4 L 118 2 C 110 46, 84 82, 48 92 C -4 106, -54 96, -74 74 C -92 52, -100 22, -98 -6 Z"
          fill="none" stroke="{outline}" stroke-width="6.5" stroke-linejoin="round"/>

    <!-- Portholes / Gunports -->
    <circle cx="-54" cy="14" r="6.5" fill="{outline}"/>
    <circle cx="-22" cy="22" r="6.5" fill="{outline}"/>
    <circle cx="12" cy="27" r="6.5" fill="{outline}"/>
    <circle cx="46" cy="30" r="6.5" fill="{outline}"/>
    <circle cx="90" cy="16" r="5.5" fill="{outline}"/>

    <!-- Warm night glow in stern lantern & portholes (only visible at dusk/night) -->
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
    """Build crisp 4-point diamond stars & dots.

    positions: list of (x, y, size, kind) where kind is 'star' or 'dot'.
    """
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


def build_celestial_body(
    sun_alt: float,
    sun_x: float,
    sun_y: float,
    sun_r: float,
    moon_alt: float,
    moon_x: float,
    moon_y: float,
    moon_r: float,
    moon_phase: float,
    pal: Dict[str, object],
    horizon_y: float,
) -> str:
    """Render Sun (when above/near horizon) and Crescent/Full Moon (at twilight/night)."""
    parts: List[str] = ['<g id="celestial">']

    # Sun visibility fades out smoothly between alt +1° and -5°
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

    # Moon appears smoothly once sun drops below -0.5°
    night_factor = clamp((-0.5 - sun_alt) / 8.0, 0.0, 1.0)
    if night_factor > 0.01:
        mx, my = moon_x, moon_y
        if moon_alt < 4.0:
            # Decorative fallback position if moon is currently below Paris horizon at night
            mx = 1480.0 if moon_r > 25 else 355.0
            my = 195.0 if moon_r > 25 else 155.0
        # Crescent cutout offset based on lunar phase
        cut_dx = moon_r * (0.55 if moon_phase < 0.5 else -0.55)
        cut_r = moon_r * 0.88
        parts.append(
            f"""  <g id="moon" opacity="{night_factor:.3f}">
    <circle cx="{mx:.1f}" cy="{my:.1f}" r="{moon_r * 2.3:.1f}" fill="#cfe2ff" opacity="0.12"/>
    <circle cx="{mx:.1f}" cy="{my:.1f}" r="{moon_r * 1.45:.1f}" fill="#dcebff" opacity="0.20"/>
    <mask id="moon-phase-mask">
      <circle cx="{mx:.1f}" cy="{my:.1f}" r="{moon_r:.1f}" fill="#ffffff"/>
      <circle cx="{mx + cut_dx:.1f}" cy="{my - moon_r * 0.16:.1f}" r="{cut_r:.1f}" fill="#000000"/>
    </mask>
    <circle cx="{mx:.1f}" cy="{my:.1f}" r="{moon_r:.1f}" fill="#f5f8ff" mask="url(#moon-phase-mask)"/>
  </g>"""
        )

    parts.append("</g>")
    return "\n".join(parts)


# ---------------------------------------------------------------------------
# 1. Circular Badge Icon (512x512)
# ---------------------------------------------------------------------------

def render_icon_svg(dt_utc: dt.datetime) -> str:
    sun_alt, sun_az = solar_position(dt_utc)
    moon_alt, moon_az, moon_phase = moon_position_and_phase(dt_utc)
    pal = compute_palette(sun_alt)

    # Inside the 512x512 badge (circle center 256,256 r=232), position sun/moon on the upper arc
    sun_x = map_azimuth_to_x(sun_az, 105.0, 407.0)
    sun_y = map_altitude_to_y(sun_alt, 285.0, 82.0, max_alt=65.0)
    moon_x = map_azimuth_to_x(moon_az, 115.0, 397.0)
    moon_y = map_altitude_to_y(moon_alt, 275.0, 95.0, max_alt=65.0)

    # Star field matching the original icon aesthetic
    star_points = [
        (120, 175, 11, "star"),
        (372, 138, 10, "star"),
        (408, 198, 11, "star"),
        (392, 165, 9, "star"),
        (146, 145, 4.5, "dot"),
        (178, 108, 4.5, "dot"),
        (206, 100, 4.5, "dot"),
        (132, 206, 4.5, "dot"),
        (318, 128, 4.5, "dot"),
        (344, 122, 4.5, "dot"),
        (355, 172, 4.5, "dot"),
        (422, 224, 4.5, "dot"),
        (110, 224, 4.5, "dot"),
    ]
    # Keep subtle decorative stars in golden hour like original icon, full bright at night
    icon_star_opacity = max(float(pal["star_opacity"]), 0.85 if sun_alt <= 8.0 else 0.15)
    stars_svg = build_stars_group(star_points, str(pal["icon_star_color"]), icon_star_opacity)
    celestial_svg = build_celestial_body(
        sun_alt, sun_x, sun_y, 34.0,
        moon_alt, moon_x, moon_y, 23.0, moon_phase,
        pal, horizon_y=300.0,
    )
    ship_svg = build_pirate_ship(pal, float(pal["lantern_opacity"]))

    outline = pal["outline"]
    water_light = pal["water_light"]
    water_dark = pal["water_dark"]
    foam = pal["foam"]

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512"
     role="img" aria-label="Authentik Pirate Ship Badge">
  <title>Authentik Pirate Ship — Paris Solar Sync ({dt_utc.strftime('%Y-%m-%d %H:%M UTC')})</title>
  <defs>
    <clipPath id="badge-clip">
      <circle cx="256" cy="256" r="232"/>
    </clipPath>
    <linearGradient id="badge-sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="{pal['sky_top']}"/>
      <stop offset="50%" stop-color="{pal['sky_mid']}"/>
      <stop offset="100%" stop-color="{pal['sky_horizon']}"/>
    </linearGradient>
    <style>
      .ship-bob {{
        transform-box: fill-box;
        transform-origin: 50% 75%;
        animation: shipBob 5.4s ease-in-out infinite;
      }}
      .flag-wave {{
        transform-box: fill-box;
        transform-origin: 0% 50%;
        animation: flagWave 2.8s ease-in-out infinite;
      }}
      .wave-back {{
        animation: waveSwayBack 6.2s ease-in-out infinite;
      }}
      .wave-front {{
        animation: waveSwayFront 4.8s ease-in-out infinite;
      }}
      .star-twinkle-a {{ animation: twinkle 4.2s ease-in-out infinite; }}
      .star-twinkle-b {{ animation: twinkle 5.7s ease-in-out 1.4s infinite; }}
      @keyframes shipBob {{
        0%, 100% {{ transform: translateY(0px) rotate(-1.6deg); }}
        50%      {{ transform: translateY(-6px) rotate(1.8deg); }}
      }}
      @keyframes flagWave {{
        0%, 100% {{ transform: scaleX(1) skewY(0deg); }}
        50%      {{ transform: scaleX(0.92) skewY(-4deg); }}
      }}
      @keyframes waveSwayBack {{
        0%, 100% {{ transform: translateX(0px) translateY(0px); }}
        50%      {{ transform: translateX(5px) translateY(-2px); }}
      }}
      @keyframes waveSwayFront {{
        0%, 100% {{ transform: translateX(0px) translateY(0px); }}
        50%      {{ transform: translateX(-6px) translateY(2px); }}
      }}
      @keyframes twinkle {{
        0%, 100% {{ opacity: 1; }}
        50%      {{ opacity: 0.48; }}
      }}
      @media (prefers-reduced-motion: reduce) {{
        * {{ animation: none !important; }}
      }}
    </style>
  </defs>

  <!-- Circular Medallion Backdrop -->
  <g clip-path="url(#badge-clip)">
    <rect id="sky-backdrop" x="0" y="0" width="512" height="512" fill="url(#badge-sky)"/>
    {celestial_svg}
    {stars_svg}
  </g>

  <!-- Back Swirling Waves Framing the Ship -->
  <g id="waves-back" class="wave-back">
    <!-- Left & right crest silhouettes -->
    <path d="M 88 332 C 68 290, 92 232, 138 228 C 166 226, 184 248, 198 272
             L 314 272 C 328 242, 352 222, 384 226 C 424 232, 444 288, 422 332
             C 438 354, 426 392, 390 404 C 350 420, 300 434, 256 436
             C 206 434, 152 418, 118 402 C 86 388, 74 356, 88 332 Z"
          fill="{water_light}" stroke="{outline}" stroke-width="6.5" stroke-linejoin="round"/>
    <!-- Left white foam crest -->
    <path d="M 88 310 C 78 274, 102 234, 140 232 C 166 230, 182 252, 194 274
             C 178 264, 160 272, 156 286 C 142 276, 122 284, 118 302
             C 104 294, 92 302, 88 310 Z"
          fill="{foam}" stroke="{outline}" stroke-width="5.5" stroke-linejoin="round"/>
    <!-- Right white foam crest -->
    <path d="M 424 310 C 434 274, 410 234, 372 232 C 346 230, 330 252, 318 274
             C 334 264, 352 272, 356 286 C 370 276, 390 284, 394 302
             C 408 294, 420 302, 424 310 Z"
          fill="{foam}" stroke="{outline}" stroke-width="5.5" stroke-linejoin="round"/>
  </g>

  <!-- Pirate Ship -->
  <g transform="translate(256, 290) scale(0.76)">
    {ship_svg}
  </g>

  <!-- Foreground Stylized Curling Waves -->
  <g id="waves-front" class="wave-front">
    <!-- Deep teal wave body -->
    <path d="M 86 344 C 102 326, 134 328, 144 352 C 154 374, 182 382, 212 372
             C 246 360, 266 330, 302 332 C 330 334, 344 358, 366 362
             C 392 366, 414 342, 428 330 C 446 352, 434 396, 392 414
             C 348 432, 304 446, 256 446 C 206 446, 158 432, 114 410
             C 76 392, 68 358, 86 344 Z"
          fill="{water_light}" stroke="{outline}" stroke-width="6.5" stroke-linejoin="round"/>
    <!-- Dark teal wave troughs -->
    <path d="M 100 374 C 142 396, 198 408, 256 394 C 314 380, 368 402, 416 366
             C 412 392, 378 416, 336 426 C 292 436, 240 438, 192 428
             C 146 418, 112 398, 100 374 Z"
          fill="{water_dark}"/>
    <!-- Center curling wave crest (foam) -->
    <path d="M 206 376 C 234 364, 258 332, 294 334 C 318 336, 332 356, 326 374
             C 316 364, 304 366, 300 376 C 290 364, 272 360, 254 368
             C 238 376, 222 384, 206 376 Z"
          fill="{foam}" stroke="{outline}" stroke-width="5.5" stroke-linejoin="round"/>
    <!-- Left front curl -->
    <path d="M 86 344 C 102 326, 134 328, 144 352 C 148 362, 138 372, 128 366
             C 122 362, 124 350, 114 348 C 102 346, 94 358, 98 370
             C 82 366, 78 352, 86 344 Z"
          fill="{foam}" stroke="{outline}" stroke-width="5.5" stroke-linejoin="round"/>
    <!-- Right front curl -->
    <path d="M 428 330 C 414 342, 392 366, 366 362 C 354 360, 352 346, 362 340
             C 370 336, 378 346, 388 342 C 402 336, 412 322, 428 330 Z"
          fill="{foam}" stroke="{outline}" stroke-width="5.5" stroke-linejoin="round"/>
    <!-- Bottom center foam highlight tucked into wave ridge -->
    <path d="M 220 402 C 236 384, 266 384, 282 400 C 272 396, 262 400, 258 408
             C 246 400, 232 402, 220 402 Z"
          fill="{foam}" stroke="{outline}" stroke-width="5" stroke-linejoin="round"/>
    <!-- Re-stroke main lower wave edge cleanly -->
    <path d="M 78 368 C 80 398, 122 422, 176 436 C 228 450, 284 450, 336 436 C 390 422, 432 396, 434 364"
          fill="none" stroke="{outline}" stroke-width="6.5" stroke-linecap="round"/>
  </g>
</svg>
"""


# ---------------------------------------------------------------------------
# 2. Panoramic Login Scene (1920x1080)
# ---------------------------------------------------------------------------

def render_scene_svg(dt_utc: dt.datetime, ship_x: float = 960.0) -> str:
    sun_alt, sun_az = solar_position(dt_utc)
    moon_alt, moon_az, moon_phase = moon_position_and_phase(dt_utc)
    pal = compute_palette(sun_alt)

    horizon_y = 650.0
    sun_x = map_azimuth_to_x(sun_az, 180.0, 1740.0)
    sun_y = map_altitude_to_y(sun_alt, horizon_y, 130.0, max_alt=65.0)
    moon_x = map_azimuth_to_x(moon_az, 220.0, 1700.0)
    moon_y = map_altitude_to_y(moon_alt, horizon_y - 30.0, 145.0, max_alt=65.0)

    # Reflection x tracks whichever body dominates the sky
    refl_x = sun_x if sun_alt > -4.0 else (moon_x if moon_alt >= 4.0 else 1480.0)

    # Wide panoramic star field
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
        sun_alt, sun_x, sun_y, 58.0,
        moon_alt, moon_x, moon_y, 40.0, moon_phase,
        pal, horizon_y=horizon_y,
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

    return f"""<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1920 1080" width="1920" height="1080"
     preserveAspectRatio="xMidYMid slice" role="img" aria-label="Authentik Pirate Ship Panorama">
  <title>Authentik Pirate Scene — Paris ({dt_utc.strftime('%Y-%m-%d %H:%M UTC')}, Sun alt={sun_alt:.1f}°, az={sun_az:.1f}°)</title>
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

      /* Vertical heave wrappers (separate from horizontal scroll transforms) */
      .heave-far       {{ animation: heaveFar 7.0s ease-in-out infinite; }}
      .heave-mid-back  {{ animation: heaveMid 5.8s ease-in-out -1.5s infinite; }}
      .heave-mid-front {{ animation: heaveMid 4.9s ease-in-out -0.6s infinite; }}
      .heave-front     {{ animation: heaveFront 4.4s ease-in-out -2.2s infinite; }}

      /* Seamless periodic horizontal parallax (scrolls left -> right past ship) */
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
    <g id="water-reflection" fill="{pal['reflection_color']}" opacity="{pal['reflection_opacity']}">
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

            if path in ("/pirate-assets/pirate-scene.svg", "/pirate-scene.svg"):
                svg = render_scene_svg(dt_utc, ship_x=ship_x)
            elif path in ("/pirate-assets/pirate-icon.svg", "/pirate-icon.svg"):
                svg = render_icon_svg(dt_utc)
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
    print(f"Serving Paris solar pirate SVGs on http://{host}:{port}/pirate-assets/ (ship_x={default_ship_x})")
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
        help="ISO-8601 UTC timestamp (default: now UTC), e.g. 2026-06-21T11:51:00Z",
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

    if args.mode in ("all", "icon"):
        atomic_write(args.out_dir / args.icon_name, render_icon_svg(dt_utc))
    if args.mode in ("all", "scene"):
        atomic_write(args.out_dir / args.scene_name, render_scene_svg(dt_utc, ship_x=args.ship_x))

    print(
        f"Rendered ({args.mode}) for Paris @ {dt_utc.strftime('%Y-%m-%d %H:%M:%S UTC')} "
        f"-> solar alt={alt:.2f}°, az={az:.2f}° -> {args.out_dir}"
    )


if __name__ == "__main__":
    main()
