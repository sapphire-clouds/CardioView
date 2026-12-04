import base64
import io

import numpy as np
from PIL import Image as PILImage
from pydicom.multival import MultiValue


def normalize_frame(arr, ds=None, apply_window=True):
    """Normalize a 2D or 3D numpy array frame to uint8 PNG base64."""
    img = arr.astype(np.float64)

    # Modality LUT
    if ds is not None:
        slope     = float(getattr(ds, "RescaleSlope", 1) or 1)
        intercept = float(getattr(ds, "RescaleIntercept", 0) or 0)
        img = img * slope + intercept

    # VOI windowing
    applied_window = False
    if apply_window and ds is not None:
        wc_raw = getattr(ds, "WindowCenter", None)
        ww_raw = getattr(ds, "WindowWidth", None)
        if wc_raw is not None and ww_raw is not None:
            try:
                wc = float(wc_raw[0] if isinstance(wc_raw, (list, MultiValue)) else wc_raw)
                ww = float(ww_raw[0] if isinstance(ww_raw, (list, MultiValue)) else ww_raw)
                if ww > 0:
                    lo, hi = wc - ww / 2, wc + ww / 2
                    img = np.clip(img, lo, hi)
                    img = (img - lo) / (hi - lo) * 255.0
                    applied_window = True
            except Exception:
                pass

    if not applied_window:
        mn, mx = img.min(), img.max()
        img = (img - mn) / (mx - mn) * 255.0 if mx > mn else np.zeros_like(img)

    img_u8 = img.astype(np.uint8)

    pi = ""
    if ds is not None:
        pi = str(getattr(ds, "PhotometricInterpretation", "MONOCHROME2")).strip()

    # MONOCHROME1 stores the minimum sample as white; invert after VOI windowing.
    if pi == "MONOCHROME1":
        img_u8 = 255 - img_u8

    if img_u8.ndim == 3 and img_u8.shape[-1] == 3:
        pil = PILImage.fromarray(img_u8, "RGB")
    elif img_u8.ndim == 3 and img_u8.shape[-1] == 4:
        pil = PILImage.fromarray(img_u8, "RGBA").convert("RGB")
    elif pi in ("RGB", "YBR_FULL", "YBR_FULL_422") and img_u8.ndim == 3:
        pil = PILImage.fromarray(img_u8, "RGB")
    else:
        if img_u8.ndim == 3:
            img_u8 = img_u8[..., 0]
        pil = PILImage.fromarray(img_u8, "L").convert("RGB")

    buf = io.BytesIO()
    pil.save(buf, format="PNG", optimize=True)
    return base64.b64encode(buf.getvalue()).decode()


def _int_tag(ds, name, default=1):
    try:
        v = getattr(ds, name, None)
        if v is None:
            return default
        return int(v)
    except (TypeError, ValueError):
        return default


def is_frame_stack(arr, ds):
    """
    True when the first axis of arr is frames, not height or color.

    The old check (ndim == 3 and shape[0] > 4) treated a 2–4 frame grayscale
    file as one image, and could treat a tall RGB image as many frames.
    NumberOfFrames and SamplesPerPixel are the DICOM tags that actually say
    how the array is laid out.
    """
    n_frames = _int_tag(ds, "NumberOfFrames", 1)
    spp = _int_tag(ds, "SamplesPerPixel", 1)
    if arr.ndim == 4 or n_frames > 1:
        return True
    if arr.ndim == 3 and spp == 1:
        rows = _int_tag(ds, "Rows", 0)
        cols = _int_tag(ds, "Columns", 0)
        # (rows, cols, 1) is still one image; (N, rows, cols) is a stack.
        if rows and cols and arr.shape[0] == rows and arr.shape[1] == cols:
            return False
        return True
    return False


def extract_image(ds):
    try:
        pixel_array = ds.pixel_array
    except Exception as e:
        return None, str(e)

    try:
        arr = pixel_array
        if is_frame_stack(arr, ds):
            arr = arr[arr.shape[0] // 2]

        return normalize_frame(arr, ds), None
    except Exception as e:
        return None, str(e)


def extract_all_frames(ds):
    """Return list of base64 PNG strings for every frame in the dataset."""
    try:
        pixel_array = ds.pixel_array
    except Exception as e:
        return [], str(e)

    try:
        arr = pixel_array
        frames = []

        if is_frame_stack(arr, ds):
            for i in range(arr.shape[0]):
                frames.append(normalize_frame(arr[i], ds))
        else:
            frames.append(normalize_frame(arr, ds))

        return frames, None
    except Exception as e:
        return [], str(e)
