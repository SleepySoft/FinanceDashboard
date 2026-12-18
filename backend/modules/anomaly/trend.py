"""Quiet-to-direction transition; price-only discovery, not a return forecast."""
import math
import warnings

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = 1
MOVE = 3
QUIET = 10
MIN_QUIET_REFS = 50
MIN_MOVE_REFS = 60
MIN_MOVE_LOG_PP = .30
MAX_CONCENTRATION = .60
MIN_EFFICIENCY = .70
MAX_DAY_LOG_PP = 3.0
MAX_MOVE_LOG_PP = 5.0


def _finite_number(x):
    return round(float(x), 4) if np.isfinite(x) else None


def _compound(logs):
    return _finite_number(100 * np.expm1(logs.sum() / 100)) if np.isfinite(logs).all() else None


def _windows(x, length):
    return sliding_window_view(x, length, axis=1)


def _med(x):
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="All-NaN slice encountered", category=RuntimeWarning)
        return np.nanmedian(x, axis=1)


def evaluate(returns, amounts, dates, codes):
    """Aligned session matrices; a missing quote is not a zero-return session."""
    if returns.shape != amounts.shape or returns.shape != (len(codes), len(dates)):
        raise ValueError("misaligned trend inputs")
    if len(dates) < QUIET + MOVE + QUIET + MIN_QUIET_REFS - 1:
        return dict(version=VERSION, eligible=0, rows=[])
    # Work in additive log percentage points; displayed returns are compounded.
    logs = 100 * np.log1p(np.where(np.isfinite(returns) & (returns > -100), returns, np.nan) / 100)
    base, quiet, move = logs[:, :-(QUIET + MOVE)], logs[:, -(QUIET + MOVE):-MOVE], logs[:, -MOVE:]
    recent = np.isfinite(logs[:, -(QUIET + MOVE):]).all(axis=1)
    ref10 = _windows(base, QUIET)
    ref3 = _windows(base, MOVE)
    past_noise = np.median(np.abs(ref10), axis=2)
    past_abs_move = np.abs(ref3.sum(axis=2))
    typical_noise = _med(past_noise)
    typical_move = _med(past_abs_move)
    eligible = (recent & (np.isfinite(past_noise).sum(axis=1) >= MIN_QUIET_REFS)
                & (np.isfinite(past_abs_move).sum(axis=1) >= MIN_MOVE_REFS)
                & (typical_noise > 0) & (typical_move > 0))
    quiet_noise = np.median(np.abs(quiet), axis=1)
    quiet_net = np.abs(quiet.sum(axis=1))
    quiet_path = np.abs(quiet).sum(axis=1)
    # Low displacement alone would mistake a volatile back-and-forth for a quiet base.
    quiet_ok = ((quiet_noise <= typical_noise) & (quiet_net <= 1.5 * typical_move)
                & (quiet_net <= .40 * quiet_path)
                & (np.max(np.abs(quiet), axis=1) <= 3 * typical_noise)
                & ((quiet != 0).sum(axis=1) >= 7))
    net = move.sum(axis=1)
    direction = np.sign(net)
    path = np.abs(move).sum(axis=1)
    largest = np.max(np.abs(move), axis=1)
    aligned = (move * direction[:, None] > 0).sum(axis=1)
    # A three-day burst can be evenly spread and still be too loud for this view.
    # Cap against both historical scale and an absolute ceiling; not a minimum day gain.
    moderate = ((largest <= np.clip(4 * typical_noise, .65, MAX_DAY_LOG_PP))
                & (np.abs(net) <= np.clip(3 * typical_move, 1.6, MAX_MOVE_LOG_PP)))
    good = (eligible & quiet_ok & moderate & (np.abs(net) >= np.maximum(
        MIN_MOVE_LOG_PP, np.maximum(.65 * typical_move, 1.6 * quiet_noise)))
        & (aligned >= 2) & (move[:, -1] * direction > 0)
        & (largest <= MAX_CONCENTRATION * path) & (np.abs(net) >= MIN_EFFICIENCY * path))
    rows = []
    for i in np.flatnonzero(good):
        efficiency = abs(net[i]) / path[i]
        concentration = largest[i] / path[i]
        quiet_ratio = quiet_noise[i] / typical_noise[i]
        # Displacement qualifies the pattern but never improves its ranking.
        balance = min(1, (1 - concentration) / (1 - 1 / MOVE))
        score = ((1 - quiet_ratio) * 35 + efficiency * 30 + balance * 20
                 + aligned[i] / MOVE * 15)
        turnover = amounts[i, -(QUIET + MOVE):]
        multiple = None
        if np.isfinite(turnover).all() and (turnover > 0).all():
            multiple = _finite_number(np.median(turnover[-MOVE:]) / np.median(turnover[:QUIET]))
        rows.append(dict(
            code=codes[i], direction="up" if direction[i] > 0 else "down",
            score=_finite_number(score), start=dates[-MOVE], quiet_start=dates[-(QUIET + MOVE)],
            quiet_end=dates[-MOVE-1], return3=_compound(move[i]),
            return5=_compound(logs[i, -5:]), return10=_compound(logs[i, -10:]),
            quiet_return=_compound(quiet[i]), quiet_ratio=_finite_number(quiet_ratio),
            aligned=int(aligned[i]), efficiency=_finite_number(efficiency),
            concentration=_finite_number(concentration), amount_ratio=multiple,
            daily=[dict(date=day, change=_finite_number(change))
                   for day, change in zip(dates[-MOVE:], returns[i, -MOVE:])],
        ))
    rows.sort(key=lambda row: (-row["score"], row["code"]))
    return dict(version=VERSION, eligible=int(eligible.sum()), rows=rows)


def valid_snapshot(value):
    """Read old archives without this optional extension; reject corrupt extensions."""
    def finite(x):
        return type(x) in (int, float) and math.isfinite(x)

    def day(x):
        return isinstance(x, str) and len(x) == 8 and x.isascii() and x.isdigit()

    def row_ok(row):
        return (isinstance(row, dict)
                and all(isinstance(row.get(k), str) for k in ("code", "name", "sector"))
                and row.get("direction") in ("up", "down")
                and all(day(row.get(k)) for k in ("start", "quiet_start", "quiet_end"))
                and all(finite(row.get(k)) for k in ("score", "return3", "quiet_return",
                                                    "quiet_ratio", "efficiency", "concentration"))
                and all(k in row and (row[k] is None or finite(row[k]))
                        for k in ("return5", "return10", "amount_ratio"))
                and type(row.get("aligned")) is int and 2 <= row["aligned"] <= MOVE
                and isinstance(row.get("daily"), list) and len(row["daily"]) == MOVE
                and all(isinstance(d, dict) and day(d.get("date")) and finite(d.get("change"))
                        for d in row["daily"]))

    return (isinstance(value, dict) and type(value.get("version")) is int and value["version"] == VERSION
            and type(value.get("eligible")) is int and value["eligible"] >= 0
            and isinstance(value.get("rows"), list) and len(value["rows"]) <= value["eligible"]
            and all(row_ok(row) for row in value["rows"]))
