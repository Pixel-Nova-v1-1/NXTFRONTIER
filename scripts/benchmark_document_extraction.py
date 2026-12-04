"""Empirical benchmark comparing offline RapidOCR vs NVIDIA Nemotron 3.5 Parse.

Tests:
1. Handwritten Machine Learning notebook image (project artifact mat_d74816600428_ml.jpeg)
2. Clean printed academic page
3. Handwritten notes excerpt (cropped handwritten region from ML notebook)
4. Mixed printed + handwritten page (printed study prompt + handwritten explanation crop)
5. Structured headings and bullet points page
6. Page with diagram and mathematical expressions

Computes CER, WER, paragraph preservation, heading recognition, reading-order accuracy,
processing latency (ms), and API failure counts.
"""

import asyncio
import io
import json
import os
import re
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv
from PIL import Image, ImageDraw, ImageFont

from services.document_extraction.nvidia_parser import (
    get_nvidia_parse_model,
    get_nvidia_parse_url,
    is_nvidia_parse_configured,
    nvidia_document_parser,
)
from services.document_extraction.router import extract_image_bytes_smart, run_offline_ocr_structured


def _levenshtein(seq_a: list[str] | str, seq_b: list[str] | str) -> int:
    n, m = len(seq_a), len(seq_b)
    if n == 0:
        return m
    if m == 0:
        return n
    prev = list(range(m + 1))
    for i in range(1, n + 1):
        curr = [i] + [0] * m
        ai = seq_a[i - 1]
        for j in range(1, m + 1):
            cost = 0 if ai == seq_b[j - 1] else 1
            curr[j] = min(prev[j] + 1, curr[j - 1] + 1, prev[j - 1] + cost)
        prev = curr
    return prev[m]


def _normalize_for_eval(text: str) -> str:
    # Strip markdown heading/emphasis escapes and normalize whitespace for fair text accuracy comparison
    cleaned = text.replace("\\*", "*")
    lines = [re.sub(r"^#{1,6}\s+", "", ln.strip()) for ln in cleaned.splitlines()]
    return re.sub(r"\s+", " ", " ".join(ln for ln in lines if ln)).strip()


def compute_cer(gt: str, pred: str) -> float:
    gt_n = _normalize_for_eval(gt).lower()
    pr_n = _normalize_for_eval(pred).lower()
    if not gt_n:
        return 0.0 if not pr_n else 1.0
    return round(_levenshtein(gt_n, pr_n) / len(gt_n), 4)


def compute_wer(gt: str, pred: str) -> float:
    gt_w = re.findall(r"[a-z0-9]+|[^\w\s]", _normalize_for_eval(gt).lower())
    pr_w = re.findall(r"[a-z0-9]+|[^\w\s]", _normalize_for_eval(pred).lower())
    if not gt_w:
        return 0.0 if not pr_w else 1.0
    return round(_levenshtein(gt_w, pr_w) / len(gt_w), 4)


def compute_paragraph_preservation(gt: str, pred: str) -> float:
    gt_paras = [p.strip() for p in re.split(r"\n\s*\n", gt.strip()) if p.strip()]
    pr_paras = [p.strip() for p in re.split(r"\n\s*\n", pred.strip()) if p.strip()]
    if not gt_paras:
        return 1.0
    if not pr_paras:
        return 0.0
    return round(min(len(gt_paras), len(pr_paras)) / max(len(gt_paras), len(pr_paras)), 4)


def compute_heading_recognition(gt_headings: list[str], pred_headings: list[str], pred_text: str) -> float:
    if not gt_headings:
        return 1.0
    hits = 0.0
    pred_low = pred_text.lower()
    struct_low = " ".join(h.lower() for h in pred_headings)
    for h in gt_headings:
        hl = h.lower()
        if hl in struct_low:
            hits += 1.0
        elif hl in pred_low:
            # Present in text, even if structural heading tag wasn't recognized
            hits += 0.5
    return round(hits / len(gt_headings), 4)


