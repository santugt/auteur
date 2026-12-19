"""Staging: where everyone is, so the shots of a scene add up to one space.

A scene can carry a top-down blocking map (metres, x = east, y = north):

    staging:
      axis: [char_arjuna, char_karna]          # the line of action (180-degree rule)
      side: left                               # axis[0] appears on frame left (camera on that side of the line)
      sun: 260                                 # compass bearing of the sun (90 = east, 270 = west)
      landmarks:                               # what is seen in the background when looking that way
        "the Pandava army in battle": [-400, 0]
        "the Kaurava army in battle": [400, 0]
      beats:
        charge:  {prop_arjuna_chariot: {at: [-150, 0], facing: prop_karna_chariot},
                  char_arjuna: {on: prop_arjuna_chariot}, ...}
        duel:    {...}

A shot points at a beat (`beat: charge`) and may give a camera; otherwise one is placed for it:

    camera: {at: [x, y] | "behind:char_x" | "auto", look: char_x | [x, y] | "midpoint"}

From that geometry every shot gets, written into its prompts: who is frame left / right / centre, how far
from camera, which way each one faces, how far apart the two sides are, what is in the background, and where
the light comes from. Lint then checks the cuts: axis jumps, characters swapping sides, singles before the
audience has seen both sides together.
"""
from __future__ import annotations

import math

FOV = {"extreme_wide": 80, "wide": 65, "full": 55, "medium": 45, "medium_close": 35, "close": 28,
       "extreme_close": 20, "ots": 45, "pov": 60, "insert": 30}
CAM_DIST = {"extreme_wide": 160, "wide": 35, "full": 12, "medium": 6, "medium_close": 3.5, "close": 2.2,
            "extreme_close": 1.2, "ots": 2.5, "pov": 0.1, "insert": 1.0}


def _v(a, b):
    return (b[0] - a[0], b[1] - a[1])


def _len(v):
    return math.hypot(v[0], v[1])


def _unit(v):
    n = _len(v) or 1.0
    return (v[0] / n, v[1] / n)


def _cross(a, b):
    return a[0] * b[1] - a[1] * b[0]


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1]


def _bearing(v):
    """Compass bearing of a direction vector (0 = north, 90 = east)."""
    return (math.degrees(math.atan2(v[0], v[1])) + 360) % 360


def _dir_from_bearing(b):
    r = math.radians(b)
    return (math.sin(r), math.cos(r))


def staging_of(proj, shot: dict) -> dict | None:
    if not shot.get("scene") or not proj.exists("scene", shot["scene"]):
        return None
    st = proj.get("scene", shot["scene"]).get("staging") or {}
    return st if st.get("beats") else None


def positions(st: dict, beat: str | None) -> dict[str, dict]:
    """Resolve {id: {at: (x, y), facing: (dx, dy)}} for a beat; `on:` rides another entity."""
    beats = st.get("beats") or {}
    if not beats:
        return {}
    raw = beats.get(beat) if beat in beats else beats[next(iter(beats))]
    out: dict[str, dict] = {}
    for _ in range(3):  # resolve `on:` chains
        for k, e in raw.items():
            at = e.get("at")
            if e.get("on") and e["on"] in out:
                at = out[e["on"]]["at"]
            if at is None:
                continue
            out[k] = {"at": (float(at[0]), float(at[1])), "facing_raw": e.get("facing")}
    for k, e in out.items():
        f = e.pop("facing_raw")
        if isinstance(f, str) and f in out:
            e["facing"] = _unit(_v(e["at"], out[f]["at"]))
        elif isinstance(f, (list, tuple)):
            e["facing"] = _unit((float(f[0]), float(f[1])))
        elif isinstance(f, (int, float)):
            e["facing"] = _dir_from_bearing(float(f))
        else:
            e["facing"] = None
    return out


def _point(ref, pos: dict, axis_mid=None):
    if isinstance(ref, (list, tuple)):
        return (float(ref[0]), float(ref[1]))
    if ref == "midpoint" and axis_mid:
        return axis_mid
    if isinstance(ref, str) and ref in pos:
        return pos[ref]["at"]
    return None


def axis_info(st: dict, pos: dict):
    ax = st.get("axis") or []
    if len(ax) == 2 and ax[0] in pos and ax[1] in pos:
        a, b = pos[ax[0]]["at"], pos[ax[1]]["at"]
        return a, b, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    return None


def _side_sign(st):
    return 1.0 if str(st.get("side", "left")).lower() == "left" else -1.0


