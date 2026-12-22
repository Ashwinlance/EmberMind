"""Backup video storyboard (scripts/make_video.py): labels on every frame, honest captions. No PNG export
here (that needs Chrome); the storyboard is the part that decides what the clip shows."""
import importlib.util
from pathlib import Path

from fireline.grid import synthetic_nilgiris


def _make_video():
    p = Path(__file__).resolve().parents[1] / "scripts" / "make_video.py"
    spec = importlib.util.spec_from_file_location("make_video", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_storyboard_labels_every_frame_and_ends_with_the_result():
    mv = _make_video()
    g = synthetic_nilgiris()
    shots, poster, case = mv.storyboard(g, "steady", seed=0, quick=True, w=640, h=360)
    assert case == "steady" and len(shots) > 5
    for fig, n in shots:
        texts = [a.text for a in fig.layout.annotations]
        assert n >= 1
        assert "SIMULATED" in texts                                   # watermark on every frame
        assert any("ASSUMED" in t for t in texts)                     # synthetic grid: data line says so
        assert "://" not in fig.to_json()                             # offline: no CDN or tiles
    cap = " ".join(a.text for a in shots[poster][0].layout.annotations)
    assert "wind turns" in cap and "fails" in cap and "fire B" in cap           # the disruption is spelled out
    assert shots[-1][0].data[0].type == "bar"                          # end card: original vs adapted
    assert {d.type for d in shots[poster][0].data} >= {"mesh3d", "cone"}


def _fake_images(fail_on=None):
    """Stand-in for plotly.io.write_images (no Chrome): small solid PNGs; `fail_on` is never written."""
    import imageio.v2 as imageio
    import numpy as np

    def write(figs, files, width, height):
        for f in files:
            if not f.endswith(f"f{fail_on:04d}.png" if fail_on is not None else "\0"):
                imageio.imwrite(f, np.full((64, 64, 3), 128, np.uint8))
    return write


def test_failed_render_keeps_the_old_video_and_a_good_one_replaces_it(tmp_path, monkeypatch):
    import plotly.io as pio
    import pytest
    mv = _make_video()
    out = tmp_path / "clip.mp4"
    out.write_bytes(b"old good video")
    shots = [(None, 2)] * 5
    monkeypatch.setattr(pio, "write_images", _fake_images(fail_on=3))      # a frame lost mid-run
    with pytest.raises(RuntimeError, match="unchanged"):
        mv.render(shots, 0, out, 64, 64)
    assert out.read_bytes() == b"old good video" and not list(tmp_path.glob("*.part.mp4"))
    assert not list(tmp_path.glob(".frames_*"))                             # frames cleaned up
    monkeypatch.setattr(pio, "write_images", _fake_images())
    mv.render(shots, 0, out, 64, 64)
    assert out.stat().st_size > 1000 and (tmp_path / "poster.png").exists()
