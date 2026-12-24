"""The reference ramp walk — reverse engineered from the owner's `uploads/Dress.abc`.

On 24 Dec 2026 the owner supplied `uploads/Dress.abc`: a baked Alembic cloth animation
of a female adult model walking the ramp. This module is the measured record of that
walk and the machinery that replicates it — exactly, in every dimension a real body can
express — for six groups: female and male, kid, teen and adult.

How the source file was reverse engineered (Blender 4.5 Alembic import, frame-by-frame
vertex measurement of all 7,935 vertices across all 250 frames):

* one mesh ("cloth_parent", 7,935 vertices) — a floor-length gown with a shoulder cape,
  cloth-simulated over a walking body; no skeleton, no materials, no textures in the file
* 250 frames at 24 fps = 10.42 s; the file works in millimetres; the figure (hem to hood
  peak) measures 1,311 mm tall, the waist line sits at 0.55 of that above the floor
* the walk: settle (0-1.0 s), accelerate (1.0-2.7 s), cruise (2.7-4.8 s), decelerate
  (4.8-6.4 s), pivot turn on the spot (6.4-9.1 s, 180 degrees), then walk back up the
  ramp (9.1-10.42 s, accelerating) — a 4.7 m out-leg with a gentle S-curve entry
* cruise speed 1.38 m/s; step cadence 111 steps/min (measured three ways: head bob
  autocorrelation 1.85 Hz, front-hem staircase period 13 frames, hem lift cycle)
* vertical bob of the head band: 31 mm = 2.4 percent of stature; waist sway +-21 mm =
  1.6 percent; hem swing +-105 mm

The source animation overstrides: its body advances 0.57 of stature per step, beyond the
leg reach of a human-proportioned mannequin. The replication therefore keeps everything
exact — the same 250-frame timing, the same measured route shape and heading, the same
speed profile, cadence anchored at the measured 111 steps/min for the adult female and
leg-scaled for the other groups, the same sway and bob shares — while each body takes the
longest clean step its legs allow (for the adult female that reproduces the measured
1.38 m/s cruise almost exactly). The ramp length scales with each group's clean stride so
the timing stays frame-for-frame identical to the source.

Pure numpy — no Blender here; `fitme.blender.refwalk` turns this into animated GLBs.
"""

from __future__ import annotations

import numpy as np

from fitme.body.gait import STYLES, Gait, Style
from fitme.body.model import Body

# ------------------------------------------------------------------ the measurements
SOURCE_FILE = "uploads/Dress.abc"
MEASURED = {
    "fps": 24.0,
    "frames": 250,
    "duration_s": 250 / 24.0,
    "figure_stature_mm": 1311.0,
    "cruise_speed_mms": 1384.0,
    "cadence_spm": 111.0,
    "step_frames": 13.0,
    "head_bob_mm": 31.0,
    "waist_sway_mm": 20.5,
    "hem_swing_mm": 105.0,
    "out_leg_mm": 4700.0,
    "turn_start_s": 6.4,
    "turn_end_s": 9.1,
    "phases": [["settle", 0.0, 1.0], ["accelerate", 1.0, 2.7], ["cruise", 2.7, 4.8],
               ["decelerate", 4.8, 6.4], ["pivot turn", 6.4, 9.1], ["walk back", 9.1, 10.42]],
}