def compute_reading_order_accuracy(ordered_anchors: list[str], pred_text: str) -> float:
    if len(ordered_anchors) < 2:
        return 1.0
    low = _normalize_for_eval(pred_text).lower()
    positions: list[int] = []
    for anchor in ordered_anchors:
        pos = low.find(anchor.lower())
        if pos >= 0:
            positions.append(pos)
    if len(positions) < 2:
        return round(len(positions) / len(ordered_anchors), 4)
    concordant = 0
    total = 0
    for i in range(len(positions)):
        for j in range(i + 1, len(positions)):
            total += 1
            if positions[i] < positions[j]:
                concordant += 1
    found_ratio = len(positions) / len(ordered_anchors)
    order_ratio = concordant / total if total else 1.0
    return round(found_ratio * order_ratio, 4)


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        r"C:\Windows\Fonts\arialbd.ttf" if bold else r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\calibrib.ttf" if bold else r"C:\Windows\Fonts\calibri.ttf",
    ]
    for c in candidates:
        if os.path.exists(c):
            return ImageFont.truetype(c, size)
    return ImageFont.load_default()


def _to_png_bytes(img: Image.Image) -> bytes:
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def build_benchmark_cases(ml_image_path: Path) -> list[dict]:
    """Construct the 6 benchmark test cases with manually verified ground truth."""
    ml_bytes = ml_image_path.read_bytes()
    ml_img = Image.open(ml_image_path).convert("RGB")
    w, h = ml_img.size

    # Case 1: Full handwritten ML notebook page
    gt_ml_full = (
        "Introduction\n\n"
        "What is machine Learning?\n\n"
        "Machine learning is a branch of artificial intelligence that develops algorithms by "
        "learning the hidden patterns of the datasets used it to make predictions on new "
        "similar type data, without being explicitly programmed for each task.\n\n"
        "A Computer program which learns from experience is called a machine learning "
        "program or simply a learning program.\n\n"
        "Machine learning is used in many different applications, from image and speech "
        "recognition to natural language processing recommendation systems, fraud detection, "
        "portfolio optimization, automated risk and so on. Machine learning models are also "
        "used to power autonomous vehicles, drones and robots, making them more intelligent "
        "and adaptable to changing environments."
    )

    # Case 2: Clean printed academic page (crisp 26px/30px/36px typography with comfortable line spacing)
    f_title = _load_font(36, bold=True)
    f_h2 = _load_font(28, bold=True)
    f_body = _load_font(24, bold=False)

    img_printed = Image.new("RGB", (1100, 560), "white")
    dp = ImageDraw.Draw(img_printed)
    dp.text((50, 40), "Gradient Descent Optimization", fill="black", font=f_title)
    dp.text((50, 110), "Overview", fill="black", font=f_h2)
    dp.text(
        (50, 160),
        "Gradient descent is an iterative first-order optimization algorithm\n"
        "used to find a local minimum of a differentiable loss function.",
        fill="black",
        font=f_body,
        spacing=10,
    )
    dp.text((50, 275), "Key Hyperparameters", fill="black", font=f_h2)
    dp.text(
        (50, 325),
        "The learning rate controls the step size taken in the opposite\n"
        "direction of the gradient during each parameter update.",
        fill="black",
        font=f_body,
        spacing=10,
    )
    gt_printed = (
        "Gradient Descent Optimization\n\n"
        "Overview\n\n"
        "Gradient descent is an iterative first-order optimization algorithm used to find a local minimum of a differentiable loss function.\n\n"
        "Key Hyperparameters\n\n"
        "The learning rate controls the step size taken in the opposite direction of the gradient during each parameter update."
    )

    # Case 3: Handwritten notes excerpt (crop paragraphs 1 & 2 from real notebook image)
    crop_hw = ml_img.crop((0, int(h * 0.23), w, int(h * 0.60)))
    gt_hw_crop = (
        "What is machine Learning?\n\n"
        "Machine learning is a branch of artificial intelligence that develops algorithms by "
        "learning the hidden patterns of the datasets used it to make predictions on new "
        "similar type data, without being explicitly programmed for each task.\n\n"
        "A Computer program which learns from experience is called a machine learning "
        "program or simply a learning program."
    )

    # Case 4: Mixed printed + handwritten page
    hw_para2 = ml_img.crop((int(w * 0.05), int(h * 0.475), int(w * 0.99), int(h * 0.60)))
    img_mixed = Image.new("RGB", (max(900, hw_para2.width + 80), 420), "white")
    dm = ImageDraw.Draw(img_mixed)
    dm.text((40, 30), "Student Worksheet: Core Definition", fill="black", font=f_title)
    dm.text((40, 85), "Printed Prompt: Define a learning program in your own words.", fill="black", font=f_body)
    dm.text((40, 130), "Handwritten Student Response:", fill="black", font=f_h2)
    img_mixed.paste(hw_para2, (40, 175))
    gt_mixed = (
        "Student Worksheet: Core Definition\n\n"
        "Printed Prompt: Define a learning program in your own words.\n\n"
        "Handwritten Student Response:\n\n"
        "A Computer program which learns from experience is called a machine learning program or simply a learning program."
    )

    # Case 5: Headings and bullet points
    img_bullets = Image.new("RGB", (900, 520), "white")
    db = ImageDraw.Draw(img_bullets)
    db.text((50, 35), "Types of Machine Learning", fill="black", font=f_title)
    db.text((50, 95), "Core Paradigms", fill="black", font=f_h2)
    bullets = [
        "- Supervised Learning: Trains on labeled input-output pairs.",
        "- Unsupervised Learning: Discovers hidden clusters without labels.",
        "- Reinforcement Learning: Learns policies from environment rewards.",
    ]
    y = 140
    for b in bullets:
        db.text((65, y), b, fill="black", font=f_body)
        y += 45
    db.text((50, 300), "Evaluation Metrics", fill="black", font=f_h2)
    db.text((65, 345), "1. Accuracy and F1-Score for classification tasks.", fill="black", font=f_body)
    db.text((65, 390), "2. Mean Squared Error for continuous regression.", fill="black", font=f_body)
    gt_bullets = (
        "Types of Machine Learning\n\n"
        "Core Paradigms\n\n"
        "- Supervised Learning: Trains on labeled input-output pairs.\n\n"
        "- Unsupervised Learning: Discovers hidden clusters without labels.\n\n"
        "- Reinforcement Learning: Learns policies from environment rewards.\n\n"
        "Evaluation Metrics\n\n"
        "1. Accuracy and F1-Score for classification tasks.\n\n"
        "2. Mean Squared Error for continuous regression."
    )

    # Case 6: Diagram + mathematical expressions
    img_diagram = Image.new("RGB", (940, 560), "white")
    dd = ImageDraw.Draw(img_diagram)
    dd.text((40, 30), "Neural Network Forward Pass", fill="black", font=f_title)
    # Draw simple block diagram: [Input x] -> [Linear z = Wx + b] -> [Activation a = sigma(z)]
    dd.rectangle([50, 120, 230, 195], outline="black", width=3)
    dd.text((85, 145), "Input x", fill="black", font=f_body)
    dd.line([230, 158, 300, 158], fill="black", width=3)
    dd.rectangle([300, 120, 540, 195], outline="black", width=3)
    dd.text((325, 145), "Linear: z = Wx + b", fill="black", font=f_body)
    dd.line([540, 158, 610, 158], fill="black", width=3)
    dd.rectangle([610, 120, 880, 195], outline="black", width=3)
    dd.text((630, 145), "Output: a = sigma(z)", fill="black", font=f_body)

    dd.text((40, 250), "Loss Objective", fill="black", font=f_h2)
    dd.text((40, 295), "L(y, y_hat) = -(y * log(y_hat) + (1 - y) * log(1 - y_hat))", fill="black", font=f_body)
    dd.text((40, 345), "Gradient Update Rule: theta := theta - alpha * grad(L)", fill="black", font=f_body)
    gt_diagram = (
        "Neural Network Forward Pass\n\n"
        "Input x Linear: z = Wx + b Output: a = sigma(z)\n\n"
        "Loss Objective\n\n"
        "L(y, y_hat) = -(y * log(y_hat) + (1 - y) * log(1 - y_hat))\n\n"
        "Gradient Update Rule: theta := theta - alpha * grad(L)"
    )

    return [
        {
            "id": "handwritten_ml_notebook_full",
            "category": "handwritten_notes",
            "description": "Project handwritten ML notebook page (mat_d74816600428_ml.jpeg)",
            "image_bytes": ml_bytes,
            "filename": ml_image_path.name,
            "ground_truth": gt_ml_full,
            "headings": ["Introduction", "What is machine Learning?"],
            "anchors": ["Introduction", "What is machine Learning", "branch of artificial intelligence", "Computer program which learns", "autonomous vehicles"],
        },
        {
            "id": "clean_printed_page",
            "category": "clean_printed",
            "description": "Clean printed academic page (Gradient Descent)",
            "image_bytes": _to_png_bytes(img_printed),
            "filename": "printed_gd.png",
            "ground_truth": gt_printed,
            "headings": ["Gradient Descent Optimization", "Overview", "Key Hyperparameters"],
            "anchors": ["Gradient Descent Optimization", "Overview", "iterative first-order", "Key Hyperparameters", "learning rate controls"],
        },
        {
            "id": "handwritten_notes_excerpt",
            "category": "handwritten_notes",
            "description": "Cropped handwritten ML notes (subheading + 2 paragraphs)",
            "image_bytes": _to_png_bytes(crop_hw),
            "filename": "handwritten_crop.png",
            "ground_truth": gt_hw_crop,
            "headings": ["What is machine Learning?"],
            "anchors": ["What is machine Learning", "hidden patterns of the datasets", "explicitly programmed", "Computer program which learns"],
        },
        {
            "id": "mixed_printed_and_handwritten",
            "category": "mixed_content",
            "description": "Mixed printed prompt + real handwritten student response",
            "image_bytes": _to_png_bytes(img_mixed),
            "filename": "mixed_worksheet.png",
            "ground_truth": gt_mixed,
            "headings": ["Student Worksheet: Core Definition", "Handwritten Student Response:"],
            "anchors": ["Student Worksheet", "Printed Prompt", "Handwritten Student Response", "learns from experience"],
        },
        {
            "id": "headings_and_bullet_points",
            "category": "structured_lists",
            "description": "Page with headings, bullet points, and numbered list",
            "image_bytes": _to_png_bytes(img_bullets),
            "filename": "headings_bullets.png",
            "ground_truth": gt_bullets,
            "headings": ["Types of Machine Learning", "Core Paradigms", "Evaluation Metrics"],
            "anchors": ["Types of Machine Learning", "Supervised Learning", "Unsupervised Learning", "Reinforcement Learning", "Evaluation Metrics", "Mean Squared Error"],
        },
        {
            "id": "diagram_and_math_expressions",
            "category": "diagram_and_math",
            "description": "Page with labeled neural forward-pass diagram and math equations",
            "image_bytes": _to_png_bytes(img_diagram),
            "filename": "diagram_math.png",
            "ground_truth": gt_diagram,
            "headings": ["Neural Network Forward Pass", "Loss Objective"],
            "anchors": ["Neural Network Forward Pass", "Input x", "Linear", "Output", "Loss Objective", "Gradient Update Rule"],
        },
    ]


