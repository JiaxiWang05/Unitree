# Pictures and font of the control page

- `chest-*.webp`, `head-*.webp`, `icon.png`: rendered with Blender from Unitree's public G1 model (MuJoCo Menagerie, BSD-3-Clause,
  copyright 2016-2023 HangZhou YuShu TECHNOLOGY CO.,LTD. "Unitree Robotics") and our own camera mounts. `full` = studio light, robot found;
  `rim` = only the light from behind, robot not found. They are drawings, not photos. The two mounts are the files in `docs/stl/`.
- `archivo.woff2` (and `greeter/robot/live.woff2`): Archivo, copyright 2020 The Archivo Project Authors
  (https://github.com/Omnibus-Type/Archivo), SIL Open Font License 1.1, https://openfontlicense.org.
- Drawing them again, for example after the webcam has a new place (`pip install bpy pillow`, and the folder `unitree_g1` of MuJoCo Menagerie):
  `G1_MODEL=.../unitree_g1 python scene.py chest-full.png place=chest light=full look=.945 dist=4.2 lens=152 az=30 el=3 w=1200 h=1500 samples=72`,
  then `rim`, then `place=head`. It prints where the two spots of the page are (`SPOT`). Save as WebP, 1200 x 1500, transparent.
