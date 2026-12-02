"""Single-node Neat Video export for Nuke 16."""
import os
import re
import tempfile
from pathlib import Path

import nuke
import wantie_media as media
import wantie_engine as engine


def create():
    selected = nuke.selectedNodes()
    read = next((n for n in selected if n.Class() == "Read"), None)
    template = nuke.nodes.NeatDenoiseTemplate(inputs=[])
    try:
        for node in selected:
            node.setSelected(False)
        group = template.makeGroup()
    finally:
        nuke.delete(template)
    group.setName("wantie_NeatDenoise")
    group.setInput(0, read)
    if read:
        group.setXYpos(read.xpos(), read.ypos() + 85)
    engine_issue = ""
    try:
        engine.install_engine(group, engine.candidates(engine.preferences(), engine.catalog()))
    except (ValueError, RuntimeError, OSError) as exc:
        engine_issue = str(exc)
    group["knobChanged"].setValue(
        "if nuke.thisKnob().name() == 'inputChange':\n"
        "    import wantie_neat\n    wantie_neat.refresh(nuke.thisNode())"
    )
    for node in nuke.selectedNodes():
        node.setSelected(False)
    group.setSelected(True)
    refresh(group)
    if engine_issue:
        group["state"].setValue(engine_issue)
    if nuke.GUI:
        group.showControlPanel()
    return group


def frame_range(read):
    first, last = int(read["first"].value()), int(read["last"].value())
    original = int(read["origfirst"].value())
    expression = read["frame"].value().strip()
    mode = read["frame_mode"].value()
    shift = 0
    if expression and expression != "frame":
        if mode == "expression" or not re.fullmatch(r"[+-]?\d+", expression):
            raise ValueError("当前 Read 使用了帧重映射表达式，无法同步原片时间轴。")
        shift = int(expression) - first if mode == "start at" else int(expression)
    if last < first or first < original or last > int(read["origlast"].value()):
        raise ValueError("Read 的帧范围超出源视频。")
    return first + shift, last + shift, first - original


def settings(group):
    read = group.input(0)
    if not read or read.Class() != "Read":
        raise ValueError("请将视频 Read 直接连接到本节点。")
    filename = nuke.callbacks.filenameFilter(nuke.filename(read) or "")
    src = Path(filename)
    if not src.is_absolute():
        project = nuke.root()["project_directory"].evaluate()
        src = Path(project or os.path.dirname(nuke.root().name())) / src
    src = src.resolve()
    if not src.is_file():
        raise ValueError("找不到 Read 对应的视频文件。")
    info = media.inspect(src)
    stream = media.video(info)
    media.preflight(src, stream)
    rate = media.fps(stream)
    first, last, skip = frame_range(read)
    dest = src.parent / "Denoised" / (src.stem + "_denoised" + src.suffix)
    group["destination"].setValue(dest.as_posix())
    group["settings"].setValue(
        f"{stream['width']} × {stream['height']}  |  {float(rate):.6g} fps  |  "
        f"{first}–{last}  |  {stream['codec_name']} {stream.get('profile', '')}"
    )
    return read, src, info, dest, first, last, skip


def resolved(value):
    match = re.fullmatch(r"default \((.*)\)", value)
    return match.group(1) if match else value


