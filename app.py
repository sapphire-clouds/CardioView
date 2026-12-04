import os
import logging
import tempfile
import warnings

from flask import Flask, request, jsonify, send_from_directory
from pydicom.errors import InvalidDicomError

from dicom_parser import build_summary, load_dicom, parse_dataset
from image_utils import extract_all_frames, extract_image

warnings.filterwarnings("ignore")

logger = logging.getLogger(__name__)

app = Flask(__name__, static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 512 * 1024 * 1024  # 512 MB hard limit

MAX_SERIES_FILES = 500


@app.route("/")
def index():
    return send_from_directory("static", "index.html")


@app.route("/api/parse", methods=["POST"])
def api_parse():
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400
    f = request.files["file"]
    if not f.filename:
        return jsonify({"error": "Empty filename"}), 400

    # Write to a secure temp file — never use original filename on disk
    tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".dcm")
    try:
        f.save(tmp.name)
        tmp.close()

        try:
            ds = load_dicom(tmp.name)
        except InvalidDicomError:
            return jsonify({"error": "Not a valid DICOM file"}), 400
        except Exception as e:
            return jsonify({"error": f"Cannot read DICOM: {e}"}), 400

        try:
            summary = build_summary(ds)
            tag_groups, total_tags = parse_dataset(ds)
            img_b64, img_err = extract_image(ds)
            return jsonify({
                "ok": True,
                "filename": f.filename,
                "summary": summary,
                "tagGroups": tag_groups,
                "totalTags": total_tags,
                "image": img_b64,
                "imageError": img_err,
            })
        except Exception:
            logger.exception("Failed to parse DICOM file")
            return jsonify({"error": "Failed to parse DICOM file"}), 500
    finally:
        try:
            os.unlink(tmp.name)
        except Exception:
            pass


@app.route("/api/parse_series", methods=["POST"])
def api_parse_series():
    """
    Accept multiple DICOM files, sort by InstanceNumber/SliceLocation,
    and return all frames as a flat ordered list.
    """
    files = request.files.getlist("files")
    if not files:
        return jsonify({"error": "No files provided"}), 400
    if len(files) > MAX_SERIES_FILES:
        return jsonify({
            "error": f"Too many files (max {MAX_SERIES_FILES} per request)"
        }), 400

    tmp_paths = []
    file_ds_pairs = []
    errors = []

    for f in files:
        if not f.filename:
            continue
        tmp = tempfile.NamedTemporaryFile(delete=False, suffix=".dcm")
        tmp_path = tmp.name
        tmp.close()
        tmp_paths.append(tmp_path)
        try:
            f.save(tmp_path)

            try:
                ds = load_dicom(tmp_path)
            except InvalidDicomError:
                errors.append(f"{f.filename}: Not a valid DICOM file")
                continue
            except Exception as e:
                errors.append(f"{f.filename}: Cannot read — {e}")
                continue

            file_ds_pairs.append((f.filename, tmp_path, ds))
        except Exception as e:
            errors.append(f"{f.filename}: {e}")

    # Sort by InstanceNumber then SliceLocation
    def sort_key(triple):
        _, _, ds = triple
        try:
            inst = int(getattr(ds, "InstanceNumber", None) or 0)
        except Exception:
            inst = 0
        try:
            loc = float(getattr(ds, "SliceLocation", None) or 0.0)
        except Exception:
            loc = 0.0
        return (inst, loc)

    file_ds_pairs.sort(key=sort_key)

    all_frames = []
    first_summary = None
    first_tag_groups = None
    first_total_tags = 0

    try:
        for orig_name, tmp_path, ds in file_ds_pairs:
            try:
                frames, frame_err = extract_all_frames(ds)
                if frame_err and not frames:
                    errors.append(f"{orig_name}: {frame_err}")
                    continue

                for idx, img_b64 in enumerate(frames):
                    all_frames.append({
                        "filename": orig_name,
                        "frameIndex": idx,
                        "image": img_b64,
                    })

                if first_summary is None:
                    first_summary = build_summary(ds)
                    first_tag_groups, first_total_tags = parse_dataset(ds)

            except Exception as e:
                errors.append(f"{orig_name}: {e}")
    finally:
        # Always clean up temp files
        for p in tmp_paths:
            try:
                os.unlink(p)
            except Exception:
                pass

    if not all_frames:
        return jsonify({"error": "No frames could be extracted. " + "; ".join(errors)}), 400

    return jsonify({
        "ok": True,
        "totalFrames": len(all_frames),
        "frames": all_frames,
        "summary": first_summary,
        "tagGroups": first_tag_groups,
        "totalTags": first_total_tags,
        "errors": errors,
    })


if __name__ == "__main__":
    app.run(debug=os.environ.get("FLASK_DEBUG", "false").lower() == "true", port=5000, host="0.0.0.0")
