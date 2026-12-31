"""Trial feet for a head arch that hangs on the G1's two shoulder lifting rings.

The full arch (helmet_arch.py) goes from one ring, over the head, to the other ring and carries
the Brio on top. These two small feet are only its ends: print them first, slide each one down
over its ring, turn an M5 screw through, and check the fit before the big part is printed.

Coordinates are the G1 torso_link frame from unitree_ros (mm): x forward, y left, z up.
The rings are flat steel lugs on top of each shoulder, beside the neck, with the eye facing
sideways, so the bolt runs left-right through cheek, eye, cheek. Their shape comes from
torso_link_23dof_rev_1_0.STL (measured by ray casting, see check_trial_feet.py): a round top
of radius 10.9 mm around the eye centre, straight sides below it. The numbers below are
measured in that file; robot_model.py says where the file sits in the torso frame.

Each foot follows the ring: its slot and its outside are arches concentric with the ring's
round top, so the wall is the same 5 mm all round. The leg stub flares out of the arch, the
outside edges are rounded, the slot mouth is chamfered so it finds the ring, and L / R and a
forward arrow are engraved on the outer cheek.

Version 3 (31 December 2026): the black neck collar rises beside each ring, so the bottom of
the foot slopes with it (18 degrees, 2 mm clear), and the nut sits in the outer cheek, in a
pocket that opens into the slot. On the neck side there is no room for it.

    python trial_feet.py      # writes trial_foot_left/right.stl, trial_feet_plate.stl and .step
"""
import math
from pathlib import Path

import cadquery as cq

from robot_model import MESH_ORIGIN, TORSO

DX, _, DZ = MESH_ORIGIN[TORSO]   # from the torso's STL file to the torso frame

# ---- rings (from Unitree's model) ----
RING_X = -0.9 + DX           # eye centre, forward of the torso origin
EYE_Z = 345.0 + DZ           # centre of the eye's round top and of the ring's outer round top
EYE_BOTTOM_Z = 339.5 + DZ
EYE_R = 5.83                 # eye: round top of this radius, straight sides down to EYE_BOTTOM_Z
RING_T = 4.2                 # plate thickness (left-right) where it is flat; the lower part
                             # is up to 6.2 mm across in the model (left 68.1-74.3, right 71.0-76.2)
RING_HALF = 10.9             # outer radius of the round top = half-width of the straight sides
RING_TOP = EYE_Z + RING_HALF
RING_Y = {1: 71.2, -1: 73.6}  # middle of the plate's left-right extent, |y|; the model is 2.4 mm asymmetric

# ---- foot ----
SLOT_W = 8.5                 # >= 1.1 mm each side of the ring's widest part
SLOT_R = RING_HALF + 1.6     # slot arch: 1.6 mm clear of the ring's edge all round
WALL = 5.0
OUTER_R = SLOT_R + WALL      # outside arch, concentric with the slot
FOOT_LEN = 2 * OUTER_R
CHEEK_OUT_T = 8.5            # nut pocket 5.5 deep + 3 mm under the screw's head
CHEEK_IN_T = 4.0             # neck side: only guides the ring and holds the screw's end
BOTTOM_Z = EYE_Z - 4.2       # the bottom at the middle of the ring; it falls outwards ...
BOTTOM_SLOPE = 0.32          # ... by this much per mm, as the collar and the shoulder do
BOTTOM_TILT = math.degrees(math.atan(BOTTOM_SLOPE))   # the foot prints standing on it
PIN_Z = EYE_Z + 2.0          # M5 bolt 2 mm above the eye centre: 1.3 mm clear of the eye's round top
PIN_HOLE = 5.5               # M5 clearance
NUT_AF, NUT_DEPTH = 8.2, 5.5  # pocket for a DIN 985 M5 nylon-insert nut (8 mm across flats, 5 mm tall)
EDGE_R = 1.2                 # rounding on the outside edges
LEAD_IN = 0.8                # chamfer on the slot mouth
LEG_W, LEG_D = 12.0, 11.0    # leg stub: front-back (sets the lidar shadow) and left-right
LEG_R = 3.5                  # its corner radius
NECK_Z = EYE_Z + OUTER_R + 9.0  # where the flare has narrowed to the leg
LEG_TOP = EYE_Z + 55.0       # high enough to judge the clearance to the head
ENGRAVE = 0.6


def bottom_z(side, y):
    """Height of the foot's sloped bottom at this y."""
    return BOTTOM_Z - BOTTOM_SLOPE * (side * y - RING_Y[side])


def rounded_rect(w, h, r):
    return cq.Sketch().rect(w, h).vertices().fillet(r)


