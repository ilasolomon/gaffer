![Gaffer Logo](resources/GafferLogo.svg)

![The MaterialX Teapot and Lion on a white studio backdrop, rendered in MoonRay](resources/readme/teapotlion_overview_moonray.jpg)

<sub>
The <a href="https://github.com/DigitalProductionExampleLibrary/MaterialXTeapotLion">asset repository</a>'s own overview image staged again in Gaffer and rendered in OpenMoonRay (2026.51) through this
branch, on Gaffer `main` : the teapot on the left and the lion, scaled to 0.57 and turned 25 degrees, in front of it on the right, on a
white cyclorama. The assets keep their standard MaterialX shading graphs, read from their USD files as they are; the
cyclorama is a Gaffer mesh with a matte MaterialX `standard_surface` (albedo 0.75). Lit by three USD rect lights (a
small key at the front right that casts the teapot's shadow to the left, a weaker one at the front left and a broad
top light) and Gaffer's studio HDRI as a dim fill. The camera has a 97 mm lens on a 36 mm film back at f/5.6,
focused on the lion's face, so the teapot and the backdrop fall slightly out of focus. 1920×1080 (shown at 1280×720),
64 samples per pixel (pixel samples 8, uniform sampling), 5 m 9 s on an Intel i9-14900HX (32 threads), most of it spent
on the backdrop, which fills every pixel. On Gaffer 1.7.8.0 with OpenMoonRay 2026.29 the same render took 9 m 20 s, and
the two images match to within the noise. Shown through Gaffer's default display transform (ACES 1.0 - SDR Video from
ACEScg), as in the Viewer; no grading. Compared with the original, the teapot's blue leans towards cyan. The asset
credits are under the next image.
</sub>

![The MaterialX Teapot and Lion rendered in MoonRay](resources/readme/teapotlion_moonray.jpg)

<sub>
The MaterialX Teapot and Lion, rendered in OpenMoonRay (2026.29, vectorized CPU mode) through this branch, on
Gaffer 1.7.8.0 before the move to `main`. Every
surface is shaded by the standard MaterialX shading graphs that come with the assets, read from their USD files as
they are : no MoonRay materials and no changes to the graphs (the backend translates them to MoonRay shaders at render
time). Lit by Gaffer's studio HDRI only (`resources/hdri/studio.exr`, also the background), 1280×640, on an Intel
i9-14900HX (32 threads). The scene and the noise target are those of the Cycles, RenderMan and Arnold images on
[`materialx-1.7.8.0`](https://github.com/ilasolomon/gaffer/tree/archive/materialx-1.7.8.0) : 64 samples per pixel (pixel
samples 8, uniform sampling, the other samples at their defaults) give a noise of 4.00 on the assets, against 3.80 for
Arnold at AA 8 (measured from two renders with different seeds, on the sRGB image). MoonRay's uniform sampling goes in
squares, and the next step, 81 samples, gives 3.61. The render time is the wall time of Gaffer's render task, from scene
translation to the written image, with the `.tx` texture cache already made (as the Arnold and RenderMan times were); a
render at 1 sample takes 2.5 s. The backend makes that cache by default : tiled, MIP-mapped copies of the assets' PNG and
JPEG textures, made once in `~/.cache/gaffermoonray/tx` (47 s for these 130 textures, 2.4 GB), never next to the assets.
Without it MoonRay reads the untiled textures directly and the same render takes 6 m 53 s. MoonRay printed no
warnings. Compared with the other three renderers, the gold of the lion is more yellow, and the low-resolution HDRI shows
as blocks in the background, as it does in RenderMan.
<br><br>
MaterialX Teapot and Lion Copyright 2026 NVIDIA Corporation. All rights reserved. From the
<a href="https://github.com/DigitalProductionExampleLibrary/MaterialXTeapotLion">Digital Production Example Library</a>,
under the ASWF Digital Assets License v1.1. The Teapot was authored by Davide Di Giannantonio Potente and Andrea Weidlich,
the Lion by Alex Liu, Zhelong Xu and Andrea Weidlich. Use of the assets implies no endorsement by NVIDIA.
</sub>

