"""Discover Neat Video OFX effects and manage this user's Nuke search paths."""
import json
import os
import re
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

import nuke


PREFS = Path.home() / ".nuke" / "wantie_neat_versions.json"
V4 = "OFXcom.absoft.neatvideo4_v4"


def preferences():
    if not PREFS.is_file():
        return {}
    return json.loads(PREFS.read_text(encoding="utf-8"))


def save(prefs):
    with tempfile.NamedTemporaryFile(mode="w", dir=PREFS.parent, encoding="utf-8",
                                     delete=False) as f:
        json.dump(prefs, f, ensure_ascii=False)
    try:
        os.replace(f.name, PREFS)
    finally:
        Path(f.name).unlink(missing_ok=True)


def startup():
    try:
        roots = preferences().get("roots", [])
        if roots:
            existing = os.environ.get("OFX_PLUGIN_PATH", "").split(os.pathsep)
            os.environ["OFX_PLUGIN_PATH"] = os.pathsep.join(dict.fromkeys(
                p for p in [*roots, *existing] if p))
    except (ValueError, OSError) as exc:
        nuke.tprint("Neat Video 配置读取失败：" + str(exc))


def bundled(path):
    return (path.name.lower().endswith(".ofx.bundle") and
            any(re.search(r'neat\s*video|reduce\s*noise', f.stem, re.I)
                for f in path.glob("Contents/*/*.ofx")))


def selected_bundle(value):
    path = Path(os.path.expandvars(value.strip().strip('"'))).expanduser().resolve()
    if not path.exists():
        raise ValueError("路径不存在，请选择 Neat Video 的 .ofx 文件或安装目录。")
    for parent in (path, *path.parents):
        if bundled(parent):
            return parent
    if path.is_dir():
        bundles = [p for p in path.rglob("*.ofx.bundle") if bundled(p)]
        if len(bundles) == 1:
            return bundles[0]
        if bundles:
            raise ValueError("此目录含有多个版本，请选择具体版本的 .ofx.bundle 目录。")
    raise ValueError("该位置未找到 Neat Video OpenFX 插件。")


def catalog():
    """Use this Nuke build's cache, including the vendor's actual effect ID and version."""
    roots = [Path(p).resolve() for p in nuke.ofxPluginPath() if p]
    cache = Path(nuke.tcl("getenv NUKE_TEMP_DIR")) / "ofxplugincache"
    entries = {}
    for file in sorted(cache.glob("ofxplugincache-" + nuke.NUKE_VERSION_STRING + "-*.xml")):
        try:
            bundles = ET.parse(file).getroot().findall("bundle")
        except (OSError, ET.ParseError):
            continue
        for bundle in bundles:
            binary = bundle.find("binary")
            if binary is None or not binary.get("bundle_path"):
                continue
            path = Path(binary.get("bundle_path")).resolve()
            if not path.is_dir() or not any(r in path.parents for r in roots):
                continue
            for plugin in bundle.findall("plugin"):
                ident = plugin.get("name", "")
                if not re.search(r"neatvideo|reducenoise", ident, re.I):
                    continue
                major, minor = int(plugin.get("major_version")), int(plugin.get("minor_version"))
                entries[path] = (major, minor, "OFX" + ident + "_v" + str(major), path)
    # A fresh Nuke installation may not have written its cache yet.
    for root in dict.fromkeys(roots):
        if root.is_dir():
            for path in root.rglob("*.ofx.bundle"):
                match = re.search(r"neat\s*video\D*(\d+)", path.name, re.I)
                if match and path not in entries and bundled(path):
                    v = int(match[1])
                    entries[path] = (v, 0, f"OFXcom.absoft.neatvideo{v}_v{v}", path)
    return sorted(entries.values(), key=lambda e: (e[0], e[1]), reverse=True)


def candidates(prefs, entries):
    pin = prefs.get("bundle")
    if pin:
        entries = [e for e in entries if e[3] == Path(pin)]
        if not entries:
            raise ValueError("所选版本尚未被 Nuke 识别。请重启 Nuke，或在「Neat 版本与路径」重新选择。")
    if not entries:
        raise ValueError("未找到 Reduce Noise，请在「Neat 版本与路径」选择已安装的 OpenFX 插件。")
    return entries


