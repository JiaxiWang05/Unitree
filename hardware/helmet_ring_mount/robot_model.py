"""Unitree's G1 meshes, placed in the torso_link frame. The only place where the offsets live.

Every mesh of the URDF has its own <origin>. For the 23-DoF rev 1.0 torso it is not zero:

    torso_link  <visual><origin xyz="0.0039635 0 -0.044"/>  torso_link_23dof_rev_1_0.STL
    head_joint          <origin xyz="0.0039635 0 -0.044"/>  head_link.STL

Up to 30 December 2026 the scripts moved the head but not the torso. The shoulder rings were
then 44 mm too high beside the head, and the arch came out 44 mm too short. So: never load
these files directly. Use load() below, and MESH_ORIGIN for numbers measured in a raw file.

Units are mm: x forward, y left, z up. Only load() and arm() need trimesh and numpy.
"""
import xml.etree.ElementTree as ET
from pathlib import Path

URDF = "g1_23dof_rev_1_0.urdf"
TORSO = "torso_link_23dof_rev_1_0.STL"
HEAD = "head_link.STL"
MESH_ORIGIN = {TORSO: (3.9635, 0.0, -44.0), HEAD: (3.9635, 0.0, -44.0)}   # all other meshes: zero
FLOOR_Z = -836.0        # floor in the torso frame, robot standing with straight legs


def _xyz(el):
    o = el.find("origin")
    return [1000.0 * float(v) for v in (o.get("xyz", "0 0 0") if o is not None else "0 0 0").split()]


def urdf_origin(urdf, name):
    """The mesh's place in the torso frame as the URDF gives it: fixed joint + visual origin."""
    root = ET.parse(str(urdf)).getroot()
    for link in root.findall("link"):
        vis = link.find("visual")
        mesh = vis.find("geometry/mesh") if vis is not None else None
        if mesh is None or not mesh.get("filename").endswith("/" + name):
            continue
        out = _xyz(vis)
        for j in root.findall("joint"):
            if j.find("child").get("link") == link.get("name") and j.find("parent").get("link") == "torso_link":
                out = [a + b for a, b in zip(out, _xyz(j))]
        return tuple(out)
    raise ValueError("%s is not in %s" % (name, urdf))


def load(folder, name):
    """One mesh in mm, in the torso frame. If the URDF lies beside it, the offset is compared with it."""
    import trimesh

    folder = Path(folder)
    origin = MESH_ORIGIN.get(name, (0.0, 0.0, 0.0))
    if name in MESH_ORIGIN and (folder / URDF).exists():
        want = urdf_origin(folder / URDF, name)
        assert max(abs(a - b) for a, b in zip(origin, want)) < 0.01, "%s: offset %s, but the URDF says %s" % (name, origin, want)
    m = trimesh.load(folder / name)
    m.apply_scale(1000.0)
    m.apply_translation(origin)
    return m


# shoulder joints of g1_23dof_rev_1_0.urdf for the left arm (the right arm is the mirror image)
PITCH_AT, PITCH_TILT, PITCH_RANGE = (3.9563, 100.22, 247.78), 0.27931, (-3.0892, 2.6704)
ROLL_AT, ROLL_TILT, ROLL_RANGE = (0.0, 38.0, -13.831), -0.27925, (-1.5882, 2.2515)


def arm(folder, side, pitch, roll):
    """The two shoulder links of one arm at these joint angles (rad; roll > 0 lifts the arm to the side)."""
    import numpy as np
    import trimesh

    name = "left" if side > 0 else "right"
    turn, move = trimesh.transformations.rotation_matrix, trimesh.transformations.translation_matrix
    mirror = np.array([1.0, side, 1.0])
    a = move(mirror * PITCH_AT) @ turn(side * PITCH_TILT, [1, 0, 0]) @ turn(pitch, [0, 1, 0])
    b = a @ move(mirror * ROLL_AT) @ turn(side * ROLL_TILT, [1, 0, 0]) @ turn(side * roll, [1, 0, 0])
    out = []
    for file, pose in (("%s_shoulder_pitch_link.STL" % name, a), ("%s_shoulder_roll_link.STL" % name, b)):
        m = trimesh.load(Path(folder) / file)
        m.apply_scale(1000.0)
        m.apply_transform(pose)
        out.append(m)
    return out
