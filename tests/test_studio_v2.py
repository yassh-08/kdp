"""Comprehensive unit & integration tests for Amazon KDP Studio v2.1 Blueprint."""

from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import pikepdf
import pytest
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import budget  # noqa: E402
import check_publish_ready  # noqa: E402
import colab_router  # noqa: E402
import kdp_pipeline  # noqa: E402
import qa_gate  # noqa: E402
from pipeline.build_cover import build_cover_pdf  # noqa: E402
from pipeline.kdp_specs import cover_dimensions_in  # noqa: E402


def _make_png(path: Path, size: tuple[int, int] = (1200, 1200), color=(255, 255, 255)) -> None:
    im = Image.new("RGB", size, color)
    d = ImageDraw.Draw(im)
    m = max(12, min(size) // 7)
    r = max(8, m // 3)
    w_line = max(4, min(size) // 80)
    d.rounded_rectangle([m, m, size[0] - m, size[1] - m], radius=r, outline=(0, 0, 0), width=w_line)
    er = max(20, min(size) // 6)
    cx, cy = size[0] // 2, size[1] // 2
    d.ellipse([cx - er, cy - er, cx + er, cy + er], outline=(0, 0, 0), width=max(3, w_line - 2))
    im.save(path, format="PNG")


def test_budget_guard_all_gates(tmp_path: Path) -> None:
    ledger = tmp_path / "ledger.json"

    # 1. Dry-run default spends $0
    ok = budget.check_and_confirm_paid_spend(
        est_usd=0.50, item="test", confirm=False, dry_run=False, ledger_path=ledger
    )
    assert ok is False
    assert budget.load_ledger(ledger)["total_spent_usd"] == 0.0

    # 2. Exceeds per-run --max-cost cap
    with pytest.raises(RuntimeError, match="per-run cap"):
        budget.check_and_confirm_paid_spend(
            est_usd=2.50, item="big", confirm=True, max_cost_usd=2.0, ledger_path=ledger, input_fn=lambda _: "YES"
        )

    # 3. Non-YES cancels
    ok = budget.check_and_confirm_paid_spend(
        est_usd=0.50, item="cancel", confirm=True, ledger_path=ledger, input_fn=lambda _: "yes"
    )
    assert ok is False

    # 4. Exact YES succeeds & updates slice ledger
    ok = budget.check_and_confirm_paid_spend(
        est_usd=1.00, item="ok", confirm=True, ledger_path=ledger, input_fn=lambda _: "YES"
    )
    assert ok is True
    budget.log_spend({"est_usd": 9.50, "item": "fill"}, ledger_path=ledger)

    # 5. Exceeds $10 slice cap
    with pytest.raises(RuntimeError, match="credit slice cap"):
        budget.check_and_confirm_paid_spend(
            est_usd=1.00, item="over_slice", confirm=True, ledger_path=ledger, input_fn=lambda _: "YES"
        )

    # 6. Secret redaction
    assert "SUPER_SECRET_123" not in budget.redact_secret("token=SUPER_SECRET_123 ok", "SUPER_SECRET_123")


def test_colab_router_dry_run_and_mismatch_verification(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret_tok = "SECRET_TEST_TOKEN_999"
    bridge = tmp_path / "bridge"
    (bridge / "inputs").mkdir(parents=True)
    (bridge / "outputs" / "images").mkdir(parents=True)
    (bridge / "endpoint_image.json").write_text(json.dumps({"base_url": "https://fake.trycloudflare.com"}), encoding="utf-8")

    books_root = tmp_path / "01_BOOKS"
    ledger = tmp_path / "api_spend_log.json"

    # Dry-run returns 0 without network
    code, res = colab_router.submit_and_verify(
        book="B1", page="page_01", prompt="test", confirm=False, books_root=books_root, ledger_path=ledger
    )
    assert code == 0 and res["dry_run"] is True

    # Simulate mismatched output dimensions + missing ref from server
    ref = tmp_path / "anchor.png"
    _make_png(ref, size=(256, 256))
    out_png = bridge / "outputs" / "images" / "page_01_s42.png"
    _make_png(out_png, size=(512, 512))  # Requested 1024x1024!

    def fake_http(url, token, method="GET", payload=None, timeout=30):
        if url.endswith("/submit"):
            return {"job_id": "job123", "status": "queued"}
        return {
            "status": "completed",
            "used_refs": [],  # Missing anchor.png!
            "final_caption": f"caption with {secret_tok}",
        }

    monkeypatch.setattr(colab_router, "_http_json", fake_http)
    monkeypatch.setattr(colab_router, "wait_for_synced_file", lambda p, timeout_s=60: p)

    code, sidecar = colab_router.submit_and_verify(
        book="B1",
        page="page_01",
        prompt=f"use ref {secret_tok}",
        width=1024,
        height=1024,
        seed=42,
        ref_images=[ref],
        confirm=True,
        bridge_dir=bridge,
        token=secret_tok,
        books_root=books_root,
        ledger_path=ledger,
        poll_interval_s=0.01,
    )
    assert code == 1  # Hard STOP on mismatch
    assert sidecar["verification_passed"] is False
    assert any("dimension_mismatch" in m for m in sidecar["mismatches"])
    assert any("used_refs_mismatch" in m for m in sidecar["mismatches"])
    # Ensure secret NEVER leaks into sidecar JSON
    sidecar_txt = (books_root / "B1" / "04_api_generated" / "images" / "page_01_s42.json").read_text(encoding="utf-8")
    assert secret_tok not in sidecar_txt


def test_storybook_track_build_and_qa_gate(tmp_path: Path) -> None:
    books_root = tmp_path / "01_BOOKS"
    slug = "SB01_test_story"
    bdir = kdp_pipeline.scaffold_book(
        slug=slug,
        track="childrens_storybook",
        trim="8.5x8.5",
        pages=24,
        title="The Little Fern",
        subtitle="A Woodland Bedtime Story",
        author="Studio Test",
        books_root=books_root,
    )
    # Create 24 full-color 300+ DPI pages (2588x2625 px @ 8.625x8.75" bleed)
    raw_dir = bdir / "02_pages_raw"
    sample_img = tmp_path / "sb_src.png"
    _make_png(sample_img, size=(2588, 2625), color=(215, 240, 225))
    for i in range(1, 25):
        (raw_dir / f"page_{i:02d}.png").write_bytes(sample_img.read_bytes())

    story_entries = [
        {"page": 1, "text": "Once upon a sunny morning, a tiny fern uncurled beneath the moss.", "zone": "bottom", "font_size": 20},
        {"page": 2, "text": "Hello woodland friends, whispered the gentle breeze.", "zone": "top", "font_size": 20},
    ]
    (bdir / "00_prompts" / "story_text.json").write_text(json.dumps(story_entries, indent=2), encoding="utf-8")

    summary = kdp_pipeline.build_interior(slug, track="childrens_storybook", dpi=300, books_root=books_root)
    assert summary["total_pages"] == 24

    rep = qa_gate.run_qa_gate(slug, track="childrens_storybook", books_root=books_root)
    assert rep["overall_pass"] is True, f"Storybook QA failed: {rep['violations']}"
    assert rep["human_approved"] is None  # Must NEVER auto-approve!
    assert len(rep["previews"]) > 0

    # Verify margin_violation caught when story_text overflows gutter (< 0.5" on odd page 1)
    bad_story = [{"page": 1, "text": "Too close to gutter!", "left_in": 0.15}]
    (bdir / "00_prompts" / "story_text.json").write_text(json.dumps(bad_story), encoding="utf-8")
    bad_rep = qa_gate.run_qa_gate(slug, track="childrens_storybook", books_root=books_root)
    assert bad_rep["overall_pass"] is False
    assert any("margin_violation" in v for v in bad_rep["violations"])


def test_bubbly_cover_style_and_publish_gate(tmp_path: Path) -> None:
    front = tmp_path / "front.png"
    _make_png(front, size=(1024, 1024), color=(190, 232, 200))
    bw = tmp_path / "bw.png"
    _make_png(bw, size=(1024, 1024), color=(255, 255, 255))

    out_cov = tmp_path / "cover_bubbly.pdf"
    res = build_cover_pdf(
        trim="8.5x8.5",
        pages=104,
        front_image=front,
        samples=[bw, bw, bw],
        color_samples=[front, front, front],
        title="Cozy Botanical Nooks",
        subtitle="50 Bold and Easy Cottagecore Coloring Pages",
        author="Studio Test",
        output_pdf=out_cov,
        bg_color="#DFF2DF",
        accent_color="#2C1B18",
        cover_style="bubbly",
        full_bleed_front=True,
        pdfx_cmyk=False,
    )
    geo = cover_dimensions_in("8.5x8.5", 104, paper="white")
    assert abs(res["actual_size_in"][0] - geo.total_w_in) <= 0.005
    assert abs(res["actual_size_in"][1] - geo.total_h_in) <= 0.005
    with pikepdf.open(out_cov) as pdf:
        assert len(pdf.pages) == 1

    # Test publish gate blocking & passing
    books_root = tmp_path / "01_BOOKS"
    slug = "CB01_gate_test"
    bdir = kdp_pipeline.scaffold_book(
        slug=slug, track="coloring_book", trim="8.5x8.5", pages=104,
        title="Test Book", subtitle="Sub", author="Author", books_root=books_root
    )
    exp = bdir / "03_final_export"
    # Initially blocked (missing qa_report + checklist flags false)
    ok, fails = check_publish_ready.validate_publish_ready(slug, books_root=books_root)
    assert ok is False and len(fails) >= 2

    # qa_report PASS but human_approved null -> STILL BLOCKED
    (exp / "qa_report.json").write_text(json.dumps({"overall_pass": True, "human_approved": None}), encoding="utf-8")
    ok, fails = check_publish_ready.validate_publish_ready(slug, books_root=books_root)
    assert ok is False and any("human_approved" in f for f in fails)

    # Flip human_approved + all compliance fields true -> PASS
    (exp / "qa_report.json").write_text(json.dumps({"overall_pass": True, "human_approved": True}), encoding="utf-8")
    chk = json.loads((exp / "publish_checklist.json").read_text(encoding="utf-8"))
    chk.update({
        "ai_disclosure_prepared": True,
        "commercial_licenses_verified": True,
        "ip_trademark_cleared": True,
        "metadata_complete": True,
        "low_content_unchecked": True,
        "price_meets_60pct_cliff": True,
        "list_price_usd": 9.99,
    })
    (exp / "publish_checklist.json").write_text(json.dumps(chk), encoding="utf-8")
    ok, fails = check_publish_ready.validate_publish_ready(slug, books_root=books_root)
    assert ok is True and fails == []


def test_colab_notebook_valid_json_and_python_syntax() -> None:
    nb_path = REPO_ROOT / "colab" / "KDP_FLUX3_Server.ipynb"
    nb = json.loads(nb_path.read_text(encoding="utf-8"))
    assert nb["nbformat"] == 4
    code_cells = [c for c in nb["cells"] if c["cell_type"] == "code"]
    assert len(code_cells) == 5
    for idx, cell in enumerate(code_cells, start=1):
        # Strip IPython ! shell magics before AST syntax check
        py_src = "\n".join(
            ln for ln in "".join(cell["source"]).splitlines() if not ln.lstrip().startswith("!")
        )
        ast.parse(py_src, filename=f"KDP_FLUX3_Server.ipynb:cell_{idx}")