def camera_for(st: dict, shot: dict, pos: dict) -> tuple[tuple, tuple] | None:
    """Camera position and look point for a shot (explicit, behind:X, or auto on the established side)."""
    cam = shot.get("camera") or {}
    framing = shot.get("framing") or "medium"
    ai = axis_info(st, pos)
    mid = ai[2] if ai else None
    subjects = [c for c in (shot.get("characters") or []) if c in pos] or \
               [c for c in (shot.get("props") or []) if c in pos]          # frame the people, not their chariot
    look = _point(cam.get("look"), pos, mid)
    if look is None:
        if len(subjects) == 1:
            look = pos[subjects[0]]["at"]
        elif subjects:
            pts = [pos[s]["at"] for s in subjects]
            look = (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))
        else:
            look = mid
    if look is None:
        return None
    at = cam.get("at", "auto")
    if isinstance(at, (list, tuple)):
        return (float(at[0]), float(at[1])), look
    if isinstance(at, str) and at.startswith("behind:") and at[7:] in pos and ai:
        me = pos[at[7:]]["at"]
        other = ai[1] if me == ai[0] else ai[0]
        u = _unit(_v(me, other))
        ab = _unit(_v(ai[0], ai[1]))
        perp = (ab[1] * _side_sign(st), -ab[0] * _side_sign(st))   # camera side of the line
        d = CAM_DIST.get(framing, 3)
        return (me[0] - u[0] * d + perp[0] * d * 0.4, me[1] - u[1] * d + perp[1] * d * 0.4), other if not cam.get("look") else look
    # auto: on the established side of the axis
    d = CAM_DIST.get(framing, 10)
    if ai:
        a, b, m = ai
        ab = _unit(_v(a, b))
        # side "left" = axis[0] appears frame left = camera on the RIGHT of the line A->B
        perp = (ab[1] * _side_sign(st), -ab[0] * _side_sign(st))
        pts = [pos[x]["at"] for x in subjects]
        one_group = bool(pts) and max(_len(_v(look, q)) for q in pts) < 15   # a rider and his chariot count as one
        if one_group and _len(_v(look, m)) > 1:
            # single: from the side, angled toward the other party, so the subject looks across the frame
            toward = _unit(_v(look, b if _len(_v(look, a)) < _len(_v(look, b)) else a))
            dvec = _unit((toward[0] * 0.55 + perp[0] * 0.85, toward[1] * 0.55 + perp[1] * 0.85))
            return (look[0] + dvec[0] * d, look[1] + dvec[1] * d), look
        span = _len(_v(a, b))
        d = max(d, span * (0.9 if framing in ("wide", "full") else 1.2))
        return (look[0] + perp[0] * d, look[1] + perp[1] * d), look
    return (look[0], look[1] - d), look


def frame_of(cam, look, pos: dict, framing: str):
    """Where each entity lands in frame: {id: {x: -1..1 (left..right), dist, where, facing_txt}}."""
    v = _unit(_v(cam, look))
    half = FOV.get(framing, 50) / 2
    out = {}
    for k, e in pos.items():
        rel = _v(cam, e["at"])
        dist = _len(rel)
        if dist < 0.05:
            continue
        ang = math.degrees(math.atan2(_cross(v, rel), _dot(v, rel)))   # + = left of view direction
        x = -ang / half
        if abs(ang) > 90:
            where = "behind the camera"
        elif x < -1:
            where = "off screen left"
        elif x > 1:
            where = "off screen right"
        elif x < -0.33:
            where = "frame left"
        elif x > 0.33:
            where = "frame right"
        else:
            where = "frame centre"
        ft = None
        if e.get("facing"):
            f = e["facing"]
            dp = _dot(f, v)
            if dp < -0.6:
                ft = "facing the camera"
            elif dp > 0.6:
                ft = "facing away from the camera"
            else:
                ft = "facing frame left" if _cross(v, f) > 0 else "facing frame right"
        out[k] = {"x": round(x, 2), "dist": round(dist, 1), "where": where, "facing": ft}
    return out


def _sun_txt(st, cam, look):
    if st.get("sun") is None:
        return None
    v = _unit(_v(cam, look))
    s = _dir_from_bearing(float(st["sun"]))
    dp, cr = _dot(s, v), _cross(v, s)
    if dp > 0.7:
        return "the low sun is in front of the camera, behind the subjects (backlight, long shadows toward camera)"
    if dp < -0.7:
        return "the sun is behind the camera, lighting the subjects from the front"
    return f"the sun comes from frame {'left' if cr > 0 else 'right'}, shadows fall to frame {'right' if cr > 0 else 'left'}"