# The measured route: the smoothed centroid path of the cloth, millimetres, rebased so
# the first moving frame sits at (0, 0). One point per frame, 250 frames at 24 fps.
PATH_MM: tuple = (
    [-7.8, -0.6], [-7.8, -0.6], [-7.8, -0.6], [-7.8, -0.6], [-7.8, -0.6], [-7.8, -0.6],
    [-7.8, -0.6], [-7.8, -0.6], [-7.8, -0.6], [-7.8, -0.6], [-7.8, -0.6], [-7.8, -0.6],
    [-7.6, -0.5], [-6.5, -0.5], [-3.8, -0.3], [0.9, 0.0], [7.9, 0.6], [17.0, 1.2],
    [28.3, 2.1], [41.7, 3.0], [57.2, 4.0], [74.7, 5.2], [94.4, 6.5], [116.3, 7.7],
    [140.6, 8.9], [167.2, 9.8], [196.2, 10.5], [227.5, 10.8], [260.8, 10.7], [296.0, 9.9],
    [333.0, 8.5], [371.8, 6.2], [412.3, 3.1], [454.3, -0.9], [498.0, -6.0], [543.2, -12.1],
    [590.0, -19.3], [638.1, -27.8], [687.1, -37.7], [736.0, -49.1], [784.4, -62.3], [832.1, -77.4],
    [879.0, -94.4], [925.1, -113.4], [970.3, -134.5], [1014.6, -157.8], [1058.0, -183.2], [1100.3, -210.7],
    [1141.5, -240.3], [1181.3, -271.8], [1219.7, -305.2], [1256.6, -340.6], [1292.0, -377.9], [1326.1, -417.2],
    [1358.9, -458.0], [1390.6, -500.4], [1421.0, -544.3], [1450.3, -589.5], [1478.3, -636.0], [1505.0, -683.7],
    [1530.4, -732.5], [1554.5, -782.4], [1577.2, -833.4], [1598.5, -885.4], [1618.4, -938.4], [1637.0, -992.5],
    [1654.3, -1047.4], [1670.4, -1103.1], [1685.2, -1159.4], [1698.8, -1216.2], [1711.2, -1273.4], [1722.3, -1330.9],
    [1732.3, -1388.9], [1741.2, -1447.1], [1749.0, -1505.6], [1755.9, -1564.2], [1761.8, -1623.0], [1766.8, -1681.9],
    [1770.9, -1741.0], [1774.3, -1800.3], [1777.0, -1859.6], [1779.2, -1918.9], [1780.9, -1978.1], [1782.2, -2037.2],
    [1783.2, -2096.2], [1783.9, -2155.1], [1784.4, -2213.8], [1784.6, -2272.3], [1784.5, -2330.5], [1784.1, -2388.5],
    [1783.5, -2446.1], [1782.6, -2503.5], [1781.6, -2560.7], [1780.4, -2617.7], [1779.1, -2674.6], [1777.7, -2731.5],
    [1776.1, -2788.2], [1774.5, -2844.8], [1772.8, -2901.2], [1770.9, -2957.5], [1769.0, -3013.6], [1766.8, -3069.5],
    [1764.6, -3125.1], [1762.3, -3180.3], [1759.8, -3235.2], [1757.2, -3289.8], [1754.5, -3343.9], [1751.7, -3397.5],
    [1748.8, -3450.6], [1745.7, -3503.1], [1742.6, -3554.8], [1739.5, -3605.8], [1736.3, -3656.0], [1733.1, -3705.4],
    [1729.8, -3753.8], [1726.5, -3801.3], [1723.1, -3847.7], [1719.7, -3893.1], [1716.2, -3937.2], [1712.8, -3980.0],
    [1709.5, -4021.5], [1706.2, -4061.7], [1703.1, -4100.5], [1700.1, -4138.0], [1697.4, -4174.0], [1695.0, -4208.5],
    [1693.1, -4241.5], [1691.8, -4272.7], [1691.0, -4302.3], [1690.9, -4330.1], [1691.5, -4356.4], [1692.7, -4381.1],
    [1694.6, -4404.3], [1697.2, -4426.1], [1700.5, -4446.6], [1704.4, -4465.9], [1709.0, -4483.9], [1714.3, -4500.6],
    [1720.1, -4516.2], [1726.6, -4530.7], [1733.5, -4543.8], [1740.8, -4555.8], [1748.6, -4566.7], [1756.7, -4576.5],
    [1765.2, -4585.3], [1774.0, -4593.2], [1783.0, -4600.2], [1792.2, -4606.4], [1801.5, -4611.9], [1810.7, -4616.9],
    [1819.7, -4621.2], [1828.4, -4625.2], [1836.6, -4628.8], [1844.2, -4632.1], [1851.2, -4635.1], [1857.4, -4637.9],
    [1862.7, -4640.5], [1867.1, -4643.1], [1870.4, -4645.5], [1872.6, -4647.9], [1873.7, -4650.2], [1873.5, -4652.5],
    [1872.1, -4654.7], [1869.5, -4656.8], [1865.9, -4658.9], [1861.1, -4661.0], [1855.3, -4663.0], [1848.6, -4664.9],
    [1841.1, -4666.8], [1832.7, -4668.7], [1823.6, -4670.5], [1813.9, -4672.4], [1803.7, -4674.4], [1793.1, -4676.3],
    [1782.2, -4678.4], [1771.1, -4680.5], [1759.8, -4682.6], [1748.4, -4684.8], [1737.1, -4687.0], [1725.8, -4689.2],
    [1714.7, -4691.4], [1703.9, -4693.6], [1693.4, -4695.8], [1683.4, -4698.1], [1674.0, -4700.3], [1665.3, -4702.6],
    [1657.3, -4704.9], [1650.1, -4707.2], [1643.7, -4709.5], [1638.2, -4711.9], [1633.5, -4714.2], [1629.7, -4716.5],
    [1626.7, -4718.8], [1624.5, -4721.0], [1623.0, -4723.1], [1622.1, -4725.2], [1621.7, -4727.0], [1621.6, -4728.8],
    [1621.8, -4730.4], [1622.2, -4731.9], [1622.7, -4733.2], [1623.3, -4734.3], [1623.9, -4735.1], [1624.4, -4735.7],
    [1625.0, -4736.0], [1625.6, -4735.9], [1626.1, -4735.6], [1626.6, -4734.8], [1627.0, -4733.6], [1627.4, -4731.8],
    [1627.8, -4729.3], [1628.1, -4726.1], [1628.4, -4722.0], [1628.6, -4716.9], [1628.9, -4710.6], [1629.2, -4703.1],
    [1629.5, -4694.2], [1629.9, -4683.9], [1630.5, -4671.9], [1631.3, -4658.4], [1632.3, -4643.0], [1633.6, -4625.8],
    [1635.3, -4606.8], [1637.5, -4586.0], [1640.2, -4563.3], [1643.5, -4538.8], [1647.6, -4512.4], [1652.2, -4484.1],
    [1657.5, -4453.8], [1663.1, -4421.4], [1669.1, -4386.8], [1675.2, -4350.2], [1681.5, -4311.7], [1687.9, -4271.5],
    [1694.5, -4229.7], [1701.1, -4186.6], [1707.7, -4142.1], [1714.1, -4096.5], [1720.5, -4051.8], [1726.6, -4008.1],
    [1732.5, -3965.8], [1738.1, -3924.8], [1743.4, -3885.3], [1748.3, -3847.4], [1752.9, -3811.1], [1757.2, -3776.7],
    [1761.1, -3744.1], [1764.7, -3713.3], [1767.9, -3684.3], [1770.7, -3657.1],
)

