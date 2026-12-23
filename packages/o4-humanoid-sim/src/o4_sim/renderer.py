"""Offscreen MuJoCo renderer and 2x2 showcase contact-sheet builder."""

from __future__ import annotations

import os
from pathlib import Path

import mujoco
from PIL import Image, ImageDraw, ImageFont


def render_camera_image(
    model: mujoco.MjModel,
    data: mujoco.MjData,
    camera: str,
    width: int = 640,
    height: int = 480,
) -> Image.Image:
    """Render a single RGB frame from a named MuJoCo camera using EGL/OSMesa."""
    if not os.environ.get("MUJOCO_GL"):
        os.environ["MUJOCO_GL"] = "egl"
    renderer = mujoco.Renderer(model, height=height, width=width)
    try:
        renderer.update_scene(data, camera=camera)
        pixels = renderer.render()
        return Image.fromarray(pixels)
    finally:
        renderer.close()


def render_tracking_camera_image(
    model: mujoco.MjModel,
    data: mujoco.MjData,
    *,
    distance: float = 2.6,
    azimuth: float = 90.0,
    elevation: float = -10.0,
    lookat_z: float = 0.68,
    width: int = 640,
    height: int = 480,
) -> Image.Image:
    """Render a free camera tracking the robot's X/Y position (ideal for multi-meter walks)."""
    if not os.environ.get("MUJOCO_GL"):
        os.environ["MUJOCO_GL"] = "egl"
    cam = mujoco.MjvCamera()
    mujoco.mjv_defaultCamera(cam)
    cam.lookat[:] = [float(data.qpos[0]), float(data.qpos[1]), float(lookat_z)]
    cam.distance = float(distance)
    cam.azimuth = float(azimuth)
    cam.elevation = float(elevation)
    renderer = mujoco.Renderer(model, height=height, width=width)
    try:
        renderer.update_scene(data, camera=cam)
        pixels = renderer.render()
        return Image.fromarray(pixels)
    finally:
        renderer.close()


def compose_showcase_sheet(frames: list[tuple[str, Image.Image]], out_path: Path) -> Path:
    """Compose up to 4 labeled frames into a clean 2x2 studio contact sheet."""
    if not frames:
        raise ValueError("Aucune image à assembler.")
    cell_w, cell_h = frames[0][1].size
    header_h = 34
    cols = 2
    rows = (len(frames) + 1) // 2
    sheet = Image.new("RGB", (cols * cell_w, rows * (cell_h + header_h)), (14, 18, 24))
    draw = ImageDraw.Draw(sheet)
    font = ImageFont.load_default()

    for idx, (label, img) in enumerate(frames):
        col = idx % cols
        row = idx // cols
        x0 = col * cell_w
        y0 = row * (cell_h + header_h)
        draw.rectangle([x0, y0, x0 + cell_w, y0 + header_h], fill=(20, 26, 35))
        draw.text((x0 + 12, y0 + 11), label, fill=(0, 217, 255), font=font)
        resized = img if img.size == (cell_w, cell_h) else img.resize((cell_w, cell_h))
        sheet.paste(resized, (x0, y0 + header_h))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out_path)
    return out_path
