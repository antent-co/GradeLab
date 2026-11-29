# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

# ---------------------------------------------------------------- 裁剪清单
# 只保留 QtWebEngine(Widgets) 真正依赖的运行库。
# 依据是 WebEngine / WebEngineWidgets / Quick 的 PE 导入表闭包；
# Quick3D、3D、Charts、Multimedia、VirtualKeyboard、Pdf、Qml 调试工具等都不在闭包里。
QT_KEEP = {
    'qt6core.dll', 'qt6gui.dll', 'qt6widgets.dll', 'qt6network.dll', 'qt6opengl.dll',
    'qt6qml.dll', 'qt6qmlmeta.dll', 'qt6qmlmodels.dll', 'qt6qmlworkerscript.dll',
    'qt6quick.dll', 'qt6quickwidgets.dll', 'qt6webchannel.dll', 'qt6positioning.dll',
    'qt6printsupport.dll', 'qt6webenginecore.dll', 'qt6webenginewidgets.dll',
    'qtwebengineprocess.exe',
    'msvcp140.dll', 'msvcp140_1.dll', 'msvcp140_2.dll', 'msvcp140_codecvt_ids.dll',
    'vcruntime140.dll', 'vcruntime140_1.dll', 'concrt140.dll',
    'pyside6.abi3.dll', 'pyside6qml.abi3.dll',
}

# 运行必需的 Qt 插件（平台、原生样式、图标常见的图片格式、网络状态）
PLUGIN_KEEP = {
    'platforms/qwindows.dll',
    'styles/qmodernwindowsstyle.dll',
    'imageformats/qjpeg.dll',
    'imageformats/qgif.dll',
    'imageformats/qico.dll',
    'imageformats/qwebp.dll',
    'networkinformation/qnetworklistmanager.dll',
}

# WebEngine 只需要中文 / 英文语言包，Qt 自身只留简体中文翻译
LOCALE_KEEP = {'zh-cn.pak', 'en-us.pak'}
TRANSLATION_KEEP = {'qtbase_zh_cn.qm'}


def _norm(path: str) -> str:
    return path.replace('/', '\\').lower()


def keep_binary(dest: str) -> bool:
    low = _norm(dest)
    base = low.rsplit('\\', 1)[-1]
    # PyInstaller 从 PATH 里误抓到 MySQL 自带的 OpenSSL，和 Python 的无关
    if base in ('libcrypto-3-x64.dll', 'libssl-3-x64.dll'):
        return False
    # OCR 只做图片识别，不需要 OpenCV 的视频解码后端
    if base.startswith('opencv_videoio_ffmpeg') or base.startswith('opencv_ffmpeg'):
        return False
    if not low.startswith('pyside6\\'):
        return True
    if base == 'opengl32sw.dll':          # 软件 OpenGL 回退，Chromium 自带 ANGLE
        return False
    if low.startswith('pyside6\\qml\\'):  # 纯 QML 资源，Widgets 版 WebEngine 不用
        return False
    if low.startswith('pyside6\\plugins\\'):
        return low[len('pyside6\\plugins\\'):].replace('\\', '/') in PLUGIN_KEEP
    if base.endswith('.pyd'):             # Python 绑定全部保留，只去掉 QtOpenGL
        return base != 'qtopengl.pyd'
    return base in QT_KEEP


def keep_data(dest: str) -> bool:
    low = _norm(dest)
    if low.startswith('pyside6\\qml\\'):
        return False
    if low.startswith('pyside6\\translations\\'):
        name = low.rsplit('\\', 1)[-1]
        if 'qtwebengine_locales' in low:
            return name in LOCALE_KEEP
        return name in TRANSLATION_KEEP
    if low.startswith('pyside6\\resources\\') and low.endswith('.debug.bin'):
        return False
    if 'devtools' in low or '.debug.pak' in low:
        return False
    return True


a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=collect_dynamic_libs('onnxruntime'),
    datas=[('icon.ico', '.'), ('app/web', 'app/web')] + collect_data_files('rapidocr_onnxruntime'),
    hiddenimports=[
        'openpyxl', 'docx', 'pypdf', 'flask', 'werkzeug',
        'rapidocr_onnxruntime', 'onnxruntime', 'onnxruntime.capi._pybind_state',
        'cv2', 'pyclipper', 'shapely', 'yaml', 'pefile',
    ],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        # 可选依赖：openpyxl / pypdf / requests 都是 try-import，缺了会自动降级
        'cryptography', 'Crypto', 'OpenSSL', 'chardet',
        # pywin32 全家桶（由 pkg_resources/appdirs 间接带入，用不到）
        'win32com', 'win32api', 'win32con', 'win32gui', 'win32ui',
        'pythoncom', 'pywintypes', 'pythonwin', 'pywin',
        # 明显用不到的第三方 / 标准库
        'pandas', 'scipy', 'matplotlib', 'IPython', 'notebook',
        'tkinter', 'pydoc_data',
        # 没有用到的 Qt 绑定
        'PySide6.QtOpenGL', 'PySide6.QtQuick', 'PySide6.QtQml', 'PySide6.QtTest',
        'PySide6.QtSvg', 'PySide6.QtSql', 'PySide6.QtMultimedia',
        'PySide6.QtCharts', 'PySide6.QtDataVisualization', 'PySide6.QtQuick3D',
        'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.QtWebEngineQuick',
    ],
    noarchive=False,
    optimize=2,
)
pyz = PYZ(a.pure)

a.binaries = [item for item in a.binaries if keep_binary(item[0])]
a.datas = [item for item in a.datas if keep_data(item[0])]

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='GradeLab',
    icon='icon.ico',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='GradeLab',
)