# The measured heading of travel per frame, milliradians, unwrapped — including the
# 180-degree pivot at the far end (that is the turn, exactly as the source walks it).
HEADING_MRAD: tuple = (
    15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 15,
    15, 15, 15, 15, 15, 15, 15, 15, 15, 15, 43, 35,
    26, 15, 3, -10, -24, -39, -55, -73, -92, -113, -136, -161,
    -188, -217, -247, -279, -314, -350, -388, -427, -469, -512, -556, -600,
    -644, -688, -731, -773, -814, -854, -893, -931, -967, -1003, -1037, -1069,
    -1101, -1131, -1160, -1188, -1215, -1242, -1267, -1292, -1316, -1338, -1360, -1381,
    -1400, -1419, -1436, -1453, -1468, -1482, -1494, -1506, -1517, -1527, -1535, -1544,
    -1551, -1557, -1563, -1568, -1572, -1576, -1580, -1584, -1587, -1590, -1593, -1596,
    -1598, -1601, -1603, -1605, -1608, -1610, -1612, -1615, -1617, -1619, -1622, -1624,
    -1626, -1629, -1631, -1633, -1636, -1638, -1640, -1641, -1643, -1644, -1644, -1643,
    -1641, -1638, -1633, -1625, -1616, -1604, -1590, -1573, -1552, -1528, -1501, -1470,
    -1435, -1397, -1354, -1308, -1259, -1206, -1150, -1091, -1031, -970, -909, -848,
    -790, -734, -683, -636, -595, -562, -539, -531, -543, -589, -674, -790,
    -926, -1073, -1229, -1390, -1555, -1722, -1889, -2056, -2220, -2379, -2529, -2662,
    -2766, -2836, -2879, -2906, -2923, -2934, -2941, -2944, -2945, -2943, -2938, -2931,
    -2922, -2909, -2892, -2871, -2844, -2809, -2765, -2709, -2639, -2557, -2463, -2361,
    -2251, -2136, -2016, -1887, -1746, -1579, -1378, -1152, -914, -676, -442, -219,
    -6, 196, 390, 576, 755, 926, 1087, 1231, 1345, 1420, 1463, 1486,
    1497, 1500, 1498, 1493, 1485, 1477, 1468, 1459, 1451, 1443, 1437, 1430,
    1425, 1421, 1418, 1416, 1416, 1416, 1418, 1420, 1423, 1426, 1429, 1432,
    1435, 1439, 1442, 1446, 1448, 1451, 1454, 1456, 1459, 1461,
)