def install_engine(group, entries):
    old = group.node("ReduceNoise")
    for major, minor, cls, path in entries:
        if old.Class() == cls:
            return old
        try:
            with group:
                live = getattr(nuke.nodes, cls)(inputs=[old.input(0)])
        except (RuntimeError, AttributeError):
            continue
        try:
            if cls == V4:
                profile = Path.home() / ".nuke" / "wantie_neat_profile.json"
                if profile.is_file():
                    for k, v in json.loads(profile.read_text(encoding="utf-8")).items():
                        if k in ("DNP", "NFP", "ParamsHash1", "ParamsHash2", "ParamsHash3"):
                            live[k].fromScript(v)
            live.setXYpos(old.xpos(), old.ypos())
        except Exception:
            nuke.delete(live)
            raise
        for downstream in old.dependent(nuke.INPUTS | nuke.HIDDEN_INPUTS):
            for i in range(downstream.inputs()):
                if downstream.input(i) == old:
                    downstream.setInput(i, live)
        nuke.delete(old)
        live.setName("ReduceNoise")
        return live
    raise ValueError("Nuke 无法创建所选的 Reduce Noise，请检查该版本的安装和主机兼容性。")


def update_saved_panels():
    for group in nuke.allNodes("Group", recurseGroups=True):
        if (group.knob("denoise_tab") and group.knob("export_movie") and
                not group.knob("neat_setup") and group.node("ReduceNoise")):
            group.addKnob(nuke.PyScript_Knob(
                "neat_setup", "Neat 版本与路径…",
                "import wantie_engine\nwantie_engine.dialog(nuke.thisNode())"))


def dialog(group=None):
    from PySide6 import QtWidgets as W
    if group is None:
        group = next((n for n in nuke.selectedNodes() if n.Class() == "Group"
                      and "denoise_tab" in n.knobs() and n.node("ReduceNoise")), None)
    try:
        prefs = preferences()
    except (ValueError, OSError):
        prefs = {}
    entries = catalog()
    window = W.QDialog(W.QApplication.activeWindow())
    window.setWindowTitle("Neat Video 版本与路径")
    layout = W.QVBoxLayout(window)
    if group:
        layout.addWidget(W.QLabel("当前节点：" + group.node("ReduceNoise").Class()))
    box = W.QComboBox()
    box.addItem("自动使用可用的最高版本", "")
    for major, minor, cls, path in entries:
        box.addItem(f"Reduce Noise v{major}.{minor}   ·   {path}", str(path))
    pin = prefs.get("bundle", "")
    if pin and box.findData(pin) < 0:
        box.addItem("已指定路径（等待 Nuke 识别）   ·   " + pin, pin)
    box.setCurrentIndex(max(0, box.findData(pin)))
    layout.addWidget(box)
    line = W.QLineEdit()
    line.setPlaceholderText("也可指定新的 .ofx 文件或安装目录")
    layout.addWidget(line)
    browse = W.QHBoxLayout()
    layout.addLayout(browse)
    def choose(folder):
        value = (W.QFileDialog.getExistingDirectory(window, "选择插件目录") if folder else
                 W.QFileDialog.getOpenFileName(window, "选择 Neat Video 插件", "", "OpenFX (*.ofx)")[0])
        if value:
            line.setText(value)
    for title, folder in (("选择插件文件…", False), ("选择目录…", True)):
        btn = W.QPushButton(title)
        btn.clicked.connect(lambda checked=False, f=folder: choose(f))
        browse.addWidget(btn)
    buttons = W.QDialogButtonBox(W.QDialogButtonBox.Ok | W.QDialogButtonBox.Cancel)
    buttons.rejected.connect(window.reject)
    layout.addWidget(buttons)
    def apply():
        try:
            custom = line.text().strip()
            path = selected_bundle(custom) if custom else None
            pin = str(path) if path else box.currentData()
            roots = prefs.get("roots", [])
            if pin:
                roots = list(dict.fromkeys([str(Path(pin).parent), *roots]))
            chosen = {"roots": roots, "bundle": pin}
            ready = not pin or any(e[3] == Path(pin) for e in entries)
            if pin and ready:
                target = next(e for e in entries if e[3] == Path(pin))
                same_id = [e for e in entries if e[2] == target[2]]
                search = [Path(p).resolve() for p in nuke.ofxPluginPath() if p]
                if len(same_id) > 1 and search and target[3].parent != search[0]:
                    ready = False
            if ready and group:
                options = candidates(chosen, entries)
                old = group.node("ReduceNoise")
                if old.Class() not in ("NoOp", options[0][2]) and not nuke.ask(
                        "将此节点切换到所选版本？切换后请在新版 Neat 中确认噪声配置。"):
                    return
                with nuke.Undo("切换 Neat Video 版本"):
                    install_engine(group, options)
                import wantie_neat
                wantie_neat.refresh(group)
            save(chosen)
            window.accept()
            if not ready:
                nuke.message("路径已保存。请重启 Nuke。新节点会使用所选版本；已有节点可再次打开此设置并点确定。")
        except (OSError, ValueError, RuntimeError) as exc:
            W.QMessageBox.warning(window, "Neat Video", str(exc))
    buttons.accepted.connect(apply)
    window.exec()