@dataclass
class EngineEval:
    engine: str
    cer: float
    wer: float
    paragraph_preservation: float
    heading_recognition: float
    reading_order_accuracy: float
    latency_ms: int
    api_failures: int
    quality_passed: bool
    flagged_for_review: bool
    mean_confidence: Optional[float]
    extracted_text: str
    error: Optional[str] = None


async def run_benchmark() -> dict:
    load_dotenv(".env")
    ml_path = Path("data/uploads/mat_d74816600428_ml.jpeg")
    if not ml_path.exists():
        raise FileNotFoundError(f"Missing ML notebook image at {ml_path}")

    cases = build_benchmark_cases(ml_path)
    results: list[dict] = []

    for case in cases:
        # 1. Offline OCR evaluation
        off_page = run_offline_ocr_structured(
            case["image_bytes"],
            page_number=1,
            document_id=case["id"],
        )
        off_eval = EngineEval(
            engine="offline_rapidocr",
            cer=compute_cer(case["ground_truth"], off_page.normalized_text),
            wer=compute_wer(case["ground_truth"], off_page.normalized_text),
            paragraph_preservation=compute_paragraph_preservation(case["ground_truth"], off_page.normalized_text),
            heading_recognition=compute_heading_recognition(case["headings"], off_page.heading_hierarchy, off_page.normalized_text),
            reading_order_accuracy=compute_reading_order_accuracy(case["anchors"], off_page.normalized_text),
            latency_ms=off_page.latency_ms,
            api_failures=0,
            quality_passed=off_page.quality.passed,
            flagged_for_review=off_page.quality.flagged_for_review,
            mean_confidence=off_page.quality.mean_confidence,
            extracted_text=off_page.normalized_text,
        )

        # 2. Smart router decision check (auto mode)
        smart_page, smart_warns = await extract_image_bytes_smart(
            case["image_bytes"],
            page_number=1,
            document_id=case["id"],
            filename=case["filename"],
            mode="auto",
        )

        # 3. Direct NVIDIA Nemotron 3.5 Parse evaluation (bypassing cache to measure real API latency)
        nv_eval: Optional[EngineEval] = None
        if is_nvidia_parse_configured():
            try:
                nv_page = await nvidia_document_parser.parse_image(
                    case["image_bytes"],
                    page_number=1,
                    document_id=case["id"],
                    filename=case["filename"],
                    routing_reason="benchmark_direct",
                    use_cache=False,
                )
                nv_eval = EngineEval(
                    engine="nvidia_nemotron_3_5_parse",
                    cer=compute_cer(case["ground_truth"], nv_page.normalized_text),
                    wer=compute_wer(case["ground_truth"], nv_page.normalized_text),
                    paragraph_preservation=compute_paragraph_preservation(case["ground_truth"], nv_page.normalized_text),
                    heading_recognition=compute_heading_recognition(case["headings"], nv_page.heading_hierarchy, nv_page.normalized_text),
                    reading_order_accuracy=compute_reading_order_accuracy(case["anchors"], nv_page.normalized_text),
                    latency_ms=nv_page.latency_ms,
                    api_failures=0,
                    quality_passed=nv_page.quality.passed,
                    flagged_for_review=nv_page.quality.flagged_for_review,
                    mean_confidence=nv_page.quality.mean_confidence,
                    extracted_text=nv_page.normalized_text,
                )
            except Exception as exc:
                nv_eval = EngineEval(
                    engine="nvidia_nemotron_3_5_parse",
                    cer=1.0,
                    wer=1.0,
                    paragraph_preservation=0.0,
                    heading_recognition=0.0,
                    reading_order_accuracy=0.0,
                    latency_ms=0,
                    api_failures=1,
                    quality_passed=False,
                    flagged_for_review=True,
                    mean_confidence=None,
                    extracted_text="",
                    error=str(exc),
                )

        results.append(
            {
                "case_id": case["id"],
                "category": case["category"],
                "description": case["description"],
                "auto_router_selected": smart_page.extractor_used,
                "auto_router_reason": smart_page.routing_reason,
                "auto_router_warnings": smart_warns,
                "offline_ocr": asdict(off_eval),
                "nvidia_parse": asdict(nv_eval) if nv_eval else None,
            }
        )

    summary = {
        "model": get_nvidia_parse_model(),
        "endpoint": get_nvidia_parse_url(),
        "nvidia_configured": is_nvidia_parse_configured(),
        "cases": results,
    }
    out_path = Path("services/document_extraction/benchmark_results.json")
    out_path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    return summary


if __name__ == "__main__":
    data = asyncio.run(run_benchmark())
    for item in data["cases"]:
        off = item["offline_ocr"]
        nv = item["nvidia_parse"]
        print(f"\n=== {item['case_id']} ({item['category']}) | auto={item['auto_router_selected']} ({item['auto_router_reason']}) ===")
        print(
            f"  Offline OCR : CER={off['cer']:.4f} WER={off['wer']:.4f} Para={off['paragraph_preservation']:.2f} "
            f"Head={off['heading_recognition']:.2f} Order={off['reading_order_accuracy']:.2f} Time={off['latency_ms']}ms"
        )
        if nv:
            print(
                f"  NVIDIA Parse: CER={nv['cer']:.4f} WER={nv['wer']:.4f} Para={nv['paragraph_preservation']:.2f} "
                f"Head={nv['heading_recognition']:.2f} Order={nv['reading_order_accuracy']:.2f} Time={nv['latency_ms']}ms Fail={nv['api_failures']}"
            )
