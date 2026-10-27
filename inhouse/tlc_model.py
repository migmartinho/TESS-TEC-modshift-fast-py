"""Limb-darkened transit light-curve model: a faithful copy of the model TESS
SPOC / transitleastsquares (TLS) actually uses to draw its light-curve pages.

This is a trimmed, dependency-free (numpy only) re-host of the MIT-licensed
``transitleastsquares.transit_model`` module (TLS 2.0.1).  It reproduces the
flat-bottomed, limb-darkened transit the user sees in the TEC/SPOC pages, as
opposed to a simple trapezoid.

Public API
----------
``intensity(mu, u, law)``                 normalised stellar intensity
``occulted_fraction(z, p, u, law)``       blocked fraction of the flux
``sky_separation(t, t0, per, a, inc,...)`` projected star-planet separation
``light_curve(t, t0, per, rp, a, inc, ecc, w, u, law)`` relative flux
``solve_a_inc(rp, b, per, t14)``          analytic (a, inc) from (rp, b, T14)
"""
from __future__ import annotations

import functools
import math
from typing import Any

import numpy

# ---------------------------------------------------------------------------
# Limb-darkening laws (as in batman / TLS)
# ---------------------------------------------------------------------------
N_COEFFICIENTS = {
    "uniform": 0,
    "linear": 1,
    "quadratic": 2,
    "squareroot": 2,
    "logarithmic": 2,
    "exponential": 2,
    "power2": 2,
    "nonlinear": 4,
}

NODES_OCCULTATION = 96
NODES_NORMALISATION = 512


def _check_law(u: Any, law: str) -> tuple[float, ...]:
    """Validate a limb-darkening law and normalise its coefficients to a tuple."""
    if law not in N_COEFFICIENTS:
        raise ValueError(
            "Unknown limb darkening law %r. Supported: %s"
            % (law, ", ".join(N_COEFFICIENTS))
        )
    u = () if u is None else [float(x) for x in numpy.atleast_1d(u)]
    n = N_COEFFICIENTS[law]
    if law == "uniform":
        return ()
    if len(u) != n:
        raise ValueError(
            "Limb darkening law %r needs %d coefficient(s), got %d"
            % (law, n, len(u))
        )
    return tuple(u)


def intensity(mu: float | numpy.ndarray, u: Any, law: str) -> numpy.ndarray:
    """Normalised specific intensity I(mu)/I(mu=1)."""
    u = _check_law(u, law)
    mu = numpy.asarray(mu, dtype=float)
    if law == "uniform":
        return numpy.ones_like(mu)
    if law == "linear":
        return 1 - u[0] * (1 - mu)
    if law == "quadratic":
        return 1 - u[0] * (1 - mu) - u[1] * (1 - mu) ** 2
    if law == "squareroot":
        return 1 - u[0] * (1 - mu) - u[1] * (1 - numpy.sqrt(mu))
    if law == "logarithmic":
        with numpy.errstate(divide="ignore", invalid="ignore"):
            log_term = numpy.where(mu > 0, mu * numpy.log(mu), 0.0)
        return 1 - u[0] * (1 - mu) - u[1] * log_term
    if law == "exponential":
        with numpy.errstate(divide="ignore"):
            return 1 - u[0] * (1 - mu) - u[1] / (1 - numpy.exp(mu))
    if law == "power2":
        return 1 - u[0] * (1 - mu ** u[1])
    if law == "nonlinear":
        return (
            1
            - u[0] * (1 - mu ** 0.5)
            - u[1] * (1 - mu)
            - u[2] * (1 - mu ** 1.5)
            - u[3] * (1 - mu ** 2)
        )
    raise AssertionError  # unreachable


@functools.lru_cache(maxsize=8)
def _cosine_nodes(n: int) -> tuple[numpy.ndarray, numpy.ndarray]:
    """Gauss-Legendre nodes mapped to [0,1] with r=(1-cos t)/2 substitution."""
    x, wx = numpy.polynomial.legendre.leggauss(n)
    theta = 0.5 * numpy.pi * (x + 1)
    s = 0.5 * (1 - numpy.cos(theta))
    w = wx * 0.5 * numpy.pi * 0.5 * numpy.sin(theta)
    return s, w


def _radial_intensity(r: numpy.ndarray, u: tuple[float, ...], law: str) -> numpy.ndarray:
    """Limb-darkened intensity at radii r (in stellar radii, 0 <= r <= 1)."""
    mu = numpy.sqrt(numpy.clip(1 - r * r, 0.0, None))
    return intensity(mu, u, law)


@functools.lru_cache(maxsize=64)
def total_flux(u: Any, law: str) -> float:
    """Disk-integrated flux 2 pi int_0^1 I(r) r dr  (u: tuple)."""
    u = _check_law(u, law)
    s, w = _cosine_nodes(NODES_NORMALISATION)
    r = s
    return 2 * numpy.pi * numpy.sum(w * _radial_intensity(r, u, law) * r)