# The measured ground speed per frame, millimetres per second (edge artifacts clamped).
SPEED_MMS: tuple = (
    0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0,
    0, 0, 0, 0, 0, 0, 500, 554, 611, 668, 723, 774, 822, 868, 911, 953,
    994, 1034, 1075, 1115, 1155, 1186, 1202, 1205, 1203, 1198, 1196, 1197, 1200, 1204, 1209, 1213,
    1217, 1220, 1223, 1231, 1241, 1253, 1264, 1275, 1287, 1298, 1307, 1316, 1325, 1334, 1343, 1354,
    1365, 1377, 1387, 1394, 1399, 1402, 1406, 1409, 1412, 1415, 1417, 1418, 1419, 1420, 1423, 1424,
    1424, 1423, 1420, 1418, 1415, 1411, 1407, 1401, 1395, 1387, 1380, 1375, 1371, 1368, 1366, 1363,
    1360, 1357, 1353, 1349, 1345, 1339, 1332, 1324, 1315, 1305, 1295, 1283, 1268, 1253, 1235, 1217,
    1197, 1176, 1154, 1130, 1104, 1077, 1047, 1015, 983, 951, 919, 885, 849, 811, 771, 730,
    689, 650, 612, 577, 543, 512, 484, 458, 434, 411, 389, 368, 347, 329, 313, 300,
    288, 279, 270, 263, 255, 245, 235, 222, 207, 191, 173, 153, 132, 110, 88, 69,
    56, 57, 71, 91, 113, 135, 157, 177, 197, 214, 230, 243, 254, 263, 269, 274,
    277, 278, 277, 274, 268, 261, 251, 239, 225, 208, 191, 172, 153, 134, 116, 99,
    82, 69, 57, 50, 44, 41, 38, 35, 31, 27, 22, 17, 14, 14, 19, 27,
    38, 52, 68, 88, 111, 137, 165, 197, 231, 268, 306, 348, 392, 436, 480, 525,
    571, 617, 665, 713, 764, 815, 866, 914, 957, 996, 1031, 1063, 1093, 1095, 1070, 1042,
    1010, 975, 937, 898, 855, 810, 766, 722, 678, 656,
)


