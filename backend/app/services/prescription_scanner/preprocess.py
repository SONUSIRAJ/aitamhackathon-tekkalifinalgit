"""
Image Preprocessing — Inochi Prescription Scanner.

Applies:
  1. EXIF auto-orientation  (Pillow)
  2. Deskew               (Hough-line angle correction via OpenCV; skipped if cv2 absent)
  3. CLAHE contrast normalization
  4. Bilateral denoising
  5. Adaptive thresholding (optional, controlled by caller)

Returns paths to:
  • original_path — the unmodified upload (never altered)
  • preprocessed_path — the enhanced copy for OCR

SAFETY: Both paths are always server-local under backend/runtime_data/uploads/.
"""

from __future__ import annotations

import logging
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)


def preprocess_image(original_path: str, output_dir: str) -> dict[str, str]:
    """
    Preprocess a prescription image for OCR.

    Parameters
    ----------
    original_path : str   — absolute path of the validated upload
    output_dir    : str   — directory to write preprocessed file into

    Returns
    -------
    dict with keys  original_path, preprocessed_path, deskew_angle
    """
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    orig   = Path(original_path)
    dest   = out / ("prep_" + orig.name)

    # Always copy the original first (Pillow EXIF fix is minimal)
    shutil.copy2(str(orig), str(dest))

    # Keep PDFs unmodified for PDF text/image extraction downstream
    if orig.suffix.lower() == ".pdf":
        return {
            "original_path":     original_path,
            "preprocessed_path": str(dest),
            "deskew_angle":      0.0,
        }

    deskew_angle = 0.0

    try:
        from PIL import Image, ImageFilter, ImageOps
        import numpy as np

        # 1. EXIF orientation & gentle upscale for small images (Pillow)
        pil_img = Image.open(str(dest))
        pil_img = ImageOps.exif_transpose(pil_img)
        pil_img = pil_img.convert("RGB")
        if pil_img.width < 900:
            scale = min(2.0, 1200.0 / max(1, pil_img.width))
            pil_img = pil_img.resize(
                (int(round(pil_img.width * scale)), int(round(pil_img.height * scale))),
                Image.Resampling.LANCZOS,
            )
        pil_img.save(str(dest), quality=95)

        used_cv = False
        try:
            import cv2

            img = cv2.imread(str(dest))
            if img is not None:
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

                # 2. Deskew
                angle = _estimate_skew(gray)
                deskew_angle = angle
                if abs(angle) > 0.5:
                    img = _rotate(img, angle)
                    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

                # 3. CLAHE
                clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
                gray  = clahe.apply(gray)

                # 4. Bilateral denoise
                img_rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
                img_rgb = cv2.bilateralFilter(img_rgb, d=9, sigmaColor=75, sigmaSpace=75)

                # Merge enhanced gray luminance back
                yuv = cv2.cvtColor(img_rgb, cv2.COLOR_RGB2YUV)
                yuv[:, :, 0] = gray
                final = cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR)

                cv2.imwrite(str(dest), final)
                used_cv = True
                logger.info("preprocess_done engine=opencv path=%s angle=%.2f", dest, angle)

        except ImportError:
            logger.info("opencv_unavailable — using Pillow + NumPy preprocessing")
        except Exception as exc:
            logger.warning("opencv_preprocess_error err=%s — falling back to Pillow + NumPy", exc)

        # Pure Pillow + NumPy contrast boost & mild sharpen fallback
        if not used_cv:
            arr = np.asarray(pil_img, dtype=np.float32)
            p2, p98 = np.percentile(arr, (2, 98))
            if p98 > p2 + 5.0:
                arr = np.clip((arr - p2) * (255.0 / (p98 - p2)), 0, 255).astype(np.uint8)
                pil_img = Image.fromarray(arr, mode="RGB")
            pil_img = pil_img.filter(ImageFilter.UnsharpMask(radius=1.2, percent=120, threshold=3))
            pil_img.save(str(dest), quality=95)
            logger.info("preprocess_done engine=pillow_numpy path=%s", dest)

    except Exception as exc:
        logger.warning("preprocess_fallback_copy path=%s err=%s", dest, exc)

    return {
        "original_path":    original_path,
        "preprocessed_path": str(dest),
        "deskew_angle":     deskew_angle,
    }


def _estimate_skew(gray_img) -> float:
    """Return rotation angle (degrees) needed to deskew the image."""
    try:
        import cv2
        import numpy as np

        edges = cv2.Canny(gray_img, 50, 150, apertureSize=3)
        lines = cv2.HoughLines(edges, 1, 3.14159 / 180, threshold=100)
        if lines is None:
            return 0.0
        angles = []
        for rho, theta in lines[:, 0]:
            angle = (theta * 180.0 / 3.14159) - 90
            if -20 < angle < 20:
                angles.append(angle)
        if not angles:
            return 0.0
        return float(np.median(angles))
    except Exception:
        return 0.0


def _rotate(img, angle: float):
    import cv2
    h, w = img.shape[:2]
    cx, cy = w // 2, h // 2
    M = cv2.getRotationMatrix2D((cx, cy), angle, 1.0)
    return cv2.warpAffine(img, M, (w, h),
                          flags=cv2.INTER_LINEAR,
                          borderMode=cv2.BORDER_REPLICATE)
