# Notcher setup: plan

**Status:** draft for review, 2026-11-28. Nothing here is built yet.

## Goal

For a simple cope, the fabricator uses the tube notcher instead of the full wrap template. The
add-in gives them what they need to set up the notcher correctly the first time, and tells them,
before they start, when this notcher can't make the cut with the saws they own:

- the tube's rotation from a 0° reference they can find on any tube, bent in any number of planes
- the angle to set on the notcher
- the offset (above or below center) and its **direction**
- the holesaw to use, and whether it cuts deep enough
- whether there is enough straight tube behind the cut to clamp it

The full template stays for odd copes, and for any cope that fails a check.

## What exists today

`calculate_cope` already computes, per pass: `notcher_angle` (0° = square, `90 - inclination`),
`rotation_mark` (degrees from REF), `plunge_depth`, `holesaw_depth_required` (`OD1 / sin(inclination)`
for a pass-through cut, which also holds for offset joints because the offset is square to the
saw's axis), and the unsigned `axis_offset`. The template prints a text procedure ("Mark tube at
X° CW from reference"). Notcher limits are fixed constants in `core/tolerances.py`:
`MAX_NOTCHER_ANGLE` 65°, `MAX_HOLESAW_DEPTH` 4.0, deep-saw thresholds 2.0 and 3.0.

What is missing:

1. **No notcher profile.** The limits are one generic notcher's, and nothing knows which saws the
   fabricator owns.
2. **The offset has no direction.** Set the wrong way, the notcher cuts the mirror image of the cope.
   On v31 the two ends differ only in which side the offset is on.
3. **"CW from reference" doesn't say seen from where.** The printed template is reflected for
   wrapping, so the rotation's direction has to be proved, not assumed (step 1 below).
4. **No straight-length check** for the notcher's clamp.
5. **0° on a bent tube** relies on a line drawn before bending, which is hard to find again after
   bends in several planes.

## 1. The notcher profile

A notcher is stored like a bender, in `resources/notchers.json`, with a `models/notcher.py`
dataclass and `storage/` persistence (same pattern as `Bender` / `ProfileManager`). **Each profile is
a specific notcher, named by brand and model** ("Rogue Fabrication VersaNotcher"), the way benders
are ("JD2 Model 3"): notchers of the same kind differ in their dials, travel and geometry, so every
profile carries its own measured numbers and dial convention (decided 2026-11-28). An internal
`kind` field (`holesaw`, later `belt`, ...) only selects which checks apply; it is never what the
user picks.

VersaNotcher profile (from Rogue's specs and the user's tools; **D and d to be measured**):

| Field | Value | Source |
|---|---|---|
| `angle_zero` | **parallel**: the dial reads the angle between saw and tube (90 = square; v31 = 60) | user, 2026-11-28 (an earlier note said square: wrong) |
| `angle_travel` | from parallel: about 125 swinging the saw left, about 100 right (seen from above, behind where the tube feeds in) | user |
| `angle_max` | practical limit from square: 65° until the user says (25 on the dial) | current constant; confirm |
| `angle_step` | 2.5° (marks), numbered every 5° | Rogue; user's photos |
| `offset_max` | 1 7/16 | Rogue |
| `offset_step` | 1/8 (big ticks every 1/2); the saw's bearing block slides, read against its line | Rogue; user's photos |
| `tube_od_range` | 3/4 to 2 on a bend, to 2 3/8 straight | Rogue |
| `holesaws` | 1.75 dia x 2, 3 and 4 usable depth | user |
| `pivot_to_far_jaw` (D) | 5 3/8 | measured 2026-11-28 |
| `pivot_to_near_jaw` (d) | 2 3/8 | measured 2026-11-28 |
| `clamp_on_bend` | false | user: a bend in the jaws tilts the tube |

Holesaw depth means usable depth: from the teeth to where the saw body or arbor stops the cut.
The nominal depth is the starting value until it is measured.

## 2. Measuring guide

A one-page picture with numbered steps (no formulas), notcher set to 0° (square), a straight tube
clamped:

```
   far jaw edge      near jaw edge              PIVOT (angle axis)
        |                  |                         ⊗
   =====|======JAWS========|============tube=========●==========> tube end
        |<---------------- D ------------------------>|
                           |<----------- d ---------->|
```

1. Clamp a straight piece of tube, notcher at 0°.
2. Find the center of the pivot bolt the angle turns on.
3. Measure along the tube from the pivot center to the far edge of the jaws: **D**.
4. Same to the near edge of the jaws: **d**.
5. Optional, only if the saw or arbor has hit a bend at shallow angles: pivot center to the arbor
   face.

## 3. The checks, per cope pass

Each check passes, or names the reason and what to do instead.

| Check | Rule | When it fails |
|---|---|---|
| Saw diameter | a saw whose diameter matches the receiver's OD (tolerance to decide: `TUBE_OD_MATCH_CM` is 0.01 cm, tighter than saw sizes) | "No 3 1/2 saw: use the template" (v31's axle) |
| Saw depth | that saw's usable depth >= `holesaw_depth_required`; picks the shortest saw that works | "Needs 2.02 of cut; your 2 deep saw is short: use the 3 deep" |
| Angle | `notcher_angle` <= `angle_max` | template |
| Offset | offset <= `offset_max` | template |
| Tube size | tube OD in `tube_od_range` | template |
| Straight behind the cut | see below | names the shortfall; cope before bending, or template |