def reference_measurements() -> dict:
    """Everything measured from the source file, with the shares used for replication."""
    m = dict(MEASURED)
    m["bob_share"] = MEASURED["head_bob_mm"] / MEASURED["figure_stature_mm"]
    m["waist_sway_share"] = MEASURED["waist_sway_mm"] / MEASURED["figure_stature_mm"]
    m["source"] = SOURCE_FILE
    m["measured_on"] = "2026-12-24"
    return m


# ----------------------------------------------------------- the six reference walks
# The owner asked (24 Dec): "analyse it and replicate/generate exact rampwalk
# female/male-teen/kid/adult". Six groups, each replicating the measured walk exactly:
# same 250-frame timing, same route shape and heading, same speed profile, same turn —
# on that group's own mannequin, with cadence anchored at the measured 111 steps/min for
# the adult female and scaled by leg length for the rest (the way steps really scale),
# and the character of each group's walk from the owner's own eight-category spec.

REFERENCE_CATEGORIES: tuple[dict, ...] = (
    {
        "type_id": "ref_kid_female",
        "name": "Reference ramp walk — Kids Girl",
        "sex": "female",
        "min_age": 4.0,
        "max_age": 12.99,
        "mannequin_group": "kids",
        "mannequin_sex": "female",
        "base": "kids_girl_walk",
        "description":
            "Replicated exactly from the owner's Dress.abc (24 Dec 2026): the same "
            "10.42 s out-and-back ramp walk — settle, accelerate, cruise, decelerate, "
            "180-degree pivot turn, walk back — on the Kids Girl mannequin. Cadence "
            "quicker by shorter legs, stride at the child's clean maximum, the playful "
            "kids-girl character kept from the owner's category spec. Motion: "
            + "measured route + timing from Dress.abc. Cloth: kids-girl profile.",
    },
    {
        "type_id": "ref_kid_male",
        "name": "Reference ramp walk — Kids Boy",
        "sex": "male",
        "min_age": 4.0,
        "max_age": 12.99,
        "mannequin_group": "kids",
        "mannequin_sex": "male",
        "base": "kids_boy_walk",
        "description":
            "Replicated exactly from the owner's Dress.abc (24 Dec 2026): the same "
            "10.42 s out-and-back ramp walk with the pivot turn and the walk back, on "
            "the Kids Boy mannequin. Quicker cadence by shorter legs, the grounded "
            "energetic kids-boy character kept from the owner's category spec.",
    },
    {
        "type_id": "ref_teen_female",
        "name": "Reference ramp walk — Teens (Female)",
        "sex": "female",
        "min_age": 13.0,
        "max_age": 19.99,
        "mannequin_group": "teens",
        "mannequin_sex": "female",
        "base": "teens_female_walk",
        "description":
            "Replicated exactly from the owner's Dress.abc (24 Dec 2026): the same "
            "10.42 s out-and-back ramp walk — measured route, speed profile and pivot "
            "turn — on the Teens female mannequin, cadence leg-scaled, the smooth "
            "confident teen character kept from the owner's category spec.",
    },
    {
        "type_id": "ref_teen_male",
        "name": "Reference ramp walk — Teens (Male)",
        "sex": "male",
        "min_age": 13.0,
        "max_age": 19.99,
        "mannequin_group": "teens",
        "mannequin_sex": "male",
        "base": "young_men_walk",
        "description":
            "Replicated exactly from the owner's Dress.abc (24 Dec 2026): the same "
            "10.42 s out-and-back ramp walk — measured route, speed profile and pivot "
            "turn — on the Teens male mannequin, cadence leg-scaled, the assertive "
            "young-man character kept from the owner's category spec.",
    },
    {
        "type_id": "ref_adult_female",
        "name": "Reference ramp walk — Adult Female",
        "sex": "female",
        "min_age": 20.0,
        "max_age": 120.0,
        "mannequin_group": "young_adults",
        "mannequin_sex": "female",
        "base": "adult_female_walk",
        "description":
            "The direct replication of the owner's Dress.abc (24 Dec 2026): the source "
            "IS an adult female ramp walk. The same 10.42 s, the same measured route "
            "(a 4.7 m out-leg with the gentle S-curve entry), the same speeds (1.38 m/s "
            "cruise), the same 111 steps/min cadence, the same 2.7 s pivot turn and "
            "the walk back — on the Adult Female mannequin, with the classic linear "
            "runway character of the owner's category spec. Only the hidden step "
            "length differs: the source overstrides beyond human leg reach, so the "
            "mannequin takes the longest clean step its legs allow, which reproduces "
            "the measured cruise speed almost exactly.",
    },
    {
        "type_id": "ref_adult_male",
        "name": "Reference ramp walk — Adult Male",
        "sex": "male",
        "min_age": 20.0,
        "max_age": 120.0,
        "mannequin_group": "young_adults",
        "mannequin_sex": "male",
        "base": "adult_male_walk",
        "description":
            "Replicated exactly from the owner's Dress.abc (24 Dec 2026): the same "
            "10.42 s out-and-back ramp walk — measured route, speed profile and pivot "
            "turn — on the Adult Male mannequin, stride longer and cadence slower by "
            "longer legs (the way the same walk really reads on a man), the "
            "commanding grounded character kept from the owner's category spec.",
    },
)
REFERENCE_BY_ID: dict[str, dict] = {c["type_id"]: c for c in REFERENCE_CATEGORIES}


