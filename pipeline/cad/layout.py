"""Sheet layout: pack panels into a plotting sheet without overlaps."""

from __future__ import annotations

from collections.abc import Mapping

__all__ = ["shelf_pack", "SheetPlacement"]


class SheetPlacement(dict):
    """``{panel_id: (dx, dy)}`` plus the resulting sheet size."""

    @property
    def width(self) -> float:
        return self["__sheet__"][0]

    @property
    def height(self) -> float:
        return self["__sheet__"][1]


def shelf_pack(
    boxes: Mapping[str, tuple[float, float, float, float]],
    gap_cm: float = 4.0,
    sheet_width_cm: float = 120.0,
    margin_cm: float = 6.0,
) -> SheetPlacement:
    """Place panels left-to-right, wrapping rows (a shelf/skyline packer).

    Deterministic: tallest panel first, then widest, then panel id. The same
    input always produces the same sheet, which keeps DXF diffs meaningful.
    """
    order = sorted(boxes, key=lambda pid: (-(boxes[pid][3] - boxes[pid][1]), -(boxes[pid][0] - boxes[pid][0]), pid))
    placement = SheetPlacement()
    cursor_x = 0.0
    cursor_y = 0.0
    row_height = 0.0
    widest = 0.0

    for panel_id in order:
        x_min, y_min, x_max, y_max = boxes[panel_id]
        width = x_max - x_min
        height = y_max - y_min
        if cursor_x > 0.0 and cursor_x + width > sheet_width_cm:
            cursor_x = 0.0
            cursor_y += row_height + gap_cm
            row_height = 0.0
        placement[panel_id] = (cursor_x - x_min, cursor_y - y_min)
        cursor_x += width + gap_cm
        row_height = max(row_height, height)
        widest = max(widest, cursor_x - gap_cm)

    # Shift everything into positive sheet coordinates with a plotting margin,
    # so a title block fits around the layout and nothing sits at negative Y.
    if placement:
        min_x = min(dx + boxes[pid][0] for pid, (dx, _) in list(placement.items()) if pid != "__sheet__")
        min_y = min(dy + boxes[pid][1] for pid, (_, dy) in list(placement.items()) if pid != "__sheet__")
        dx_shift = margin_cm - min_x
        dy_shift = margin_cm - min_y
        for pid in list(placement.keys()):
            if pid == "__sheet__":
                continue
            dx, dy = placement[pid]
            placement[pid] = (dx + dx_shift, dy + dy_shift)
    placement["__sheet__"] = (
        widest + 2 * margin_cm,
        cursor_y + row_height + 2 * margin_cm,
    )
    return placement