def occulted_fraction(z: float | numpy.ndarray, p: float, u: Any, law: str,
                      nodes: int = NODES_OCCULTATION) -> numpy.ndarray:
    """Fraction of the stellar flux blocked by a disk of radius p (stellar radii)
    at projected separations z (array). 0 outside of transit."""
    u = _check_law(u, law)
    z = numpy.abs(numpy.asarray(z, dtype=float))
    p = float(p)
    result = numpy.zeros_like(z)
    inside = z < 1 + p
    if p <= 0 or not numpy.any(inside):
        return result
    zi = z[inside]
    s, w = _cosine_nodes(nodes)
    blocked = numpy.zeros_like(zi)

    # (A) annuli completely covered by the planet: r in [0, min(p - z, 1)]
    hi_a = numpy.clip(p - zi, 0.0, 1.0)
    has_a = hi_a > 0
    if numpy.any(has_a):
        h = hi_a[has_a, None]
        r = h * s[None, :]
        integrand = _radial_intensity(r, u, law) * r
        blocked[has_a] += 2 * numpy.pi * numpy.sum(w * integrand, axis=1) * h[:, 0]

    # (B) partially covered annuli: r in [|z - p|, min(z + p, 1)]
    lo_b = numpy.abs(zi - p)
    hi_b = numpy.minimum(zi + p, 1.0)
    has_b = (hi_b > lo_b) & (zi > 0)
    if numpy.any(has_b):
        lo = lo_b[has_b, None]
        width = hi_b[has_b, None] - lo
        zb = zi[has_b, None]
        r = lo + width * s[None, :]
        cos_alpha = numpy.clip((r * r + zb * zb - p * p) / (2 * r * zb), -1.0, 1.0)
        integrand = _radial_intensity(r, u, law) * 2 * numpy.arccos(cos_alpha) * r
        blocked[has_b] += numpy.sum(w * integrand, axis=1) * width[:, 0]

    result[inside] = blocked / total_flux(tuple(u), law)
    return result


def sky_separation(t: float | numpy.ndarray, t0: float, per: float, a: float,
                   inc: float, ecc: float = 0.0, w: float = 90.0) -> numpy.ndarray:
    """Projected star-planet separation (stellar radii); +inf on the eclipsed
    (behind-the-star) side."""
    t = numpy.asarray(t, dtype=float)
    inc_rad = numpy.deg2rad(inc)
    w_rad = numpy.deg2rad(w)
    if ecc == 0:
        phase = 2 * numpy.pi * (t - t0) / per
        x = a * numpy.sin(phase)
        y = a * numpy.cos(phase) * numpy.cos(inc_rad)
        z = numpy.sqrt(x * x + y * y)
        front = numpy.cos(phase) > 0
    else:
        # (eccentric path not needed for these circular TESS transits)
        raise ValueError("eccentric orbits not supported here (pass ecc=0)")
    return numpy.where(front, z, numpy.inf)


def light_curve(t: float | numpy.ndarray, t0: float, per: float, rp: float,
                a: float, inc: float, ecc: float = 0.0, w: float = 90.0,
                u: Any = (0.5, 0.35), law: str = "quadratic") -> numpy.ndarray:
    """Relative flux of a transit (1 = out of transit) at times t."""
    _check_law(u, law)
    z = sky_separation(t, t0, per, a, inc, ecc, w)
    return 1 - occulted_fraction(z, rp, u, law)


# ---------------------------------------------------------------------------
# Fit helpers
# ---------------------------------------------------------------------------
def solve_a_inc(rp: float, b: float, per: float, t14: float) -> tuple[float, float]:
    """Analytic (a, inc) in stellar radii / degrees from (rp, impact b, T14).

    Given the 4th->4th contact time T14 the half contact angle is
    phi_c = pi*T14/per.  The 4th contact sits at separation z = 1 + rp.  With
    z(phi) = b*sqrt(1 + tan^2(i) sin^2(phi)) one obtains tan^2(i) and hence
    inc; a = b/cos(inc)."""
    phi_c = math.pi * t14 / per
    s2 = math.sin(phi_c) ** 2
    if s2 < 1e-12 or b < 1e-9:
        # degenerate (central or zero duration): pick a large a, near 90 deg
        return (10.0, 89.0)
    tan2 = ((1.0 + rp) / b) ** 2 - 1.0
    tan2 = max(tan2, 0.0) / s2
    sin2 = tan2 / (1.0 + tan2)
    sin2 = min(max(sin2, 0.0), 0.999999)
    inc = math.degrees(math.asin(math.sqrt(sin2)))
    a = b / max(math.cos(math.radians(inc)), 1e-3)
    return float(a), float(inc)


def model_flux_at_binned(ph: float | numpy.ndarray, t0: float, per: float,
                         rp: float, a: float, inc: float,
                         u: Any = (0.5, 0.35), law: str = "quadratic") -> numpy.ndarray:
    """Relative flux of the model at binned phases `ph` (in cycles, 0 at the
    requested mid-transit)."""
    t = ph * per
    return light_curve(t, t0, per, rp, a, inc, 0.0, 90.0, u, law)