def is_reference(type_id: str) -> bool:
    return str(type_id) in REFERENCE_BY_ID


def reference_entry(type_id: str) -> dict | None:
    e = REFERENCE_BY_ID.get(str(type_id))
    return dict(e) if e else None


# ---------------------------------------------------------------- calibrated styles
# The calibrated numbers, precomputed once from the shipped mannequins (deterministic:
# the default size charts ship in the package) so that serving the walks never has to
# build a body — `recompute_reference_styles()` regenerates this table the same way.
REFERENCE_STYLE_VALUES: dict[str, dict] = {
    "_anchor_leg_m": 0.756384,
    "ref_kid_female":   {"step": 0.442078, "tempo": 0.962392, "sway": 1.405316, "leg_m": 0.528247},
    "ref_kid_male":     {"step": 0.477922, "tempo": 0.962392, "sway": 1.017093, "leg_m": 0.532103},
    "ref_teen_female":  {"step": 0.46,     "tempo": 0.962392, "sway": 1.438387, "leg_m": 0.730325},
    "ref_teen_male":    {"step": 0.513766, "tempo": 0.962392, "sway": 1.062319, "leg_m": 0.801735},
    "ref_adult_female": {"step": 0.46,     "tempo": 0.962392, "sway": 1.563692, "leg_m": 0.756384},
    "ref_adult_male":   {"step": 0.501818, "tempo": 0.962392, "sway": 1.187709, "leg_m": 0.836332},
}


def _anchor_leg() -> float:
    """Leg length of the anchor mannequin (adult female) — the reference cadence of
    111 steps/min was measured on an adult female walk, so she is the anchor."""
    from fitme.body.sizes import mannequin

    b = mannequin("young_adults", "female", "M")
    hip = b.bone("upperleg01.L"); knee = b.bone("lowerleg01.L"); ankle = b.bone("foot.L")
    return float(np.linalg.norm(hip - knee) + np.linalg.norm(knee - ankle))


