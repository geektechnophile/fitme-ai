# Form — a FitMe AI particle study

An independent prototype inspired by the supplied particle-sculpture references. It does not change the existing fitting application.

```sh
cd particle-studio
npm install
npm run dev
```

Open the URL printed by Vite. `npm run build` creates a production build. Use the arrows or the three labels to move between studies; motion can be paused. Arrow keys work too.

## Implementation

Three.js renders 25,600 points. `GPUComputationRenderer` uses floating-point framebuffer textures (FBOs) to update particle positions on the GPU; the point shader reads that texture directly. The stage is layered CSS, and the garment is a procedural surface sampled into the initial texture. WebGL 2 and floating-point render-target support are required. The current implementation is WebGL-based; WebGPU is not implemented.

## Blender workflow

The initial procedural silhouette is a stand-in, not a Blender asset. The app can also load a Blender-exported GLB using `GLTFLoader` and `MeshSurfaceSampler`, then write the sampled positions into the FBO texture. Keep exported assets appropriately licensed and avoid committing private body data.

### Loading a Blender garment

The **Load garment** control accepts a self-contained `.glb` and samples all mesh surfaces locally in your browser. For example, using Blender 4.x from this directory:

```sh
blender --background --python blender/export_garment.py -- ../uploads/Dress.abc garment.glb 1
```

Choose `garment.glb` in the studio. The optional final argument selects the frame to export; the GLB contains a static evaluated mesh, not an animation. The source mesh and any body data stay on your machine. Blender is required for this conversion and the command has not been tested in this environment.
