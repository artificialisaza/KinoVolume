# macos.spec  — run from the deep_vid_visualizer/ directory:
#   pyinstaller macos.spec

from importlib import metadata

from PyInstaller.utils.hooks import copy_metadata

block_cipher = None

# The versions that crash reports and research packages name
versions = []
for library in ('PySide6', 'pyvista', 'pyvistaqt', 'vtk', 'numpy', 'opencv-python',
                'opencv-python-headless', 'matplotlib', 'trimesh', 'rembg', 'onnxruntime'):
    try:
        versions += copy_metadata(library)
    except metadata.PackageNotFoundError:
        pass

a = Analysis(
    ['main.py'],
    pathex=['.'],
    binaries=[],
    datas=[
        ('resources/icons',    'resources/icons'),
        ('resources/styles',   'resources/styles'),
        ('resources/models',   'resources/models'),
        ('resources/guide',    'resources/guide'),
        ('resources/example',  'resources/example'),
        ('resources/blender',  'resources/blender'),
        ('resources/language', 'resources/language'),
        ('config.py',          '.'),
    ] + versions,
    hiddenimports=[
        'pyvista',
        'pyvistaqt',
        'cv2',
        'numpy',
        # matplotlib loads these by name when a chart is saved, so PyInstaller can't see them
        'matplotlib.backends.backend_pdf',
        'matplotlib.backends.backend_svg',
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='KinoVolume',
    debug=False,
    strip=False,
    upx=False,
    console=False,
    icon='resources/icons/KinoVolume.icns',
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    strip=False,
    upx=False,
    name='KinoVolume',
)

app = BUNDLE(
    coll,
    name='KinoVolume.app',
    icon='resources/icons/KinoVolume.icns',
    bundle_identifier='com.geocinema.kinovolume',
    info_plist={
        'NSHighResolutionCapable': True,
        'NSPrincipalClass': 'NSApplication',
        'CFBundleShortVersionString': '0.13',
        'CFBundleVersion': '0.13',
        'CFBundleDevelopmentRegion': 'en',
        'CFBundleLocalizations': ['en', 'es'],
        'LSMinimumSystemVersion': '11.0',
        'NSRequiresAquaSystemAppearance': False,
        'LSApplicationCategoryType': 'public.app-category.graphics-design',
    },
)

# Some versions of PyInstaller 6 left MacOS/ empty on macOS arm64. Only then is the
# COLLECT output copied into the bundle: doing it always made the app twice as large
# and broke its signature.
import os, shutil
_dist = os.path.join(os.path.dirname(os.path.abspath(SPEC)), 'dist')
_app_macos = os.path.join(_dist, 'KinoVolume.app', 'Contents', 'MacOS')
_collect_dir = os.path.join(_dist, 'KinoVolume')
_is_empty = not os.path.lexists(os.path.join(_app_macos, 'KinoVolume'))
if _is_empty and os.path.isdir(_collect_dir) and os.path.isdir(_app_macos):
    for _item in os.listdir(_collect_dir):
        _src = os.path.join(_collect_dir, _item)
        _dst = os.path.join(_app_macos, _item)
        if os.path.lexists(_dst):
            continue

        if os.path.islink(_src):
            os.symlink(os.readlink(_src), _dst)
        elif os.path.isdir(_src):
            shutil.copytree(_src, _dst, symlinks=True)
        else:
            shutil.copy2(_src, _dst, follow_symlinks=False)