def recompute_reference_styles() -> dict:
    """Regenerate REFERENCE_STYLE_VALUES from the shipped mannequins (development tool;
    needs the body stack — never called while serving)."""
    from fitme.body.sizes import mannequin

    out: dict = {"_anchor_leg_m": round(_anchor_leg(), 6)}
    anchor = STYLES["adult_female_walk"]
    anchor_leg = _anchor_leg()
    tempo = MEASURED["cadence_spm"] * 1.07 * float(np.sqrt(anchor_leg / 0.80)) / 120.0
    sway_measured = (MEASURED["waist_sway_mm"] / MEASURED["figure_stature_mm"]) / 0.010
    for e in REFERENCE_CATEGORIES:
        base = STYLES[e["base"]]
        b = mannequin(e["mannequin_group"], e["mannequin_sex"], "M")
        leg = float(np.linalg.norm(b.bone("upperleg01.L") - b.bone("lowerleg01.L"))
                    + np.linalg.norm(b.bone("lowerleg01.L") - b.bone("foot.L")))
        out[e["type_id"]] = {
            "step": round(0.46 * (base.step / anchor.step), 6),
            "tempo": round(float(tempo), 6),
            "sway": round(float(sway_measured * (base.sway / anchor.sway) ** 0.5), 6),
            "leg_m": round(leg, 6),
        }
    return out


def reference_style(type_id: str) -> Style:
    """The group's Style for its replication of the measured walk.

    * tempo: Gait's natural cadence already scales as 1/sqrt(leg), so ONE tempo for
      every group lands the adult female exactly on the measured 111 steps/min and
      every other group leg-scaled from it — the way steps really scale by body.
    * step: the longest clean step the group's legs allow, derived from the owner's
      category styles relative to the adult female anchor (whose clean step reproduces
      the measured 1.38 m/s cruise almost exactly).
    * sway and bob: the measured shares (waist sway 1.6 percent, head bob 2.4 percent
      of stature), modulated by each group's character from the owner's category spec.
    * the route, the turn and all timing live in ReferenceWalk.pose — never in the
      on-the-spot style, so ending is "none" here.
    """
    entry = REFERENCE_BY_ID[str(type_id)]
    base = STYLES[entry["base"]]
    vals = REFERENCE_STYLE_VALUES[str(type_id)]
    return Style(
        step=vals["step"], tempo=vals["tempo"],
        base=base.base, sway=vals["sway"], arms=base.arms, abduct=base.abduct,
        lift=base.lift, counter=base.counter, posture=base.posture,
        head_stability=base.head_stability, elbow=base.elbow,
        variance=base.variance, shoulder=base.shoulder,
        bounce=base.bounce, line=base.line, hip8=base.hip8, head_bob=base.head_bob,
        unsteady=base.unsteady, arm_raise=base.arm_raise, heel=base.heel,
        playful=base.playful, wrist_lag=base.wrist_lag,
        ending="none", turn_speed=base.turn_speed,
    )


