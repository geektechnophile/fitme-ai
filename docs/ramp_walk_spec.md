# Ramp walk & stage spec — the owner's structured breakdown (24 Dec 2026)

Recorded verbatim from the owner's requirement message of 24 Dec 2026. This is the
source of truth for the eight ramp-walk categories (avatar motion + cloth kinematics)
and the three runway stage types and background areas. The same text is stored in each
asset's `description` and shown in the client's Assets tab.

## 1. Ramp walk biomechanics and cloth kinematics, by category (outfit-free)

### 1. Infant Unisex
- **Avatar Motion:** Very short, rapid, unsteady steps with wide stance; slight forward torso lean; arms held high and out slightly for balance; noticeable head bobbing; minimal hip counter-rotation.
- **Cloth Kinematics:** Short-amplitude, high-frequency jiggle synced to choppy footsteps; loose fabric bunches softly around the lower belly and thighs due to forward tilt; very light inertia with quick, damped settling on stops.

### 2. Toddler Unisex
- **Avatar Motion:** Energetic, bouncy flat-footed gait; wide leg swing; slight knee bounce on every landing; playful upper-body sway and expressive, uncoordinated arm swing.
- **Cloth Kinematics:** Bouncy vertical oscillation on loose hems; soft radial creases form rapidly at hips and knees from high leg lift; fabric trails slightly behind sudden hops or pivots before settling gently.

### 3. Kids Girl
- **Avatar Motion:** Light, brisk runway stride; slight bounce on the balls of the feet; relaxed upright posture; natural, lively arm swing with occasional playful hip pivot or gentle end-pose turn.
- **Cloth Kinematics:** Crisp trailing motion during brisk strides; loose sections flare smoothly outward on pivots and twirls; clean, rapid rebound with minimal lag and soft air-drag ripple along lower edges.

### 4. Kids Boy
- **Avatar Motion:** Straight-line, energetic stride with slightly longer steps; grounded heel-to-midfoot strikes; minimal hip sway; confident, slightly wider arm swing and firm shoulder stance.
- **Cloth Kinematics:** Directional forward-and-back pendular swing synced to leg drive; sharp momentary tension creases across the thighs and elbows during wider arm/leg swings; fast settling with clean collision at the knees.

### 5. Teens / Juniors (Female)
- **Avatar Motion:** Smooth, confident heel-to-toe runway walk; developing linear foot placement; subtle rhythmic hip sway; upright shoulders with gentle torso counter-rotation and poised, slightly trailing wrist follow-through.
- **Cloth Kinematics:** Fluid secondary lag behind the stride; smooth wave propagation from hip anchor points down to lower hems; graceful outward centrifugal flare on end-of-ramp turns followed by soft, damped settling.

### 6. Young Men (Male)
- **Avatar Motion:** Assertive, athletic stride with longer reach; firm heel-to-toe strike; square, relaxed shoulders; minimal lateral hip sway; controlled, rhythmic arm swing with steady head gaze.
- **Cloth Kinematics:** Strong directional inertia trailing behind fast leg extension; crisp diagonal tension folds radiating from shoulder and waist anchor points; controlled hem sway with minimal excess bounce on sharp stops.

### 7. Adult Female
- **Avatar Motion:** Classic linear runway walk (one foot placed closely in front of the other); pronounced yet fluid figure-eight hip sway; smooth spine counter-rotation; tall, poised posture; relaxed, symmetrical arm swing; sharp, balanced pivot turn at the end.
- **Cloth Kinematics:** High-contrast primary anchor stability at the waist/shoulders with elongated secondary sway across loose areas; smooth, rippling fabric lag synchronized to hip rotation; dramatic outward billowing on the end-ramp pivot with slow, graceful gravity damping.

### 8. Adult Male
- **Avatar Motion:** Commanding, heavy-grounded stride with long, measured steps; strong heel-to-toe transfer; broad, stationary shoulder line; subtle vertical rise-and-fall; deliberate, slightly slower arm swing; crisp weight shift into a firm final pause.
- **Cloth Kinematics:** Weighted, deliberate inertia with deeper, slower-moving folds; pronounced tension creases at bending elbows and knees on stride peaks; disciplined hem pendulum movement that dampens smoothly and cleanly to a halt without lingering flutter.

## 2. Runway stage types and background areas (pair with avatar motion and cloth simulation)

