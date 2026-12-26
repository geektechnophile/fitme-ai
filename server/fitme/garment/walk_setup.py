"""Pure validation helpers for walk cloth setup."""
import numpy as np


def anchor_weights(cloth):
    """Keep only named structural seams; never silently pin an entire garment."""
    weights = np.zeros(len(cloth.pin), dtype=float)
    for name, ids in cloth.loops.items():
        if name == 'waist' or name.startswith(('shoulder.', 'neck_')):
            ids = np.asarray(ids, dtype=int).ravel()
            if np.any((ids < 0) | (ids >= len(weights))):
                raise ValueError(f"invalid anchor indices in {name}")
            weights[ids] = np.maximum(weights[ids], np.asarray(cloth.pin)[ids])
    if not np.any(weights > 0):
        raise ValueError(f"{cloth.name}: no weighted shoulder, collar or waistband anchor seams")
    if np.all(weights > 0):
        raise ValueError(f"{cloth.name}: anchor seams cover the entire garment")
    if not np.isfinite(weights).all() or np.any((weights < 0) | (weights > 1)):
        raise ValueError(f"{cloth.name}: invalid pin weights")
    return weights
