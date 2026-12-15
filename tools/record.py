"""Produce a captioned walkthrough from real interactions in a local browser."""

import subprocess
from pathlib import Path

import imageio_ffmpeg
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "media" / "walkthrough.mp4"
TEMP = ROOT / ".tmp" / "video"


def record():
    OUT.parent.mkdir(exist_ok=True)
    TEMP.mkdir(parents=True, exist_ok=True)
    frames = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 1060}, offline=True,
                                reduced_motion="reduce")

        def load(path):
            page.goto((ROOT / path).as_uri())
            page.wait_for_selector("#miners .active")
            page.evaluate("""() => {
                const caption=document.createElement('div')
                caption.id='video_caption'
                caption.style.cssText='height:92px;padding:15px 4%;background:#006c61;color:#fff;display:flex;flex-direction:column;justify-content:center'
                document.body.prepend(caption)
            }""")

        def shot(seconds, text):
            page.evaluate("""([num,text]) => {
                const block=document.getElementById('video_caption')
                block.replaceChildren()
                const counter=document.createElement('div')
                counter.textContent='AXON REPLAY     /     BITTENSOR DEVELOPER TOOLS     /     '+num
                counter.style.cssText='font:14px Consolas,monospace;letter-spacing:2px;color:#bde4d8'
                const note=document.createElement('div')
                note.textContent=text
                note.style.cssText='font-size:24px;font-weight:600;margin-top:5px'
                block.append(counter,note)
            }""", [str(len(frames) + 1).zfill(2), text])
            path = TEMP / f"step{len(frames):02d}.png"
            page.screenshot(path=str(path))
            frames.append((path.name, seconds))

        load("index.html")
        page.get_by_text("Baseline 1200 ms").click()
        shot(6, "Can we cut a validator’s deadline to 550 ms without changing the leading miner?")
        shot(5, "Start with the same 24 synthetic rounds. UID 17 leads at 1,200 ms.")
        page.get_by_text("Candidate 550 ms").click()
        shot(7, "At 550 ms, UID 43 takes the lead. The change shifts 18% of the local weight distribution.")
        page.locator("#strip button").first.click()
        shot(7, "Round 1 explains the loss. UID 17 returned high quality at 834 ms, too late to score.")
        page.get_by_label("Inspect UID 43").click()
        shot(5, "UID 43 made all 24 deadlines. No miner had to answer twice.")
        page.get_by_label("Inspect UID 17").click()
        page.get_by_text("First pass 834 ms").click()
        page.locator("#strip button").first.click()
        shot(7, "834 ms is the earliest deadline preserving the leader with at most 5% drift.")
        page.locator("#plus").click()
        page.locator("#plus").click()
        shot(7, "At 900 ms, dropping any single round keeps the same leader. At 834 ms, one drop changed it.")
        load("examples/measured.html")
        shot(7, "The second trace uses real HTTPX timings from localhost. Service delays and rewards are simulated.")
        load("index.html")
        page.get_by_text("First pass 834 ms").click()
        shot(6, "Save the report with its input hash or run the same check in CI. No wallet is needed.")
        browser.close()
    playlist = TEMP / "timeline.txt"
    text = "".join(f"file '{name}'\nduration {seconds}\n" for name, seconds in frames)
    playlist.write_text(text + f"file '{frames[-1][0]}'\n", encoding="utf-8")
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-loglevel", "error", "-y", "-f", "concat",
                    "-safe", "1", "-i", str(playlist), "-vf", "fps=12", "-c:v", "libx264",
                    "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                    str(OUT)], check=True)
    reader = imageio_ffmpeg.read_frames(str(OUT))
    metadata = next(reader)
    next(reader)
    reader.close()
    print(metadata["duration"], metadata["size"], OUT.stat().st_size)


if __name__ == "__main__":
    record()
