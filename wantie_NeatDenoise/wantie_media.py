"""Movie inspection, encoding and final-file checks for the Nuke node."""
import json
import shutil
import subprocess
from fractions import Fraction


PRORES = {"ap4x": 0, "ap4h": 1, "apch": 2, "apcn": 3, "apcs": 4, "apco": 5}
ENCODERS = {
    "h264": "libx264", "hevc": "libx265", "dnxhd": "dnxhd", "mjpeg": "mjpeg",
    "mpeg4": "mpeg4", "png": "png", "qtrle": "qtrle", "ffv1": "ffv1",
    "rawvideo": "rawvideo", "mpeg2video": "mpeg2video",
}
COLOR = ("color_range", "color_space", "color_transfer", "color_primaries")
COLOR_ARGS = ("-color_range", "-colorspace", "-color_trc", "-color_primaries")


def run(program, args):
    binary = shutil.which(program)
    if not binary:
        raise ValueError("找不到 " + program + "，请确认 FFmpeg 已加入 PATH。")
    result = subprocess.run([binary, *map(str, args)], stdin=subprocess.DEVNULL,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if result.returncode:
        raise RuntimeError(result.stderr.decode("utf-8", "replace").strip()[-1200:])
    return result.stdout


def inspect(path):
    return json.loads(run("ffprobe", ["-v", "error", "-show_streams", "-show_format",
                                      "-of", "json", path]))


def video(info):
    streams = [s for s in info["streams"] if s["codec_type"] == "video"
               and not s.get("disposition", {}).get("attached_pic")]
    if len(streams) != 1:
        raise ValueError("当前只支持一个视频画面轨道。")
    return streams[0]


def fps(stream):
    try:
        rate = Fraction(stream["avg_frame_rate"])
        nominal = Fraction(stream["r_frame_rate"])
    except (ValueError, ZeroDivisionError, KeyError):
        raise ValueError("源视频缺少可用的帧率信息。") from None
    if rate <= 0 or abs(rate - nominal) > Fraction(1, 1000):
        raise ValueError("检测到可变或不确定的帧率，无法按源帧率输出。")
    return rate


def native(stream):
    if stream["codec_name"] == "h264":
        return (stream.get("profile") in ("Main", "High") and stream["pix_fmt"] == "yuv420p"
                and stream.get("color_range") != "pc"
                and stream.get("color_space") in (None, "bt709", "bt470bg", "smpte170m"))
    return stream["codec_name"] == "prores" and stream["codec_tag_string"] in PRORES


def preflight(path, stream):
    if path.suffix.lower() not in {".mov", ".mp4", ".m4v", ".avi", ".mkv", ".mxf"}:
        raise ValueError("暂不支持写出源容器 " + path.suffix)
    if not native(stream) and stream["codec_name"] not in ENCODERS:
        raise ValueError("暂不支持按原编码写出 " + stream["codec_name"])
    if stream.get("field_order", "unknown") not in ("progressive", "unknown"):
        raise ValueError("暂不支持隔行素材。")
    if any(s.get("rotation") for s in stream.get("side_data_list", [])):
        raise ValueError("素材带有显示旋转，当前无法保证输出方向一致。")


def encode_options(s):
    codec = s["codec_name"]
    result = ["-c:v", ENCODERS[codec], "-pix_fmt", s["pix_fmt"]]
    profiles = {"Baseline": "baseline", "Constrained Baseline": "baseline", "Main": "main",
                "High": "high", "High 10": "high10", "High 4:2:2": "high422",
                "High 4:4:4 Predictive": "high444", "Main 10": "main10"}
    profile = profiles.get(s.get("profile"))
    if codec in ("h264", "hevc") and profile:
        result += ["-profile:v", profile]
    if codec == "dnxhd" and s.get("profile", "").startswith("DNXHR "):
        result += ["-profile:v", s["profile"].lower().replace(" ", "_")]
    if codec in ("h264", "hevc", "dnxhd", "mpeg2video", "mpeg4") and s.get("bit_rate"):
        result += ["-b:v", s["bit_rate"]]
    matrix = {"bt709": "bt709", "bt470bg": "bt601", "smpte170m": "bt601",
              "bt2020nc": "bt2020"}.get(s.get("color_space"))
    if not matrix:
        matrix = "bt709" if s["height"] >= 720 else "bt601"
    out_range = "pc" if s.get("color_range") == "pc" else "tv"
    sar = s.get("sample_aspect_ratio", "1:1")
    sar = "1/1" if sar in ("N/A", "0:1") else sar.replace(":", "/")
    result += ["-vf", f"scale=out_color_matrix={matrix}:out_range={out_range},setsar={sar}"]
    return result


def assemble(src, info, rendered, dest, start, count, timeline_first):
    s = video(info)
    rate = fps(s)
    native_write = native(s)
    args = ["-v", "error", "-nostdin", "-n"]
    if not native_write:
        args += ["-framerate", str(rate), "-start_number", timeline_first, "-i", rendered]
    else:
        args += ["-i", rendered]
        intermediate = video(inspect(rendered))
    # Preserve leading audio offsets relative to the video, also on a trimmed Read.
    video_lead = float(s.get("start_time", 0)) - float(info["format"].get("start_time", 0))
    offset = max(0, video_lead + float(start / rate))
    if offset:
        args += ["-ss", f"{offset:.9f}"]
    duration = f"{float(count / rate):.9f}"
    trimmed = start != 0 or (s.get("nb_frames") and int(s["nb_frames"]) != count)
    if not s.get("nb_frames") and s.get("duration"):
        trimmed = trimmed or abs(float(s["duration"]) * float(rate) - count) > 0.5
    if trimmed:
        # Limit the source audio input only. Nuke's intermediate movie may
        # still have a different duration until its timestamps are corrected.
        args += ["-t", duration]
    args += ["-i", src,
             "-map", "0:v:0", "-map", "1:a?", "-map_metadata", "1",
             "-map_metadata:s:v:0", f"1:s:{s['index']}", "-map_chapters", "-1"]
    if trimmed:
        for i, audio in enumerate(t for t in info["streams"] if t["codec_type"] == "audio"):
            args += [f"-c:a:{i}", audio["codec_name"]]
            if audio.get("bit_rate") and not audio["codec_name"].startswith("pcm_"):
                args += [f"-b:a:{i}", audio["bit_rate"]]
    else:
        args += ["-c:a", "copy"]
    args += ["-c:v", "copy"] if native_write else encode_options(s)
    filters = []
    if native_write and Fraction(intermediate["avg_frame_rate"]) != rate:
        old_rate = fps(intermediate)
        # Convert presentation and decode timestamps to frame indices separately
        # so stream copy also preserves H.264 B-frame presentation order.
        scale = f"*TB*{old_rate.numerator}/{old_rate.denominator}"
        ticks = rate.denominator
        filters.append(f"setts=time_base=1/{rate.numerator}:"
                       f"pts=round(PTS{scale})*{ticks}:dts=round(DTS{scale})*{ticks}:duration={ticks}")
        args += ["-r:v", str(rate)]
        if dest.suffix.lower() in (".mov", ".mp4", ".m4v"):
            args += ["-video_track_timescale", rate.numerator]
    if native_write and s["codec_name"] == "h264":
        # MOV tags alone do not override H.264 VUI fields emitted by Nuke.
        values = {"bt709": 1, "bt470m": 4, "bt470bg": 5, "smpte170m": 6,
                  "smpte240m": 7, "bt2020": 9, "bt2020nc": 9,
                  "smpte2084": 16, "arib-std-b67": 18, "iec61966-2-1": 13}
        vui = [f"{name}={values[s[key]]}" for key, name in
               (("color_space", "matrix_coefficients"), ("color_transfer", "transfer_characteristics"),
                ("color_primaries", "colour_primaries")) if s.get(key) in values]
        if vui:
            filters.append("h264_metadata=" + ":".join(vui))
    if filters:
        args += ["-bsf:v", ",".join(filters)]
    for key, flag in zip(COLOR, COLOR_ARGS):
        if s.get(key) not in (None, "unknown", "reserved"):
            args += [flag, s[key]]
    if dest.suffix.lower() in (".mov", ".mp4", ".m4v"):
        tag = s.get("codec_tag_string", "")
        if len(tag) == 4 and tag.isprintable():
            args += ["-tag:v", tag]
        args += ["-f", "mov" if dest.suffix.lower() == ".mov" else "mp4",
                 "-movflags", "+write_colr+use_metadata_tags"]
    source_tc = s.get("tags", {}).get("timecode") or info["format"].get("tags", {}).get("timecode")
    if source_tc:
        tc = advance_timecode(source_tc, start, rate) if start else source_tc
        args += ["-timecode", tc]
    elif dest.suffix.lower() in (".mov", ".mp4", ".m4v"):
        args += ["-write_tmcd", "0"]
    run("ffmpeg", [*args, dest])


def advance_timecode(value, delta, rate):
    import re
    match = re.fullmatch(r"(\d\d):(\d\d):(\d\d)([:;])(\d{2,3})", value)
    if not match:
        raise ValueError("无法解析源时间码 " + value)
    h, m, s, sep, f = match.groups()
    nominal = round(rate)
    minutes = int(h) * 60 + int(m)
    drop = round(nominal * 0.0666667) if sep == ";" else 0
    frames = (minutes * 60 + int(s)) * nominal + int(f) + delta
    frames -= drop * (minutes - minutes // 10)
    if drop:
        blocks, remainder = divmod(frames, nominal * 600 - drop * 9)
        frames += drop * (blocks * 9 + max(0, (remainder - drop) // (nominal * 60 - drop)))
    seconds, f = divmod(frames, nominal)
    minutes, s = divmod(seconds, 60)
    h, m = divmod(minutes, 60)
    width = len(match[5])
    return f"{h % 24:02}:{m:02}:{s:02}{sep}{f:0{width}d}"


def verify(src_info, dest, count):
    out = inspect(dest)
    a, b = video(src_info), video(out)
    checks = ["codec_name", "width", "height", "pix_fmt", "profile", *COLOR]
    if dest.suffix.lower() in (".mov", ".mp4", ".m4v"):
        checks.append("codec_tag_string")
    for key in checks:
        if a.get(key) not in (None, "unknown", "reserved") and a[key] != b.get(key):
            raise ValueError(f"输出规格不匹配：{key}，源为 {a[key]}，输出为 {b.get(key)}。")
    def aspect(stream):
        value = stream.get("sample_aspect_ratio")
        return Fraction(value.replace(":", "/")) if value and value not in ("N/A", "0:1") else 1
    if aspect(a) != aspect(b):
        raise ValueError("成片像素宽高比与素材不一致。")
    if Fraction(b["avg_frame_rate"]) != fps(a):
        raise ValueError(f"成片帧率 {b['avg_frame_rate']} 与素材帧率 {fps(a)} 不一致。")
    frames = b.get("nb_frames")
    if not frames:
        frames = run("ffprobe", ["-v", "error", "-select_streams", "v:0", "-count_packets",
                                 "-show_entries", "stream=nb_read_packets", "-of", "csv=p=0", dest])
    if int(frames) != count:
        raise ValueError("成片帧数与 Read 范围不一致。")
    def audio(info):
        return [(s["codec_name"], s.get("channels"), s.get("sample_rate"))
                for s in info["streams"] if s["codec_type"] == "audio"]
    if audio(src_info) != audio(out):
        raise ValueError("成片音轨与素材不一致。")
