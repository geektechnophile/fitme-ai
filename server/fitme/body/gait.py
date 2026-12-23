"""Procedural ramp walk.

Feet are planned first (heel strike, flat, toe-off, swing) and the legs are solved to reach them,
so feet never slide. Stride and rhythm scale with leg length, age and how narrow the hem is. The
walk is on the spot: the runway moves instead, which keeps a 60-second walk inside one stage and
is physically the same thing for the cloth.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from fitme.body.model import Body
from fitme.body.pose import X, Y, Z, rot, transforms


@dataclass(frozen=True)
class Style:
    step: float  # step length as a share of stature
    tempo: float  # multiplier on the natural step rate
    base: float  # distance of each foot from the centre line, share of stature
    sway: float  # hip movement
    arms: float  # arm swing in degrees
    abduct: float  # how far arms hang from the body, degrees
    lift: float  # foot clearance, share of stature
    # runway technique: how the upper body carries the walk
    counter: float = 1.75  # shoulder/hip counter-rotation (chest turns against the hips)
    posture: float = 2.2  # chest lift in degrees (negative leans forward)
    head_stability: float = 0.9  # how much the neck and head keep the gaze level
    elbow: float = 19.0  # elbow bend in degrees while the arms swing
    variance: float = 1.0  # natural step-to-step variation (0 = metronome)
    shoulder: float = 1.0  # shoulder-girdle participation in the arm swing


STYLES = {
    "ramp_walk": Style(0.385, 1.0, 0.024, 1.0, 21, 11, 0.028,
                       counter=1.75, posture=2.2, head_stability=0.9, elbow=19.0,
                       variance=1.0, shoulder=1.0),
    "relaxed_walk": Style(0.36, 0.95, 0.030, 0.8, 18, 12, 0.026,
                          counter=1.4, posture=1.2, head_stability=0.85, elbow=16.0,
                          variance=1.2, shoulder=0.8),
    "senior_walk": Style(0.31, 0.88, 0.036, 0.6, 13, 13, 0.020,
                         counter=1.2, posture=-1.0, head_stability=0.8, elbow=14.0,
                         variance=0.6, shoulder=0.6),
    "child_walk": Style(0.36, 1.0, 0.032, 0.8, 20, 13, 0.030,
                        counter=1.3, posture=0.5, head_stability=0.8, elbow=22.0,
                        variance=1.5, shoulder=0.7),
    "toddler_walk": Style(0.26, 0.92, 0.050, 1.1, 10, 24, 0.032,
                          counter=1.0, posture=0.0, head_stability=0.5, elbow=12.0,
                          variance=1.8, shoulder=0.4),
    "stand": Style(0.0, 0.35, 0.040, 0.35, 0, 14, 0.0,
                   counter=0.8, posture=1.5, head_stability=0.95, elbow=12.0,
                   variance=0.4, shoulder=0.5),
}

# How the same walk is presented by each sex — a runway is not unisex. Multipliers on
# the style above: a female walk carries more hip and a quieter arm, a male walk keeps
# a squarer shoulder and a stronger arm swing.
SEX_ADJUST = {
    "female": {"sway": 1.22, "arms": 0.80, "counter": 1.15, "base": 0.92,
               "posture": 1.5, "elbow": 1.12, "abduct": 0.92, "tempo": 1.02,
               "lift": 1.05, "shoulder": 1.10},
    "male": {"sway": 0.86, "arms": 1.15, "counter": 0.95, "base": 1.10,
             "posture": 0.8, "elbow": 0.90, "abduct": 1.10, "tempo": 0.97,
             "lift": 0.95, "shoulder": 0.90},
}


def adapted(style: Style, sex: str) -> Style:
    """The style as this sex walks it."""
    a = SEX_ADJUST.get(sex)
    if not a:
        return style
    return Style(step=style.step, tempo=style.tempo * a["tempo"],
                 base=style.base * a["base"], sway=style.sway * a["sway"],
                 arms=style.arms * a["arms"], abduct=style.abduct * a["abduct"],
                 lift=style.lift * a["lift"], counter=style.counter * a["counter"],
                 posture=style.posture * a["posture"],
                 head_stability=style.head_stability, elbow=style.elbow * a["elbow"],
                 variance=style.variance, shoulder=style.shoulder * a["shoulder"])


def preset_for(age: float) -> str:
    if age < 1.25:
        return "stand"  # not yet walking: gentle sway while the cameras move around
    if age < 4:
        return "toddler_walk"
    if age < 13:
        return "child_walk"
    return "senior_walk" if age > 68 else "ramp_walk"


def body_preset(body: Body) -> str:
    """The walk this body should be doing: its age band decides the preset."""
    return preset_for(float(getattr(getattr(body, "shape", None), "age", 30.0)))


def walk_type(body: Body) -> str:
    """The reusable name of this body's ramp walk, e.g. 'female_young_adult_ramp_walk'."""
    from fitme.body.sizes import group_of

    shape = getattr(body, "shape", None)
    sex = str(getattr(shape, "sex", "female"))
    age = float(getattr(shape, "age", 30.0))
    return f"{sex}_{group_of(age)}_{preset_for(age)}"


