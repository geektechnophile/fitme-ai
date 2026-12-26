from types import SimpleNamespace

import numpy as np
import pytest

from fitme.garment.walk_setup import anchor_weights


def garment(pin, loops):
    return SimpleNamespace(name="dress", pin=np.array(pin, dtype=float), loops=loops)


def test_only_named_seams_are_kept():
    c = garment([0.5, 0.1, 0.3, 0.8, 0.7], {"shoulder.L": [0], "hem": [1, 2], "neck_front": [3]})
    np.testing.assert_array_equal(anchor_weights(c), [0.5, 0, 0, 0.8, 0])


def test_no_anchor_or_full_pin_rejected():
    with pytest.raises(ValueError, match="no weighted"):
        anchor_weights(garment([0.5, 0.5], {"hem": [0, 1]}))
    with pytest.raises(ValueError, match="entire garment"):
        anchor_weights(garment([1, 1], {"waist": [0, 1]}))


def test_invalid_index_rejected():
    with pytest.raises(ValueError, match="invalid anchor"):
        anchor_weights(garment([1, 0], {"waist": [-1]}))