### 1. Minimalist White Cyclorama Stage (Clean Studio Background)
- **Stage Surface & Geometry:** Seamless, matte-to-semi-gloss white infinity floor with a straight, flat runway plane and zero visible edges or risers; high-traction surface keeps footfalls grounded with crisp contact shadows.
- **Background Area:** Curved, uninterrupted white cyclorama wall fading gently into soft neutral grey at the far perimeter, eliminating visual clutter so garment silhouettes and folds remain the sole focal point.
- **Lighting & Atmosphere:** Large diffused overhead softboxes paired with subtle side fill lights; even, shadow-softened illumination highlights micro-creases, weave texture, and surface sheen without harsh contrast.
- **Camera & Depth Physics:** Steady eye-level or slightly low tracking shot with deep focus, minimal background bokeh, and clean, accurate light bounce off the white floor onto lower hems and limbs.

### 2. Dark Industrial Brutalist Stage (Moody Concrete & Truss Background)
- **Stage Surface & Geometry:** Elevated matte black or polished dark concrete catwalk flanked by narrow steel edging strips and shallow floor seams; slight specular reflections mirror the avatar's lower silhouette and hem movement.
- **Background Area:** Deep shadowy warehouse interior featuring raw concrete pillars, exposed overhead steel lighting trusses, subtle haze, and distant tiered seating blurred out of focus into near-black negative space.
- **Lighting & Atmosphere:** High-contrast top-down spotlights and directional rim lights carving sharp edges along the shoulders, arms, and rippling cloth folds; faint volumetric haze gives beams subtle atmospheric depth.
- **Camera & Depth Physics:** Medium-long telephoto lens compression with shallow depth of field, keeping the avatar and draped fabric razor-sharp while background trusses and lights fall into soft circular bokeh.

### 3. Outdoor Reflective Water Stage (Architectural / Open-Air Background)
- **Stage Surface & Geometry:** Slightly raised, narrow travertine or brushed-stone walkway surrounded closely by a thin, still sheet of dark reflective water; crisp geometric edges create real-time mirror reflections of every stride and fabric sway.
- **Background Area:** Open-air courtyard or waterfront horizon framed by minimalist stone colonnades, distant foliage, or clean architectural facades stretching under natural dusk or overcast sky light.
- **Lighting & Atmosphere:** Soft, directional natural skylight combined with subtle warm architectural uplights along the colonnades; gentle open-air breeze adds mild, continuous directional flutter to loose hems and edges.
- **Camera & Depth Physics:** Low-angle tracking shot capturing both the physical avatar and the elongated water reflection below, with gentle atmospheric haze softening the far architectural background.

## How the system implements this

- **Walk categories** (`server/fitme/rampwalk.py` `WALK_CATEGORIES`, gait styles in
  `server/fitme/body/gait.py` `STYLES`): each category's motion lines are concrete
  style values (step, tempo, sway, arms, bounce, line, hip8, head_bob, unsteady,
  arm_raise, heel, playful, wrist_lag, ending, turn_speed); its cloth lines are a
  cloth dynamics profile (mass/bend/damping/air/tension scales) applied in the walk
  bake on top of the fabric's own preset. Walks end the way the spec says: Kids Girl /
  Teens Female / Adult Female finish with a pivot turn (gentleness per category),
  Young Men / Adult Male with a weight-shifted final pause. Bodies past 68 keep the
  earlier age adaptation: the adult category taken shorter and more careful.
- **Stages** (`server/fitme/rampwalk.py` `BUILTIN_STAGES`, scene construction in
  `server/fitme/blender/walk.py`): the three stages are built and cached out of the box,
  each carrying its verbatim spec as its description, and the Minimalist White
  Cyclorama is the default stage every job selects (the original grey ramp stays
  available, renamed "Classic grey ramp"). Floor material and roughness, background
  style (cyclorama sweep / dark warehouse with pillars and trusses / dusk colonnade),
  lighting (diffused softboxes / high-contrast spots and rims / natural skylight with
  warm uplights) and camera physics (eye-level deep focus / telephoto with shallow depth
  of field / low-angle tracking over a real mirror-like water sheet) all come from the
  stage's cached params. The outdoor stage's breeze is a real wind on the cloth during
  the bake — measured end to end: up to 8.5 cm of extra hem flutter in a 5-second walk.
