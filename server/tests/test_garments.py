"""The garment catalogue: every entry is described, and a sample can be cut and put on a body."""

from functools import cache

import numpy as np
import pytest

from fitme.body.sizes import mannequin
from fitme.garment.catalogue import entries
from fitme.garment.check import Surface
from fitme.garment.outfit import assemble, frame_for

SAMPLE = [(e, sex) for e in entries()[::12] for sex in e.genders()[:1]]
STARTS_INSIDE = {"kids-male-kids-blazer"}  # two points; Sprint 2 settles it on the body


@cache
def frame(group: str, sex: str):
    return frame_for(mannequin(group, sex, "M"))


def test_every_catalogue_entry_has_a_garment():
    assert len(entries()) == 160
    assert len({e.id for e in entries()}) == 160
    for e in entries():
        assert e.variants and all(spec.ordered() for _, spec in e.variants), e.id


@pytest.mark.parametrize(("entry", "sex"), [
    pytest.param(e, sex, id=e.id, marks=pytest.mark.xfail(e.id in STARTS_INSIDE, strict=True,
                                                          reason="starts inside the skin"))
    for e, sex in SAMPLE])
def test_garment_is_cut_and_placed_outside_the_skin(entry, sex):
    body = frame(entry.group, sex)
    dressed = assemble(entry.spec, body, body)
    skin = Surface(dressed.body.vertices, dressed.body.faces)
    for cloth in dressed.cloths:
        assert np.isfinite(cloth.rest).all()
        assert (skin.depth(cloth.start)[0] > -0.002).all(), cloth.name
