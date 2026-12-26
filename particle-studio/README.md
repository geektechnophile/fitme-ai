# Form — a FitMe AI particle study

An independent prototype inspired by the supplied particle-sculpture references. It does not change the existing fitting application.

```sh
cd particle-studio
npm install
npm run dev
```

Open the URL printed by Vite. `npm run build` creates a production build. Use the arrows or the three labels to move between studies; motion can be paused. Arrow keys work too.

## Implementation

Three.js renders 25,600 points. `GPUComputationRenderer` uses floating-point framebuffer textures (FBOs) to update particle positions on the GPU; the point shader reads that texture directly. The stage uses seven solid Three.js disks with a CSS fallback, and the default mascot is sampled from the supplied depth image into an approximate rounded 3D particle relief. WebGL 2 and floating-point render-target support are required. The current implementation is WebGL-based; WebGPU is not implemented.

## Blender workflow

The initial image-derived mascot is an approximate extrusion, not a Blender asset. The app can also load a Blender-exported GLB using `GLTFLoader` and `MeshSurfaceSampler`, then write the sampled positions into the FBO texture. Keep exported assets appropriately licensed and avoid committing private body data.

### Loading a Blender garment

The **Load garment** control accepts a self-contained `.glb` and samples all mesh surfaces locally in your browser. For example, using Blender 4.x from this directory:

```sh
blender --background --python blender/export_garment.py -- ../uploads/Dress.abc garment.glb 1
```

Choose `garment.glb` in the studio. The optional final argument selects the frame to export; the GLB contains a static evaluated mesh, not an animation. The source mesh and any body data stay on your machine. Blender is required for this conversion and the command has not been tested in this environment.

### Particle shapes

Use the **Shape** selector to switch between the supplied mascot, a sculpted 3D polar bear and a penguin sampled from the supplied OBJ mesh, and the supplied character image. **Upload image** accepts PNG, JPEG or WebP; images with a transparent or plain contrasting background work best. Image shapes are inflated into approximate rounded 3D reliefs; a single image does not provide the true back or sides. The bear is a procedural 3D sculpture; the penguin is sampled from the supplied 3D OBJ mesh. Image files stay in your browser. Use **Load garment** for a GLB mesh instead.

### Blender penguin chick rig

The blueprint-inspired Blender 4.x generator creates a roughly 60 cm tall chick, a named armature with leg IK and switchable (muted by default) flipper IK, editable initial region weights, separate beak/eyes/claws, materials and a basic in-place waddle action:

```sh
cd particle-studio
blender --background --python blender/create_penguin.py -- penguin.blend penguin.glb
```

The `.blend` is the editable master; the optional `.glb` can be loaded into the particle studio. The script has not been run here because Blender isn't installed. It is a starting rig, **not** a complete production reconstruction: the skin uses overlapping editable surfaces rather than a unified retopologized quad mesh; weights are proximity-based rather than Blender automatic weights with manual cleanup; the waddle isn't a verified planted-foot 20 cm stride; and down fur, subsurface scattering, custom control shapes, exact anatomical proportions, and export interoperability require Blender-side work. The particle studio samples a static GLB mesh and does not play its rig animation.

The penguin generator now uses a tapered, mostly-quad torso profile (approximately 45 × 26 × 26 cm), curved flipper profiles (approximately 18 cm long), and modeled legs, toes, and tail informed by the turnaround sheets. These are manually inferred shapes, not the original master mesh; individual parts still overlap and require Blender-side cleanup and validation. Re-run the generator to create updated output files.

The built-in penguin option loads `EmperorSketchfab.obj` and samples its 3D mesh surface into the particle simulation. It is separate from the editable Blender penguin generator. Confirm you have the right to use and distribute the OBJ asset.

