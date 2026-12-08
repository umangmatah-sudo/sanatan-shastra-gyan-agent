"""
2.5D Depth-Parallax Renderer for Sanatan Shastra Gyan ($0 CPU-only).
Uses Depth-Anything-V2-Small ONNX via onnxruntime + OpenCV + FFmpeg rawvideo pipe
to turn static AI mythological paintings into smooth 3D parallax camera shots.
"""

import math
import subprocess
import urllib.request
from pathlib import Path
from typing import Optional

_DEPTH_MODEL_URL = (
    "https://huggingface.co/onnx-community/depth-anything-v2-small-ONNX/resolve/main/onnx/model.onnx"
)
_DEPTH_DATA_URL = (
    "https://huggingface.co/onnx-community/depth-anything-v2-small-ONNX/resolve/main/onnx/model.onnx_data"
)
_DEPTH_CACHE_DIR = Path.home() / ".cache" / "sanatan_models"
_DEPTH_CACHE_PATH = _DEPTH_CACHE_DIR / "model.onnx"
_DEPTH_DATA_PATH = _DEPTH_CACHE_DIR / "model.onnx_data"
_ORT_SESSION = None


def _get_depth_session():
    global _ORT_SESSION
    if _ORT_SESSION is not None:
        return _ORT_SESSION
    import onnxruntime as ort

    _DEPTH_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    if not _DEPTH_CACHE_PATH.exists() or _DEPTH_CACHE_PATH.stat().st_size < 100_000:
        req = urllib.request.Request(_DEPTH_MODEL_URL, headers={"User-Agent": "SanatanShastraGyan/1.0"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            _DEPTH_CACHE_PATH.write_bytes(resp.read())
    if not _DEPTH_DATA_PATH.exists() or _DEPTH_DATA_PATH.stat().st_size < 1_000_000:
        req = urllib.request.Request(_DEPTH_DATA_URL, headers={"User-Agent": "SanatanShastraGyan/1.0"})
        with urllib.request.urlopen(req, timeout=120) as resp:
            _DEPTH_DATA_PATH.write_bytes(resp.read())

    opts = ort.SessionOptions()
    opts.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    _ORT_SESSION = ort.InferenceSession(
        str(_DEPTH_CACHE_PATH), sess_options=opts, providers=["CPUExecutionProvider"]
    )
    return _ORT_SESSION


def render_25d_parallax_clip(
    image_path: Path,
    output_path: Path,
    width: int,
    height: int,
    duration: float,
    fps: int = 30,
    shot_idx: int = 0,
    ember_overlay_path: Optional[Path] = None,
) -> bool:
    """Render a 2.5D depth-parallax MP4 from a static image on CPU. Returns True on success."""
    try:
        import cv2
        import numpy as np
    except ImportError:
        return False

    try:
        sess = _get_depth_session()
        img_bgr = cv2.imread(str(image_path))
        if img_bgr is None:
            return False

        # Cover-fit source image to target (width x height) with slight 6% overscan margin
        ih, iw = img_bgr.shape[:2]
        scale = max(width / iw, height / ih) * 1.06
        rw, rh = int(round(iw * scale)), int(round(ih * scale))
        resized = cv2.resize(img_bgr, (rw, rh), interpolation=cv2.INTER_LANCZOS4)
        x0 = max(0, (rw - width) // 2)
        y0 = max(0, (rh - height) // 2)
        base_bgr = resized[y0 : y0 + height, x0 : x0 + width]
        base_rgb = cv2.cvtColor(base_bgr, cv2.COLOR_BGR2RGB)

        # Estimate depth at 518x518
        inp_img = cv2.resize(base_rgb, (518, 518), interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255.0
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)
        inp_tensor = np.transpose((inp_img - mean) / std, (2, 0, 1))[None, ...]

        depth_raw = sess.run(None, {sess.get_inputs()[0].name: inp_tensor})[0][0]
        depth_resized = cv2.resize(depth_raw, (width, height), interpolation=cv2.INTER_CUBIC)
        d_min, d_max = float(depth_resized.min()), float(depth_resized.max())
        depth = (depth_resized - d_min) / (d_max - d_min + 1e-8)
        depth = cv2.GaussianBlur(depth.astype(np.float32), (11, 11), 0)

        grid_x, grid_y = np.meshgrid(np.arange(width, dtype=np.float32), np.arange(height, dtype=np.float32))
        total_frames = max(1, int(round(duration * fps)))
        mode = shot_idx % 3
        max_shift = 22.0 if width >= 1920 else 16.0

        # Pipe raw RGB frames into FFmpeg (with optional ember blend & subtle vignette)
        if ember_overlay_path and ember_overlay_path.exists():
            cmd = [
                "ffmpeg", "-y",
                "-f", "rawvideo", "-vcodec", "rawvideo",
                "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps), "-i", "-",
                "-stream_loop", "-1", "-i", str(ember_overlay_path),
                "-filter_complex",
                "[0:v]eq=contrast=1.08:saturation=1.20,vignette=PI/5,format=gbrp[bg];"
                "[1:v]format=gbrp[emb];"
                "[bg][emb]blend=all_mode=screen:shortest=1,format=yuv420p[vout]",
                "-map", "[vout]", "-an", "-c:v", "libx264", "-preset", "fast",
                "-crf", "20", "-r", str(fps), "-t", f"{duration:.3f}", str(output_path),
            ]
        else:
            cmd = [
                "ffmpeg", "-y",
                "-f", "rawvideo", "-vcodec", "rawvideo",
                "-s", f"{width}x{height}", "-pix_fmt", "rgb24", "-r", str(fps), "-i", "-",
                "-vf", "eq=contrast=1.08:saturation=1.20,vignette=PI/5,format=yuv420p",
                "-an", "-c:v", "libx264", "-preset", "fast",
                "-crf", "20", "-r", str(fps), "-t", f"{duration:.3f}", str(output_path),
            ]

        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        assert proc.stdin is not None
        try:
            centered_depth = depth - 0.35
            for f_idx in range(total_frames):
                t = f_idx / max(1, total_frames - 1)
                ease = 0.5 - 0.5 * math.cos(math.pi * t)
                if mode == 0:
                    sx = (ease - 0.5) * 2.0 * max_shift
                    sy = math.sin(t * math.pi) * (max_shift * 0.25)
                elif mode == 1:
                    sx = math.sin(t * math.pi) * (max_shift * 0.30)
                    sy = (0.5 - ease) * 2.0 * (max_shift * 0.75)
                else:
                    # Subtle dolly-in zoom + parallax sway
                    sx = math.sin(t * 2.0 * math.pi) * (max_shift * 0.45)
                    sy = (ease - 0.5) * (max_shift * 0.45)

                map_x = grid_x + centered_depth * sx
                map_y = grid_y + centered_depth * sy
                frame = cv2.remap(
                    base_rgb, map_x, map_y,
                    interpolation=cv2.INTER_LINEAR,
                    borderMode=cv2.BORDER_REFLECT_101,
                )
                proc.stdin.write(frame.tobytes())
        finally:
            proc.stdin.close()
            ret = proc.wait()

        return ret == 0 and output_path.exists() and output_path.stat().st_size > 10_000
    except Exception as exc:
        print(f"[info] 2.5D parallax skipped ({exc}); using FFmpeg zoompan.")
        return False
