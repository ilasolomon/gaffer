MaterialX OSL implementation overrides
======================================

Copies of MaterialX 1.39.4 `libraries/stdlib/genosl` files, with the UDIM
fix from upstream MaterialX (`main`, AcademySoftwareFoundation/MaterialX)
backported. MaterialX is licensed under the Apache License 2.0.

Gaffer generates OSL with `fileTextureVerticalFlip` on, and 1.39.4 flips with
`1 - v`. For `<UDIM>`/`<UVTILE>` files that moves texture coordinates out of
their tile row (v in [1, 2] becomes [-1, 0]), so renderers that pick the tile
from the coordinates (Cycles' OSL texture lookup does) read the wrong tiles.
Upstream flips within each tile for tiled filenames instead :

- `lib/mx_transform_uv.osl`, `lib/mx_transform_uv_vflip.osl` : upstream
  versions, adding `mx_transform_uv( texcoord, filename )`.
- `mx_image_*.osl` : 1.39.4 versions, calling `mx_transform_uv( texcoord, file.filename )`
  as upstream does.

`GafferMaterialX/_MaterialXUtils.py` and `IECoreMaterialX::ShaderNetworkAlgo`
point the `IM_image_*_genosl` implementations at these files
(`gaffer/genosl/mx_image_*.osl`, resolved through the MaterialX source search
path; they are installed to `$GAFFER_ROOT/materialX/gaffer/genosl`).

Remove these files once Gaffer uses a MaterialX release that includes the fix.

`translucent_bsdf`
------------------

`mx_translucent_bsdf.osl` is Gaffer's own implementation of `translucent_bsdf`,
which MaterialX 1.39.4 implements inline with the `translucent_bsdf()` closure.
Cycles doesn't provide that closure (OSL reports "Closure 'translucent_bsdf' is
not supported by the current renderer" and the surface renders black), so this
uses Cycles' `translucent()` closure instead. `standard_surface` uses it for
`thin_walled` subsurface.

`layer_bsdf`
------------

`mx_layer_bsdf.osl` replaces MaterialX's inline `layer( top, base )`. When OSL's
optimiser folds the base to an empty closure, Cycles crashes dereferencing it in
`flatten_closure_tree()` (Cycles 5.1.0 handles an empty top, but not an empty
base). `standard_surface` with a `base` of exactly 0 did this, through its
diffuse layer, and Gaffer used to work around it by clamping `base` to 0.0001.
A layer over nothing is just the top layer, so the override returns that.

`layer_vdf`
-----------

`mx_layer_vdf.osl` does the same for the VDF variant of `layer`. It isn't
precompiled, so it only matters once it can be compiled on demand, and a
`layer_vdf` with nothing connected to its base crashed Cycles there.

`subsurface_bsdf`
-----------------

`mx_subsurface_bsdf.osl` backports Cycles 5.2's fix to its OSL `subsurface_bssrdf`
closure (blender/cycles 4f1067b3) to Cycles 5.1. Cycles' random walk divides
its throughput by the albedo, expecting the closure weight to include it, but
Cycles 5.1 leaves the albedo out of the weight, so MaterialX subsurface rendered
near-white. Cycles 5.1 also scales the random walk radius by 1/(4pi), which 5.2
drops for this closure to match MaterialX. The override multiplies the weight by
the albedo and the radius by 4pi. Remove it when moving to Cycles 5.2 or later,
which does both itself (with it, the albedo would apply twice).

`viewdirection`
---------------

`mx_viewdirection_vector3.osl` replaces MaterialX's inline `transform( space, I )`.
The spec defines `viewdirection` as a normalized vector from the viewer position to
the shading position, the direction of primary camera rays, independent of
secondary rays. `I` is none of these reliably : RenderMan's isn't normalized
(NVIDIA's Teapot ceramic, whose colour depends on |V.N|, rendered 9% darker),
Cycles' points from the surface to the camera, and in every renderer it is the
current ray's direction. The override computes the direction from the camera's
position (`P - point( "camera", 0, 0, 0 )`), or, for an orthographic camera
(detected because it projects points at two depths on one camera space line to
the same screen position), the camera's viewing axis.

`anisotropic_vdf`
-----------------

`mx_anisotropic_vdf.osl` replaces MaterialX's implementation, which calls the
`anisotropic_vdf()` closure. `open_pbr_surface` and `gltf_pbr` layer their
transmission over it, for the medium inside the surface. Cycles doesn't provide
the closure (OSL reports "Closure 'anisotropic_vdf' is not supported by the
current renderer" and OpenPBR glass rendered nothing), and takes volumes only
from a volume shader, so the override returns an empty VDF and the layer
(`mx_layer_vdf.osl`) gives the transmission alone : the medium's absorption and
scattering are lost, and Gaffer's Cycles backend warns when they are used.
Arnold provides the closure, so the shaders it compiles define
`__GAFFER_ARNOLD__`, which keeps MaterialX's implementation.

Hair helpers
------------

`mx_deon_hair_absorption_from_melanin.osl`, `mx_chiang_hair_absorption_from_color.osl` and
`mx_chiang_hair_roughness.osl` port MaterialX's GLSL implementations
(`pbrlib/genglsl/mx_chiang_hair_bsdf.glsl`) to OSL. In MaterialX 1.39.4 the first two are
implemented inline in OSL as `vector(1.0)`, ignoring their inputs, and the OSL
`mx_chiang_hair_roughness` returns zeros ("TODO: Write OSL implementation"). So hair coloured
by melanin, or with roughness from `chiang_hair_roughness`, rendered wrongly in every OSL
renderer. Remove them once a MaterialX release implements these in OSL.