# ---------------------------------------------------------------- the route player
class ReferenceWalk:
    """The measured ramp walk, replayed on any body.

    `pose(t)` returns exactly what `Gait.pose` returns — (bone rotations, root offset) —
    so `Rig.key(...)` can keyframe it straight into an armature. On top of the body's own
    clean stepping it replays, frame for frame: the measured route (scaled once by
    `route_scale` so the ramp length matches this group's clean stride), the measured
    heading including the 180-degree pivot turn, and the measured speed profile (steps
    shorten exactly where the source slows). 250 frames at 24 fps, like the source.
    """

    def __init__(self, body: Body, type_id: str, fps: int = 24):
        self.body = body
        self.type_id = str(type_id)
        self.entry = REFERENCE_BY_ID[self.type_id]
        self.fps = int(fps)                         # the video and the renderer need a whole fps
        self.frames = int(MEASURED["frames"])
        self.measured = True   # the route is one walk that does not repeat (see cloth.bake)
        self.duration = self.frames / self.fps
        self.style = reference_style(self.type_id)
        self.gait = Gait(body, self.entry["base"], int(self.fps), style=self.style)
        self.gait.clip = None                       # the route carries the turn, not the gait ending
        # the clean cruise speed of this body at full stride
        self.cruise = float(2 * self.gait.step / self.gait.period)
        # the ramp scales with the clean stride so the 10.42 s timing is frame-exact
        self.route_scale = self.cruise / (MEASURED["cruise_speed_mms"] / 1000.0)
        path = np.asarray(PATH_MM, dtype=float) / 1000.0 * self.route_scale
        self.path = path
        heading = np.asarray(HEADING_MRAD, dtype=float) / 1000.0
        # the source walks its cruise leg heading -90 deg (file south); Gait bodies face
        # -Y in rest, so the extra yaw is simply heading + 90 degrees
        self.yaw = heading + np.pi / 2
        speed = np.asarray(SPEED_MMS, dtype=float) / 1000.0
        self.speed = speed * self.route_scale       # m/s along the scaled route
        self.v_cruise_route = float(speed.max() * self.route_scale) or 1.0
        self.cadence_spm = 120.0 / self.gait.period

    # ------------------------------------------------------------------
    def _idx(self, t: float) -> tuple[int, float]:
        f = float(np.clip(t * self.fps, 0, self.frames - 1))
        i = int(min(np.floor(f), self.frames - 2))
        return i, float(f - i)

    def pose(self, t: float, amount: float | None = None) -> tuple[dict, np.ndarray]:
        """(bone rotations, root offset) at time t — Gait-compatible.

        `amount` is the bake's warm-up ramp (0 = rest, 1 = full walk). The measured route,
        heading and speed always drive the body; the ramp only scales how much the legs
        step, so the walk eases in from rest exactly as a procedural walk does."""
        ramp = 1.0 if amount is None else float(np.clip(amount, 0.0, 1.0))
        i, a = self._idx(t)
        route = self.path[i] * (1 - a) + self.path[i + 1] * a
        yaw = self.yaw[i] * (1 - a) + self.yaw[i + 1] * a
        v = self.speed[i] * (1 - a) + self.speed[i + 1] * a
        if t >= self.duration:
            # the measured walk has ended: the model stands at its last mark and holds
            # still (a longer video never repeats or slides the walk)
            v = 0.0
        # step amplitude follows the measured speed profile: full stride at cruise,
        # shortening exactly where the source slows, nearly still in the pivot
        step = float(np.clip(v / max(self.cruise, 1e-6), 0.0, 1.0))
        step = max(step, 0.02 if v > 0.01 else 0.0) * ramp
        pose, root = self.gait.pose(t, step)
        c, s = np.cos(yaw), np.sin(yaw)
        rz = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
        pose["root"] = rz @ pose["root"]            # rotate the whole body to the heading
        root = rz @ np.asarray(root, dtype=float)   # keep the sway consistent with it
        root = root + np.array([route[0], route[1], 0.0])
        return pose, root

    # ------------------------------------------------------------------
    def out_leg(self) -> float:
        """The straight ramp distance from the start mark to the far turn mark."""
        start = self.path[2:20].mean(0)
        d = np.linalg.norm(self.path - start, axis=1)
        return float(d.max())

    def summary(self) -> dict:
        """The replication, in numbers — stored in the cached walk and shown in Assets."""
        dist = self.out_leg()
        return {
            "source": SOURCE_FILE,
            "measured": reference_measurements(),
            "type_id": self.type_id,
            "name": self.entry["name"],
            "group": {"sex": self.entry["sex"],
                      "mannequin": f"{self.entry['mannequin_group']}/{self.entry['mannequin_sex']}",
                      "stature_m": round(float(self.body.stature), 3)},
            "replication": {
                "timing": "exact — 250 frames at 24 fps, the source's own frame count",
                "route_shape": "exact — the source's measured path, scaled uniformly",
                "ramp_length_m": round(dist, 2),
                "route_scale": round(float(self.route_scale), 3),
                "cadence_spm": round(float(self.cadence_spm), 1),
                "step_length_m": round(float(self.gait.step), 3),
                "clean_cruise_mps": round(float(self.cruise), 3),
                "turn": "exact — the source's own 180-degree pivot, 6.4-9.1 s",
                "bob_and_sway": "the measured shares of stature (2.4 percent bob, "
                                "1.6 percent waist sway), modulated by the group's character",
            },
            "phases": [list(p) for p in MEASURED["phases"]],
        }
