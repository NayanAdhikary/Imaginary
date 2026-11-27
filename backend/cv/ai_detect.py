import io
import cv2
import numpy as np
from PIL import Image

def score(image: np.ndarray, raw_bytes: bytes = None, is_historical: bool = False):
    """
    Multi-signal AI generation detection engine.
    Analyzes:
      1. PNG parameter chunks and EXIF generator headers
      2. Generative diffusion canvas dimensions
      3. 2D FFT frequency spectrum roll-off (sensor noise check; skipped for historical scans)
      4. Residual skin texture variance (synthetic airbrush smoothing; skipped for historical scans)
      5. Synthetic color grading / hyper-saturation
    Returns (confidence: float, signals: list).
    """
    confidence = 0
    signals = []

    # 1. Metadata inspection across image formats
    if raw_bytes:
        try:
            with Image.open(io.BytesIO(raw_bytes)) as pil_img:
                meta_strings = []
                if hasattr(pil_img, 'text') and pil_img.text:
                    for k, v in pil_img.text.items():
                        if isinstance(v, str): meta_strings.append(v.lower())
                        if isinstance(k, str): meta_strings.append(k.lower())

                if hasattr(pil_img, 'info') and pil_img.info:
                    for k, v in pil_img.info.items():
                        if isinstance(v, str): meta_strings.append(v.lower())
                        elif isinstance(v, bytes): meta_strings.append(v.decode('utf-8', errors='ignore').lower())

                try:
                    exif = pil_img.getexif()
                    if exif:
                        for tag_id, value in exif.items():
                            if isinstance(value, str): meta_strings.append(value.lower())
                            elif isinstance(value, bytes): meta_strings.append(value.decode('utf-8', errors='ignore').lower())
                except Exception:
                    pass

                combined_meta = " ".join(meta_strings)
                ai_keywords = [
                    'midjourney', 'dall-e', 'dalle', 'stable diffusion', 'stablediffusion',
                    'comfyui', 'automatic1111', 'novelai', 'firefly', 'bing image creator',
                    'leonardo.ai', 'civitai', 'photoshop generative', 'steps:', 'sampler:',
                    'cfg scale:', 'clip skip:', 'model hash:', 'negative prompt:'
                ]
                for kw in ai_keywords:
                    if kw in combined_meta:
                        confidence += 85
                        signals.append(f"AI generator metadata signature detected ({kw})")
                        break
        except Exception:
            pass

    if image is None and raw_bytes:
        from .ingest import decode
        image = decode(raw_bytes)

    if image is None:
        return float(min(confidence, 99)), signals

    h, w = image.shape[:2]

    # 2. Diffusion canvas aspect ratios
    exact_ai_resolutions = [(512, 512), (768, 768), (1024, 1024), (1024, 1536), (1536, 1024)]
    if (w, h) in exact_ai_resolutions:
        confidence += 15
        signals.append("Standard generative AI canvas resolution")

    # Downscale for ultra-fast frequency, texture, and color analysis
    target_dim = 512
    if max(h, w) > target_dim:
        scale = target_dim / float(max(h, w))
        analysis_img = cv2.resize(image, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    else:
        analysis_img = image
    ah, aw = analysis_img.shape[:2]

    # 3. 2D FFT Frequency Analysis (only for live captures; scans/old CCDs naturally lack high-frequency PRNU)
    if not is_historical:
        try:
            gray = cv2.cvtColor(analysis_img, cv2.COLOR_BGR2GRAY)
            f = np.fft.fft2(gray)
            fshift = np.fft.fftshift(f)
            mag = np.abs(fshift)
            cy, cx = ah // 2, aw // 2
            r = min(ah, aw) // 4
            y, x = np.ogrid[:ah, :aw]
            high_freq_mask = (x - cx)**2 + (y - cy)**2 > r**2
            high_freq_ratio = float(np.sum(mag[high_freq_mask]) / (np.sum(mag) + 1e-8))

            if high_freq_ratio < 0.12:
                confidence += 15
                signals.append("Abnormally low high-frequency sensor noise (characteristic of diffusion models)")
        except Exception:
            pass
    else:
        gray = cv2.cvtColor(analysis_img, cv2.COLOR_BGR2GRAY)

    # 4. Residual texture variance (airbrush smoothing detection - only for live captures)
    if not is_historical:
        try:
            blurred = cv2.GaussianBlur(gray, (5, 5), 0)
            noise_residual = cv2.absdiff(gray, blurred)
            noise_variance = float(np.var(noise_residual))
            if noise_variance < 3.8:
                confidence += 20
                signals.append("Unnaturally uniform skin texture / synthetic airbrush smoothing")
        except Exception:
            pass

    # 5. Color saturation & hyper-contrast artifacts
    try:
        hsv = cv2.cvtColor(analysis_img, cv2.COLOR_BGR2HSV)
        sat = hsv[:, :, 1]
        sat_mean = float(np.mean(sat))
        if sat_mean > 150:
            confidence += 15
            signals.append("Hyper-saturated synthetic color grading")
    except Exception:
        pass

    final_confidence = float(min(int(round(confidence)), 99))
    return final_confidence, signals