> [!NOTE]
> **This is a personal project and highly experimental, use at your own risk.**
> It is the `gaffer_moonray-main` branch of a personal fork, not an official Gaffer release.
> It adds a [MoonRay](https://openmoonray.org) renderer backend to the
> [`materialx-main`](https://github.com/ilasolomon/gaffer/tree/materialx-main) branch
> (Gaffer `main` plus MaterialX shading). The same backend on Gaffer 1.7.8.0 is archived as the tag
> [`archive/gaffer_moonray`](https://github.com/ilasolomon/gaffer/tree/archive/gaffer_moonray). See [About this branch](#about-this-branch) below.

## About this branch ##

`gaffer_moonray-main` = [`materialx-main`](https://github.com/ilasolomon/gaffer/tree/materialx-main)
+ a MoonRay backend (`IECoreMoonRay`, `GafferMoonRay`), rendering with OpenMoonRay 2026.51. It is
[`gaffer_moonray`](https://github.com/ilasolomon/gaffer/tree/archive/gaffer_moonray) (on Gaffer 1.7.8.0 and
OpenMoonRay 2026.29) merged onto Gaffer `main` on 2026-12-22. `materialx-main` is merged in from time to time;
this branch is merged back into it once the backend is usable. Everything that branch adds (MaterialX shading,
the MaterialX menu and tools, Cycles, RenderMan and Arnold MaterialX support, USD export fixes) is here too
and is described in [its README](https://github.com/ilasolomon/gaffer/blob/materialx-main/README.md),
including the credit for the MaterialX integration to Alex Fuller
([boberfly](https://github.com/boberfly)).

Status : **batch rendering works** (phases 0-2 of the plan below), and **interactive renders show in
Gaffer's Viewer** (the 3D viewport's *MoonRay* mode, or the Catalogue) through an Arras session, updated
live as the scene is edited. Without display outputs, interactive renders open MoonRay's own viewer
window (`moonray_gui`) instead.

### How it works ###

MoonRay's dependencies don't mix with Gaffer's in one process, so the renderer isn't loaded into Gaffer.
OpenMoonRay 2026.51's VFX Reference Platform 2026 build (oneTBB 2022.3, USD 26.05, OIIO 3.1, OpenVDB 13,
Boost 1.88, Python 3.13, built as C++17) is much closer to Gaffer `main`'s (oneTBB 2022.3, USD 26.11, OIIO
3.2, Boost 1.88, Python 3.13, C++20) than 2026.29 was to Gaffer 1.7.8.0, but USD and OIIO still differ.
Instead :

- **In Gaffer's process**, `IECoreMoonRay` builds the scene with MoonRay's scene library
  (`scene_rdl2`), using **proxy DSOs** for MoonRay's classes : attribute declarations without rendering code.
  This "client kit" (scene_rdl2, the proxy DSOs and the Arras client libraries) is rebuilt against
  Gaffer's dependency bundle.
- **MoonRay itself** runs out of process, in its own environment (here a Rocky Linux 9 distrobox, CPU or
  GPU/XPU). For a batch render, the scene is written to a temporary `.rdlb` file and `moonray` is run on it.
  The image is written by MoonRay to the outputs' file names.

For an interactive render with display (`ieDisplay`) outputs, the backend starts a local **Arras**
session, as MoonRay's own Hydra delegate does : MoonRay's progressive renderer runs in its own process
(in MoonRay's environment), receives the scene and then each edit as rdl2 messages, and sends back
progressive frames, which go to Gaffer's display drivers (the Viewer's buffer, the Catalogue).

Without display outputs, MoonRay's viewer `moonray_gui` is opened on a scene file and watches a
second, "deltas" file : each edit in Gaffer writes what changed to it, and the viewer applies it and
renders on.

### What it adds ###

**Nodes and UI**

- A *MoonRay* node menu : `MoonRayOptions` (scene variables : samples, texture cache, threads, ...),
  `MoonRayAttributes` (visibility, shadows, ...), `MoonRayLight` and `MoonRayShader` (any MoonRay class,
  materials and maps, from the proxy DSOs : 118 classes in the menu, maps grouped into submenus), and
  the `Render` and `InteractiveRender` nodes with the `MoonRay` renderer. MoonRay's implementations of
  MaterialX nodes (`ND_*`) aren't listed : MaterialX graphs are authored with the MaterialX menu.
- Node editor metadata generated from MoonRay's attribute declarations (groups, defaults, enums, help).
- Light visualisers for MoonRay lights.

**Scene translation** (`src/IECoreMoonRay`)

- Meshes, curves, points and spheres, partial spheres included (`zMin`, `zMax`, `thetaMax` : the same
  silhouettes as Cortex's matching meshes, `checks/moonray_partial_spheres.py`); cameras (perspective,
  orthographic); transforms.
- Primitive variables : `uv` and `N` go to the geometry itself; every other one (float, int, bool, string,
  colour, V2f, V3f, M44f; constant, uniform, vertex, varying or face-varying) becomes a MoonRay primitive
  attribute, read by MaterialX `geompropvalue`, MoonRay's attribute maps and `primvar:` outputs. MoonRay
  keys them by type, so a `geompropvalue` has to match the variable's type (`color3` for colours, `vector3`
  for V3f). Color4f has no MoonRay equivalent and is skipped; spheres take none.
  Curves' `uv` goes to MoonRay as `uv_list` (per curve, as groomed hair has, per vertex, or constant), so
  textures on hair use the surface's uv rather than MoonRay's along-the-curve parametrisation.
- `user:` attributes : read by shaders by their full name (`geompropvalue` of `user:myColor`), as in
  Gaffer's other renderers. Instances share their prototype and carry their own values (MoonRay instancer
  attributes, one value per instance); a point instancer's points take their prototype's. Single values of
  the types above; spheres take none.
- Capsules (encapsulated Instancers, Encapsulate) : expanded into the scene, their contents named
  `<capsule>/<path>`, under the capsule's transform and attributes, their geometry shared by automatic
  instancing as any is. The same scene as without encapsulation (`checks/moonray_capsules.py`). Lights in
  capsules are left out (warning); edits to a capsule's attributes rebuild it.
- With no camera chosen, the scene renders through a default camera, as with Gaffer's other renderers.
- A connection to a float, colour or vec2 parameter of a native MoonRay shader sets its value to one, as
  MoonRay expects for a bound attribute.
- Native MoonRay shader networks and lights.
- Render outputs (`OutputAlgo.cpp`), to EXR files and to Gaffer's Viewer :
  - `rgba`, `rgb`, depth (`float Z`).
  - Light path expressions, `lpe <expression>`, in MoonRay's syntax : events R(eflection), T(ransmission),
    V(olume), L(ight), O (emission), B(ackground), scattering D(iffuse), G(lossy), S (mirror), s (straight).
  - State variables : `P`, `N`, `Ng`, `St`, `Wp`, `depth`, `motionvec`, `dPds` ... `P` and `N` are in
    camera space, as MoonRay gives them (its render space is the camera's); `Wp` is the world position.
  - Material AOVs, `shader:<expression>` : `albedo`, `color`, `roughness`, `normal`, `emission`, `radius`,
    `factor`, `matte`, `pbr_validity`, `eye_mask`, narrowed by lobe (`RD.color`, `G.roughness`, `SS.radius`).
  - Primitive attributes, `primvar:<name>`, and the `wireframe`, `alpha` and `weight` results.
  - `float id` : Gaffer's object IDs, so objects can be picked in the Viewer, and with the render manifest in
    batch files (MoonRay writes numbers : the backend rewrites them as the bits of Gaffer's `uint32_t` IDs).
  - `float instanceID` : Gaffer's instance IDs, from encapsulated Instancers and point instancers (their points'
    `id`s, or their indices), as `float id`. Exact up to 2^24.
  - `header:<name>` output parameters : EXR header attributes (int, bool, float, double, string, V2i, V2f, V3i,
    V3f, Color3f, M33f, M44f). The outputs writing one file share its header, as MoonRay requires.
  - `cryptomatte object` (batch only), with its manifest in the EXR header for Gaffer's `Cryptomatte` node.
    It adds a `cryptomatte_object` channel to the file, which MoonRay needs to load the IDs.
  - Output parameters : `filter` (`closest`, `min`, `max`, `sum`, else average), `halfFloat`, `layerName`,
    and `moonray:<attribute>` for any other RenderOutput attribute.
  - Presets in the `Outputs` node : *Interactive/MoonRay/...* and *Batch/MoonRay/...* (diffuse, specular and
    transmission, direct and indirect, emission, albedo, normal, positions, uv, motion vector, wireframe,
    Cryptomatte). On a test scene the diffuse, specular and transmission passes add up exactly to `C.*[LOB]`.
- `SceneDescription` mode : writes `.rdla` (text) or `.rdlb` (binary) for MoonRay's command line tools.

**USD lights** (`LightAlgo.cpp`) : Rect, Disk, Sphere, Cylinder, Distant and Dome lights, with colour
temperature, exposure, `normalize` and cone shaping (spot lights), converted to MoonRay lights following
the UsdLux definitions. Checked against Cycles, Arnold and RenderMan on the same scenes.
Normalised distant lights give UsdLux's illuminance (`intensity`), not MoonRay's (pi x `intensity`).
Dome lights are visible to the camera, as in Gaffer's other renderers and Hydra (MoonRay's lights follow its
`lights_visible_in_camera` option, off by default).

- Mesh lights (`MeshLightAPI`) : the mesh is rendered with its material, to the camera only, and lights the
  scene through a MoonRay MeshLight of a copy of the mesh (MoonRay won't light from a geometry in its layer).
  As UsdLux's default `materialSyncMode` asks, the light's colour is multiplied by the material's emission :
  its value and weight, and its map (`map_shader`) when one is connected. Gaffer's `testUSDMeshLight` passes.
- Portal lights : MoonRay PortalLights, guiding the sampling of the scene's dome light (with one dome; more or
  none warn). `checks/moonray_portal.py` : same brightness, less than half the noise.
- `treatAsPoint` and `treatAsLine` : a normalised sphere or cylinder of radius 1e-4 (MoonRay has no point or
  line lights), as Gaffer's Cycles backend makes a normalised point light.
- `shadow:enable` off puts the light in every geometry's ShadowSet; `shadow:distance` is MoonRay's
  `max_shadow_distance`.

**MaterialX, translated at render time** (`MaterialXAlgo.cpp`). MaterialX graphs stay pure MaterialX in the
scene and in exported USD; the translation happens only inside the backend.

- Pattern nodes map 1:1 to MoonRay's MaterialX map shaders (`moonray/materialx_shaders`, about 600 `ND_*`
  classes), with colour spaces converted to MoonRay's `gamma` input and `separate*` nodes to `extract`.
- `standard_surface` and `open_pbr_surface` become `DwaBaseMaterial`. pbrlib BSDF graphs (`surface` with
  `oren_nayar`, `dielectric`, `conductor`, `sheen`, `generalized_schlick`, `mix_bsdf`, `layer_bsdf` ...) become
  Dwa material layers. A `generalized_schlick_bsdf` is a Dwa metal (`color0` its reflectivity, `color82` its edge
  colour, as for OpenPBR's metals), or a dielectric (index from `color0`) when `color0` is a grey below 0.2 with
  white `color82` and `color90`, or it transmits; `color90` other than white and `exponent` other than 5 are ignored.
- Subsurface (`standard_surface` `subsurface`, `open_pbr_surface` `subsurface_weight`, `subsurface_bsdf`)
  becomes Dwa's random walk subsurface, which replaces the diffuse. A partial weight mixes the diffuse and
  subsurface albedos and scales the scattering distance by the weight; weights of 0 and 1 are exact. Within
  2 % of Cycles at a scattering distance of a third of the object's size; at the object's size, redder
  (random walk models differ). Subsurface anisotropy has no equivalent (warned).
- Displacement (`mtlx:displacement`) : `ND_displacement_float` becomes MoonRay's NormalDisplacement
  (`displacement` as its height, `scale` as its multiplier) and `ND_displacement_vector3` its
  VectorDisplacement in tangent space (x, y, z the tangent, bitangent and normal; a connected `scale`
  multiplies the vector, which MoonRay can't scale by a map). Meshes, polygon or subdivision, are
  tessellated up to `moonray:mesh_resolution` (MoonRay's default 2; raise it for coarse meshes, or use
  `moonray:adaptive_error`, which instances don't support). Matches Cycles (`checks/moonray_displacement.py` :
  a sphere displaced by 0.25 measures 2.499 units across, 2.500 in Cycles). Unwelded vertices, such as
  the poles of Gaffer's mesh sphere, split apart when displaced, as in any renderer.
- `UsdPreviewSurface` and `UsdUVTexture` render natively. A UsdPreviewSurface's `displacement` output
  becomes a NormalDisplacement of its `displacement` input (object space units along the normal), as the
  MaterialX displacement above (`checks/moonray_displacement.py`, USD=1 : the same shapes as the MaterialX
  twins). `UsdPrimvarReader_float2` with `varname` `uv`, Gaffer's name for a mesh's UVs, reads them as
  `st` does.
- Inputs, nodes and closures MoonRay can't represent are listed in one warning per material, never
  silently dropped (asset-side problems are reported, not worked around). Inputs MoonRay's classes lack
  (MaterialX 1.39's worley noise `style`) are removed, with a warning unless they are at their default.
- Surface priority : `moonray:surface`, then `mtlx:surface`, then `surface`.
- **Automatic instancing**, as in Gaffer's other backends : meshes, curves and points with the same
  geometry and the same attributes share one geometry. Each location becomes an `RdlInstancerGeometry`
  holding its transform, object ID and Cryptomatte ID, which references a prototype geometry built once in
  object space. MoonRay instances take the prototype's material, displacement and geometry attributes, so
  locations that differ in any of them get their own prototype; an attribute edit that changes them makes
  the object again. `gaffer:automaticInstancing` off (StandardAttributes) turns it off; spheres are never
  instanced. 400 copies of a 160k triangle sphere (`checks/moonray_instancing.py`) : 2.1 s and 0.84 GB
  peak instead of 14.7 s and 9.5 GB. In interactive renders MoonRay logs "Geometry is not in the Layer"
  for a prototype when one of its instances is edited : harmless (MoonRay rebuilds the prototype, with the
  primitive variables its material reads).
- **Point instancers** (`IECoreScene::PointInstancer` objects) : one `RdlInstancerGeometry` for the whole
  instancer, with a transform for each point (`xform_list`), its prototype (`ref_indices`) and the hidden
  points (`invisibleIds`, `inactiveIds`) in `disable_indices`. Prototypes are shared with automatic
  instancing; meshes, curves, points and spheres can be prototypes (others are left out, with a warning).
  Per-point primitive variables become per-instance attributes, so a MaterialX `geompropvalue` reads them,
  and object IDs and Cryptomatte apply to every instance. USD PointInstancers only get here when Gaffer's
  USD point instancer adaptor is off (`gafferUSD:pointInstancerAdaptor:enabled` False in a CustomOptions) :
  by default it expands them into a location per point, which automatic instancing then shares, and drops
  their primitive variables (see `gafferUSD:pointInstancerAdaptor:attributes`). 250 000 points
  (`checks/moonray_pointinstancer.py`) : 3.9 s and 1.15 GB peak with the adaptor off, 17.7 s and 1.91 GB
  with it on. Gaffer's own `RenderTest` runs for MoonRay (`GafferMoonRayTest.MoonRayRenderTest`), with
  the features below skipped.
- **Light filters** : the MoonRayLightFilter node (MoonRay > Light Filter in the node menu) loads a
  MoonRay light filter class. Its `filteredLights` link it to lights, which list it in their
  `light_filters`. Rod, BarnDoor, ColorRamp, Cookie_v2 and Vdb filters are placed by the node's
  transform; Decay and Intensity work in their light's space. CookieLightFilter (it takes a map : use
  CookieLightFilter_v2's `texture`) and CombineLightFilter (it takes other filters) aren't offered, and
  shaders connected to filters aren't translated. Checked in `checks/moonray_lightfilter.py`.
- **Motion blur** : transform blur (objects, lights, cameras), deformation blur (meshes, curves, points)
  and point instancer motion. MoonRay has two motion steps : they are put at Gaffer's shutter open and
  close (`motion_steps` and the camera's `mb_shutter_open` / `mb_shutter_close`, relative to the frame),
  and objects give their first and last samples, so extra blur segments are ignored and motion between
  the steps is a straight line (rotations are interpolated as rotations). Deforming objects get
  `vertex_list_1` and are not automatically instanced. A point instancer's points move by `velocities`
  from their first positions to their last; their rotation and scale don't blur. Matches Cycles in
  `checks/moonray_motionblur.py`, and Gaffer's point instancer motion blur test passes.
- **Depth of field** (`render:depthOfField`, perspective cameras) : the camera's focus distance and a
  lens radius of `0.5 * focalLength * focalLengthWorldScale / fStop` world units, as in Cycles, converted to
  MoonRay's `dof_aperture` with the `moonray:scene_scale` option. Blur matches Cycles pixel for pixel in
  `checks/moonray_dof.py`. Orthographic cameras and bokeh shapes are not translated.
- **Light linking** (`linkedLights`) and **shadow linking** (`shadowedLights`) : each object's layer
  assignment gets a LightSet of its linked lights and a ShadowSet of the lights it casts no shadow from
  (all but its shadowed lights). Unlinked objects share one LightSet of all lights. MoonRay instances take
  their prototype's sets, so differently linked objects get prototypes of their own; links edited in an
  interactive render move an instance to the right prototype. Gaffer's light and shadow linking tests pass.
  Light filters are linked to lights with `filteredLights` (see below).
- **Transparent shadows**, as Arnold and RenderMan do : MoonRay's shadow rays stop at glass, so transmissive
  MaterialX surfaces get a `RaySwitchMaterial` whose shadow-ray material has a presence of
  `1 - transmission`, and `enable_presence_shadows` is on by default. Camera rays see the material
  unchanged; indirect rays see a copy whose specular lobes take no direct light, because the shadow rays
  of the path vertex before have already counted the light through it (without that, a dome seen through
  glass was twice as bright). The copy only works for single Dwa materials : mixes of BSDFs with
  transmission (`DwaLayerMaterial`, which drops light sets) still count light through them twice.
  Shadows are untinted (presence is a single value).
- **Image textures on curves** (fur, hair) : MoonRay works out curves' texture derivatives from the span,
  not from the uv, which blurs images to their average colour. Curves get a variant of the surface where
  `image` nodes on the default texcoord become `ImageMap` shaders with point sampling, as ImageMap's own
  hair mode does. Meshes and the authored graph are unchanged; other image nodes (`tiledimage`, other
  texcoords) aren't covered.
- **`.tx` texture cache, on by default** : before rendering, image textures that aren't tiled and
  MIP-mapped (PNG, JPEG, scanline EXR ...) get `.tx` copies, made in parallel with OpenImageIO's
  `make_texture()` as `maketx --oiio` makes them, in `~/.cache/gaffermoonray/tx` under each source's
  absolute path (never next to the source). Copies are remade when a source's modification time changes;
  textures that are already tiled and MIP-mapped, and files that can't be converted, keep their path
  (the latter with a warning). Only the paths given to MoonRay change : shaders as authored, and exported
  scene descriptions, keep theirs. `<UDIM>` paths convert every tile. Untiled textures made the README
  header render take 6 m 53 s, 37 s with the cache. `MoonRayOptions` : *Make .tx Textures* and
  *.tx Cache Directory* (`moonray:process:autoTx`, `moonray:process:txCachePath`).

**Batch rendering**

- MoonRay's messages are mapped to Gaffer's levels : fatal and error lines to errors, warnings to warnings,
  progress and written images to info, the statistics to debug.
- Cancelling a render stops MoonRay (the launcher has to forward the signal, see below).

**Interactive rendering, in Gaffer's Viewer**

- The 3D Viewer has a *MoonRay* render mode (next to OpenGL, Cycles, ...), and `InteractiveRender`
  nodes with `ieDisplay` outputs render to the Catalogue. Both run an Arras session.
- Edits are sent as rdl2 deltas, geometry included : on the sphere test scene the first pixels of an
  edit arrive in about 0.25s. Removed objects are hidden (rdl2 objects can't be deleted) : geometry is made
  invisible, lights are switched off.
- Scenes and edits go to MoonRay through Arras' sending thread (asynchronous sends), so large scenes (a
  110 MB scene tested) arrive whole and don't block Gaffer.
- Every `ieDisplay` output is shown (beauty, depth and the AOVs above), and outputs can be added or removed
  while rendering.
- Stopping the render ends the session (about 1s).

**Interactive rendering, in MoonRay's viewer** (no display outputs)

- Starting an `InteractiveRender` opens `moonray_gui`; stopping it closes the viewer. Closing the
  viewer window by hand reopens it at the next edit.
- Edits to lights, shaders, materials, cameras and options are sent as rdl2 deltas and update in a second
  or two. Edits to geometry (transforms, attributes, new or changed objects) rewrite the whole scene, which
  the viewer reloads.
- Removed objects are hidden, as above.
- The viewer's messages go to Gaffer's, at the same levels as batch renders.

### Requirements and setup ###

- **The client kit**, built against Gaffer's dependency bundle and installed in one directory, passed to
  SCons as `MOONRAY_ROOT`. Without `MOONRAY_ROOT`, the MoonRay modules are skipped and the build is the
  same as `materialx-main`. Building it needs a few patches to OpenMoonRay (a `<functional>` include in
  scene_rdl2, `Boost::headers` links in arras4_core), and its libraries installed to `lib`
  (`CMAKE_INSTALL_LIBDIR=lib`; Rocky Linux defaults to `lib64`). The build scripts aren't published yet.
- **A MoonRay build** with `BUILD_MATERIALX_SHADERS=ON`. The backend relies on fixes to OpenMoonRay that
  are on the [`gaffer_moonray-2026.51`](https://github.com/ilasolomon/openmoonray/tree/gaffer_moonray-2026.51)
  branch of the personal fork [ilasolomon/openmoonray](https://github.com/ilasolomon/openmoonray) and the branches of
  the same name in its forked submodules (moonray, scene_rdl2, arras4_core, materialx_shaders; the branch's
  `.gitmodules` points at them and at OpenMoonRay for the others, so `git clone --recursive` works). The 2026.29
  versions (`gaffer_moonray`) are not published : image node `gamma` input, UDIM sampling, `texcoord` v sign, untiled textures (PNG, JPEG) accepted
  and read in 1024 pixel tiles, an `ND_viewdirection_vector3` node.
- **`GAFFERMOONRAY_MOONRAY`** : the command that runs `moonray`. It is called as
  `$GAFFERMOONRAY_MOONRAY -in <scene.rdlb> -out <file.exr> -info` and must render with those arguments.
  With MoonRay in a container this is a script that enters the container (clearing Gaffer's
  `LD_LIBRARY_PATH`, `PYTHONPATH` and `OCIO`, which break MoonRay) and stops MoonRay when it receives
  SIGTERM, so cancelled renders stop. Defaults to `moonray` on the `PATH`.
- **`GAFFERMOONRAY_MOONRAY_GUI`** : the command that runs `moonray_gui`, for interactive renders. It is
  called as `$GAFFERMOONRAY_MOONRAY_GUI -in <scene.rdlb> -deltas <deltas.rdla> -out <file.exr> -info`
  and must stop the viewer on SIGTERM. Defaults to `moonray_gui` on the `PATH`. With MoonRay in a
  container, the window has to reach the host's display (distrobox does this on X11). To keep the viewer
  above Gaffer's windows, the launcher can find it by its `_NET_WM_PID` and set it "above" with `wmctrl`.
- **`GAFFERMOONRAY_ARRAS_PATH`** : for renders in Gaffer's Viewer, a directory holding an `execComp`
  that runs Arras' `execComp` in MoonRay's environment (Arras' local sessions run `execComp` from the
  PATH, with the computation's arguments; its config file and socket are in `/tmp`). With MoonRay in a
  container, that is a script entering the container, which must stop the process there on SIGTERM.
  Unset, `execComp` is looked up on the `PATH`.
- Linux only. Built with GCC 14.2.1 in a Rocky Linux 9 container against the 12.0.0a5 dependency bundle,
  run on Linux Mint 22 (glibc 2.39), with OpenMoonRay 2026.51 (CPU and XPU) in the same container. On
  2026-12-22 IECoreMoonRayTest (45) and GafferMoonRayTest (42, 3 skipped) pass. With the 1.7.8.0 build
  (Cortex 10.7.4.0 bundle), the bundle's jemalloc 3.6.0 could crash once MoonRay's libraries were loaded (TLS
  recursion in `__tls_get_addr`) and was rebuilt with `-ftls-model=initial-exec`; the 12.0.0a5 bundle's
  unchanged jemalloc hasn't crashed in the tests or the overview render.

Other environment variables :

- `GAFFERMOONRAY_DSO_PATH` (or `RDL2_DSO_PATH`) : where the proxy DSOs are, by default
  `$MOONRAY_ROOT/rdl2dso`.
- `GAFFERMOONRAY_KEEP_SCENE=1` : keep the `/tmp/gaffermoonray-*.rdlb` scene files after rendering (and
  the `/tmp/gaffermoonray-*-i*` directories of interactive renders).
- `GAFFERMOONRAY_HIDE_UI=1` : hide the MoonRay menu.
- `MOONRAY_TEXTURE_AUTOTILE` (read by the patched MoonRay) : tile size for untiled textures, 0 to read
  whole images. With the `.tx` cache MoonRay rarely sees untiled textures.
- `GAFFERMOONRAY_TX_CACHE` : the default `.tx` cache directory, in place of `~/.cache/gaffermoonray/tx`
  (`XDG_CACHE_HOME` is respected). It must be readable from where MoonRay runs.

Tests : `gaffer test IECoreMoonRayTest GafferMoonRayTest`. `IECoreMoonRayTest.RendererTest.testBatchRender`
and the `.tx` cache tests run only when `GAFFERMOONRAY_MOONRAY` is set. `testInteractive` uses a stand-in for MoonRay's viewer;
`testInteractiveArras` runs only when `GAFFERMOONRAY_ARRAS_PATH` is set.

### Limitations ###

- Batch renders don't show in Gaffer (`ieDisplay` outputs warn) : load the EXR, in an `ImageReader` for
  example.
- Interactive renders : files aren't written; light edits recreate the light, so Gaffer warns that an
  "attribute edit required geometry to be regenerated".
- In Gaffer's Viewer : MoonRay's messages from the render process go to the terminal, not to Gaffer's
  message log; the session uses MoonRay's default progressive settings.
- Outputs that need data from the geometry (wireframe, `float id`, motion vectors, primvars) come out empty
  when they are added while an interactive render is running : MoonRay only loads that data at the start
  of a render. Restart the render after adding them.
- Orthographic cameras (the Viewer's front, side and top views) render nothing after they are moved in an
  interactive render, from a MoonRay bug (its orthographic rays take their direction with a point
  transform). Perspective cameras are fine.
- AOVs : closest-filtered outputs are infinite in empty pixels (not `id` and `instanceID`, which are zero); Cryptomatte is object
  names only and batch only; camera-visible lights (a dome seen directly) are in no light path expression
  in MoonRay's default vectorized mode, so passes add up to less than the beauty where the dome shows;
  `primvar:` outputs need a primvar of the type they ask for.
- In MoonRay's viewer : moving its camera doesn't move Gaffer's; geometry edits reload the whole scene,
  which takes a while for large scenes (textures are read again).
- Not translated yet : crop and overscan.
- MaterialX : partial mixes of metal and non-metal BSDFs render darker than in Cycles (up to 25 % at a
  0.5 mix, from Dwa's metallic model), and Dwa's fuzz is brighter than MaterialX's sheen. MoonRay's noise
  nodes don't match MaterialX's reference noise, so noise patterns differ from other renderers.
- USD lights : no IES profiles, `shaping:focus`, `shadow:color` or `shadow:falloff`; `diffuse` and `specular`
  only 0 or 1; dome textures latlong only (MoonRay has no equivalents). Mesh lights don't blur and take
  `materialSyncMode` "noMaterialResponse" as "independent".
- Native MoonRay light values are passed as they are; MoonRay's units differ from USD's.
- Shaders connected to lights aren't supported.

### Plan ###

0. Client kit on Gaffer's dependencies. *Done.*
1. Batch backend : geometry, cameras, native shaders and lights, options and attributes nodes, UI. *Done.*
2. MaterialX and USD lights. *Done*.
3. Interactive rendering. *Done* : 3a, in MoonRay's viewer window; 3b, in Gaffer's Viewer through a local
   Arras session.
4. Production features : AOVs (*done* : LPEs, state and material AOVs, IDs, Cryptomatte), instancing
   (*done* : automatic instancing, point instancers and capsules),
   light linking (*done*), motion blur (*done*), volumes, denoising.

# Gaffer #

Gaffer is a VFX application that enables look developers, lighters, and compositors to easily build, tweak, iterate, and render scenes. Gaffer supports in-application scripting in Python and [OSL](https://github.com/AcademySoftwareFoundation/OpenShadingLanguage), so VFX artists and technical directors can design shaders, automate processes, and build production workflows.

An open-source project, Gaffer also provides an application framework for studios to design and create their own VFX production pipeline tools. Built using the [Cortex](https://github.com/ImageEngine/cortex) libraries, Gaffer ships with a multi-threaded, deferred evaluation engine and a flexible user interface framework.

More information about Gaffer and its use in studios can be found at [GafferHQ](https://gafferhq.org).

Users can learn how to use Gaffer through the [documentation](https://gafferhq.org/documentation).

Developer notes are available on the [Gaffer developer wiki](https://github.com/GafferHQ/gaffer/wiki).

Participating in the Gaffer community requires abiding by the project's [Code of Conduct](CODE_OF_CONDUCT.md).


## Download ##

Compiled binary releases are available for download from the [releases page](https://github.com/GafferHQ/gaffer/releases).

Gaffer is officially supported and tested on **Linux** (RHEL/Rocky/AlmaLinux 9) and **Windows** (Windows 10/11).


## Building ##

[![CI](https://github.com/GafferHQ/gaffer/workflows/CI/badge.svg)](https://github.com/GafferHQ/gaffer/actions?query=workflow%3ACI)

Gaffer targets the [VFX Reference Platform](https://vfxplatform.com). We are currently on **CY2025**. Aside from general platform development packages, we specifically require the following tools that may not be installed by default on your system. Without these, you will not be able to build Gaffer.

> **Note:** From time to time, this list may change. For a complete, accurate, and up-to-date method of installing the prerequisites on Linux, refer to the [Podman setup](https://github.com/GafferHQ/build/blob/main/Containerfile) we use for building automatic releases.

### Build requirements ###


> **Note:** Specific package names may differ depending on your Linux distribution and repository.

#### Main build requirements ####


Package Name | Version
------------ |:--------------:
[`gcc`](https://gcc.gnu.org/index.html) | 11.2.1
[`scons`](http://www.scons.org) |
[`inkscape`](http://inkscape.org) |


#### Documentation build requirements ####

> **Note:** Building the documentation is optional.

Package Name | Minimum Version
------------ |:--------------:
[`sphinx`](http://www.sphinx-doc.org/) | 4.3.1

Python Module | Required version
------------- |:---------------:
`sphinx_rtd_theme` | 1.0.0
`myst-parser` | 0.15.2
`docutils` | 0.17.1


### Build process ###

```bash
git clone https://github.com/GafferHQ/gaffer.git
cd gaffer
```

Gaffer depends on a number of 3rd-party libraries. We recommend using the pre-built dependencies from the [Gaffer dependencies project](https://github.com/GafferHQ/dependencies/releases). These are used in our automated test builds and so are guaranteed to be up-to-date with Gaffer's requirements.

The dependencies distribution forms the basis of a Gaffer build and the root of the expanded archive becomes the `BUILD_DIRECTORY` we pass to `scons`.

The easiest way to get the right dependencies version is to use the `config/installDependencies.sh` script included in the Gaffer source tree. This downloads the correct version for the version of Gaffer you are building and unpacks them to a directory of your choice.

In this example we're going to build gaffer to a `gaffer-build` directory next to our checkout.


```bash
./config/installDependencies.sh ../gaffer-build
```

You can then build Gaffer itself:

```bash
scons build BUILD_DIR=../gaffer-build
```

> **Note:** If `scons` has any issues finding dependencies or tools, see `SConstruct` for the various options that can be set to specify their location.

With any luck, you now have a functioning version of Gaffer.

```bash
../gaffer-build/bin/gaffer
```

### Building with third-party renderer support

Gaffer dependencies ships with Cycles, but to build the modules for one of the other supported third-party renderers, you will need to set appropriate `scons` options pointing to your installation. The options are:

- Arnold: `ARNOLD_ROOT`
- 3Delight: `DELIGHT_ROOT`

For example, the following command builds Gaffer with Arnold support:

```bash
scons build ARNOLD_ROOT=/path/to/arnold BUILD_DIR=...
````

## Questions and troubleshooting ##

If you have any questions about using Gaffer, or encounter problems setting it up, feel free to ask on the [Gaffer community group](https://groups.google.com/g/gaffer-dev). Our users and contributors are happy to help.


## Requesting features ##

If there is a feature you would like to see in Gaffer, request it on the [Gaffer community group](https://groups.google.com/g/gaffer-dev). Do not create an Issue for it on GitHub.


## Contributions and bugs reports ##

Please see the project's [contribution guidelines](CONTRIBUTING.md).


## Copyright and license ##

© 2011–2026 John Haddon. All rights reserved.

© 2011–2026 Image Engine Design Inc. All rights reserved.

© 2011–2026 Cinesite VFX Ltd. All rights reserved.

Distributed under the [BSD license](LICENSE).
