#!/usr/bin/env python3
"""Test that _do_shift runs correctly and produces conv_ppm."""
import sys
sys.path.insert(0, 'code')

import numpy as np
from modshift_page import _do_shift, _compute_geometry

P = 2.8  # Period
bigT = 0.014  # Transit duration (~0.5%)
depth = 0.007  # Transit depth (0.7%)
T14 = bigT / 4.0  # Ingress/egress

halfingress = T14 / 2.0

# Create data with enough points in transit
num_transit_samples = 30
dt_inside = bigT / num_transit_samples
times_transit = np.linspace(-bigT/2, bigT/2 - dt_inside, num_transit_samples)

# Times outside the transit window (to ensure wrap-around behavior):
# Pre-transit: negative large times
num_outside1 = 50
times_pre = -(P * np.arange(1, num_outside1 + 1))[:-1] - bigT/2 + dt_inside

# Post-transit: positive large times (after end of transit, wraps to beginning)
num_outside2 = 50
times_post = P * np.arange(num_outside2) + bigT/2

# Combine all times and sort
time_array = np.concatenate([times_pre, times_transit, times_post])
time_array = time_array[np.argsort(time_array)]

# Compute model flux relative to baseflux
dt_arr = np.abs(time_array)
phase_model_rel = np.full(len(time_array), 1.0 - depth)
mask_inside_transit = (dt_arr > halfingress) & (dt_arr <= bigT - halfingress)
if mask_inside_transit.any():
    phase_model_rel[mask_inside_transit] -= depth

# Add noise
noise = 1e-5
flux_array = phase_model_rel.copy() + np.random.normal(scale=noise, size=len(time_array))

print(f"Time array length: {len(time_array)}")
print(f"In-transit samples expected: ~{num_transit_samples}")

# Generate model relative flux (flat bottom with trapezoid)
model_rel = phase_model_rel.copy()

# Create geometry dictionary similar to what TEC would produce
geom = {
    'period': float(P),
    'epoch': 0.0,
    'duration': bigT,
    'cadence': dt_inside if num_transit_samples > 20 else P / len(time_array),
    'transits': 3,
}

# Also get phase for the geometry computation
from modshift_page import _phase_c_unit
phase_arr = period * _phase_c_unit(time_array, period, epoch)

print(f"Time span: [{time_array.min():.4f}, {time_array.max():.4f}]")
print(f"Phase range: [{phase_arr.min():.4f}, {phase_arr.max():.4f}]")
print(f"TStart/Tend from geom: {geom['tstart']:.6f}, {geom['tend']:.6f}")

# Now compute geometry to get tstart/tend properly set
geom_computed = _compute_geometry(
    time_array, flux_array, model_rel, P / 2.0,  # use half-amplitude as initial estimate
    epoch=0, period=P, duration=bigT, transits=3
)

print(f"Computed geometry: tstart={geom_computed[0]:.6f}, tend={geom_computed[1]:.6f}")

# Now run _do_shift and check for conv_ppm
result = _do_shift(
    time_array, flux_array, model_rel, {
        'period': float(P),
        'epoch': 0.0,
        'duration': bigT,
        'cadence': geom_computed[2],
        'transits': int(3),
        'tstart': geom_computed[0],
        'tend': geom_computed[1]
    }
)

print(f"do_shift result ok: {result.get('ok')}")
print(f"'conv_ppm' in result: {'conv_ppm' in result}")

if 'conv_ppm' not in result:
    print("FAIL: conv_ppm missing from result!")
    sys.exit(1)
else:
    print(f"conv_ppm = {result['conv_ppm']}")
    print("PASS: All good!")
