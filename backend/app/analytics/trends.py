"""
trends.py
---------
Time-series diagnostics applied to each parameter's 10-year history
(rainfall, temperature, NDVI, NDMI, EVI, SAVI, LST) before it ever reaches
the recommendation engine. This is what turns "here is a pile of pixels"
into "this AOI is drying at X mm/year and greening is declining Y%/year" -
the actual analytical signal the crop suitability scoring depends on.

No external stats dependency - Mann-Kendall and Sen's slope are simple
enough to implement directly and this keeps the backend light.
"""
import math
from statistics import mean, stdev


def mann_kendall(values):
    """
    Non-parametric trend test. Returns dict with:
      trend: 'increasing' | 'decreasing' | 'no trend'
      p_approx: rough two-sided p-value (normal approximation)
      s: the Mann-Kendall S statistic
    Robust to non-normal, noisy climate data - preferred over a plain
    linear regression p-value for this kind of series.
    """
    n = len(values)
    if n < 4:
        return {"trend": "insufficient_data", "p_approx": None, "s": 0}

    s = 0
    for i in range(n - 1):
        for j in range(i + 1, n):
            s += _sign(values[j] - values[i])

    var_s = (n * (n - 1) * (2 * n + 5)) / 18.0
    if s > 0:
        z = (s - 1) / math.sqrt(var_s)
    elif s < 0:
        z = (s + 1) / math.sqrt(var_s)
    else:
        z = 0

    p_approx = 2 * (1 - _norm_cdf(abs(z)))

    if p_approx < 0.1 and z > 0:
        trend = "increasing"
    elif p_approx < 0.1 and z < 0:
        trend = "decreasing"
    else:
        trend = "no significant trend"

    return {"trend": trend, "p_approx": round(p_approx, 4), "s": s, "z": round(z, 3)}


def sen_slope(years, values):
    """Sen's slope estimator: robust estimate of the trend magnitude
    (e.g. mm/year for rainfall, degC/year for temperature)."""
    n = len(values)
    slopes = []
    for i in range(n - 1):
        for j in range(i + 1, n):
            dy = years[j] - years[i]
            if dy != 0:
                slopes.append((values[j] - values[i]) / dy)
    if not slopes:
        return 0.0
    slopes.sort()
    m = len(slopes)
    mid = m // 2
    return slopes[mid] if m % 2 else (slopes[mid - 1] + slopes[mid]) / 2.0


def anomaly_score(current_value, historical_values):
    """Z-score of the current-year value against the 10-year climatology.
    Used to flag 'this year is unusually dry / hot / low-vegetation'
    relative to the AOI's own baseline."""
    if len(historical_values) < 3:
        return None
    mu = mean(historical_values)
    sigma = stdev(historical_values) if len(historical_values) > 1 else 0
    if sigma == 0:
        return 0.0
    return round((current_value - mu) / sigma, 2)


def summarize_series(years, values, label=""):
    """Bundle the full diagnostic package for one parameter's decadal series."""
    mk = mann_kendall(values)
    slope = sen_slope(years, values)
    current = values[-1]
    hist = values[:-1] if len(values) > 1 else values
    anomaly = anomaly_score(current, hist)
    return {
        "label": label,
        "n_years": len(values),
        "mean": round(mean(values), 3),
        "trend": mk["trend"],
        "trend_p": mk["p_approx"],
        "sen_slope_per_year": round(slope, 4),
        "current_year_value": round(current, 3),
        "current_year_anomaly_z": anomaly,
    }


def _sign(x):
    if x > 0:
        return 1
    if x < 0:
        return -1
    return 0


def _norm_cdf(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))