def foot(side: int) -> cq.Workplane:
    """One foot at its ring; side +1 = robot's left, -1 = right."""
    yc = side * RING_Y[side]
    in_face = yc - side * (SLOT_W / 2 + CHEEK_IN_T)   # towards the neck
    out_face = yc + side * (SLOT_W / 2 + CHEEK_OUT_T)
    y0, y1 = sorted((in_face, out_face))
    ymid = (y0 + y1) / 2

    low = BOTTOM_Z - 15.0     # everything is drawn down to here, then cut along the sloped bottom

    def arch(r, z_bottom):
        """U shape in the x-z plane: straight sides from z_bottom up to the eye centre, round top."""
        return (
            cq.Workplane("XZ")
            .moveTo(RING_X - r, z_bottom).lineTo(RING_X - r, EYE_Z)
            .threePointArc((RING_X, EYE_Z + r), (RING_X + r, EYE_Z))
            .lineTo(RING_X + r, z_bottom).close()
        )

    body = arch(OUTER_R, low).extrude((y1 - y0) / 2, both=True).translate((0, ymid, 0))
    rim = [e for e in body.faces(">Y or <Y").edges().vals() if e.Center().z > low + 0.5]
    body = body.newObject(rim).fillet(EDGE_R)

    # leg stub, flaring out of the top of the arch
    base_z = EYE_Z + OUTER_R - 7.0
    flare = (
        cq.Workplane("XY")
        .placeSketch(
            rounded_rect(22.0, y1 - y0 - 2 * EDGE_R, 5.0).moved(cq.Location(cq.Vector(RING_X, ymid, base_z))),
            rounded_rect(LEG_W, LEG_D, LEG_R).moved(cq.Location(cq.Vector(RING_X, yc, NECK_Z))),
        )
        .loft()
    )
    leg = (
        cq.Workplane("XY").workplane(offset=NECK_Z - 0.01)
        .placeSketch(rounded_rect(LEG_W, LEG_D, LEG_R).moved(cq.Location(cq.Vector(RING_X, yc, 0))))
        .extrude(LEG_TOP - NECK_Z + 0.01)
        .faces(">Z").edges().fillet(2.5)
    )
    body = body.union(flare).union(leg)

    slot = arch(SLOT_R, low - 1).extrude(SLOT_W / 2, both=True).translate((0, yc, 0))
    body = body.cut(slot)
    ya, yb = yc - 40.0, yc + 40.0
    under = (
        cq.Workplane("YZ", origin=(RING_X, 0, 0))
        .polyline([(ya, bottom_z(side, ya)), (yb, bottom_z(side, yb)), (yb, low - 30), (ya, low - 30)]).close()
        .extrude(FOOT_LEN, both=True)
    )
    body = body.cut(under)
    mouth = [e for e in body.edges().vals()
             if abs(abs(e.Center().y - yc) - SLOT_W / 2) < 0.01
             and abs(e.Center().z - bottom_z(side, e.Center().y)) < 0.01]
    body = body.newObject(mouth).chamfer(LEAD_IN)

    pin = cq.Workplane("XZ", origin=(RING_X, 0, PIN_Z)).circle(PIN_HOLE / 2).extrude(200, both=True)
    body = body.cut(pin)
    # hex pocket in the outer cheek, open into the slot; a corner points up so it prints without support
    slot_face = yc + side * SLOT_W / 2
    nut = (
        cq.Workplane("XZ", origin=(RING_X, 0, PIN_Z))
        .transformed(rotate=(0, 0, 30)).polygon(6, NUT_AF / 0.8660254)
        .extrude((NUT_DEPTH + 1.0) / 2, both=True)   # 1 mm into the slot so the pocket opens cleanly
        .translate((0, slot_face + side * (NUT_DEPTH - 1.0) / 2, 0))
    )
    body = body.cut(nut)

    # engravings on the outer cheek: a forward arrow above the screw, L or R in front of it
    ax, az = RING_X, EYE_Z + 10.5
    arrow = (
        cq.Workplane("XZ")
        .polyline([(ax - 7, az - 0.9), (ax + 2.5, az - 0.9), (ax + 2.5, az - 2.6), (ax + 7, az),
                   (ax + 2.5, az + 2.6), (ax + 2.5, az + 0.9), (ax - 7, az + 0.9)]).close()
        .extrude(ENGRAVE, both=True).translate((0, out_face, 0))
    )
    body = body.cut(arrow)
    face = cq.Plane(origin=(RING_X + 11.2, out_face, EYE_Z - 3.0),
                    xDir=(-side, 0, 0), normal=(0, side, 0))   # reads the right way from outside
    letter = cq.Workplane(face).text("L" if side > 0 else "R", 6.5, -ENGRAVE, combine=False,
                                     halign="center", valign="center", kind="bold")
    body = body.cut(letter)
    assert len(body.solids().vals()) == 1, "foot must be one piece"
    return body


def to_print(part, side):
    """The foot standing on its sloped bottom, at the middle of the bed."""
    p = part.translate((0, -side * RING_Y[side], -BOTTOM_Z)).rotate((0, 0, 0), (1, 0, 0), side * BOTTOM_TILT)
    bb = p.val().BoundingBox()
    return p.translate((0, -(bb.ymin + bb.ymax) / 2, -bb.zmin))


def plate(left: cq.Workplane, right: cq.Workplane) -> cq.Workplane:
    """Both feet standing on the bed, 20 mm apart."""
    l, r = to_print(left, 1), to_print(right, -1)
    lb, rb = l.val().BoundingBox(), r.val().BoundingBox()
    return l.translate((0, 10.0 - lb.ymin, 0)).union(r.translate((0, -10.0 - rb.ymax, 0)))


if __name__ == "__main__":
    here = Path(__file__).resolve().parent
    left, right = foot(1), foot(-1)
    for name, part in (("trial_foot_left", left), ("trial_foot_right", right)):
        # in robot coordinates, so check_trial_feet.py can place them on Unitree's model
        cq.exporters.export(part, str(here / (name + "_robot_frame.stl")), tolerance=0.02, angularTolerance=0.08)
    both = plate(left, right)
    cq.exporters.export(both, str(here / "trial_feet_plate.stl"), tolerance=0.02, angularTolerance=0.08)
    cq.exporters.export(both, str(here / "trial_feet_plate.step"))
    bb = both.val().BoundingBox()
    print("plate: %.1f cm3 for both, %.1f x %.1f x %.1f mm" % (both.val().Volume() / 1000, bb.xlen, bb.ylen, bb.zlen))
