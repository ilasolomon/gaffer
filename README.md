![Gaffer Logo](resources/GafferLogo.svg)

![The MaterialX Teapot and Lion on a white studio backdrop, rendered in OpenMoonRay, Cycles, RenderMan and Arnold](resources/readme/teapotlion_overview_4renderers.jpg)

<sub>
The <a href="https://github.com/DigitalProductionExampleLibrary/MaterialXTeapotLion">asset repository</a>'s own overview
image staged again in Gaffer <code>main</code> and rendered with the same scene, lights and camera in OpenMoonRay 2026.51 (through
this branch's <a href="#moonray-backend">MoonRay backend</a>) and Cycles 5.1 (top),
RenderMan 27.3 and Arnold 7.5 (bottom). The assets keep the standard MaterialX shading graphs that come with them; the
white cyclorama is a Gaffer mesh with a matte MaterialX <code>standard_surface</code>. Lit by three USD rect lights and Gaffer's
studio HDRI as a dim fill; a 97 mm lens at f/5.6 focused on the lion's face. 1920×1080 (shown at 1280×721) on an Intel
i9-14900HX (32 threads), at equal noise : MoonRay 64 samples, Cycles 448, RenderMan 234 (fixed, no adaptive sampling),
Arnold AA 8, each measured from two renders with different seeds at 960×540 (display noise 2.0 to 2.03 code values out
of 255, <code>checks/noise_measure.py</code>). RenderMan's diffuse depth is set to 2, as Arnold's and MoonRay's defaults
(RenderMan's own default is 1, which loses about 5 % here, where most of the light bounces off the backdrop; Cycles'
default is 4). Average brightness of the frame against Cycles : MoonRay 0.98, RenderMan 0.99, Arnold 1.00. The times in the images are the wall time of
Gaffer's render task, with the texture caches already made, one render at a time, each started with the CPU at 45 °C;
the clock in brackets is the average over the render. On this laptop the clock falls from about 2.7 to 1.5 GHz as it
heats, and times vary by up to 2 times with it, so the ranking is firmer than the ratios : scaled to the same clock,
Cycles takes about 1.2 times as long as MoonRay, RenderMan 1.8 times and Arnold 1.9 times. Shown through Gaffer's default display transform (ACES 1.0 -
SDR Video from ACEScg), as in the Viewer. Arnold renders with a watermark because it has no licence here. Made by
<code>checks/teapotlion_overview.py</code>. The asset credits are under the next images.
</sub>

![The MaterialX Teapot and Lion rendered in Cycles](resources/readme/teapotlion_cycles.jpg)
![The MaterialX Teapot and Lion rendered in RenderMan](resources/readme/teapotlion_renderman.jpg)
![The MaterialX Teapot and Lion rendered in Arnold](resources/readme/teapotlion_arnold.jpg)
![The MaterialX Teapot and Lion rendered in MoonRay](resources/readme/teapotlion_moonray.jpg)

