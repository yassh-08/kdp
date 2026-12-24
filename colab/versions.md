# Pinned Model Revisions & Package Manifest (`colab/`)

## FLUX 3 Image Klein (Colab Pro A100 — `$0.00` GCP API)
- **Hugging Face Repo:** `black-forest-labs/flux-3-image-klein` (5.6B distilled, up to 10 reference images)
- **Verified Pinned Revision:** `3b767ff9b5261d71645e2ec49d87d298d955238d`
- **Companion Upsampler:** `flux-3-image-klein-pup` (referenced via `modular_model_index.json`)
- **Commercial License:** FLUX Kommunity License v1.0 (`<$5M/yr` gross annualized revenue; human output review logged + mandatory KDP AI disclosure)
- **Pinned Colab Python Packages:** See `colab/requirements-flux.txt` (`diffusers==0.43.0`, `transformers==5.27.1`, `huggingface-hub==2.8.0`, `accelerate==1.16.0`, `safetensors==0.8.0`, `pillow==13.0.0`, `fastapi==0.168.1`, `uvicorn==0.58.0`, `pydantic==2.14.4`)

## Known Harmless Warnings
- `datasets 5.0.1` vs `huggingface-hub 2.8.0` pip resolver warning — harmless, does not affect generation.
- `torchao 0.10.0` disabled warning (`diffusers` wants `>=0.15.0`) — harmless, does not affect `bfloat16` / `float32` VAE generation.

## Environment Isolation Rule (Critical)
- **NEVER** share one Python environment between FLUX 3 (`transformers==5.27.1`) and models requiring older `transformers` (e.g., LTX-2.5 requires `>=5.8.0,<5.15`).

## Local Windows 11 `.venv` (Python 3.14.10 — Zero-AGPL)
- See root `requirements.txt`. Core print stack: `pillow==13.0.0`, `numpy==2.5.5`, `opencv-python-headless==5.1.0.95`, `scikit-image==0.26.0`, `vtracer==1.0.0`, `resvg==0.2.0`, `img2pdf==0.6.3`, `reportlab==5.2.0`, `pikepdf==10.19.0`, `pypdfium2==5.15.2`, `imagehash==5.0.3`, `python-dotenv==1.2.4`, `requests==2.34.2`, `pydantic==2.14.4`.
