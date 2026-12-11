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
