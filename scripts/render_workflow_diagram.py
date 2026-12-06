"""Render README documentation assets; does not import or launch the application.

From the repository root: uv run --no-sync python scripts/render_workflow_diagram.py
Requires Pillow (a core project dependency). Outputs a GIF and static PNG.
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "assets"
WIDTH, HEIGHT = 1280, 820
INK = "#172c32"
MUTED = "#52666b"
TEAL = "#126b61"
BACKGROUND = "#f3f5ef"
STEPS = [
    ("Import records", "PDFs, scans, JSON / CSV", "Keep originals unchanged"),
    ("Extract fields", "Parser + optional local OCR / AI", "Check source quotations"),
    ("Match lines", "Exact IDs + reviewed mappings", "Optional ML suggestions"),
    ("Verify amounts", "Decimal arithmetic + policies", "No model controls the totals"),
    ("Investigate", "Optional local agent + search", "Read-only workspace evidence"),
    (
        "Validate claims",
        "Citation checks + optional reviewer",
        "Withhold unsupported claims",
    ),
    ("Human decision", "Inspect, correct, add evidence", "Explicit approval required"),
    ("Export approved", "JSON report / unsent email", "No sending or payment tools"),
]
POSITIONS = [(56 + 296 * i, 184) for i in range(4)] + [
    (56 + 296 * i, 418) for i in range(3, -1, -1)
]
DETAILS = [
    "Import only the files or watch folder you choose.",
    "Uncertain or unsupported extraction pauses for correction.",
    "A person accepts proposed matches; source identifiers are preserved.",
    "The same financial checks apply in every agent mode.",
    "Generation and local search have explicit call and time budgets.",
    "A second model opinion cannot override financial evidence.",
    "New evidence triggers fresh analysis and invalidates old approvals.",
    "Approval applies to the current report or draft revision only.",
]


def font(size, bold=False):
    candidates = [
        "/System/Library/Fonts/Helvetica.ttc",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "C:/Windows/Fonts/arial.ttf",
    ]
    for candidate in candidates:
        if Path(candidate).exists():
            index = 1 if bold and candidate.endswith("Helvetica.ttc") else 0
            return ImageFont.truetype(candidate, size, index=index)
    return ImageFont.load_default(size=size)


def arrow(draw, start, end):
    draw.line([start, end], fill="#b4c8bf", width=3)
    x, y = end
    if end[0] > start[0]:
        points = [(x, y), (x - 8, y - 5), (x - 8, y + 5)]
    elif end[0] < start[0]:
        points = [(x, y), (x + 8, y - 5), (x + 8, y + 5)]
    else:
        points = [(x, y), (x - 5, y - 8), (x + 5, y - 8)]
    draw.polygon(points, fill="#b4c8bf")


def render(active=None, pulse=0):
    image = Image.new("RGB", (WIDTH, HEIGHT), BACKGROUND)
    draw = ImageDraw.Draw(image)
    draw.text((56, 34), "BILLINGAGENTSLOCAL", fill=TEAL, font=font(18, True))
    draw.text(
        (56, 70),
        "From documents to a decision you can inspect.",
        fill=INK,
        font=font(36, True),
    )
    draw.text(
        (56, 124),
        "Next.js web UI + CLI. Local processing. Human approval.",
        fill=MUTED,
        font=font(23),
    )

    for i in range(7):
        x, y = POSITIONS[i]
        nx, ny = POSITIONS[i + 1]
        if y == ny:
            start = (x + 280, y + 82) if nx > x else (x, y + 82)
            end = (nx, ny + 82) if nx > x else (nx + 280, ny + 82)
        else:
            start, end = (x + 140, y + 164), (nx + 140, ny)
        arrow(draw, start, end)

    for i, ((title, line1, line2), (x, y)) in enumerate(zip(STEPS, POSITIONS)):
        selected = active == i
        fill = "#e0eee5" if selected else "#ffffff"
        outline = TEAL if selected else "#d4dfd7"
        if selected and i == 6:
            fill, outline = "#fff0cf", "#956315"
        draw.rounded_rectangle(
            (x, y, x + 280, y + 164),
            radius=14,
            fill=fill,
            outline=outline,
            width=3 if selected else 1,
        )
        draw.ellipse(
            (x + 18, y + 16, x + 50, y + 48), fill=outline if selected else TEAL
        )
        draw.text(
            (x + 28, y + 32), str(i + 1), fill="white", font=font(19, True), anchor="mm"
        )
        draw.text((x + 18, y + 60), title, fill=INK, font=font(25, True))
        draw.text((x + 18, y + 104), line1, fill=MUTED, font=font(16))
        draw.text((x + 18, y + 130), line2, fill=MUTED, font=font(16))
        if selected:
            left = x + 65
            draw.rounded_rectangle(
                (left, y + 28, left + 180, y + 34), radius=3, fill="#c4d7cc"
            )
            draw.rounded_rectangle(
                (left, y + 28, left + 45 * (pulse + 1), y + 34), radius=3, fill=outline
            )

    # The label on the return path makes the snake reading order explicit.
    draw.text((1190, 383), "CONTINUE", fill=MUTED, font=font(12), anchor="rm")
    draw.rounded_rectangle((56, 620, 1224, 724), radius=14, fill="#e4eae2")
    draw.text(
        (78, 637),
        "NEXT.JS APP ROUTER UI  /  FASTAPI  /  SHARED LOCAL ENGINE",
        fill=TEAL,
        font=font(16, True),
    )
    draw.text(
        (78, 666),
        "SQLite records + original files + resumable LangGraph checkpoints",
        fill=INK,
        font=font(22),
    )
    draw.text(
        (78, 697),
        "One shared inference adapter  /  Configurable budgets  /  Versioned evidence and approvals",
        fill=MUTED,
        font=font(17),
    )
    text = (
        DETAILS[active]
        if active is not None
        else "Correction loop: new records or edits trigger fresh checks and invalidate earlier approvals."
    )
    draw.text((56, 752), text, fill=INK, font=font(21))
    draw.text(
        (56, 790),
        "Workflow illustration — not live model output. Optional AI stages can be disabled.",
        fill=MUTED,
        font=font(16),
    )
    return image


def main():
    OUTPUT.mkdir(parents=True, exist_ok=True)
    render().save(OUTPUT / "engine-workflow.png", optimize=True)
    frames = []
    durations = []
    for step in range(8):
        for pulse in range(4):
            frames.append(render(step, pulse).quantize(colors=96))
            durations.append(400 if step == 6 else 220)
    # Finite loops allow the illustration to settle; the static image is linked too.
    frames[0].save(
        OUTPUT / "engine-workflow.gif",
        save_all=True,
        append_images=frames[1:],
        duration=durations,
        loop=2,
        disposal=2,
        optimize=True,
    )
    for name in ("engine-workflow.gif", "engine-workflow.png"):
        path = OUTPUT / name
        print(f"{path.relative_to(ROOT)} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