<sub>
The MaterialX Teapot and Lion, rendered from top to bottom in Cycles 5.1, RenderMan 27.3 and Arnold 7.5 on
<a href="https://github.com/ilasolomon/gaffer/tree/archive/materialx-1.7.8.0"><code>materialx-1.7.8.0</code></a>, and in OpenMoonRay 2026.29
(vectorized CPU mode) on <a href="https://github.com/ilasolomon/gaffer/tree/archive/gaffer_moonray"><code>gaffer_moonray</code></a> (both now archived
as tags), the branches this one continues on Gaffer <code>main</code>. Every surface is shaded by the standard MaterialX shading graphs that come with the assets,
read from their USD files as they are : no renderer-specific materials and no changes to the graphs. Lit by
Gaffer's studio HDRI only (<code>resources/hdri/studio.exr</code>, also the background), 1280×640, on an Intel i9-14900HX
(32 threads). The sampling of each renderer is set so that the three images have about the same noise on the
assets (measured from two renders with different seeds, on the sRGB image) : Cycles 192 samples and RenderMan 180
samples, both without adaptive sampling, Arnold AA 8 with its other samples at their defaults, and MoonRay 64 samples
(pixel samples 8, uniform sampling; a noise of 4.00 against Arnold's 3.80 : MoonRay's uniform sampling goes in squares,
and 81 samples give 3.61). The render times in
each image are the wall time of Gaffer's render task, from scene translation to the written image, with each renderer's
texture cache already made (RenderMan's <code>txmake</code> textures, Arnold's and MoonRay's <code>.tx</code> files). About 10 s of that is start-up in
Cycles and RenderMan, 20 s in Arnold (a render at 1 sample). Arnold renders
with a watermark because it has no licence here. The background is the low-resolution HDRI
(1000×500) seen directly: Cycles and Arnold smooth it, RenderMan and OpenMoonRay show it as blocks. In MoonRay the gold of the lion is more yellow than in the other three.
<br><br>
MaterialX Teapot and Lion Copyright 2026 NVIDIA Corporation. All rights reserved. From the
<a href="https://github.com/DigitalProductionExampleLibrary/MaterialXTeapotLion">Digital Production Example Library</a>,
under the ASWF Digital Assets License v1.1. The Teapot was authored by Davide Di Giannantonio Potente and Andrea Weidlich,
the Lion by Alex Liu, Zhelong Xu and Andrea Weidlich. Use of the assets implies no endorsement by NVIDIA.
</sub>

> [!NOTE]
> **This is a personal project and highly experimental, use at your own risk.**
> It is the `materialx-main` branch of a personal fork, not an official Gaffer release.
> It is a step towards a MaterialX-centric look-dev tool built on Gaffer : Gaffer `main` (the 1.8
> development line) plus MaterialX shading, rendered with Cycles, RenderMan, Arnold and
> [MoonRay](https://openmoonray.org). The MoonRay backend was developed on the `gaffer_moonray-main` branch and
> merged in on 2026-12-23. The same work on Gaffer 1.7.8.0 is archived as the tags
> [`archive/materialx-1.7.8.0`](https://github.com/ilasolomon/gaffer/tree/archive/materialx-1.7.8.0) and
> [`archive/gaffer_moonray`](https://github.com/ilasolomon/gaffer/tree/archive/gaffer_moonray).
> See [About this branch](#about-this-branch) below.
>
> **To download it** : packages for Linux and Windows, with Gaffer, Cycles and OpenMoonRay, are on the
> [Gaffer[X] 2027.01.01 release](https://github.com/ilasolomon/gaffer/releases/tag/gafferx-2027.01.01).
> MoonRay on Windows differs a little (see [MoonRay on Windows](contrib/gafferx/README.md#moonray-on-windows));
> RenderMan and Arnold are used from their own installs. Unpack anywhere and run `bin/gaffer` (Linux, glibc 2.34 or
> later : Rocky / RHEL 9, Ubuntu 22.04, Debian 12 and later) or `bin\gaffer.cmd` (Windows 11, unzipped to a short path).
>
> **To learn what it adds and how to use it**, read the [Gaffer[X] wiki](https://github.com/ilasolomon/gaffer/wiki) :
> getting started, MaterialX shading, the look-dev workflow, each renderer, MoonRay and the interface changes.
>
> **To build it**, with MoonRay, follow [Building Gaffer[X]](contrib/gafferx/README.md) : step by step
> instructions and scripts, from a fresh Linux machine to a running build.

## About this branch ##

Based on upstream Gaffer `main` (`8b267e049`, Gaffer 1.8.0.0 in development), with
[`materialx-1.7.8.0`](https://github.com/ilasolomon/gaffer/tree/archive/materialx-1.7.8.0) merged in. `main` moves to
the 12.0.0a5 dependencies : Cortex 10.8.0.0a2, C++20, Python 3.13, Boost 1.88, oneTBB 2022.3, USD 26.11.1,
OpenImageIO 3.2.3, OSL 1.14.11 and MaterialX 1.39.5. Cycles stays at 5.1.0 (Gaffer `main` still uses it).
The work started on `1.7.6.0` (kept as the tag `archive/materialx-1.7.6.0`), was rebased onto 1.7.8.0, and
was merged into `main` on 2026-12-22. The MoonRay backend (`gaffer_moonray-main`, see [MoonRay backend](#moonray-backend))
was merged in on 2026-12-23.

### Credit ###

The MaterialX integration is the work of **Alex Fuller ([boberfly](https://github.com/boberfly))**,
from the "MaterialX WIP" commit on
[boberfly/gaffer `wip/cycles52_materialx`](https://github.com/boberfly/gaffer/tree/wip/cycles52_materialx)
(`cf0892356`). It was rebased onto 1.7.6.0 here (the first commit on this branch, which lists the
conflict resolutions), and the later commits build on it.

### What differs from upstream Gaffer ###

The list below was written against Gaffer 1.7.8.0 and holds for `main` too. Moving to `main` needed two
more commits :

- MaterialX 1.39.5 keeps the names it is given for generated OSL shaders, where 1.39.4 made them valid,
  so a name like `__mtlx/__ND_surface_unlit` put a `/` in the shader declaration. `IECoreMaterialX` now
  makes the names valid itself.
- RenderMan's `txmake` is run with Boost.Process v1, since Boost 1.88 makes v2 the default.

**MaterialX (from boberfly's commit)**

- New `IECoreMaterialX` library and `GafferMaterialX` module. MaterialX nodes are converted to OSL
  shaders using MaterialX's OSL code generator, which runs at build time for the node definitions
  Gaffer supports, and on demand for any others.
- A *MaterialX* menu at the root of the node menu : the material tools (MaterialX Library, Assign Material,
  Edit Material, Shader Tweaks), then the MaterialX shaders by category, created as `USDShader` nodes.
  Shader Tweaks is the standard ShaderTweaks node with its shader set to `mtlx:surface`.
- The MaterialX menu offers the pbrlib nodes (BSDFs, EDFs and VDFs in PBR > BSDF, EDF, VDF and Hair),
  `surface_unlit`, `disney_principled`, `gltf_pbr`, `layer`, `displacement`, `volume`, `separate2/3/4`,
  the logical nodes, `fract`, `fractal2d`, `ramp`, `triplanarprojection`, `latlongimage`, the glTF
  textures, the NPR nodes and `dot`, with their OSL built at build time. The node type menu of a
  MaterialX shader also switches signatures that contain "_" (the glTF nodes).
- MaterialX shaders are assigned as `mtlx:surface`, `mtlx:displacement` and `mtlx:volume`
  attributes, alongside each renderer's own attributes.
- Cycles renders MaterialX surfaces. Volume assignments are supported too, but have not been
  render-checked on this branch.
- Arnold and RenderMan conversion code is included, but was **not tested** in that commit (the later
  commits below test and extend it).

**Later commits on this branch**

- `USDShader` gives MaterialX nodes `mtlx:` shader types, so the `mtlx:*` attributes above are used.
- Cycles reads MaterialX texture coordinates and primitive variables with Cycles' own nodes. OSL
  `getattribute()` can't see mesh UVs or Gaffer's `user:` attributes in Cycles.
- `UsdPrimvarReader` shaders are left to Cycles' own conversion.
- UDIM textures in MaterialX `image` nodes read the right tiles, backporting the upstream MaterialX
  fix (see [materialX/gaffer/genosl/README.md](materialX/gaffer/genosl/README.md)).
- USD material bindings with the `full` purpose (as authored by Houdini) are used when there is no
  plain binding, in Cycles, Arnold and RenderMan. Bindings without a purpose take precedence.
- MaterialX `translucent_bsdf` (used by `standard_surface` for `thin_walled` subsurface) is
  implemented with Cycles' `translucent` closure. Before, it rendered black.
- OpenPBR and glTF glass render in Cycles. Both put an `anisotropic_vdf` medium under the
  transmission, a closure Cycles doesn't provide, so the surface rendered nothing. Gaffer's
  `anisotropic_vdf` leaves the medium out for Cycles (Arnold keeps it), and Cycles warns when
  `transmission_depth` or `thickness` asks for one.
- Arnold : MaterialX OpenPBR emission matches the other renderers. Arnold's native
  `openpbr_surface` takes 1000 nits as 1 where MaterialX takes 1 nit, so emission was 1000 times
  too dark. MaterialX `boolean` inputs on OSL shaders (eg. `thin_walled` on `surface`) are no
  longer dropped with an "Unsupported value type BoolData" warning.
- MaterialX `subsurface_bsdf` in Cycles backports Cycles 5.2's fix to the OSL `subsurface_bssrdf`
  closure: the albedo is part of the weight (it rendered near-white), and `radius` is the mean free
  path, without Cycles 5.1's legacy 1/(4π) scaling. It now matches Cycles' native random walk
  subsurface (with its `subsurface_scale` at 4π times the radius). Remove the override
  (`materialX/gaffer/genosl/mx_subsurface_bsdf.osl`) with Cycles 5.2 or later.
- On-demand compiled MaterialX shaders are cached under a name that includes a hash of their code
  (`<node>_<hash>.oso`), so changed implementations are recompiled. A stale shader compiled before
  a change used to be reused.
- MaterialX `viewdirection` is computed from the camera, as the spec defines it (a unit vector from
  the camera to the shading point, the same for secondary rays), in Cycles, RenderMan and Arnold.
  MaterialX implements it with OSL's `I`, which isn't normalized in RenderMan (NVIDIA's Teapot
  rendered 9% darker than in Cycles) and points the other way in Cycles. Orthographic cameras use
  the viewing axis.
- Cycles viewport : the Full lighting mode now uses the scene's own caustics settings (they were
  always off, which made milk inside glass black), and a new Max Bounces setting overrides the
  scene's bounces for Full. Direct and One Bounce are unchanged.
- RenderMan only reads `.tex` textures made by `txmake`. Other images (EXR, PNG, ...), as USD
  and MaterialX files usually reference, are converted with `txmake` into a cache and reused until
  the source changes, including `<UDIM>` tiles and dome light maps. The cache is
  `$GAFFERRENDERMAN_TEXTURE_CACHE`, or `gafferRenderManTextures` in the temporary directory; set the
  variable to an empty string to turn the conversion off.
- `UsdPreviewSurface` `opacityMode` defaults to `presence`.
- `surfaceshader` struct inputs (eg. `mix_surfaceshader`) are connected.
- Fixed OSL code generation signatures for MaterialX 1.39, and dropped Cycles 5.2-only sockets
  when building against Cycles 5.1.
- MaterialX normal maps and bump follow the UVs in Cycles. MaterialX's OSL defaults for tangents
  (`dPdu`/`dPdv`) and for the texture coordinates inside `bump` (`u`/`v`) follow each triangle in
  Cycles, not the UVs. At render time, unconnected `Tworld`/`Bworld` inputs are connected to
  MikkTSpace tangents that Cycles computes from the FaceVarying `uv` (or `uv.tangent` and
  `uv.tangent_sign` if the mesh has them), and `bump` is expanded into its `heighttonormal` and
  `normalmap` nodes so it gets the UVs too. Surface shaders only get tangents when a specular or coat
  anisotropy is used. MaterialX `tangent` and `bitangent` nodes output the same UV tangent frame
  (in their `space`; `index` other than 0 uses the default UVs with a warning). Meshes without
  FaceVarying `uv` get no tangent.
- Regression test for `user:` and `render:` attributes of a type Cycles doesn't support (eg.
  strings, such as Houdini's `render:visualizer`). Gaffer 1.7.8.0 fixed them being passed to Cycles
  unnamed (#6315), which in OSL mode could make lookups of geometry attributes like `uv` fail,
  leaving MaterialX textures untextured.
- Texture colour spaces are applied : the `colorSpace` authored on a texture's file (read by Cortex
  as `file_colorspace`, see below) and `UsdUVTexture`'s `sourceColorSpace`. With OSL, MaterialX's own
  colour transform nodes convert `image`, `tiledimage` and `UsdUVTexture` colours to `lin_rec709`.
  With Cycles' own `image_texture` (SVM), the name is looked up in the OCIO config, and USD's `sRGB`
  token is mapped to `srgb_texture`. RenderMan swaps `image` and `UsdUVTexture` for `PxrTexture`, and
  turns on its `linearize` for sRGB colour spaces (eg. `srgb_texture`, USD's `sRGB`, OCIO's
  `sRGB - Texture`); it warns about other non-linear colour spaces and doesn't convert them.
- RenderMan converts MaterialX's `lama_add`, `lama_mix` (BSDF and EDF) and `lama_layer` nodes to the
  native `LamaAdd`, `LamaMix` and `LamaLayer`, like the other Lama nodes. MaterialX's `color` and `normal`
  inputs of the Lama nodes are passed as the native names (`diffuseColor`, `diffuseNormal`, ...), and
  the dielectric's `direction` and `rotation` as `anisotropyDirection` and `anisotropyRotation` :
  RenderMan 27.3 lists the MaterialX names as hidden parameters, but ignores them.
- RenderMan renders `open_pbr_surface`, which used to render grey : at render time, MaterialX's own
  `open_pbr_surface_to_standard_surface` translation node computes Standard Surface inputs from the
  OpenPBR ones, and the result renders as `standard_surface` (`PxrSurface`). It is an approximation : see
  [OpenPBR by renderer](#openpbr-by-renderer) below.
- RenderMan renders MaterialX's standard BSDF and EDF nodes, by converting them to native Lama shaders
  at render time (RenderMan has no OSL closures, so they couldn't render, and materials made from them
  rendered grey). `oren_nayar_diffuse_bsdf`, `dielectric_bsdf`, `conductor_bsdf`, `sheen_bsdf`,
  `generalized_schlick_bsdf`, `subsurface_bsdf`, `translucent_bsdf`, `uniform_edf`, `layer`, `mix`,
  `add`, `multiply` and `surface` are converted. The conversions invert MaterialX's own definitions of
  the Lama nodes (`libraries/bxdf/lama`), eg. roughness, which MaterialX gives as alpha, Oren-Nayar sigma
  or sheen roughness. Connected values are converted by standard MaterialX nodes added to the rendered
  network; the authored network is unchanged. Layers use Lama's "Fresnel Blend" mode, MaterialX's model.
  A weighted node in the top of a layer is mixed with a clear dielectric rather than scaled with
  `LamaAdd`, which with a connected weight attenuates the base by the weight itself, as if the top were
  opaque. A diffuse (or other opaque BSDF) in a layer top hides the base by its weight, as the MaterialX
  specification defines. NVIDIA's Lion renders like Cycles (object mean within 2%; its gold alone is
  about 13% darker). Differences : Lama's sheen model differs from both of MaterialX's; anisotropic roughness and `thinfilm_thickness` are ignored with
  a warning; constant colour weights (`multiply` by a `color3`) are averaged, connected ones ignored. Other BSDFs
  (`burley_diffuse_bsdf`, ...) are left out with a warning.
- `mtlx:displacement` is used as displacement in Cycles and Arnold. It was a surface shader fallback in
  Cycles and ignored in Arnold. `displacement` nodes are converted to each renderer's own : Cycles'
  `displacement` (float, along the normal) and `vector_displacement` (vector3, in tangent space, with
  Y and Z swapped to Cycles' order), which also work with SVM; Arnold's `disp_map`, through Gaffer's
  `MultiplyFloat` OSL shader (float) or `vector_map` (vector3, checked along the normal only). Per-face-set displacements
  from USD GeomSubsets are used in Cycles. In Cycles, MaterialX displacement moves the geometry by
  default, as in Arnold and RenderMan : when `cycles:shader:displacement_method` isn't set it is `true`
  for MaterialX `displacement` nodes (Cycles' own displacement keeps Cycles' `bump` default). Arnold's
  `disp_height`, `disp_padding` and subdivision attributes apply as usual. RenderMan already converted float `displacement` to
  `PxrDisplace`; `ND_displacement_vector3` now renders there too, as a `PxrDispTransform` in tangent space (x along
  dPdu, y along dPdv, z along N, as in MaterialX) feeding `PxrDisplace`'s `dispVector`. Displaced meshes without `N`
  get smooth vertex normals, so their faces no longer come apart, and per-face-set displacements are used.
- MaterialX volumes render in Cycles. `mtlx:volume` is used as the volume shader (it was a surface
  shader fallback), and the MaterialX volume nodes are converted to Cycles' own : `anisotropic_vdf` and
  `absorption_vdf` to `volume_coefficients`, `volume` and `add_vdf` to `add_closure`, `mix_vdf` to
  `mix_closure`. MaterialX 1.39.4 has no OSL implementation of `volume` and `absorption_vdf`, and
  implements `anisotropic_vdf` with an OSL closure Cycles doesn't provide. EDFs such as `uniform_edf`
  stay MaterialX OSL shaders and emit in volumes. `multiply_vdf` isn't supported.
- MaterialX hair (`chiang_hair_bsdf`) renders in Cycles and RenderMan, converted at render time to the
  same model in each : Cycles' `principled_hair_bsdf` (Chiang, absorption coefficient) and Lama's
  `LamaHairChiang`. It rendered black in Cycles (whose OSL lacks the `chiang_hair_bsdf` closure) and was
  left out in RenderMan. MaterialX gives each lobe's roughness as the variance and scale that
  `chiang_hair_roughness` computes; both renderers take the roughness itself, so the mapping is inverted.
  Lama takes the hair colour instead of the absorption (converted with the inverse of
  `chiang_hair_absorption_from_color`, by MaterialX nodes when connected), tilts the cuticle the other way
  and limits it to 10 degrees. Not supported, with a warning : lobe tints and TT/TRT roughness other than
  `chiang_hair_roughness`'s default scales in Cycles, a `tint_TRT` other than `tint_TT` in RenderMan, and
  roughness inputs other than a `chiang_hair_roughness` with constant inputs in both. Rendered with Cycles,
  the MaterialX network matches the equivalent native `principled_hair_bsdf`. MoonRay renders it too, as
  its `HairMaterial_v3` (see the MoonRay section).
- The MaterialX hair helpers `deon_hair_absorption_from_melanin`, `chiang_hair_absorption_from_color` and
  `chiang_hair_roughness` work in OSL (every renderer). MaterialX 1.39.4's OSL versions are stubs returning
  a constant or zeros; Gaffer's (`materialX/gaffer/genosl`) port the GLSL ones.
- MaterialX volumes render in Arnold, and MaterialX `uniform_edf` emission works there. Arnold doesn't
  provide the `anisotropic_vdf()` and `uniform_edf()` OSL closures that the MaterialX OSL shaders call
  (its own `stdosl.h` defines them as functions), and OSL's `getattribute()` doesn't see volume grids.
  At render time : `anisotropic_vdf` and `absorption_vdf` use Gaffer's `__arnold/MaterialXVDF` OSL
  shader (Arnold's `volume_henyey_greenstein()` closure), `uniform_edf` uses `__arnold/MaterialXUniformEDF`
  (`volume_emission()` in volumes, `emission()` on surfaces), `volume`, `mix_vdf`, `add_vdf` and
  `multiply_vdf` use the MaterialX `add_bsdf`, `mix_bsdf` and `multiply_bsdf` shaders (the same OSL for
  any closure), and `geompropvalue` (float, color3, vector3) in a volume network becomes Arnold's
  `volume_sample_float` or `volume_sample_rgb`.
- MaterialX BSDF, EDF and surface nodes render in Arnold (`oren_nayar_diffuse_bsdf`, `dielectric_bsdf`,
  `conductor_bsdf`, `layer`, `mix`, `open_pbr_surface`...). Arnold's OSL doesn't provide the MaterialX
  closures as builtins : its own `stdosl.h` defines them as functions of Arnold's closures. So for Arnold,
  MaterialX shaders with closure outputs are generated again and compiled against
  `$ARNOLD_ROOT/osl/include` into the on-demand shader cache (names end in `_arnold_<hash>`).
  Two calls are adapted for Arnold : `subsurface_bssrdf()` (MaterialX 1.39 uses the OSL 1.14 form) and
  `conductor_bsdf()`, which Arnold ignores `ior` and `extinction` for, so it uses Arnold's `metal()`
  closure as Arnold's own MaterialX implementation does (thin film ignored).
  `sheen_bsdf` renders MaterialX's default Conty-Kulla model in Arnold, but the Zeltner model in Cycles (the
  generated OSL ignores `mode`, and neither renderer has the other model), so cloth sheen is much darker in Cycles.
- MaterialX volumes render in RenderMan. RenderMan has no OSL closures, so at render time the VDFs become
  OSL patterns that pass their coefficients on (`__renderman/__MaterialXVDF`, and
  `__renderman/__MaterialXVDFCombine` for `mix_vdf`, `add_vdf` and `multiply_vdf`), and `volume` becomes
  `PxrVolume`, fed by `__renderman/__MaterialXVolumeParameters` : density = absorption + scattering,
  albedo = scattering / density, and `uniform_edf` emission divided by the density (`PxrVolume`
  multiplies it back). `mtlx:volume` is read as a volume shader. `volume:dsominmax` defaults to off for
  MaterialX volumes : RenderMan bounds a VDB's density with its grids' min and max, which is too low
  when the shader raises the density (eg. a `power` or a constant), and renders far too bright.
- RenderMan : MaterialX `vector2` connections (OSL struct members such as `roughness.x`) no longer throw
  "No value found for parameter". RenderMan's component-adapter pass took them for colour components; it now
  leaves connections to and from struct members alone.
- RenderMan : `vector3` values with no interpretation (as MaterialX gives) are passed with the type of
  the shader parameter (`vector`, `point` or `normal`). Passed as three floats, RenderMan silently drops
  the node.
- MaterialX documents read through USD's MaterialX file format plugin (eg. a `.mtlx` file referenced
  from a USD stage) render. The plugin names shader outputs after their type (`surface`), where the
  generated OSL uses `out` : at render time, an output the OSL shader doesn't have is mapped to its
  only output. Before, these materials rendered black in Cycles. The mapping runs in a pass of its own
  before any shader is converted, so it doesn't depend on the order of the shader names. (In the
  first version it ran during conversion, and a shader whose name sorted before the node it fed, eg.
  `a_std` into `z_mix`, made Cycles and RenderMan fail with "Connection ... not in network".)
- MaterialX > MaterialX Library creates an editable Box for a USD-style material library : a Scope location
  (the Box's `name`, under its `parent`) with a Material location per material built inside it. Each
  material is a MaterialXContainer connected to the `Library` node (one is included to start from).
  Written to USD they are `Scope` and `Material` prims. The Box is loaded from
  `startup/gui/materialXLibrary.gfr`, which can be edited in Gaffer. The Scope and Material typing and
  the Location are done inside the `Library` Box.
  Its `parent` plug (label Location, "Asset Root" before 2026-12-14) is created when the input doesn't have it, so the library can sit
  inside an asset's root prim (eg. `/model_high_root`) and travel with the asset when it is referenced.
  "Add Files..." loads `.mtlx` files (or USD material libraries), from any folder, each listed as a row
  with an on/off switch, its path, Reload and Remove buttons, and a warning when the file changed on
  disk since it was loaded. Each file's materials are a Box inside the library, with a Box per material
  holding the rebuilt shader nodes (laid out as EditMaterial does). Materials stay flat under the
  library's Scope : one named like another in the library gets its file's name as a suffix, with a
  warning. Files are read as they are on disk, even if a SceneReader holds them open. The material
  assignments of a file's looks aren't loaded (a warning says so). When a row's path is changed (the
  asset folder moved), its "Relink" button points the materials' absolute texture paths at the same
  place relative to the new file, where it exists, keeping the edits that a Reload would lose. Paths
  found in neither place are reported. MaterialX > Import MaterialX
  Files... asks for files and makes a library of just their materials. "Export Materials..." writes the
  library's own materials to `.mtlx` with the MaterialX Writer's code (one file, or one per material with
  `${material}`, textures relative to the file).
- MaterialX > MaterialX Container creates a Box for one material : a location named by its Material Name
  plug, a `standard_surface` assigned as `mtlx:surface`, and an `ND_displacement_float` assigned as
  `mtlx:displacement` by an assignment that is off until enabled. Turned off (its `enabled` plug, or D
  in the Graph Editor), it outputs nothing, so the material leaves the library and keeps its settings.
  It is loaded from `startup/gui/materialXContainer.gfr`.
- The library's Merge keeps the library's attributes over the input's, so a library named like a
  location already in the asset (eg. its own `Looks` Xform) is still a Scope, and its Material prims
  are written with their shaders.
- MaterialX > Resolve Material Bindings (`GafferUSD::ResolveMaterialBindings`, C++) updates the
  `usd:material:binding*` attributes after materials were moved or renamed (Rename, SubTree, a changed
  Location ...), from rows of From -> To path prefixes matched by whole names, first match wins.
  Its Node Editor lists the bound materials missing from its output and can add remaps for them,
  found by name elsewhere in the scene. USDLayerWriter warns about bindings to materials that aren't in
  its `layer` scene. It was named RemapMaterialBindings at first : `GafferUSD.RemapMaterialBindings`
  is kept as an alias, so scripts saved with it load.
- MaterialX > MaterialX Writer (`GafferUSD.MaterialXWriter`, a Python TaskNode) writes the MaterialX
  materials of a scene to `.mtlx` files, with the MaterialX Python API : a `surfacematerial` per
  Material location, its shaders at the top of the document and the nodes feeding them in a
  `NG_<material>` nodegraph, writing only inputs that differ from the node definitions (as the USD
  export does). One file by default, or one per material with `${material}` in the file name. Texture
  paths relative to the file (default) or absolute. Optionally a `default` look with a
  `materialassign` per bound location. Materials with other shaders are skipped with a warning, and
  each document is checked with MaterialX's validation.
- MaterialX nodes look and read as MaterialX in the UI (GafferUSDUI/MaterialXUI.py) : the Boxes made by
  the library and container, EditMaterial(s) and MaterialXAssign are a dark MaterialX blue, the Boxes
  show the MaterialX logo's emblem as their icon (`python/GafferUSDUI/images/materialXNode.png`, from
  the MaterialX repository's `documents/Images/MaterialXLogo.png`, Apache-2.0; the logo is a mark of
  the MaterialX project), and the Node Editor names them (eg. "MaterialX Library" rather than "Box").
  Their info button opens instruction pages installed in `python/GafferUSDUI/help`, also in
  Help > MaterialX Look-Dev. MaterialX shader nodes are the same blue, describe their MaterialX node
  and group, and link to their section of the MaterialX 1.39.4 specification.
- GafferUI NodeEditor and NodeGadget : a node's `typeLabel` metadata, when set, replaces its type name in the
  Node Editor header and info tooltip, and in the Graph Editor tooltip.
- MaterialX shader nodes show only their main inputs in the GraphEditor, like Gaffer's other
  shaders, with + to show the rest : a curated set for the large surface shaders (eg. 9 of
  `standard_surface`'s 42), and the inputs MaterialX doesn't mark `uniform` or `uiadvanced` for other
  nodes. Connected inputs stay visible.
- SceneReader opens `.mtlx` files directly (needs the Cortex fix on `mtlx-usd-prs`), through USD's MaterialX
  file format plugin : their materials are material locations under `/MaterialX/Materials`, the same
  networks as when the file is referenced from a USD layer, ready for MaterialXAssign or EditMaterial.
  Read only.
- New `GafferUSD.MaterialXAssign` node (MaterialX > Assign Material) : assigns a material to the filtered
  locations from a material location in the scene, such as a USD Material prim read by SceneReader,
  for all purposes, `full` or `preview`, and updates `usd:material:binding` to match. All purposes
  also removes existing purpose-specific shaders and bindings, which USD would otherwise prefer.
- New `GafferUSD.EditMaterial` node (MaterialX > Edit Material), like Solaris' or Katana's
  edit material nodes : "Load from Upstream" rebuilds the MaterialX networks of a material location
  (such as a USD Material prim read by SceneReader) as USDShader nodes inside it, which can be edited
  freely : values, connections, new nodes. The result is assigned back to the material location and
  copied to the locations bound to it, with the purpose of their binding. It is a snapshot : upstream
  changes are ignored until the next load, which discards the edits. Node graphs are flattened, and
  texture colour spaces are kept as `<input>_colorspace` plugs.
  The rebuilt nodes are laid out in columns spaced by their labels, with each node graph in rows of
  its own framed by a Backdrop titled with its name. Names that mostly share a suffix (the material
  name that DCCs append, eg. `_teapot_ceramic`) are shown without it, through a new `nodeGadget:label`
  node metadata that the GraphEditor shows instead of the name ; the names, and so the exported shader
  names, are kept.
  The node remembers what it loaded : when the material changes upstream (or goes away), the Node
  Editor shows "Changed upstream since loaded", and `upstreamChanged()` returns True. Edits inside
  don't count. EditMaterials lists its materials that changed.
  It can be disabled (Ctrl+D, or the node's Disable menu item) : an internal Switch driven by its `enabled`
  plug then passes the input scene through, like a BoxOut pass-through. Nodes loaded before this change
  get the bypass at their next load.
- New `GafferUSD.EditMaterials` node (MaterialX > Edit Materials) : edits several materials, with one
  EditMaterial per material inside, chained in order, each loaded, disabled or deleted on its own. In the
  Hierarchy View, the right-click menu's "Edit Materials (2)" (counting the selected materials) adds the
  selected material locations to a new node inserted after the node selected in the Graph Editor, or,
  with none selected, after the viewed one (the focus, often at the end of the graph), which then takes the
  focus. "Add to Edit Materials" adds to that node when it is one; a new node is left selected for that. Its
  "Add Selected Materials" button does the same, and "Reload All" reloads every material, after asking.
- USDShader's UI no longer raises for parameter plugs that aren't Sdr properties.
- USDLayerWriter keeps material bindings : material locations are never pruned and keep their attributes,
  and `usd:schemaType` is always kept, so Cortex still writes bindings to the original materials instead of
  generating new ones. Needs the Cortex binding fixes on `mtlx-usd-prs`.
  A binding removed in the layer scene is written as an empty target list (`rel material:binding = None`),
  so the base's binding no longer composes through, as removed attributes are blocked.
  Prims that aren't in the base (moved or renamed locations) don't get the identity transforms SceneWriter
  writes for every location. With the Cortex fixes on `mtlx-usd-10.8` (no transforms on Scopes and Materials,
  no `__materials` collection for Material prims, Materials outside Scopes keep their shaders), moving a
  material or a mesh writes just the moved prims and the deactivated originals.
- MaterialX `distribution` inputs (dielectric, conductor, generalized_schlick BSDFs) showed `Invalid` instead of
  `ggx` : USD gives a lone enum option an empty value, which the UI only replaced with the name for two or more.
- color4 and vector4 inputs keep their connections from any source. Cycles and RenderMan split them
  into components, which needs the source's output type; it was guessed from the nodedef name ending
  in `color4`/`vector4`, so sources such as `multiply_color4FA`, `ifgreater_color4I` or
  `combine2_vector4VF` were disconnected and rendered black. The type now comes from the nodedef.
- `ND_image`'s `filtertype` is used in Cycles SVM and RenderMan (it was read as `filterType`).
- The MaterialX menu has a `surface` node, to make a surface shader from BSDFs and EDFs, and `ln`
  (listed as `in` before). Some menu labels were misspelt.
- MaterialX `layer` nodes whose top is a `mix` containing a BSDF that isn't layerable (eg. a diffuse
  applied through a mask over a zero-weight dielectric) render in Cycles. Cycles' `layer()` hides
  the whole base when such a closure is in the top, so at render time the layer is distributed over
  the mix, `mix( layer( fg, base ), layer( bg, base ), m )`, which is exact as MaterialX layering is
  linear in the top. NVIDIA's MaterialX Teapot ceramic rendered nearly black before.
- MaterialX `layer` nodes whose top is itself a `layer` attenuate the base in Cycles. Cycles doesn't
  support a layer in the top of another (it asserts against it, in debug builds only), and in release
  builds the base showed at full strength. At render time `layer( layer( a, b ), c )` is re-associated
  as `layer( a, layer( b, c ) )`, which is the same under MaterialX's layering. NVIDIA's Lion has this
  for its dust (a sheen layered over a masked diffuse); its dust mask is small, so it changes little there.
- RenderMan renders MaterialX `tiledimage` (and other image nodes that stay OSL shaders rather than
  becoming a `PxrTexture`). Their files are now converted with `txmake` too: RenderMan's OSL `texture()`
  returned black for other images, without an error. Their unconnected `texcoord` reads the `st` primvar
  (Gaffer's `uv`), as Cycles reads `uv`; the OSL default rendered black too. NVIDIA's Lion has a tiled
  cracks normal map, which made its gold about 30% darker than in Cycles.
- Cycles converts the textures of MaterialX image nodes to tiled, MIP-mapped `.tx` copies at render
  time (OSL mode only), with OpenImageIO's `make_texture()`, as RenderMan does with `txmake`. OSL reads
  plain images (PNG, scanline EXR...) in emulated tiles, decoding much of the file again each time :
  NVIDIA's Lion took 274 s to its first sample, and takes 8 s once converted. The copies are cached in
  `$GAFFERCYCLES_TEXTURE_CACHE` (default `gafferCyclesTextures` in the temporary directory; an empty
  value turns conversion off) and reused until the source's modification time changes, even to an older
  one. `<UDIM>` tiles are all converted,
  and images that are already tiled and MIP-mapped are used as they are. Authored data is unchanged.
- Tools > Cycles > Cache :
  - Reload Textures : running Cycles renders reread their textures (the `cycles:reloadTextures` renderer command), so
    edits made on disk show without restarting the render. Converted textures whose source changed are
    converted again first. Native Cycles image nodes aren't reloaded : Cycles' ImageManager can't reload a
    single image. New renders always read textures afresh.
  - Purge Converted Textures... : deletes the texture copies in `GAFFERCYCLES_TEXTURE_CACHE`, after confirmation
    (showing the folder and size), and only while no render is running. Only `.tx` files in the cache's
    hash-named folders are deleted.
- Texture colour spaces are applied once in Arnold. Gaffer converts colour textures with MaterialX's colour
  transform nodes, because Cycles ignores the colour space that MaterialX 1.39's OSL image shaders also pass
  to `texture()`. Arnold applies it, so sRGB textures were decoded twice and rendered far too dark (the Lion's
  brown base rendered near-black, 3.7x darker than Cycles). Once a transform node is inserted, the image's
  `file_colorspace` is now removed (`sourceColorSpace` set to `raw` on `UsdUVTexture`).
- RenderMan : normalised USD distant lights follow UsdLux. `PxrDistantLight`'s `areaNormalize` keeps the
  illuminance of a 0.53 degree light whatever the angle, so a normalised DistantLight with intensity 1 and
  angle 2 rendered almost black. The radiance is now divided by UsdLux's size factor and the light left
  unnormalised, matching Cycles and Arnold.
- RenderMan : `standard_surface` uses the 1.0.1 defaults (`base = 1`, `base_color = 0.8`), so shaders that
  set only `base_color` (as Houdini writes them) no longer render 20% darker. `USDShader` looks Sdr shaders
  up by identifier before name, so `ND_standard_surface_surfaceshader` loads version 1.0.1 rather than the
  1.0.0 definition that shares its name.
- RenderMan : MaterialX normal maps are oriented as MaterialX (OpenGL) defines them (bumps rendered as
  dents), and `texcoord` connections into converted `ND_image` nodes go to `PxrTexture`'s `manifold`.
- Cycles : a MaterialX `layer` over an empty base (eg. `standard_surface` with `base` 0) no longer crashes :
  Gaffer's `mx_layer_bsdf.osl` returns the top alone. Arnold : creating objects with null attributes
  (cameras) no longer crashes with GCC 13.
- ShaderTweaks and ShaderQuery have MaterialX shader presets : `mtlx:surface`, `mtlx:displacement`,
  `mtlx:volume`, and their `:full` and `:preview` variants.
- MaterialXAssign's material browser, with "Show only materials" on, lists a MaterialX Library's materials
  as well as USD Material prims read by SceneReader.
- MaterialX shader nodes keep their MaterialX colour when duplicated or pasted (they stayed grey until the
  script was reloaded).
- The Boxes made by the MaterialX tools hide their plug creators : the four `+` in the Graph Editor and
  the Node Editor's `+`. They can be turned back on per node in the UI Editor.
- Windows fixes, from a Windows build of this branch : `IECoreMaterialX` imports without `MATERIALX_ROOT`;
  MaterialX Library and MaterialX Writer paths use `/` separators (backslashes were taken as escapes);
  Cycles' Reload Textures closes textures before replacing them (Windows refuses to replace an open file);
  the file browser treats `C:` as the drive root and ignores trailing separators; File > Open keeps the
  window's position and its maximized or full-screen state.
- Tests for the `full` purpose fallback, UDIM tiles, unsupported custom attribute types and
  texture colour spaces (`GafferCyclesTest` `RendererTest`), and for the colour transforms
  (`IECoreMaterialXTest`).

### OpenPBR by renderer ###

`open_pbr_surface` (OpenPBR 1.1, from MaterialX 1.39.4) renders in all three renderers, by three
different routes. Checked on 2026-12-20 by rendering 45 spheres, most changing one input, in each
renderer and comparing them with Cycles.

- **Cycles** renders MaterialX's own OpenPBR shading graph, so it is the reference. Not supported :
  the transmission medium (`transmission_depth`, `transmission_scatter`, which Cycles drops with a
  warning), dispersion, and thin film on dielectrics (Cycles 5.1's dielectric Fresnel ignores it; metals
  work; Cycles 5.3 adds it). **Known bug** : MaterialX glass (OpenPBR, `standard_surface`,
  `dielectric_bsdf`) refracts wrongly where rays leave the object, as a weak lens : Cycles' OSL
  `dielectric_bsdf` doesn't invert the IOR on back faces, as its own glass shader does before the closure.
  Blender fixed it upstream (commit 0c293e8), after Cycles 5.1.
- **Arnold** renders its native `openpbr_surface`, with all 41 inputs. The most complete : the only one
  that renders the transmission medium, dispersion and thin-walled glass. Small differences : a partial
  coat, emission under a coat, and subsurface.
- **RenderMan** (RIS and XPU) renders the translation to `standard_surface` (`PxrSurface`). Lost or
  changed : `geometry_opacity` (renders opaque), the coat normal, tangents, dispersion, the transmission
  medium and thin-walled glass; thin film is all or nothing and takes over the specular IOR; fuzz is
  darker. **Known bug** : a partial `base_metalness` (0.5) renders 0.6 times too dark (0 and 1 are fine).
  RenderMan 27.3 XPU evaluates MaterialX OpenPBR natively only through Hydra, which Gaffer doesn't use.

### Requirements and limitations ###

- **MaterialX only renders with Cycles' OSL shading system** (CPU, or OptiX). With SVM, MaterialX
  surfaces are ignored.
- **USD export needs a patched Cortex** : [ilasolomon/cortex `mtlx-shader-ids`](https://github.com/ilasolomon/cortex/tree/mtlx-shader-ids).
  On Gaffer `main`, use [ilasolomon/cortex `mtlx-usd-10.8`](https://github.com/ilasolomon/cortex/tree/mtlx-usd-10.8),
  which carries all the fixes below on Cortex 10.8.0.0a2.
  Without it, exported MaterialX shaders get `mtlx:ND_*` ids that other applications can't find.
  With it, exports have standard `ND_*` ids and render in Houdini (Karma).
  [ilasolomon/cortex `mtlx-usd-prs`](https://github.com/ilasolomon/cortex/tree/mtlx-usd-prs) adds
  ImageEngine/cortex#1453 (texture colour spaces), #1521 (Material prims and bindings) and #1530
  (GeomSubsets) on top. Texture colour spaces from USD files need it, and so do per-face-set
  materials (GeomSubsets in the `materialBind` family), which render in Cycles, Arnold and RenderMan.
  It also writes only the MaterialX inputs that differ from their node definition's defaults (from
  USD's Sdr registry) and aren't connected, so an exported EditMaterial holds what was changed rather
  than every input. Inputs MaterialX fills from the geometry (`texcoord`, `normal`, `tangent`), which
  have no default, are no longer written as zero constants.
- Build with `MATERIALX_ROOT` set, running SCons with a Python that has MaterialX's Python bindings
  (eg. the dependency bundle's), because `SConstruct` generates the OSL shaders.
- Built and tested on Linux with the 12.0.0a5 `linux-platform26` dependency bundle (Cycles 5.1.0,
  MaterialX 1.39.5), RenderMan 27.3, Arnold 7.5 and OpenMoonRay 2026.51. It is built with GCC 14.2.1 in a Rocky Linux 9 container,
  and the binaries run on Linux Mint 22. Give SCons GCC 14 by its path (`CXX`), and import `PATH`
  (`ENV_VARS_TO_IMPORT`) : SCons doesn't pass `PATH` on, and an older system `g++` builds Python bindings
  with another pybind11 ABI, which crashes OCIO conversions in `GafferImage`. Test suites on 2026-12-22 :
  IECoreMaterialXTest, GafferUSDTest, GafferCyclesTest, IECoreRenderManTest and GafferRenderManTest pass;
  GafferArnoldTest has 1 failure (the licence watermark) and GafferSceneTest 2 (OpenGL shader tests that
  upstream's CI skips). The Windows fixes above come from a Windows build of the 1.7.8.0 branch.
- Known gaps : `lama_surface` has no OSL shader, so only RenderMan (native `LamaSurface`) renders it. MaterialX 1.39.5 has no OSL implementation
  for the `*_vdf` nodes, `mix_displacementshader` or `mix_volumeshader`. It adds ones for `hextiledimage`
  and `hextilednormalmap`, which 1.39.4 lacked; they aren't tested here yet. Cycles' SVM mode is untested. A `mix` of two surface shaders inside a `.mtlx`
  file referenced from USD still renders black : USD's MaterialX reader (USD 26.05) drops the `fg`
  and `bg` connections ("Shader not found"), so they never reach Gaffer.

## MoonRay backend ##

A MoonRay backend (`IECoreMoonRay`, `GafferMoonRay`), rendering with OpenMoonRay 2026.51. It was developed on
[`gaffer_moonray`](https://github.com/ilasolomon/gaffer/tree/archive/gaffer_moonray) (on Gaffer 1.7.8.0 and
OpenMoonRay 2026.29), moved onto Gaffer `main` as `gaffer_moonray-main` on 2026-12-22 and merged into this branch on
2026-12-23. It is built only when SCons is given `MOONRAY_ROOT` (see [Requirements and setup](#requirements-and-setup)).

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
- **MoonRay itself** runs out of process, in its own environment (here built in a Rocky Linux 9 distrobox and
  run on the host, CPU or GPU/XPU). For a batch render, the scene is written to a temporary `.rdlb` file and `moonray` is run on it.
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
  Curves' `uv` (per curve, as groomed hair has, per vertex, or constant) goes to MoonRay as the primitive
  attribute `surface_st`, MoonRay's own name for the uv of the surface hair grows from. As `uv_list` it
  replaced the curves' st, from which MoonRay's hair material works out where a ray crosses the hair : hair
  shading then depended on the uv, and was NaN for uvs outside [0, 1] (UDIMs). MaterialX surfaces on curves
  read it as their default texture coordinates (see "Image textures on curves").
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
- `chiang_hair_bsdf` becomes MoonRay's `HairMaterial_v3`, and a mix of two hair BSDFs a `HairLayerMaterial`.
  The R, TT and TRT longitudinal roughnesses and the TT azimuthal roughness are set separately, inverted from
  the variances `chiang_hair_roughness` computes (or passed through when that node is connected, with its
  scales). The absorption becomes MoonRay's hair colour, inverting its own absorption-from-colour mapping :
  `chiang_hair_absorption_from_color` and `deon_hair_absorption_from_melanin` are folded in (MoonRay has no
  classes for them), evaluated when constant, built from MoonRay's MaterialX math nodes when connected.
  `tint_R`, `tint_TT` and `tint_TRT` are the primary, transmission and secondary tints; `cuticle_angle` the lobe
  offsets (2, -1 and -4 times the tilt, MoonRay limits them to 10 degrees). Warned : hair mixed with another
  BSDF or layered (MoonRay renders the hair alone), a connected `curve_direction`, roughness from other nodes.
  The models differ : MoonRay's R and TRT lobes have a fixed azimuthal spread, it adds a TRRT lobe and turns
  hair diffuse after a diffuse bounce. `checks/hair_chiang_compare.py`, at 32 bounces : white and black hair
  match Cycles and Arnold within 5-20 %, coloured hair is 0.55-0.95 of Cycles (darker reds), at the same hue.
  MoonRay's default `max_hair_depth` of 5 halves light hair against Cycles' 7 bounces.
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
- Volumes (`mtlx:volume`, or a native `moonray:volume`) on VDBs : a VDB loaded from a file becomes a
  `VdbGeometry` (its `density` grid, else its first float grid) with no surface material. MaterialX `volume`
  with `anisotropic_vdf` or `absorption_vdf`, and `uniform_edf` emission, becomes `BaseVolume` : extinction =
  absorption + scattering, albedo = scattering / extinction, and a `geompropvalue` of a grid reads it through
  an `OpenVdbMap`. Other VDFs (`mix_vdf`, `add_vdf`, ...) aren't supported (warned). The MachineFlesh smoke
  renders with the hue Cycles, Arnold and RenderMan give it. MoonRay reads the VDB file itself, so VDBs
  edited in Gaffer (no longer as in their file) aren't rendered (warned).
- `heighttonormal` and `bump` evaluate their height one pixel over in x and in y, as MaterialX's
  implementations do (they were stubs in MoonRay's MaterialX shaders) : the same normals as Cycles.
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
- **Image textures on curves** (fur, hair) : curves' `uv` is MoonRay's `surface_st`, so curves get a variant
  of the surface whose default texture coordinates read it : `image` nodes on them become `ImageMap` shaders
  with MoonRay's "hair surface" coordinates (point sampled : MoonRay works out curves' texture derivatives
  from the span, which would blur images to their average colour), `texcoord` nodes of index 0 and
  unconnected inputs that default to the texture coordinates (`ramp`, `tiledimage` ..., from the MaterialX
  node definitions) read it as a primitive attribute, unfiltered. Meshes and the authored graph are unchanged.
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
  progress and written images to info, the statistics to debug. When MoonRay fails, one error says how it
  ended (exit status or signal) with its last 40 lines of output, whatever their level.
- Cancelling a render stops MoonRay (the launcher has to forward the signal, see below).

**Denoising** (MoonRayOptions > Denoising : `moonray:denoise:enabled`, `:engine`, `:guides`)

- The beauty is denoised with MoonRay's denoiser library, OptiX or Intel Open Image Denoise, guided by
  albedo (`shader:albedo`) and normal (`N`) RenderOutputs marked as MoonRay's `denoiser_input`, which the
  renderer adds. The guides keep textures and fine detail such as fur, which the denoiser smooths away
  without them. AOVs aren't denoised, and the alpha is kept.
- Batch : MoonRay 2026.51 declares each RenderOutput's `denoise` attribute ("Run optix denoiser before
  writing to disk") but never reads it; the patched MoonRay (`gaffer_moonray-2026.51`) honours it in the
  final output (not checkpoints, nor with resumable output), using the denoiser `$MOONRAY_DENOISER_MODE`
  names (`optix`, `oidn`, `oidn_cpu`, `oidn_cuda`, as the `denoise` command's `-mode`; OptiX by default),
  which the renderer sets from the engine option. The guides write to a temporary file, removed after the
  render; scene descriptions write them next to the beauty (`<beauty>_denoiseGuides.exr`). On MachineFlesh
  (960x540, 16 samples) the result matches MoonRay's `denoise` command on the same images (mean difference
  0.0003).
- Interactive : the Arras client denoises the beauty it receives (not the first pass of an edit, to keep it
  responsive), with OIDN on the CPU, or OptiX when the client kit is built with it (with `OPTIX_ROOT`, see
  `contrib/gafferx`; it needs the host's CUDA 12 runtime). In a kit without OptiX, choosing it warns once and
  the beauty shows undenoised. On Windows `moonray_live` denoises instead, in the same way (see
  `contrib/gafferx`). The Viewer's MoonRay settings have a *Denoise* menu (From Scene, Off, OIDN,
  OptiX).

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
  SCons as `MOONRAY_ROOT`. Without `MOONRAY_ROOT`, the MoonRay modules are skipped. Building it needs a few patches to OpenMoonRay (a `<functional>` include in
  scene_rdl2, `Boost::headers` links in arras4_core), and its libraries installed to `lib`
  (`CMAKE_INSTALL_LIBDIR=lib`; Rocky Linux defaults to `lib64`). [`contrib/gafferx/buildMoonRayClient.sh`](contrib/gafferx/buildMoonRayClient.sh)
  builds it (see [Building Gaffer[X]](contrib/gafferx/README.md)).
- **A MoonRay build** with `BUILD_MATERIALX_SHADERS=ON`. The backend relies on fixes to OpenMoonRay that
  are on the [`gaffer_moonray-2026.51`](https://github.com/ilasolomon/openmoonray/tree/gaffer_moonray-2026.51)
  branch of the personal fork [ilasolomon/openmoonray](https://github.com/ilasolomon/openmoonray) and the branches of
  the same name in its forked submodules (moonray, scene_rdl2, arras4_core, moonshine, materialx_shaders, mcrt_denoise,
  cmake_modules; the branch's
  `.gitmodules` points at them and at OpenMoonRay for the others, so `git clone --recursive` works). The 2026.29
  versions (`gaffer_moonray`) are not published : image node `gamma` input, UDIM sampling, `texcoord` v sign, untiled textures (PNG, JPEG) accepted
  and read in 1024 pixel tiles, an `ND_viewdirection_vector3` node.
- **`GAFFERMOONRAY_MOONRAY`** : the command that runs `moonray`. It is called as
  `$GAFFERMOONRAY_MOONRAY -in <scene.rdlb> -out <file.exr> -info` and must render with those arguments.
  Gaffer's `LD_LIBRARY_PATH`, `PYTHONPATH` and `OCIO` break MoonRay, so this is a script that clears them,
  sources MoonRay's `setup.sh` and runs `moonray` (with `exec`, so a cancelled render's SIGTERM reaches it). With
  MoonRay in a container, the script enters the container and stops MoonRay there when it receives SIGTERM.
  Defaults to `moonray` on the `PATH`.
- **`GAFFERMOONRAY_MOONRAY_GUI`** : the command that runs `moonray_gui`, for interactive renders. It is
  called as `$GAFFERMOONRAY_MOONRAY_GUI -in <scene.rdlb> -deltas <deltas.rdla> -out <file.exr> -info`
  and must stop the viewer on SIGTERM. Defaults to `moonray_gui` on the `PATH`. With MoonRay in a
  container, the window has to reach the host's display (distrobox does this on X11). To keep the viewer
  above Gaffer's windows, the launcher can find it by its `_NET_WM_PID` and set it "above" with `wmctrl`.
- **`GAFFERMOONRAY_ARRAS_PATH`** : for renders in Gaffer's Viewer, a directory holding an `execComp`
  that runs Arras' `execComp` in MoonRay's environment (Arras' local sessions run `execComp` from the
  PATH, with the computation's arguments; its config file and socket are in `/tmp`). With MoonRay in a
  container, that is a script entering the container, which must stop the process there on SIGTERM.
  Unset, `execComp` is looked up on the `PATH`. Not used on Windows, where these renders run the
  `moonray_live.exe` beside `GAFFERMOONRAY_MOONRAY`.
- Linux and Windows. MoonRay on Windows differs a little : see
  [MoonRay on Windows](contrib/gafferx/README.md#moonray-on-windows). On Linux it is built with GCC 14.2.1 in a Rocky Linux 9 container against the 12.0.0a5 dependency bundle,
  run on Linux Mint 22 (glibc 2.39). OpenMoonRay 2026.51 (CPU and XPU) is built in the same container and, since
  2026-12-23, runs on the host as it is (its libraries resolve through its run paths and the host's system
  libraries); before, it ran in the container. On 2026-12-31 IECoreMoonRayTest (67, 3 skipped) and GafferMoonRayTest
  (45, 3 skipped) pass, with MoonRay on the host. With the 1.7.8.0 build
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
the `testInteractiveArras` tests run only when `GAFFERMOONRAY_ARRAS_PATH` is set or, on Windows, with `moonray_live.exe`.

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
  names only and batch only; `primvar:` outputs need a primvar of the type they ask for. (Camera-visible
  lights are in the light path expressions in vectorized mode too, with the patched MoonRay.)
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
   light linking (*done*), motion blur (*done*), volumes (*done* : VDBs, MaterialX and native volume shaders), denoising (*done* : the beauty, batch
   and interactive).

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

> [!NOTE]
> The instructions below are upstream Gaffer's. To build this branch (Gaffer[X], with MaterialX and MoonRay), follow
> [Building Gaffer[X]](contrib/gafferx/README.md) instead.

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