**Straight behind the cut.** The cut is centered on the pivot at every angle and offset: the saw's
axis turns about the pivot axis, and moving the saw above or below center slides the tube along
the pivot axis, so distances along the tube don't change. The straight between the tube end and
the first bend's tangent must cover both:

- the clamp: from the tube end back to the far jaw edge (D, plus the length of the cut on the
  tube-end side of the pivot), or to the near jaw edge (d) when `clamp_on_bend` is true, with a
  "may not sit square" warning;
- the cut zone, exactly at this angle and offset (from the cope math: long point to deepest point).

The result reports the larger, which one governs, and the straight the tube has ("needs 6.2 at
30°, governed by the clamp; this end has 9.5").

**The saw running into the jaws.** Pushing through at an angle, the saw also travels back along the
tube toward the jaws; a deep saw lets it travel far enough to hit them (it has happened to the user).
The pivot sits d in front of the jaws' near face. With the saw pushed a distance s along its axis
from the pivot, the edge of its teeth nearest the jaws is s·sin(angle) + saw radius·cos(angle)
behind the pivot; it must stay under d. The check reports two pushes: where the cut is through,
and where the saw would reach the jaws (or that the saw's own depth stops it first), and fails when
the cut needs more push than the jaws allow. VersaNotcher example, 1.75 tube and saw, d = 2 3/8:
the full 4" saw clears at 30° (about 2.25) and hits at 35° (about 2.40); the cut alone needs about
1.0 of push at 30°. The collision model gets a test against a drawn layout before it is trusted.

The angle shown is the computed angle and the nearest marks ("31.7°: between 30 and 32.5, closer
to 32.5"), never a reading the dial can't give.

The fixed constants in `tolerances.py` stay as the defaults when no notcher profile is chosen.

## 4. The 0° reference and rotation

**Bent tube (one or more bends):** 0° comes from the bend next to the cut, which can be found on any
tube whatever its other bends:

1. Clamp the tube in the notcher at this end.
2. Turn it until the next leg (past the first bend) points straight up: an angle finder or level
   on that leg reads plumb.
3. That is 0°. Turn the tube the printed number of degrees, the way the arrow on the setup strip
   shows.

The cope's REF is already the back of that bend (the extrados), so this is the same 0° the math
uses.

**Straight tube coped at both ends:** the first cope sets 0°. The second end's rotation is given
relative to the first cope's NOTCHER mark (or long point), which can still be seen when the
second end is cut. The REF line drawn on the tube remains a cross-check.

**Prove the direction (first build step).** Before anything is printed, a test on a deliberately
lopsided joint (offset receiver, odd angle, at the rotation where a mirror image would differ)
checks that `rotation_mark`'s direction, seen from the cope end, matches the reflected printed
template. If it does not, `rotation_mark` is fixed first.

## 5. The offset direction

The cope math has the offset as a vector (`_ReceiverGeometry.offset`); only its length is reported.
New: a signed offset in the clamped tube's frame. With the tube rotated to its setting and clamped,
"above" and "below" center are fixed directions, square to the plane of the cut's angle. The setup
says "offset 7/8 toward the arrow", and the arrow is printed on the strip. Tested by mirroring a
joint: the offset flips side and nothing else changes.

## 5a. Cutting from either side

The VersaNotcher's head swings past 180° (225° of travel), and the tube can be turned 180° in the
vise. The two flips are independent, so one cut has four setups. A setup is (tube rotation, head
angle, offset direction); for each pass the add-in lists every one this notcher can reach:

| Setup | Tube | Head | Offset | Saw enters from | Valid for |
|---|---|---|---|---|---|
| 1. As planned | rotation r | angle θ | toward the arrow | the mark's side | all cuts |
| 2. Head swung 180° | r | θ + 180° | same side | the opposite side | push-through only |
| 3. Tube turned 180° | r + 180° | θ mirrored to the other side of square | other side of center | the opposite side | push-through only |
| 4. Both | r + 180° | mirrored θ, + 180° | other side of center | the mark's side | all cuts |

A plunge (a multi-pass cut stopped at a depth) removes material only on the side the saw enters,
so it needs the saw on the mark's side: setups 1 and 4. (Corrected 2026-11-28 while building it:
the first draft had 3 and 4 the other way round. Proved in tests/test_notcher_setup.py.)

Reasons to change setup: the next leg of a bent tube, the drill or the other (already coped) end
hits the notcher on the planned side, or the cut was planned from the wrong side.

**On the VersaNotcher's dial** (0 = saw parallel to the tube; a = the angle between saw and
tube = 90 - notcher angle), the four setups sit at a and 180 - a, on the left or the right:
setups 1 and 4 at a (one each side, any cut up to the side's travel), 2 and 3 at 180 - a (left
reaches it only when a >= 55, right when a >= 80). So for an ordinary cut the usable pair is a on
the left and a on the right, which are setups 1 and 4: both put the saw on the mark's side, so
plunge cuts work either way. Which side is setup 1 is fixed by the mark: the card says which way
the mark faces.

Each setup is checked on its own (angle in range, plunge vs push-through). One is recommended,
the others are listed with their numbers, and the caller can pick a side; the strip and card print
for the side chosen (when a tube-turned setup, 3 or 4, is listed, the strip shows both NOTCHER marks, r and
r + 180°, each labeled). Proved by test: every listed setup puts the saw's cylinder in the same place relative to
the tube (same cut), on lopsided and offset joints.

The angle reading for each setup is given as the dial reads it, so the profile needs how the
VersaNotcher's scale reads past square on each side (open point).

## 6. What prints

**Setup strip (1:1):** a band about 1 wide that wraps the tube near the end:

- REF line (lines up with the back-of-bend reference line)
- degree ticks every 15°, labeled every 45°
- a bold NOTCHER line at the rotation, with an arrow showing which way to turn from 0°
- an OFFSET arrow and amount, when the joint is offset
- End letter and side ("End A — Right end")

**Setup card**, next to the strip:

1. Saw: 1.75 dia x 3 deep.
2. 0°: level the next leg (or: the first cope's mark).
3. Rotate to the NOTCHER line; clamp with it facing the saw.
4. Dial: 60, saw left (30° from square; on a mark).
5. Offset: 7/8 toward the arrow.
6. Push through (or: plunge to X, then stop), then check against the template.

**Which sheet:**

| Cope | Prints |
|---|---|
| Single pass (method A), every check passes | strip + card |
| Multi-pass (method B), every check passes | strip + card per pass, plus the full template |
| Any check fails, or method C | full template, plus the reasons |

The caller can ask for either one regardless.

## 7. Where it goes

- `models/notcher.py`, `storage/notchers.py`, `resources/notchers.json`: profile and storage.
- `core/notcher_setup.py`: the checks and setup numbers (pure, fully tested).
- `core/cope_math.py`: signed offset; `rotation_mark` direction proved (and fixed if needed).
- `core/notcher_strip.py`: the strip + card SVG.
- Tube Fabrication command: notcher dropdown next to the bender; pages chosen as in section 6.
- Bridge: `tubefab_notchers` (list), and a `notcher` option on `tubefab_cope_template` /
  `tubefab_cope_from_selection` returning the checks and setup per pass, plus `strip_svg`.

## 8. Build steps (each with tests, full Definition of Done, report after each)

1. Prove the rotation direction on a lopsided joint; fix if wrong.
2. Signed offset in the cope result.
2a. Equivalent setups (section 5a): all four, with the same-cut proof.
3. Notcher profile, storage, VersaNotcher entry (D and d as "unmeasured" until the user measures).
4. Checks and setup numbers in `core/notcher_setup.py`.
5. Setup strip and card SVG.
6. Command dialog and page choice; bridge tools.
7. Live: a 1.75-on-1.75 joint from a real design, compared with the full template.

## Open points

- How the VersaNotcher's angle scale reads on each side of square and past 90°, and where its 225°
  of travel starts and ends: decides which other-side setups are reachable and how their angle is
  written.

- `angle_max` for the VersaNotcher: is 65° the practical limit, or can it go further?
- How the offset is set on the VersaNotcher (the saw head moves, or the vise), and whether its
  scale reads from center both ways: decides the card's wording for step 5.
- Measured D and d, and measured usable depth of each saw.
- Holesaw clearance: today 0.03 is added only to a plunge cut's depth, none to a push-through. Should a
  push-through also need some margin over the saw's usable depth?
- The deep-saw warnings in `tolerances.py` are in inches whatever the units (a known issue); the
  profile's saw depths replace them when a notcher is chosen.
