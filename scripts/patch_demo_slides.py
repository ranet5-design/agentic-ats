"""Re-render the title/closing slides of the demo video (e.g. after a team-detail change) without re-recording.

Renders the intro and outro slides from record_demo.SCENES at 1280x720 and overlays them on the existing video for
exactly the time ranges those scenes occupied; audio and subtitles are copied unchanged.
    python scripts/patch_demo_slides.py
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import record_demo as rd  # noqa: E402

DEMO = ROOT / "docs" / "demo" / "Agentic_ATS_Demo.mp4"
RANGES = {"intro": (0.0, 38.2), "outro": (407.0, 10_000.0)}  # from the recording log


def main():
    from playwright.sync_api import sync_playwright
    import imageio_ffmpeg
    work = rd.WORK
    work.mkdir(parents=True, exist_ok=True)
    shots = {}
    with sync_playwright() as pw:
        try:
            br = pw.chromium.launch(channel="msedge")
        except Exception:
            br = pw.chromium.launch(channel="chrome")
        page = br.new_page(viewport={"width": 1280, "height": 720})
        for s in rd.SCENES:
            if s["id"] in RANGES:
                page.set_content(rd.slide(s["slide"], s.get("sub", ""), s.get("bullets", ()), s.get("foot", "")))
                page.wait_for_timeout(300)
                shots[s["id"]] = work / f"slide_{s['id']}.png"
                page.screenshot(path=str(shots[s["id"]]))
        br.close()
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    src = work / "demo_before_patch.mp4"
    shutil.copyfile(DEMO, src)
    (a0, a1), (b0, b1) = RANGES["intro"], RANGES["outro"]
    fc = (f"[0:v][1:v]overlay=0:0:enable='between(t,{a0},{a1})'[v1];"
          f"[v1][2:v]overlay=0:0:enable='between(t,{b0},{b1})'[v]")
    cmd = [ff, "-y", "-i", str(src), "-loop", "1", "-i", str(shots["intro"]), "-loop", "1", "-i", str(shots["outro"]),
           "-filter_complex", fc, "-map", "[v]", "-map", "0:a", "-map", "0:s", "-c:v", "libx264", "-preset", "medium",
           "-crf", "23", "-pix_fmt", "yuv420p", "-r", "25", "-c:a", "copy", "-c:s", "copy", "-shortest",
           "-movflags", "+faststart", str(DEMO)]
    subprocess.run(cmd, check=True, capture_output=True)
    print("patched", DEMO, f"{DEMO.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