def _background(st, cam, look, framing):
    """Landmarks inside the view, or else the one the camera faces most toward (within 80 degrees)."""
    v = _unit(_v(cam, look))
    half = FOV.get(framing, 50) / 2 + 10
    seen, near = [], []
    for name, p in (st.get("landmarks") or {}).items():
        rel = _v(cam, (float(p[0]), float(p[1])))
        ang = abs(math.degrees(math.atan2(_cross(v, rel), _dot(v, rel))))
        (seen if ang <= half else near).append((ang, name))
    if seen:
        return [n for _, n in sorted(seen)]
    near = sorted(x for x in near if x[0] <= 80)
    return [near[0][1]] if near else []


def start_beat(shot: dict):
    """Where everyone is in the FIRST frame: the shot's `from_beat` when the shot shows a change happening
    (Karna is still in his chariot at the start of the shot where he leaps down), else its own beat."""
    return shot.get("from_beat") or shot.get("beat")


def describe(proj, shot: dict) -> dict | None:
    """Geometry of one shot, plus the sentence that goes into its prompts."""
    st = staging_of(proj, shot)
    if not st:
        return None
    pos = positions(st, start_beat(shot))
    camlook = camera_for(st, shot, pos)
    if not camlook:
        return None
    cam, look = camlook
    framing = shot.get("framing") or "medium"
    fr = frame_of(cam, look, pos, framing)
    names = {**{c["id"]: c["name"] for c in proj.list("character")}, **{p["id"]: p["name"] for p in proj.list("prop")}}
    parts = []
    cam_at = (shot.get("camera") or {}).get("at")
    over = cam_at[7:] if isinstance(cam_at, str) and cam_at.startswith("behind:") else None
    if over and over in fr:
        lr = "left" if fr[over]["x"] < 0 else "right"
        parts.append(f"{names.get(over, over)}'s shoulder and back fill the near foreground, frame {lr}, out of focus")
    on_screen = [k for k in (shot.get("characters") or []) + (shot.get("props") or []) if k in fr and k != over]
    raw = (st.get("beats") or {}).get(start_beat(shot)) or {}
    vehicle_of = {k: e["on"] for k, e in raw.items() if isinstance(e, dict) and e.get("on")}
    group = {}
    for k in on_screen:
        if vehicle_of.get(k) in on_screen:
            group.setdefault(vehicle_of[k], []).append(names.get(k, k))
    for k in on_screen:
        if vehicle_of.get(k) in on_screen:
            continue                                   # described with the vehicle they ride
        f = fr[k]
        who = names.get(k, k)
        if group.get(k):
            who = f"{who} (carrying {' and '.join(group[k])})"
        s_ = f"{who} is {f['where']}, about {f['dist']:.0f} m from camera"
        if f["facing"]:
            s_ += f", {f['facing']}"
        parts.append(s_)
    ai = axis_info(st, pos)
    ax = st.get("axis") or []
    if ai:
        gap = _len(_v(ai[0], ai[1]))
        a, b = names.get(ax[0], ax[0]), names.get(ax[1], ax[1])
        parts.append(f"{a} and {b} are about {gap:.0f} m apart")
        v = _unit(_v(cam, look))
        for k in ax:
            if k in fr and k not in on_screen and k != over and not fr[k]["where"].startswith("frame"):
                side_lr = "left" if _cross(v, _v(cam, pos[k]["at"])) > 0 else "right"
                parts.append(f"{names.get(k, k)} is off screen {side_lr}, {fr[k]['dist']:.0f} m away")
    bg = _background(st, cam, look, framing)
    if bg:
        parts.append("in the background: " + ", ".join(bg))
    sun = _sun_txt(st, cam, look)
    if sun:
        parts.append(sun)
    side = None
    if ai:  # which frame side axis[0] lands on, as seen from this camera's side of the line
        side = "left" if _cross(_v(ai[0], ai[1]), _v(ai[0], cam)) < 0 else "right"
    return {"camera": [round(cam[0], 1), round(cam[1], 1)], "look": [round(look[0], 1), round(look[1], 1)],
            "frame": fr, "side": side, "on_axis": bool(ai) and abs(_cross(_unit(_v(ai[0], ai[1])), _v(ai[0], cam))) < 2,
            "text": "; ".join(parts) + "." if parts else ""}


def states_until(proj, shot: dict) -> list[str]:
    """Visible states set by earlier beats (e.g. Arjuna's crown knocked off), in story order."""
    if not shot.get("scene") or not proj.exists("scene", shot["scene"]):
        return []
    sc = proj.get("scene", shot["scene"])
    beats = sc.get("beats") or []
    ids = [b.get("id") for b in beats]
    if shot.get("beat") not in ids:
        return []
    upto = ids.index(shot["beat"])
    state = {}
    for b in beats[:upto]:  # states set BEFORE this beat hold for the whole shot
        state.update(b.get("sets") or {})
    return [f"{k}: {v}" for k, v in state.items()]
