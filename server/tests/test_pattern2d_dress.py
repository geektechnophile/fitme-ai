"""Regression on an existing dress, not a comparison with a reference pattern."""
from fitme.body.sizes import mannequin
from fitme.garment.catalogue import entries
from fitme.garment.outfit import assemble, frame_for
from fitme.garment.pattern2d import Pattern, from_flat_cloth
from fitme.garment.drawing import audit_shared_edges


def test_existing_wrap_dress_outlines_are_editable_but_not_certified():
    entry = next(e for e in entries() if e.id == 'young-adults-female-wrap-shift-bodycon-maxi-dress')
    body = frame_for(mannequin('young_adults', 'female', 'M'))
    cloth = assemble(entry.variants[0][1], body, body).cloths[0]
    audit = audit_shared_edges(cloth)
    # Separate side and shoulder paths: grouping all four front/back contacts
    # together would mask their very different length errors.
    front_back = [p for p in audit['paths'] if p['panels'] == ['front', 'back']]
    assert len(front_back) == 4
    assert all(p['kind'] == 'open' and p['exceeds_tolerance'] for p in front_back)
    assert sorted(round(p['difference_mm']) for p in front_back) == [-31, -31, 8, 10]
    assert len(audit['paths']) == 8
    pattern = from_flat_cloth(cloth)
    assert [p.id for p in pattern.panels] == cloth.panels
    assert len(pattern.panels) == 4
    assert not pattern.seams
    assert not pattern.check()['all_seams_within_tolerance']
    restored = Pattern.from_json(pattern.to_json())
    assert restored == pattern
    edge = restored.panels[0].edges[0]
    updated = restored.move_vertex(restored.panels[0].id, edge.id,
                                   (edge.start[0] + .01, edge.start[1]))
    assert updated.panels[0].edges[0].start[0] == edge.start[0] + .01