def configure(writer, read, stream, target, first, last):
    writer["file"].setValue(target.as_posix())
    if media.native(stream):
        writer["file_type"].setValue("mov")
        if stream["codec_name"] == "prores":
            writer["mov64_codec"].setValue("appr")
            writer["mov_prores_codec_profile"].setValue(media.PRORES[stream["codec_tag_string"]])
        else:
            writer["mov64_codec"].setValue("h264")
            writer["mov_h264_codec_profile"].setValue(0 if stream["profile"] == "Main" else 1)
            if stream.get("bit_rate"):
                writer["mov64_limit_bitrate"].setValue(True)
                writer["mov64_bitrate"].setValue(max(1, round(int(stream["bit_rate"]) / 1000)))
        writer["mov64_fps"].setValue(float(media.fps(stream)))
        if "mov64_decode_video_levels" in read.knobs():
            levels = resolved(read["mov64_decode_video_levels"].value())
            if levels in writer["dataRange"].values():
                writer["dataRange"].setValue(levels)
        if "mov64_ycbcr_matrix" in read.knobs():
            matrix = resolved(read["mov64_ycbcr_matrix"].value())
            if matrix in writer["mov64_ycbcr_matrix_type"].values():
                writer["mov64_ycbcr_matrix_type"].setValue(matrix)
    else:
        writer["file_type"].setValue("tiff")
        writer["datatype"].setValue("16 bit")
        writer["compression"].setValue("LZW")
    alpha = stream["pix_fmt"].startswith(("yuva", "gbrap", "rgba", "argb", "bgra", "abgr", "ya"))
    writer["channels"].setValue("rgba" if alpha else "rgb")
    writer["raw"].setValue(read["raw"].value())
    space = resolved(read["colorspace"].value())
    if not read["raw"].value():
        writer["colorspace"].setValue(space)
        if resolved(writer["colorspace"].value()) != space:
            raise ValueError("Write 无法匹配 Read 的色彩空间 " + space)
    writer["use_limit"].setValue(True)
    writer["first"].setValue(first)
    writer["last"].setValue(last)


def sync(group):
    data = settings(group)
    read, src, info, dest, first, last, skip = data
    stream = media.video(info)
    # Secondary codecs are encoded from a temporary high-bit-depth image sequence.
    target = dest if media.native(stream) else dest.parent / "frame.%08d.tif"
    configure(group.node("WriteDenoised"), read, stream, target, first, last)
    if not media.native(stream):
        group.node("WriteDenoised")["file"].setValue("")
    return data


def refresh(group):
    if not group.node("WriteDenoised"):
        return
    try:
        sync(group)
        group["state"].setValue("就绪")
    except Exception as exc:
        group["destination"].setValue("")
        group["settings"].setValue("")
        group["state"].setValue(str(exc))
        group.node("WriteDenoised")["file"].setValue("")


def read_changed():
    if nuke.thisKnob().name() in {"file", "first", "last", "frame", "frame_mode", "colorspace",
                                   "raw", "mov64_ycbcr_matrix", "mov64_decode_video_levels"}:
        read = nuke.thisNode()
        for group in read.dependent(nuke.INPUTS):
            if group.Class() == "Group" and "denoise_tab" in group.knobs() and group.input(0) == read:
                refresh(group)


def stamp(path):
    try:
        s = path.stat()
        return s.st_size, s.st_mtime_ns, s.st_ino
    except FileNotFoundError:
        return None


def render(group):
    read, src, info, dest, first, last, skip = sync(group)
    neat = group.node("ReduceNoise")
    if not neat.Class().startswith("OFX"):
        raise ValueError("请先在「Neat 版本与路径」选择已安装的 Reduce Noise。")
    if neat.Class() == engine.V4 and not neat["DNP"].value():
        raise ValueError("请点「调整 Neat 降噪」，在 Prepare Profile 中执行 Auto Profile 并应用。")
    return write_movie(group, group.node("WriteDenoised"), src, info, dest, first, last, skip, "降噪")


