# fitme-ai

A virtual fitting agent for one local server. When it's finished, a phone video or typed-in sizes become a 3D avatar, the avatar tries on an outfit, and the result is a 60-second ramp-walk video.

**What works today:** the avatar, from typed-in sizes (Sprint 1 of 10). See the [plan](docs/ai_virtual_fitting_10_sprint_plan_reordered.md) for the rest.

![A woman of 160 cm and a man of 172 cm, seen from the front, the side and the back, and in mid-step](docs/images/sample-avatars.jpg)

## Install on Ubuntu

It needs Python 3.11, because Blender 4.5 loads in no other version, and about 10 GB of disk.

```bash
sudo add-apt-repository ppa:deadsnakes/ppa
sudo apt update
sudo apt install python3.11 python3.11-venv libgl1 libice6 libsm6 libxfixes3 libxi6 libxrender1 libxkbcommon0

cd server
python3.11 -m venv .venv
. .venv/bin/activate
pip install -e ".[test]"
```

## Make an avatar

Lengths are in centimetres and weight is in kilograms. Sex, age and height are required, and every other size you add makes the body closer to the person. [How to measure](docs/measurements.md) lists all of them.

```bash
fitme-avatar --sex female --age 28 --height 160 --weight 56 --chest 88 --waist 72 --hip 96 --id sample
```

This writes three files to `avatars/sample/`:

| File | What it is |
| --- | --- |
| `avatar.glb` | Life-size avatar with a skeleton. Opens in any glTF viewer |
| `measurements.json` | Every size on the avatar, which ones were typed or estimated, how well they match, and the check of the finished file |
| `body.npz` | The exact body, used by later stages |

It takes 10 to 30 seconds on a two-core machine. The first run takes about a minute longer and stores 0.8 GB in `~/.cache/anny`.

The body is fitted on the CPU, so `gpu_memory_mb` in `measurements.json` should be 0 on a PC with an NVIDIA card. It is `null` where the driver can't be asked.

The command ends with code 0 when the avatar matches the sizes, 3 when it was made but some sizes can't be true together, 2 when the input is refused (nothing is written), and 1 if something broke.

To see avatars as a picture:

```bash
python tools/preview.py avatars/sample/avatar.glb --out preview.png
```

`avatars/` holds people's bodies, so Git ignores it.

## Make the garment library

```bash
cd server
python -m fitme.library --list                 # 242 sizes across 160 garments
python -m fitme.library young-adults-male-polo-shirt
python -m fitme.library --wave 1 --workers 2   # a whole wave
```

Every garment is cut from our own patterns, settled on its mannequin through
cloth simulation, checked (nothing clipped, no missing details) and
photographed. Each outfit lands in `gallery/<outfit-id>/`:

* `outfit.json` — the template file: status, faults, fit numbers, fingerprint.
* `thumbnail.jpg` — front and back, with plain underwear drawn where the
  garment would otherwise show bare skin.
* `pattern.svg` — the real-size sewing pattern in millimetres.

`gallery/library.json` indexes them all. A build whose code and size chart
haven't changed is skipped, so a second run is instant. The command ends with
code 0 when everything passed, 3 when some outfits need review (their `faults`
say why), 2 when the input is refused, and 1 if something broke.

`gallery/` is generated output, so Git ignores it. One garment takes about a
minute; a wave of 141 sizes takes hours.

## Fit an outfit on a person

```bash
cd server
python -m fitme.fitting --avatar avatars/sample --outfit young-adults-male-polo-shirt
python -m fitme.fitting --body my-body.npz --sex female --age 30 \
    --outfit young-adults-female-formal-shirt --mode custom_tailored --ease chest=2
```

Two fit modes, as the catalogue declares. `auto_size_tier` (the default) sizes every piece
separately, so a small shirt with medium trousers is fine; `custom_tailored` cuts on the wearer,
with `--ease PART=CM` setting the ease by hand (chest, waist, hip, thigh, arm, calf). Each
fitting writes into `fits/`:

* `output2.glb` — the dressed avatar for 360° viewing, textures packed in.
* `fit_reconciliation_report.json` — what was asked for, what was cut and how the cloth sits:
  stretch, clearance and tension/clearance zones per body zone.
* `thumbnail.jpg` and `pattern.svg`, as the library writes them.

The same exit codes as `fitme.library`: 0 passed, 3 a person should look, 2 bad input, 1 broke.
A fitting takes one to two minutes.

## Test

```bash
pytest
```

This builds real avatars and settles real garments, and takes about five minutes.
