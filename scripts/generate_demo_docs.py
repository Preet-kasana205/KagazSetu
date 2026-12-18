"""Generate 4 synthetic, zero-real-PII Indian demo document PNGs for KagazSetu testing."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, PngImagePlugin

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.ai.extractor import DEMO_PROFILES  # noqa: E402

OUT_DIR = Path(__file__).resolve().parent.parent / "sample_data"


def _make_card(filename: str, title: str, header_color: tuple[int, int, int], lines: list[str], meta: dict) -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (900, 540), color=(252, 253, 250))
    draw = ImageDraw.Draw(img)

    # Top banner
    draw.rectangle([(0, 0), (900, 88)], fill=header_color)
    draw.text((28, 28), title, fill=(255, 255, 255))

    # Border & synthetic watermark
    draw.rectangle([(12, 12), (888, 528)], outline=(180, 195, 185), width=2)
    draw.text((28, 495), "SYNTHETIC DEMO DOCUMENT — ZERO REAL PII — FOR KAGAZSETU TESTING ONLY", fill=(180, 40, 40))

    y = 120
    for line in lines:
        draw.text((36, y), line, fill=(25, 35, 30))
        y += 44

    pnginfo = PngImagePlugin.PngInfo()
    pnginfo.add_text("kagazsetu_mock_json", json.dumps(meta, ensure_ascii=False))
    img.save(OUT_DIR / filename, format="PNG", pnginfo=pnginfo)


def main() -> None:
    _make_card(
        "demo_aadhaar.png",
        "SYNTHETIC AADHAAR CARD (DEMO)",
        (27, 107, 58),
        [
            "Name: Ram Kumar Yadav",
            "Father's Name: Shyamlal Yadav",
            "Year of Birth: 1978 | Gender: Male",
            "Address: Village Cholapur, Varanasi, Uttar Pradesh - 221101",
            "Masked Aadhaar: XXXX-XXXX-4821",
        ],
        DEMO_PROFILES["aadhaar"],
    )
    _make_card(
        "demo_ration_card.png",
        "SYNTHETIC NFSA RATION CARD (UP DEMO)",
        (180, 83, 9),
        [
            "Head of Family: Ramkumar Jadav",
            "Father's Name: Syamlal Yadav",
            "District: Varanasi | State: Uttar Pradesh",
            "Category: PHH (Priority Household)",
            "Masked Ration Card No: XXXX9012",
        ],
        DEMO_PROFILES["ration_card"],
    )
    _make_card(
        "demo_bank_passbook.png",
        "SYNTHETIC BANK PASSBOOK (MERGED PSU DEMO)",
        (30, 64, 175),
        [
            "Bank: Allahabad Bank (Merged -> Indian Bank)",
            "Account Holder: Ram K Yadav",
            "Father's Name: Shyam Lal Yadav",
            "Masked Account No: XXXX7734",
            "IFSC Code: ALLA0210456 (Legacy Pre-Merger IFSC)",
            "District: Varanasi, UP",
        ],
        DEMO_PROFILES["bank_passbook"],
    )
    _make_card(
        "demo_khatauni.png",
        "SYNTHETIC KHATAUNI / BHULEKH EXTRACT (UP DEMO)",
        (91, 33, 182),
        [
            "Khatedar Name (Devanagari): Ramkumar Yadav (रामकुमार यादव)",
            "Father's Name: Shyamlal Yadav (श्यामलाल यादव)",
            "District: Varanasi | State: Uttar Pradesh",
            "Khata No: 00142 | Khasra No: 418/2",
            "Recorded Land Area: 2 Bigha 5 Biswa (Pucca Bigha UP)",
        ],
        DEMO_PROFILES["khatauni"],
    )
    print(f"Generated 4 synthetic demo documents in {OUT_DIR}")


if __name__ == "__main__":
    main()
