# Form — a FitMe AI particle study

The particle-based upgrade page is served at `/upgrade` by the FitMe Python server. The browser bundle in `built/` is included in the project, so running the server requires no separate frontend build or server. Wardrobe and avatar submission remain a local prototype, separate from the fitting API.

For frontend development (Node.js 20.19+ or 22.12+):

```sh
cd client/upgrade
npm ci
npm run dev
```

Run `npm run build` after changing the frontend and include the updated `built/` files in the same change. The Python server discovers `.obj` and `.OBJ` files in `assets-obj/` at runtime; these models are not duplicated in `built/`. Choose an avatar, adjust measurements, and use the build icon to enter the wardrobe prototype.

## Implementation

Three.js renders 25,600 points. `GPUComputationRenderer` uses floating-point framebuffer textures (FBOs) to update particle positions on the GPU; the point shader reads that texture directly. The stage uses seven Three.js disks and rings with a CSS fallback. The default shape is sampled from the supplied penguin OBJ mesh. WebGL 2 and floating-point render-target support are required. The current implementation is WebGL-based; WebGPU is not implemented.

## Blender workflow

The scripts below are separate Blender tools. The current page displays OBJ surfaces and does not import GLB files. Keep exported assets appropriately licensed and avoid committing private body data.

### Particle shapes

The penguin loads by default. Select Man, Woman, Boy, or Girl beside the avatar to open the measurement form. The build button applies an approximate height and weight scale to the selected OBJ; age is collected in the interface but does not change the mesh. Boy and Girl start at two-thirds scale, and switching avatars uses a particle transition. After the penguin loads, the four selectable OBJ avatars are preloaded in the background and their sampled positions are cached for the current page session. Mesh colors, textures, rigging, and animation are not shown in the particle rendering. Large OBJ files may take time and memory to load. Confirm you have the right to use and distribute these assets.

### Wardrobe prototype

Building an avatar is simulated locally. Select up to four colored avatar regions (upper/lower and outer/inner), search for a garment using at least three letters, then choose a neutral color and fabric for each region. Material specifications are representative examples from the supplied matrix, not guarantees about a specific product. The FIT it control keeps selections in the current page session; it does not perform garment fitting. The optional 15-second plain-road walk video is a preference only: no video, asynchronous job, or backend integration is created.

### Blender penguin chick rig

The blueprint-inspired Blender 4.x generator creates a roughly 60 cm tall chick, a named armature with leg IK and switchable (muted by default) flipper IK, editable initial region weights, separate beak/eyes/claws, materials and a basic in-place waddle action:

```sh
cd client/upgrade
blender --background --python blender/create_penguin.py -- penguin.blend penguin.glb
```

The `.blend` is the editable master; the script can also export an optional `.glb`. The script has not been run here because Blender isn't installed. It is a starting rig, **not** a complete production reconstruction: the skin uses overlapping editable surfaces rather than a unified retopologized quad mesh; weights are proximity-based rather than Blender automatic weights with manual cleanup; the waddle isn't a verified planted-foot 20 cm stride; and down fur, subsurface scattering, custom control shapes, exact anatomical proportions, and export interoperability require Blender-side work. The particle studio currently displays OBJ surfaces and does not play rig animation.

The penguin generator now uses a tapered, mostly-quad torso profile (approximately 45 × 26 × 26 cm), curved flipper profiles (approximately 18 cm long), and modeled legs, toes, and tail informed by the turnaround sheets. These are manually inferred shapes, not the original master mesh; individual parts still overlap and require Blender-side cleanup and validation. Re-run the generator to create updated output files.

The built-in penguin option loads `assets-obj/EmperorSketchfab.obj` and samples its 3D mesh surface into the particle simulation. It is separate from the editable Blender penguin generator. Confirm you have the right to use and distribute the OBJ asset.