def align(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Shortest rotation taking direction a to direction b."""
    a = a / np.linalg.norm(a)
    b = b / np.linalg.norm(b)
    v = np.cross(a, b)
    c = float(a @ b)
    s = float(np.linalg.norm(v))
    if s < 1e-9:
        return np.eye(3)
    k = np.array([[0, -v[2], v[1]], [v[2], 0, -v[0]], [-v[1], v[0], 0]])
    return np.eye(3) + k + k @ k * ((1 - c) / s**2)


def frame_of(d: np.ndarray, hinge: np.ndarray) -> np.ndarray:
    d = d / np.linalg.norm(d)
    h = hinge - (hinge @ d) * d
    h = h / np.linalg.norm(h)
    return np.stack([d, h, np.cross(d, h)], 1)


def smooth(t):
    t = np.clip(t, 0, 1)
    return t * t * (3 - 2 * t)


class Gait:
    """Poses for a body, by time in seconds. The body's current pose counts as rest.

    `preset` "auto" picks the age-appropriate walk for the body (a 70-year-old on the
    ramp does not stride like a 25-year-old), and the style is adapted to the body's
    sex — `style` overrides both, for cached walk types built elsewhere."""

    def __init__(self, body: Body, preset: str = "ramp_walk", fps: int = 24,
                 step_limit: float | None = None, abduct: float | None = None,
                 style: Style | None = None):
        self.body = body
        sex = str(getattr(getattr(body, "shape", None), "sex", "female"))
        if style is not None:
            s = style
            self.preset = preset if preset not in ("", "auto") else "custom"
        else:
            if preset == "auto":
                preset = body_preset(body)
            s = adapted(STYLES[preset], sex)
            self.preset = preset
        self.style = s
        # a personal offset for the slow natural variation, deterministic per body
        self._seed = float((body.stature * 1234.5
                            + float(getattr(getattr(body, "shape", None), "age", 30.0)) * 7.7)
                           % (2 * np.pi))
        st = body.stature
        b = body.bone
        self.hip = {k: b("upperleg01" + k) for k in (".L", ".R")}
        self.knee = {k: b("lowerleg01" + k) for k in (".L", ".R")}
        self.ankle = {k: b("foot" + k) for k in (".L", ".R")}
        v = body.vertices
        self.sole = {}
        for k in (".L", ".R"):
            foot = np.array([n.startswith(("foot", "toe")) and n.endswith(k) for n in np.array(
                body.bones)[body.weight_idx[np.arange(len(v)), body.weight_val.argmax(1)]]])
            f = v[foot]
            self.sole[k] = (float(f[:, 1].max()), float(b("toe2-1" + k)[1]), float(f[:, 2].min()))
        leg = float(np.linalg.norm(self.hip[".L"] - self.knee[".L"])
                    + np.linalg.norm(self.knee[".L"] - self.ankle[".L"]))
        self.leg = leg
        self.step = min(s.step * st, step_limit if step_limit else 9)
        natural = 1.07 * np.sqrt(leg / 0.80) / s.tempo
        shorter = np.clip(self.step / max(s.step * st, 1e-6), 0.4, 1) if s.step else 1.0
        self.frames = max(int(round(natural * (0.72 + 0.28 * shorter) * fps)), 8)
        self.fps = fps
        self.period = self.frames / fps
        self.speed = 2 * self.step / self.period
        self.abduct = abduct if abduct is not None else self.arm_clearance(s.abduct)

    # ------------------------------------------------------------------
    def arm_clearance(self, wanted: float, extra: float = 0.0) -> float:
        """Smallest arm angle that keeps the forearms off the hips."""
        b = self.body
        s, e = b.bone("upperarm01.L"), b.bone("lowerarm01.L")
        w = b.bone("wrist.L")
        length = np.linalg.norm(e - s) + np.linalg.norm(w - e)
        names = np.array(b.bones)[b.weight_idx[np.arange(len(b.vertices)), b.weight_val.argmax(1)]]
        trunk = np.array([n.startswith(("spine", "pelvis", "root", "upperleg01")) for n in names])
        v = b.vertices[trunk]
        best = wanted
        for a in np.arange(wanted, 40, 1.0):
            best = float(a)
            ok = True
            for t in (0.45, 0.6, 0.8, 1.0):
                x = s[0] + np.sin(np.radians(a)) * length * t
                z = s[2] - np.cos(np.radians(a)) * length * t
                near = v[np.abs(v[:, 2] - z) < 0.02 * b.stature]
                if len(near) and x - near[:, 0].max() < 0.030 * b.stature + extra:
                    ok = False
            if ok:
                break
        return best

    def ankle_path(self, phase: float, side: str):
        """Ankle position and foot pitch (degrees, toe up positive) for one leg."""
        s, st = self.style, self.body.stature
        heel_y, ball_y, sole_z = self.sole[side]
        a0 = self.ankle[side]
        sign = 1 if side == ".L" else -1
        # thighs must pass each other with room for cloth, so wider bodies walk wider
        x = sign * max(s.base * st, 0.80 * abs(a0[0]))
        if s.step == 0:
            return np.array([a0[0], a0[1], a0[2]]), 0.0
        stance = 0.61
        start = -self.step * 0.98  # how far in front of the hips the heel lands
        per = 2 * self.step
        heel = np.array([0, heel_y - a0[1], sole_z - a0[2]])  # contact points seen from the ankle
        ball = np.array([0, ball_y - a0[1], sole_z - a0[2]])

        def on_ground(p):
            y = start * 0.5 + per * p  # ankle position if the foot were flat
            strike = 17 * (1 - smooth(p / 0.10))
            rise = -34 * smooth((p - 0.36) / (stance - 0.36)) ** 1.3
            pitch = strike if p < 0.2 else rise
            pivot = heel if p < 0.2 else ball
            r = rot(X, -pitch)
            pos = np.array([x, y, 0]) + pivot * [0, 1, 0] - r @ pivot
            return pos, pitch

        if phase < stance:
            return on_ground(phase)
        t = (phase - stance) / (1 - stance)
        (p0, a), (p1, b) = on_ground(stance), on_ground(0.0)
        eps = 1e-3
        v0 = (p0 - on_ground(stance - eps)[0]) / eps * (1 - stance)
        v1 = (on_ground(eps)[0] - p1) / eps * (1 - stance)
        h = np.array([2 * t**3 - 3 * t**2 + 1, t**3 - 2 * t**2 + t, -2 * t**3 + 3 * t**2, t**3 - t**2])
        pos = h[0] * p0 + h[1] * v0 + h[2] * p1 + h[3] * v1
        pos[2] = max(h[0] * p0[2] + h[2] * p1[2], 0) + s.lift * st * np.sin(np.pi * t) ** 1.2
        pitch = a + (b - a) * smooth(t * 1.15) + 4 * np.sin(np.pi * t)
        return pos, pitch

    def pose(self, time: float, amount: float = 1.0) -> tuple[dict[str, np.ndarray], np.ndarray]:
        """Bone rotations (parent frame) and root offset at a moment. `amount` fades the walk in."""
        s, st, b = self.style, self.body.stature, self.body
        p = (time / self.period) % 1.0
        w = 2 * np.pi * p
        walk = amount if s.step else 0.0
        ratio = self.step / (s.step * st) if s.step else 0.0
        # slow, deterministic drift on three incommensurate clocks so no two steps are
        # ever identical — a perfectly periodic walk reads robotic on a 60-second ramp
        v = s.variance * walk
        d1 = v * np.sin(2 * np.pi * 0.083 * time + self._seed)
        d2 = v * np.sin(2 * np.pi * 0.037 * time + 2.1 * self._seed)
        d3 = v * np.sin(2 * np.pi * 0.151 * time + 0.7 * self._seed)
        sway_v = 1.0 + 0.05 * d2
        arm_v = 1.0 + 0.06 * d3
        drop = (0.012 + 0.030 * ratio) * self.leg
        root = np.array([
            0.010 * st * s.sway * sway_v * np.cos(w - 0.6) * (1 if s.step else 0.8),
            0.0,
            (-drop - 0.010 * st * ratio * np.cos(2 * w - 0.25) + 0.002 * st * d1
             if s.step else -0.002 * st),
        ])
        # hip joint of the leading leg moves forward (towards -Y), the free side dips
        yaw = -5.0 * s.sway * sway_v * ratio * np.cos(w)
        roll = 3.2 * s.sway * sway_v * (ratio if s.step else 0.5) * np.sin(w + 0.25)
        q_root = rot(Z, yaw) @ rot(Y, roll) @ rot(X, 1.5 if s.step else 0)
        q_root = rot_power(q_root, amount)
        root = root * amount
        out: dict[str, np.ndarray] = {"root": q_root}
        pelvis0 = b.bone("root")
        world: dict[str, np.ndarray] = {}
        for side, shift in ((".L", 0.0), (".R", 0.5)):
            target, pitch = self.ankle_path((p + shift) % 1.0, side)
            rest_ankle = self.ankle[side]
            target = rest_ankle + (target - rest_ankle) * walk
            hip = pelvis0 + root + q_root @ (self.hip[side] - pelvis0)
            l1 = np.linalg.norm(self.knee[side] - self.hip[side])
            l2 = np.linalg.norm(self.ankle[side] - self.knee[side])
            d = target - hip
            dist = np.clip(np.linalg.norm(d), 0.3 * (l1 + l2), 0.9985 * (l1 + l2))
            d = d / np.linalg.norm(d)
            cos1 = np.clip((l1**2 + dist**2 - l2**2) / (2 * l1 * dist), -1, 1)
            sign = 1 if side == ".L" else -1
            fwd = np.array([sign * 0.10, -1.0, 0.0])
            fwd = fwd - (fwd @ d) * d
            fwd /= np.linalg.norm(fwd)
            knee = hip + l1 * (cos1 * d + np.sqrt(1 - cos1**2) * fwd)
            hinge0 = np.array([1.0, sign * 0.10, 0])
            hinge = np.cross(d, fwd)
            hinge *= np.sign(hinge @ hinge0) or 1
            up_rest = frame_of(self.knee[side] - self.hip[side], hinge0)
            lo_rest = frame_of(self.ankle[side] - self.knee[side], hinge0)
            q1 = frame_of(knee - hip, hinge) @ up_rest.T
            q2 = frame_of(hip + dist * d - knee, hinge) @ lo_rest.T
            q3 = rot(Z, sign * 4 * walk) @ rot(X, -pitch * walk)
            out["upperleg01" + side] = q_root.T @ q1
            out["lowerleg01" + side] = q1.T @ q2
            out["foot" + side] = q2.T @ q3
            toe = rot(X, np.clip(-pitch, 0, 30) * walk)
            for i in range(1, 6):
                out[f"toe{i}-1{side}"] = toe.T if pitch < 0 else np.eye(3)
            world["leg" + side] = q1
        # the chest turns against the hips and carries itself lifted, the head stays
        # level, and the shoulders work with the arms — runway technique
        turn = -yaw * s.counter
        lift_each = -s.posture / 4.0  # spread the chest lift over the spine
        lean = rot(Z, turn / 4) @ rot(Y, -roll * 1.0 / 4) @ rot(X, lift_each)
        lean = rot_power(lean, amount)
        for name in ("spine04", "spine03", "spine02", "spine01"):
            out[name] = lean
        q_chest = q_root @ lean @ lean @ lean @ lean
        steady = s.head_stability * amount
        for name in ("neck01", "neck02", "neck03", "head"):
            out[name] = rot_power(q_chest.T, 0.25 * steady)
        for side, sign in ((".L", 1), (".R", -1)):
            swing = s.arms * arm_v * ratio * np.cos(w) * (1 if side == ".L" else -1)  # against the leg
            # the shoulder girdle participates a few degrees: it lifts and rolls
            # forward as its arm swings through, as real shoulders do
            clav = -0.09 * s.shoulder * swing * amount * (1 if s.step else 0.4)
            out["clavicle" + side] = rot(Y, -sign * clav)
            out.update(self._arm(side, sign, swing, q_chest, amount))
        if not s.step:
            breath = 1 + 0.6 * np.sin(w)
            out["spine02"] = out["spine02"] @ rot(X, -0.5 * breath * amount)
        return out, root

    def _arm(self, side, sign, swing, q_chest, amount):
        b = self.body
        s0, e0, w0 = b.bone("upperarm01" + side), b.bone("lowerarm01" + side), b.bone("wrist" + side)
        ab = np.radians(self.abduct)
        fl = np.radians(swing)
        down = np.array([sign * np.sin(ab), np.sin(fl) * np.cos(ab), -np.cos(ab) * np.cos(fl)])
        bend = np.radians(self.style.elbow + 0.45 * max(-swing, 0))
        fore = np.array([sign * np.sin(ab) * 0.75, np.sin(fl) * np.cos(ab), -np.cos(ab) * np.cos(fl)])
        fore /= np.linalg.norm(fore)
        fore = rot(X, -np.degrees(bend)) @ fore
        q1 = align(e0 - s0, down)
        q2 = align(w0 - e0, fore)
        twist = rot(fore, sign * 0.0)
        q1, q2 = rot_power(q1, amount), rot_power(twist @ q2, amount)
        wrist = rot(X, float(np.clip(0.22 * swing, -8, 8)) * amount)  # a relaxed, living wrist
        return {"upperarm01" + side: q_chest.T @ q1, "lowerarm01" + side: q1.T @ q2,
                "wrist" + side: wrist}

    def standing(self, amount: float = 1.0) -> tuple[dict[str, np.ndarray], np.ndarray]:
        """Arms lowered, legs untouched: the pose garments are fitted and shown in."""
        out = {}
        for side, sign in ((".L", 1), (".R", -1)):
            out.update(self._arm(side, sign, 0.0, np.eye(3), amount))
        return out, np.zeros(3)

    def transforms(self, time: float, amount: float = 1.0):
        pose, root = self.pose(time, amount)
        return transforms(self.body, pose, root)


def rot_power(r: np.ndarray, t: float) -> np.ndarray:
    """A fraction of a rotation."""
    if t >= 1:
        return r
    a = np.degrees(np.arccos(np.clip((np.trace(r) - 1) / 2, -1, 1)))
    if a < 1e-6 or t <= 0:
        return np.eye(3)
    axis = np.array([r[2, 1] - r[1, 2], r[0, 2] - r[2, 0], r[1, 0] - r[0, 1]])
    if np.linalg.norm(axis) < 1e-9:
        return np.eye(3)
    return rot(axis, a * t)


def step_limit(hem_girth: float, hem_z: float, hip_z: float, leg_width: float,
               slit: bool = False) -> float:
    """Longest step that fits inside a closed hem without tearing it."""
    room = hem_girth / 2 * (1.45 if slit else 0.98) - leg_width
    spread = max((hip_z - hem_z) / hip_z, 0.15)
    return max(room / spread, 0.0)
