# Building Gaffer[X] #

How to build this branch, [`materialx-main`](https://github.com/ilasolomon/gaffer/tree/materialx-main) of
[ilasolomon/gaffer](https://github.com/ilasolomon/gaffer), from source : Gaffer `main` with MaterialX
shading, rendering in Cycles, OpenMoonRay, RenderMan and Arnold. The scripts named below are in this folder
(`contrib/gafferx`).

> [!NOTE]
> This is a personal, experimental project, not an official Gaffer release. It is built and tested on
> **Linux** (Linux Mint 22, x86_64) and, without MoonRay, on **Windows 11** (see [Windows](#windows)). Other
> Linux distributions with glibc 2.34 or newer should work but have not been tried. There is no macOS build
> of this branch.

## What you build ##

| Part | Source | What it is |
|---|---|---|
| Gaffer[X] | [ilasolomon/gaffer `materialx-main`](https://github.com/ilasolomon/gaffer/tree/materialx-main) | Gaffer `main` plus MaterialX and the MoonRay backend |
| Dependencies | [GafferHQ/dependencies 12.0.0a5](https://github.com/GafferHQ/dependencies/releases/tag/12.0.0a5) | Gaffer's prebuilt libraries (USD, OIIO, OSL, MaterialX 1.39.5, Cycles 5.1...). Downloaded, not built |
| Cortex | [ilasolomon/cortex `mtlx-usd-10.8`](https://github.com/ilasolomon/cortex/tree/mtlx-usd-10.8) | Cortex 10.8.0.0a2 with our USD and MaterialX fixes. Only its `IECoreUSD` module replaces the bundle's |
| jemalloc 3.6.0 | [jemalloc 3.6.0](https://github.com/jemalloc/jemalloc/releases/tag/3.6.0) | The bundle's allocator, rebuilt so that it doesn't crash with glibc 2.39 |
| OpenMoonRay 2026.51 | [ilasolomon/openmoonray `gaffer_moonray-2026.51`](https://github.com/ilasolomon/openmoonray/tree/gaffer_moonray-2026.51) | MoonRay with the fixes the backend needs (in forks of moonray, scene_rdl2, arras4_core, moonshine, materialx_shaders, mcrt_denoise and cmake_modules) |
| MoonRay client kit | the same OpenMoonRay checkout | The part of MoonRay that runs inside Gaffer (scene library, shader declarations, Arras client), built against Gaffer's libraries |

MoonRay and Gaffer can't share a process : MoonRay is built on its own stack of libraries (the VFX
Reference Platform 2026 versions its superbuild makes). Gaffer builds MoonRay scenes in its own process with
the client kit and runs MoonRay as a separate program, for batch renders and for renders in the Viewer.
MoonRay is optional : without it you get Gaffer[X] with Cycles (and Arnold and RenderMan if you have them).

Everything is **compiled in a Rocky Linux 9 container** ([distrobox](https://distrobox.it)) with GCC 14,
the compiler Gaffer's dependency bundle and MoonRay's 2026 profile are built with. The programs it builds
**run on the host** as they are. The one exception is jemalloc, which is compiled on the host, because it has
to match the host's glibc.

```
host (Mint 22, Ubuntu 24.04...)               Rocky 9 box (distrobox, sees $HOME)
  git clones, downloads                         MoonRay superbuild  -> moonray-work/install/...
  buildJemalloc.sh                              Cortex              -> build/cortex   (IECoreUSD copied to build/gaffer)
  run Gaffer[X] and MoonRay                     MoonRay client kit  -> build/moonray-client
                                                Gaffer[X]           -> build/gaffer
```

## Requirements ##

- **Linux, x86_64**, glibc 2.34 or newer (the box's), and a CPU with AVX2 (MoonRay is built for it).
- **Memory** : 32 GB is comfortable with the default 12 compilers at once (`GAFFERX_JOBS`). With 16 GB, use 6.
  Too many at once can run the machine out of memory : MoonRay's dependency build is the hungriest step.
- **Disk** : about 30 GB free (MoonRay's work folder alone is 11 GB, the box with its packages a few more,
  and 3 to 4 GB more with CUDA).
- **Time** : on the reference machine (i9-14900HX, 12 compilers, CPU profile), MoonRay's dependencies took
  38 minutes, MoonRay 16, Gaffer 8, the client kit 6 and Cortex 4 : a little over an hour in all, from a new
  user's empty home folder. The XPU profile builds more (CUDA).
- **Host packages** : distrobox (1.7 or newer) and podman (or docker), git, git-lfs, curl, a C compiler and
  make. On Debian, Ubuntu or Mint :

  ```bash
  sudo apt install distrobox podman git git-lfs curl build-essential
  ```

  Optional : `wmctrl` keeps MoonRay's interactive viewer above Gaffer's windows.
- **Optional renderers**, installed by you (they need licences) : Arnold 7.5 (eg `/opt/Arnold-7.5.3.0-linux`)
  and RenderMan 27.3 (eg `/opt/pixar/RenderManProServer-27.3`). Without a licence Arnold renders with a
  watermark.
- **Optional GPU rendering in MoonRay (XPU)** : an NVIDIA GPU with driver 570 or newer, and the
  [OptiX](https://developer.nvidia.com/optix) 7.6.0 SDK headers (from NVIDIA's legacy OptiX downloads) (they need an NVIDIA
  developer login and can't be redistributed; only the SDK's `include` folder is used). The CUDA 12.8
  toolkit is installed in the box by `createBox.sh --gpu`.

## Layout ##

Everything goes in one folder, which must be **under your home directory** : the box sees `$HOME` at the
same path (and the host's `/` at `/run/host`, which the scripts handle for `/opt`). Paths must not contain
spaces. The default layout, with `~/gafferx` as the root :

```
~/gafferx/
  gaffer/                 this repository, branch materialx-main
  cortex/                 ilasolomon/cortex, branch mtlx-usd-10.8
  openmoonray/            ilasolomon/openmoonray, branch gaffer_moonray-2026.51 (with submodules)
  config.local.sh         your settings (optional)
  moonray-work/           MoonRay's downloads, builds and install
  build/
    downloads/            the dependency bundle and jemalloc archives
    gaffer/               Gaffer[X] : the dependency bundle with Gaffer built into it
    cortex/               a second copy of the bundle, which Cortex is built into
    moonray-client/       the MoonRay client kit (and moonray-client-src/, moonray-client-build/)
    jemalloc/, scons/
```

The scripts find the root from where this checkout is (`<root>/gaffer/contrib/gafferx`). Every path can be
changed : see [`config.sh`](config.sh).

## 1. Get the source ##

```bash
mkdir ~/gafferx
cd ~/gafferx
git clone --branch materialx-main https://github.com/ilasolomon/gaffer.git
gaffer/contrib/gafferx/getSources.sh
```

`getSources.sh` clones Cortex and OpenMoonRay (with its 20 submodules and their Git LFS files) next to Gaffer.

## 2. Settings ##

The defaults build MoonRay for the CPU, with no Arnold or RenderMan. To change that, write
`~/gafferx/config.local.sh`, for example :

```bash
ARNOLD_ROOT=/opt/Arnold-7.5.3.0-linux
RENDERMAN_ROOT=/opt/pixar/RenderManProServer-27.3
OPTIX_ROOT=$HOME/NVIDIA-OptiX-SDK-7.6.0-linux64-x86_64   # MoonRay XPU (GPU) : the folder holding include/optix.h
GAFFERX_JOBS=12                                         # compilers at once
```

The other settings are in [`config.sh`](config.sh). The same variables can also be set in the environment.

## 3. Make the build box ##

```bash
gaffer/contrib/gafferx/createBox.sh          # CPU
gaffer/contrib/gafferx/createBox.sh --gpu    # with the CUDA 12.8 toolkit and the host's NVIDIA driver, for XPU
```

This creates the distrobox `gafferx-rocky9` from the Rocky Linux 9 image. It installs MoonRay's build
prerequisites (from `openmoonray/building/scripts/install-rocky9-prerequisites.sh` : GCC 14, CMake, X11 and
OpenGL headers...), plus Inkscape (which draws Gaffer's icons), the GLU headers and libcurl. It runs `sudo` inside the box,
which distrobox allows without a password.

You can do the rest in one go with `gaffer/contrib/gafferx/buildAll.sh` (or `buildAll.sh --no-moonray`),
or step by step as below. Every build script enters the box by itself when it needs to : run them all from
the host.

## 4. Build MoonRay ##

Skip this step and step 8 to build without MoonRay.

```bash
gaffer/contrib/gafferx/buildMoonRay.sh deps      # MoonRay's dependencies : the longest MoonRay step
gaffer/contrib/gafferx/buildMoonRay.sh moonray   # MoonRay itself, with its MaterialX shaders
gaffer/contrib/gafferx/buildMoonRay.sh test      # renders MoonRay's smoke-test scenes
```

This is MoonRay's own build ([`openmoonray/building/README.md`](https://github.com/ilasolomon/openmoonray/blob/gaffer_moonray-2026.51/building/README.md)),
on the `rocky9-vfx2026` profile (`rocky9-vfx2026-xpu` when `OPTIX_ROOT` is set). Two things differ from its
defaults :
- The dependencies are built one at a time, with `GAFFERX_JOBS` compilers each. By default the superbuild
  runs several of them side by side, each with as many compilers as there are CPUs, which can take more than
  32 GB.
- MoonRay is built with `BUILD_MATERIALX_SHADERS=ON` (MoonRay's versions of the MaterialX pattern nodes),
  which Gaffer's MaterialX translation needs. The superbuild doesn't offer that option, so MoonRay itself is
  built through the checkout's root CMake preset, which reuses the superbuild's dependencies.

MoonRay is installed in `moonray-work/install/rocky9-vfx2026[-xpu]-moonray-release`. It runs on the host as it is.

## 5. Get Gaffer's dependencies ##

```bash
gaffer/contrib/gafferx/installDependencies.sh
```

Downloads the prebuilt dependency bundle the Gaffer source names (12.0.0a5, `linux-platform26`, about 470 MB),
and unpacks it into `build/gaffer` (where Gaffer is then built) and `build/cortex` (where Cortex is built).

## 6. Build Cortex ##

```bash
gaffer/contrib/gafferx/buildCortex.sh
```

Builds the patched Cortex into `build/cortex` and copies its USD module (`lib/libIECoreUSD.so`,
`python/IECoreUSD`) into `build/gaffer`. Without it, exported MaterialX shaders get ids other applications
can't read, and USD material bindings, texture colour spaces and GeomSubsets aren't read (the main
[README](../../README.md#requirements-and-limitations) has the list).

**Redo this step after unpacking the bundle again**, which brings back the bundle's own `IECoreUSD`.

## 7. Rebuild jemalloc ##

```bash
gaffer/contrib/gafferx/buildJemalloc.sh
```

Runs on the host. It downloads jemalloc 3.6.0, builds it with `-ftls-model=initial-exec` and puts it in
`build/gaffer/lib` (the bundle's copy is kept as `libjemalloc.so.1.bundle`). The bundle's jemalloc crashes
Gaffer on glibc 2.39 (Ubuntu 24.04, Mint 22) when a thread's thread-local storage has to grow : creating an
Outputs node in a new script was enough, as the Viewer compiles its OpenGL shaders.

The rebuilt library needs the host's glibc, so it can't load in the box : `buildGaffer.sh` turns jemalloc off
for the one Gaffer run inside the build (`GAFFER_JEMALLOC=0`). **Redo this step after unpacking the bundle again.**

## 8. Build the MoonRay client kit ##

```bash
gaffer/contrib/gafferx/buildMoonRayClient.sh
```

Builds, against Gaffer's bundle (its Boost 1.88, oneTBB 2022.3 and Python 3.13), into `build/moonray-client` :
- a few small libraries the kit needs (Lua, log4cplus, JsonCpp, libmicrohttpd, CppUnit, OpenImageDenoise CPU),
  downloaded from their own sites;
- `scene_rdl2`, MoonRay's scene library;
- the *proxy* DSOs : MoonRay's shader, light and geometry declarations without their rendering code, which
  the backend needs to build MoonRay scenes in Gaffer's process. Their list comes from the MoonRay install of step 4;
  `moonrayProxies.py` writes the CMake project that builds them;
- the Arras client libraries, `mcrt_messages`, `mcrt_denoise` and `mcrt_dataio` (the client receiver, which
  brings progressive frames from MoonRay into Gaffer's Viewer and denoises them). With `OPTIX_ROOT` set, the
  denoiser is built with OptiX too (it then needs the host's CUDA 12 runtime, `libcudart.so.12`); without it
  the Viewer denoises with OIDN on the CPU.

It uses the two ISPC compilers MoonRay's superbuild installed in step 4. Gaffer's MoonRay modules link the
kit by its absolute path : **don't move `build/moonray-client`** after building Gaffer (or rebuild Gaffer).

## 9. Build Gaffer[X] ##

```bash
gaffer/contrib/gafferx/buildGaffer.sh
```

Runs SCons (installed into `build/scons` with the bundle's Python : `SConstruct` imports MaterialX's Python
bindings to generate OSL shaders) with [`gafferOptions.py`](gafferOptions.py), into `build/gaffer`. The
MoonRay modules are built when `build/moonray-client` exists, Arnold's and RenderMan's when `ARNOLD_ROOT` and
`RENDERMAN_ROOT` are set. Extra arguments go to SCons, eg `buildGaffer.sh MOONRAY_ROOT=` to leave MoonRay out.

After changing the Gaffer source, run this step again : SCons rebuilds what changed.

## 10. Run it ##

```bash
gaffer/contrib/gafferx/bin/gafferx            # the GUI
gaffer/contrib/gafferx/bin/gafferx gui file.gfr
```

`bin/gafferx` runs `build/gaffer/bin/gaffer` with the renderers set up : `RMANTREE` and `ARNOLD_ROOT` from
your settings, and for MoonRay `MOONRAY_SETUP` (the install's `setup.sh`), `GAFFERMOONRAY_MOONRAY`
(`bin/moonray.sh`, which runs MoonRay with Gaffer's library paths and OCIO config cleared : they break
MoonRay), `GAFFERMOONRAY_MOONRAY_GUI` (`bin/moonray_gui.sh`, MoonRay's interactive viewer) and
`GAFFERMOONRAY_ARRAS_PATH` (`bin/arras`, for renders in Gaffer's Viewer). Link `bin/gafferx` into a folder on
your `PATH` to run it from anywhere.

MaterialX renders in Cycles only with its **OSL** shading system (the Cycles Options node's *Shading System*),
not SVM.

## 11. Test it ##

```bash
gaffer/contrib/gafferx/bin/gafferx test -threads 16 IECoreMaterialXTest GafferUSDTest GafferCyclesTest
gaffer/contrib/gafferx/bin/gafferx test -threads 16 IECoreMoonRayTest GafferMoonRayTest
gaffer/contrib/gafferx/bin/gafferx test -threads 16 IECoreRenderManTest GafferRenderManTest GafferArnoldTest
```

On 2026-12-24 the whole guide was followed from GitHub as a new user (an empty home folder, a clean
environment and a new box), with Arnold and RenderMan and the CPU MoonRay profile : the build and the test
results were as below. The XPU (GPU) profile has only been built on the reference machine.

Limit the threads (`-threads`) : the Cycles and RenderMan suites render many scenes at once. Results on the
reference machine (Mint 22, i9-14900HX, 32 GB) : IECoreMaterialXTest, GafferUSDTest, GafferCyclesTest,
IECoreMoonRayTest, GafferMoonRayTest (3 skipped), IECoreRenderManTest and GafferRenderManTest pass.
GafferArnoldTest has 1 failure without an Arnold licence (the watermark), and GafferSceneTest 2 (OpenGL shader
tests that upstream's CI skips too).

## 12. Package it ##

```bash
gaffer/contrib/gafferx/packageGafferX.sh                 # into build/package
```

makes `gafferx-<version>-moonray-linux.tar.gz` : a folder that runs from wherever it is unpacked, like
Gaffer's own downloads (`bin/gaffer`, no `gafferx` launcher needed). It holds the Gaffer build, the MoonRay
client kit's libraries (in `lib/`), and MoonRay in `moonray/` : the renderer, the run-time part of its
dependencies, NVIDIA's CUDA run-time and GCC's `libatomic`, the scripts from `bin/` and a `setup.sh` that works
from the package's own location. `startup/Gaffer/gafferxMoonRay.py` points Gaffer's MoonRay backend at it.
RenderMan and Arnold are not in it : set `RMANTREE` / `ARNOLD_ROOT` to use them, as with Gaffer.

`buildJemalloc.sh` links jemalloc against the host's glibc, so it loads only where glibc is as new. Build it the
same way in the box and pass it as `GAFFERX_JEMALLOC=<path to libjemalloc.so.1>` : the package then needs
glibc 2.34 (Rocky / RHEL 9, Ubuntu 22.04, Debian 12 and later). The script prints the newest glibc version any
library in the package needs. Where it runs, the system needs the usual desktop libraries Gaffer needs (OpenGL
and GLU, X11 / xcb, fontconfig, xkbcommon).

On 2026-12-28 the package (929 MB) was unpacked in a clean Rocky 9 container (no network, none of the build
folders) with Rocky's own desktop libraries : IECoreMoonRayTest, IECoreMaterialXTest, GafferMoonRayTest
(3 skipped) and GafferCyclesTest passed, MoonRay batch and Viewer renders included. Python's `ssl` module
doesn't load (the dependency bundle's Python wants OpenSSL 1.1), in the package as in the build.

## Windows ##

Gaffer[X] builds natively on Windows, with the scripts in [`windows`](windows). They follow steps 5, 6, 9, 11
and 12 above; there is no container, and no jemalloc. They don't build MoonRay : see [below](#moonray-on-windows).

You need :
- **Visual Studio 2022** or its Build Tools, with the C++ workload and a Windows SDK. Use toolset 14.44, the one
  the dependency bundle was built with : the package ships the bundle's Visual C++ runtime, and libraries
  built with a newer toolset may not run with it.
- [**Inkscape**](https://inkscape.org) 1.x, which draws the icons. `INKSCAPE` names it if it isn't in `C:\Program Files\Inkscape`.
- **git**, and about 15 GB of disk.
- Optionally **Arnold** and **RenderMan** : `ARNOLD_ROOT`, and `RENDERMAN_ROOT` or `RMANTREE`.

From a Command Prompt, in a folder whose path has no spaces :

```bat
mkdir C:\gafferx
cd /d C:\gafferx
git clone --branch materialx-main https://github.com/ilasolomon/gaffer.git
git clone --branch mtlx-usd-10.8 https://github.com/ilasolomon/cortex.git
gaffer\contrib\gafferx\windows\installDependencies.bat
gaffer\contrib\gafferx\windows\buildCortex.bat
gaffer\contrib\gafferx\windows\buildGaffer.bat
build\gaffer\bin\gaffer.cmd
```

The settings are in [`windows\config.bat`](windows/config.bat); put yours in `config.local.bat` in the root
folder (`set "GAFFERX_JOBS=6"`...) or in the environment. The Arnold and RenderMan extensions are installed by version,
so for a package that works with several, run `buildGaffer.bat` once for each :

```bat
set "RENDERMAN_ROOT=C:\Program Files\Pixar\RenderManProServer-27.2"
gaffer\contrib\gafferx\windows\buildGaffer.bat
```

Test it, with other Gaffer configs out of the environment (`GAFFER_STARTUP_PATHS`, `GAFFER_EXTENSION_PATHS`, `PYTHONPATH`) :

```bat
build\gaffer\bin\gaffer.cmd test -threads 4 IECoreMaterialXTest GafferUSDTest GafferCyclesTest
```

Package it :

```bat
gaffer\contrib\gafferx\windows\packageGafferX.bat
```

makes `build\package\gafferx-<version>-windows.zip`, which runs from wherever it is unzipped
(`bin\gaffer.cmd`), with nothing else to install. `checkLibraries.py` first checks that every library in it finds
the DLLs it needs, in the package or in Windows. GafferDelight (3Delight) and the HTML documentation aren't in it.

If Gaffer was built with MoonRay, set `MOONRAY_ROOT` to the same MoonRay install to put it in the package too, and
`GAFFERX_MOONRAY_LICENSES` to a folder with the licences of MoonRay and its libraries. That makes
`gafferx-<version>-moonray-windows.zip`, which uses its own MoonRay without any setup.

On 2026-12-28, on Windows 11 (i7-7700K, 64 GB, RTX 3060, 8 compilers), Cortex took 10 minutes and Gaffer 30.
The package (409 MB) was unzipped elsewhere and run with an environment holding only what Windows sets, on the
same PC (it hasn't been tried on another one) : IECoreMaterialXTest, GafferUSDTest, GafferCyclesTest (9 skipped)
and the file browser and window tests of GafferUITest passed, and a MaterialX scene with UDIM textures rendered
in Cycles. Known problems, from the build :
- **RenderMan 28.0** : IECoreRenderManTest and GafferRenderManTest crash part way through, usually in RenderMan's
  interactive denoiser (`testEditCropWindowWithInteractiveDenoiser`, which passes when it is run on its own).
  Batch renders are fine. Use 27.2 for long interactive sessions.
- **RenderMan 27.2** : all the tests pass, but GafferRenderManTest crashed once, in an interactive XPU test, with
  another RenderMan suite running beside it.
- **Arnold 7.4.5.2** : `ArnoldTextureBakeTest.testMerging` fails, without an Arnold licence.

### MoonRay on Windows ###

> **Newer than the 2026.12.30 release** : live rendering, denoising and GPU rendering on Windows are only in this
> branch so far. The Windows package of that release renders to files, on the CPU.

Experimental : a native build of MoonRay. Batch renders run `moonray.exe`.
Interactive renders, in the Viewer and the Catalogue, run `moonray_live.exe`, a small program of the `moonray` fork
that receives the scene and its edits from Gaffer and sends images back; on Linux, Arras does that. It runs at a
lower priority than Gaffer, so another renderer working at the same time slows it down a lot. There is no MoonRay
viewer (`moonray_gui`) : interactive renders need an `ieDisplay` output.

Denoising works in both, with Open Image Denoise (on the CPU or an NVIDIA GPU) or OptiX, if MoonRay is built with
them. `moonray_live.exe` denoises the beauty itself, but not the first, coarse passes after an edit. GPU rendering
(the *XPU* execution mode) and OptiX denoising need an NVIDIA GPU and driver 570 or newer. MoonRay traces rays on
the GPU but shades on the CPU, and traces shadow rays on the GPU only when `enable_presence_shadows` is off (it is
on by default in Gaffer, for cut-out and transparent shadows). With an RTX 3060 and an i7-7700K, two test scenes
took 10% and 26% less time with it off; with it on, one took 7% less and the other 22% more.

The `gaffer_moonray-2026.51` branches of the `cmake_modules`, `scene_rdl2`, `mcrt_denoise`, `moonray`, `moonshine` and `materialx_shaders` forks build with
Visual Studio, but there is no script for it yet. They must be built against Gaffer's dependency bundle, and
installed in one folder, with their other libraries (Lua, log4cplus, JsonCpp) in its `bin` and `include`. For
denoising and GPU rendering, configure `mcrt_denoise` with `MCRTDENOISE_USE_OIDN` and `MOONRAY_USE_OPTIX`, and
`moonray` with `MOONRAY_USE_OPTIX` (Open Image Denoise 2.3.3, CUDA 12.8 and the OptiX 7.6 headers), and put Open
Image Denoise's DLLs and `cudart64_12.dll` in `bin` too.

`MOONRAY_ROOT` names that folder, for `buildGaffer.bat` and when running Gaffer. Without it, Gaffer looks for a
`moonray` folder in its own, and hides its MoonRay nodes if there is none.

## Updating ##

| After | Run again |
|---|---|
| pulling new Gaffer commits | `buildGaffer.sh` |
| pulling new Cortex commits | `buildCortex.sh` |
| pulling new OpenMoonRay commits (`git submodule update` too) | `buildMoonRay.sh moonray`, `buildMoonRayClient.sh`, `buildGaffer.sh` |
| a new dependency bundle (remove `build/gaffer` and `build/cortex` first) | steps 5 to 9 |

## Troubleshooting ##

- **`git clone` stops with `curl 92 ... HTTP/2 stream ... was not closed cleanly` or `early EOF`** : the
  connection dropped during a large download. Run the command again (remove the half-made folder first).
- **Gaffer crashes (SIGSEGV) soon after starting, deep in `__tls_get_addr` / `_dl_update_slotinfo`** : the
  bundle's jemalloc is back (the bundle was unpacked again). Run `buildJemalloc.sh`. To check :
  `objdump -d build/gaffer/lib/libjemalloc.so.1 | grep -c __tls_get_addr` must print 0.
- **`GLIBC_2.38 not found` during the Gaffer build** : Gaffer ran in the box with the host-built jemalloc.
  `buildGaffer.sh` sets `GAFFER_JEMALLOC=0`, and `gafferOptions.py` passes it on to SCons' commands; check
  both if you build another way.
- **Crashes converting OCIO configs, or other pybind11 type errors** : Gaffer's Python bindings were built with
  another compiler than the bundle's. `gafferOptions.py` names GCC 14 by its path (`CXX`); Rocky's system
  `g++` is GCC 11.
- **CMake finds the wrong TBB or OpenVDB in the box** : system `tbb-devel` or `openvdb-devel` packages are
  installed in the box; `createBox.sh` removes them.
- **CMake errors naming `/__w/dependencies/...`** : the bundle's CMake files name the folder it was built
  in on Gaffer's CI. The scripts link that path to `build/gaffer` inside the box.
- **The machine runs out of memory while building** : lower `GAFFERX_JOBS`.
- **MoonRay renders fail from Gaffer** : check that MoonRay runs through the same wrapper Gaffer uses :
  `MOONRAY_SETUP=<install>/scripts/setup.sh gaffer/contrib/gafferx/bin/moonray.sh -help`.
- **No MoonRay menu in Gaffer** : Gaffer was built before the client kit existed, or with `MOONRAY_ROOT=`.
  Build the kit and run `buildGaffer.sh` again.

The [main README](../../README.md#moonray-backend) describes the MoonRay backend's own environment variables
and limitations.