def write_movie(group, writer, src, info, dest, first, last, skip, action):
    stream = media.video(info)
    existing = stamp(dest)
    if existing and not (nuke.GUI and nuke.ask("替换已有的成片？\n" + str(dest))):
        group["state"].setValue("已保留已有文件")
        return None
    dest.parent.mkdir(exist_ok=True)
    previous_file = writer["file"].value()
    proxy = nuke.root()["proxy"].value()
    try:
        nuke.root()["proxy"].setValue(False)
        with tempfile.TemporaryDirectory(dir=dest.parent, prefix=".neat-") as temp:
            folder = Path(temp)
            rendered = folder / ("video.mov" if media.native(stream) else "frame.%08d.tif")
            complete = folder / ("complete" + dest.suffix)
            writer["file"].setValue(rendered.as_posix())
            group["state"].setValue("正在" + action)
            nuke.execute(writer, first, last, 1, [nuke.views()[0]], continueOnError=False)
            group["state"].setValue("正在封装并校验成片")
            media.assemble(src, info, rendered, complete, skip, last - first + 1, first)
            media.verify(info, complete, last - first + 1)
            if stamp(dest) != existing:
                raise ValueError("输出期间目标文件发生变化，请重新输出。")
            if existing:
                try:
                    os.replace(complete, dest)
                except PermissionError as exc:
                    if getattr(exc, "winerror", None) not in (5, 32, 33) or not result_reads(group, dest):
                        raise
                    # A movie open in Nuke can be locked by the Windows decoder.
                    for version in range(2, 10000):
                        alternate = dest.with_name(f"{dest.stem}_v{version:03d}{dest.suffix}")
                        try:
                            os.rename(complete, alternate)
                        except FileExistsError:
                            continue
                        dest = alternate
                        break
                    else:
                        raise ValueError("找不到空闲的输出版本号。")
            else:
                # On Windows rename fails if a concurrent render just claimed the name.
                os.rename(complete, dest)
    finally:
        writer["file"].setValue(previous_file)
        nuke.root()["proxy"].setValue(proxy)
    group["state"].setValue("输出完成")
    return dest


def result_reads(group, key):
    return [r for r in group.parent().nodes() if r.Class() == "Read"
            and r.knob("wantie_result_for") and Path(r["wantie_result_for"].value()) == key]


def load_result(group, dest, writer=None, source=None):
    key = Path(group["destination"].value())
    matches = result_reads(group, key)
    with group.parent():
        read = matches[0] if matches else nuke.nodes.Read(inputs=[])
        try:
            if not matches:
                tag = nuke.String_Knob("wantie_result_for")
                tag.setVisible(False)
                read.addKnob(tag)
                tag.setValue(key.as_posix())
                read.setXYpos(group.xpos() + 130, group.ypos() + 85)
            read["file"].fromUserText(dest.as_posix())
            read["reload"].execute()
            writer = writer if writer is not None else group.node("WriteDenoised")
            first, last = int(writer["first"].value()), int(writer["last"].value())
            origin = int(read["origfirst"].value())
            read["first"].setValue(origin)
            read["last"].setValue(origin + last - first)
            read["frame_mode"].setValue("start at")
            read["frame"].setValue(str(first))
            source = source if source is not None else group.input(0)
            read["raw"].setValue(source["raw"].value())
            if not source["raw"].value():
                read["colorspace"].setValue(resolved(source["colorspace"].value()))
            for node in nuke.selectedNodes():
                node.setSelected(False)
            read.setSelected(True)
        except Exception:
            if not matches:
                nuke.delete(read)
            raise
    return read


def export(group):
    try:
        dest = render(group)
        if dest:
            try:
                loaded = load_result(group, dest)
                plate = group.input(0)
                for key, knob_type, value in (
                    ("wantie_source_path", nuke.String_Knob, nuke.callbacks.filenameFilter(nuke.filename(plate))),
                    ("wantie_source_offset", nuke.Int_Knob, frame_range(plate)[2]),
                ):
                    if not loaded.knob(key):
                        knob = knob_type(key)
                        knob.setVisible(False)
                        loaded.addKnob(knob)
                    loaded[key].setValue(value)
            except Exception as exc:
                raise RuntimeError(f"成片已写入 {dest}，载入 Read 失败：{exc}") from exc
            group["state"].setValue("已载入 " + dest.name)
            group["destination"].setValue(dest.as_posix())
        return dest
    except Exception as exc:
        group["state"].setValue(str(exc))
        if nuke.GUI:
            nuke.message(str(exc))
        else:
            raise
