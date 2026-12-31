# Head arch for the Brio (G1 shoulder rings), version 3

> **Do not print or use files from before 31 December 2026. An arch printed from them does not
> fit the robot: its legs are 44 mm too short.** The old feet do not fit either: their inner side
> touches the black neck collar. The old scripts put the shoulder rings 44 mm too high (see
> "What was wrong"). To tell the files apart, look at the size in the slicer:
>
> | File | Old, does not fit | New, version 3 |
> |---|---|---|
> | `helmet_crown.stl` | 135 × 156 mm on the bed | **179 × 156 mm** |
> | `helmet_foot_left.stl`, `helmet_foot_right.stl` | 35 × 22 mm, legs upright | **35 × 39 mm, legs lean** |
> | `trial_feet_plate.stl` | 35 × 63 mm | **35 × 92 mm** |
>
> Version 3 is checked on Unitree's 3D model only. Nothing has been fitted on the real robot yet,
> so print the trial feet first and measure.

The arch goes from one shoulder lifting ring, over the head, to the other ring. It carries the
Logitech Brio on top of the head, with the lens about **1.365 m** above the floor.

![the arch on Unitree's model: from behind, from the left and from the front](preview_arch_on_robot.png)
![details: the cable hidden in the back of the left leg, and the ring screw](preview_arch_details.png)

Two feet hang on the rings, each with one M5 screw. The crown bolts onto the feet, goes over the
head and holds the camera, tilted 10° up. The weight rests on the top of the head, on a saddle
with 3 mm foam. The ring screws only keep the arch from lifting off or falling sideways.

## What was wrong

In Unitree's `g1_23dof_rev_1_0.urdf` both files have an offset of (4, 0, −44) mm: the head through
its joint, and the torso through the `<origin>` of its own `<visual>`. The old scripts moved the
head and forgot the torso. The rings then stood 131 mm below the head top. The right distance is
**175 mm**. These agree with it:

- The 29-DoF model, whose torso file has no offset, has its rings at the same height (0.4 mm).
- With the offset, the shoulder's round seat in the torso is centred on the shoulder joint
  (z 247.8 mm in both). Without it, it is 44 mm too high.
- In photos of the real robot the neck is visible above the rings. In the old pictures it was
  buried in the body.

The offsets now stand in one place, `robot_model.py`, and every script loads the robot through it.
If the URDF is in the mesh folder, the numbers are compared with it.

What changed from version 2 to 3:

- The legs are 44 mm longer. The camera, the saddle and the lens height stay the same.
- The bottom of each foot slopes 18°, because the neck collar rises beside the ring.
- The nut sits in the outer cheek, in a pocket that opens into the slot. There is no room for it
  on the neck side.
- **The ring screws are M5 × 20 socket cap screws, not thumb screws.** A real M5 knurled thumb
  screw has a 20 × 11.5 mm head, and the shoulder passes it with less than 1 mm when the arm
  swings back by 40°.

## Step 1: print the trial feet and measure

The rings' shape and place come only from Unitree's 3D model. The trial feet are the ends of the
arch, a short print that shows whether the model is right.

![both trial feet on their rings](preview_on_robot.png)
![the print plate](preview_part.png)

**Print** `trial_feet_plate.stl` in PLA: both feet on one plate, standing on their sloped bottoms,
so the posts lean 18°. No supports, 0.2 mm layers, 3–4 walls, 30 % infill.

**Fit**, with the robot switched off, sitting or lying, **not** hanging from its rings:

1. L goes on the robot's left shoulder, R on its right. The arrow points forward.
2. Push an M5 nylon-insert nut into the pocket inside the slot. Turn the M5 × 20 screw in from the
   outside until it holds the nut but does not stick into the slot.
3. Slide the foot straight down over the ring until the hole lines up with the ring's eye.
4. Turn the screw on with a 4 mm hex key, through the eye and into the inner cheek, until its head
   just touches. Don't tighten it hard.

**Check:** the foot goes on and off without force. A sheet of paper slides under it, also on the
neck side. Lift the arm slowly to the front and to the back: the shoulder must not touch the screw.

**Measure** with a caliper or a ruler:

| What | In the model |
|---|---|
| **Top of a ring to the top of the head, straight up.** This is the number that was wrong | **175 mm** |
| Between the rings, outer face to outer face and inner to inner | 149 mm and 140.5 mm |
| Ring eye: width, and height from the shell | 12 mm and 11 mm |
| Ring plate thickness, at the top and near the bottom | 4.3 mm, up to 6.2 mm |
| Do the rings turn or wobble? | fixed |

The arch needs the 175 mm to be right within about 2 mm: the foam and the play at the rings take
up that much. If the real distance is larger, lower `EYE_Z` in `trial_feet.py` by the difference; if
it is smaller, raise it. The legs follow. Then build and check again.

## Step 2: the full arch

![the three print pieces](preview_arch_parts.png)

### Files

| File | What it is |
|---|---|
| `helmet_crown.stl` | The crown, lying on its flat back as it prints |
| `helmet_foot_left.stl`, `helmet_foot_right.stl` | The feet, standing on their sloped bottoms as they print |
| `helmet_arch.step` | All three pieces in place, in the robot's frame |
| `*_robot_frame.stl` | The same pieces in the robot's frame, for the checks |
| `robot_model.py` | Where Unitree's meshes sit in the robot's frame |
| `trial_feet.py`, `helmet_arch.py` | The CadQuery models |
| `check_trial_feet.py`, `check_helmet_arch.py` | The checks; results in `check_output.txt` and `check_arch_output.txt` |

### Parts

| Part | Notes |
|---|---|
| The three printed pieces | PETG. PLA creeps under load and softens in a warm hall |
| 2× M5 × 20 socket cap screws, 2× M5 nylon-insert nuts | ISO 4762 and DIN 985, A2. The same ones as for the trial feet. No washers |
| 4× M3 × 12 socket cap screws, 4× M3 nuts | ISO 4762 and ISO 4032, A2. Two for each leg joint |
| 1× ¼"-20 UNC × 5/8" socket cap screw, 1× M6 washer | Holds the Brio from below, 4.0 mm into its thread |
| 3 mm adhesive EVA foam, about 50 × 50 mm | On the saddle. Cut a hole for the screw pocket |
| 4 cable ties, 2.5–3.6 mm wide | One for the USB-C plug, three for the cable in the left leg |
| Hex keys 4 mm, 2.5 mm and 3/16" | For the M5, M3 and ¼" screws |

### Printing

- **Crown:** lying on its flat back, no supports, 179 × 156 × 37 mm, so it fits a 256 mm bed.
- **Feet:** standing on their sloped bottoms, no supports, 35 × 39 × 67 mm each. A brim helps, because the
  legs lean 18°.
- PETG, 0.2 mm layers, 4 walls, 30–40 % gyroid infill. Printed solid, the three pieces weigh
  130 g; with the Brio (about 63 g) the head carries about 193 g at most.

### Assembly

The robot sits or lies, switched off, **not** hanging from its rings.

1. Stick the foam on the saddle. Cut a hole for the screw pocket.
2. Off the robot: pull the clip off the Brio and set the camera on the seat, lens forward, USB-C
   socket over the gap in the back lip. Put the washer on the ¼" screw, push it up through the
   pocket and turn it in by hand about three turns (4 mm), then just snug it. If it stops sooner,
   add a second washer.
3. Fit the feet on the rings as in step 1.
4. Lower the crown over the head. Its legs go behind the feet's front halves, and the saddle rests
   on the head. Push the M3 × 12 screws in from the back into the nuts and tighten gently.
5. Plug in the USB-C cable and tie the plug down at the back lip. Press the cable into the channel
   of the left leg and close it with three cable ties. The cable leaves the channel just above the
   leg joint. Run it to a USB-C port behind the neck and leave some slack.
6. Check that the saddle rests on its foam, nothing rocks, and nothing else touches the head.

### Cautions

- **Take the arch off before you hoist the robot by its rings.** Undo the two M5 screws and lift the
  whole arch up. Never lift the robot by a printed part.
- **Keep the arms below shoulder height.** The shoulders and upper arms stay clear there. Raised
  above the head, the upper arms can hit the arch. Forearms and hands were not checked, so try each
  arm gesture slowly by hand first.
- **Front to back, only the foam's grip holds the arch.** It can swing about the ring screws, and the
  head's shape hardly stops it: 12 mm at the camera squeezes the foam by only 0.3 mm forward and
  1 mm backward. For walking, put removable double-sided tape between the foam and the head.
- The legs shade about 10° of the head lidar's view on each side. Test anything that uses the lidar
  with the arch on.
- Check all six screws before each session.
- After moving the Brio to the head, run the distance calibration again
  (`python -m greeter.robot.calibrate --distance`).

**Stiffness.** The longer legs are a little less than half as stiff as before. A 10 N push from the side at the
top moves the camera by about 5 mm (before: 2 mm), with only about 3 MPa in the plastic; PETG takes
well over 20 MPa. This is a beam estimate for the legs alone (E 1800 N/mm²); the head under the
saddle also holds the arch sideways.

## What was checked, on Unitree's model only

- **Feet:** at least 1.19 mm from the rings and 2.0 mm from the shoulder shell and the neck collar.
  The screws and nuts are at least 1.4 mm from the rings and 3.5 mm from the collar.
- **Head:** the arch is at least 8.9 mm from the head outside the camera block. The saddle sits
  2.6–3.0 mm above the head, right for 3 mm foam. The Brio and its plug are 24 mm from the head.
- **Shoulders:** at least 6.5 mm from the feet and 6.9 mm from the screws at every angle. The upper
  arms are at least 14 mm away up to shoulder height.
- **Brio's view:** none of 1,575 rays is blocked. It reaches 16° below level and 36° above.
- **Head depth camera:** none of its 1,275 sight lines to the talk spot is blocked.
- **Head lidar:** each leg casts 10.5° of new shadow.
- All pieces are watertight and fit a 256 mm bed.

**Not measured, because it needs the real robot:** the distance from the rings to the head top
(175 mm), the rings' size and whether they turn, the shape of the head top and the neck collar,
whether the arch stays in place when the robot walks, and the forearms and hands.

## Run it again

```bash
python docs/src/fetch_g1_model.py g1mesh --extra      # Unitree's meshes and URDF
cd hardware/helmet_ring_mount                         # needs cadquery, trimesh, scipy, rtree, matplotlib
python trial_feet.py && python helmet_arch.py
python check_trial_feet.py ../../g1mesh && python check_helmet_arch.py ../../g1mesh
python tools/render_feet.py . ../../g1mesh            # also render_helmet.py and render_details.py
python tools/compare_ring_models.py ../../g1mesh      # ring_models_output.txt
```

Unitree's own head camera mount (`xr_teleoperate`) is not used here: it goes inside the head and
looks 49° down, where the depth camera looks. The hidden cable channel comes from it.
