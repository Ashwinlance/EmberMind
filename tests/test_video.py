"""Backup video storyboard (scripts/make_video.py): labels on every frame, honest captions. No filming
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
    b = mv.storyboard(g, "steady", seed=0, quick=True, h=360)
    F = b["frames"]
    assert b["case"] == "steady" and len(F) > 20 and "ASSUMED" in b["line"]        # synthetic grid: the data line says so
    page = mv.page(b, 640, 360)
    marks = page[:page.index("window.ACTS")]
    assert "SIMULATED" in marks and "ASSUMED" in marks and "illustrative" in marks  # drawn over every frame, never hidden
    assert "://" not in marks and "__" not in marks                                 # offline, and every blank filled in
    assert all(f["title"] and f["sub"] for f in F)
    cap = F[b["poster"]]["caption"]
    assert "wind turns" in cap and "fails" in cap and "fire B" in cap               # the disruption is spelled out
    assert [n for n, _ in F[-1]["bars"]][:2] == ["ORIGINAL", "ADAPTED"]             # end card: original vs adapted
    assert [r["title"] for r in b["acts"][1]["runs"]] == ["ORIGINAL strategy", "ADAPTED strategy"]
    for f in F:                                                                     # never past the end of the run
        assert 0 <= f["step"] <= max(len(r["steps"]) for r in b["acts"][f["act"]]["runs"]) - 1


def _fake_pictures(stop_at=None):
    """Stand-in for the Chrome that films the frames: small solid images; stops early at `stop_at`."""
    import io

    import numpy as np
    from PIL import Image

    async def pictures(board, folder, w, h):
        for i, _ in enumerate(board["frames"]):
            if i == stop_at:
                return
            buf = io.BytesIO()
            Image.fromarray(np.full((64, 64, 3), 128, np.uint8)).save(buf, "JPEG")
            yield buf.getvalue()
    return pictures


def test_failed_render_keeps_the_old_video_and_a_good_one_replaces_it(tmp_path, monkeypatch):
    import pytest
    mv = _make_video()
    out = tmp_path / "clip.mp4"
    out.write_bytes(b"old good video")
    board = dict(frames=[{}] * 10, poster=0)
    monkeypatch.setattr(mv, "pictures", _fake_pictures(stop_at=6))                  # Chrome died mid-run
    with pytest.raises(RuntimeError, match="unchanged"):
        mv.render(board, out, 64, 64)
    assert out.read_bytes() == b"old good video" and not list(tmp_path.glob("*.part.mp4"))
    assert not list(tmp_path.glob(".frames_*"))                                     # working files cleaned up
    monkeypatch.setattr(mv, "pictures", _fake_pictures())
    mv.render(board, out, 64, 64)
    assert out.stat().st_size > 1000 and (tmp_path / "poster.png").exists()
