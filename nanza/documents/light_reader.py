"""2.9.150: the built-in reader for photos and handwritten invoices. Nothing to install, nothing leaves the computer.

Four small models in Assets/ocr/light:
  text_lines.onnx, text_words.onnx  PP-OCRv4 mobile by PaddlePaddle (Apache-2.0): where the writing is, and Latin letters / digits
  numbers.onnx                      made for Nanza from public handwritten digits (MNIST) and handwriting fonts: amounts and dates
  numbers_arabic.onnx               the same for ٠١٢٣٤٥٦٧٨٩, taught with strokes drawn by the program and Arabic fonts. It tells that
                                    a page uses these digits; it does not read them well enough (6 of 10 amounts), so they are
                                    only suggested in the review notes and the fields stay empty
A Latin amount or date is read by BOTH the words model and the numbers model. When they give different digits the line is
marked doubtful and the field is left for the user, never guessed. Printed Arabic words are read by Tesseract and put
together with the handwritten numbers; handwritten Arabic WORDS are not read reliably by any of them.
Handwriting can always be misread, so every reading goes through the review window before it is saved."""
from __future__ import annotations

import logging
import math
from pathlib import Path
import re
import threading

log = logging.getLogger("saber.ocr")
_LOCK = threading.Lock()
_SESSIONS = {}
MODELS = ("text_lines.onnx", "text_words.onnx", "numbers.onnx", "numbers_arabic.onnx")
SURE = .97  # the least sure digit of a figure that only one reader sees this way
NUMBER_CHARACTERS = "0123456789.,/-"
NUMBER_LINE = re.compile(r"^[\s\d.,/\\:$€£|Il OoSB\-]*$")


class LightReaderError(RuntimeError):
    pass


def folder():
    import nanza_paths
    root = nanza_paths.ROOT
    return next((p for p in (root / "ocr" / "light", root / "Assets" / "ocr" / "light") if p.is_dir()), root / "ocr" / "light")


def ready():
    try:
        import importlib.util
        return importlib.util.find_spec("onnxruntime") is not None and importlib.util.find_spec("cv2") is not None \
            and all((folder() / name).is_file() for name in MODELS)
    except (ImportError, OSError, ValueError):
        return False


def _session(name):
    if name not in _SESSIONS:
        import onnxruntime
        options = onnxruntime.SessionOptions(); options.log_severity_level = 3
        options.intra_op_num_threads = 2; options.inter_op_num_threads = 1
        _SESSIONS[name] = onnxruntime.InferenceSession(str(folder() / name), options, providers=["CPUExecutionProvider"])
    return _SESSIONS[name]


def _run(name, values):
    session = _session(name)
    return session.run(None, {session.get_inputs()[0].name: values.astype("float32")})[0]


# ---------------------------------------------------------------- where the writing is
def find_lines(image):
    """The boxes of the written lines of a BGR picture: [4 corners, clockwise from the top left], top to bottom."""
    import cv2
    import numpy as np
    height, width = image.shape[:2]
    scale = min(1600 / max(height, width), max(1.0, 960 / min(height, width)))
    small_w, small_h = (max(32, int(round(v * scale / 32)) * 32) for v in (width, height))
    small = cv2.resize(image, (small_w, small_h)).astype("float32") / 255
    small = (small - np.array([.485, .456, .406], "float32")) / np.array([.229, .224, .225], "float32")
    chance = _run("text_lines.onnx", small.transpose(2, 0, 1)[None])[0, 0]
    mask = cv2.dilate((chance > .3).astype("uint8"), np.ones((2, 2), "uint8"))
    boxes = []
    for contour in cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)[0][:1000]:
        (x, y), (w, h), angle = cv2.minAreaRect(contour)
        if min(w, h) < 3: continue
        inside = np.zeros(mask.shape, "uint8"); cv2.drawContours(inside, [contour], -1, 1, -1)
        if float(chance[inside == 1].mean()) < .5: continue
        grow = w * h * 1.6 / (2 * (w + h))  # the model marks the heart of the line: grow back to the whole letters
        corners = cv2.boxPoints(((x, y), (w + 2 * grow, h + 2 * grow), angle))
        corners[:, 0] = np.clip(corners[:, 0] * width / small_w, 0, width - 1); corners[:, 1] = np.clip(corners[:, 1] * height / small_h, 0, height - 1)
        order = corners[np.argsort(corners[:, 0], kind="stable")]
        left = order[:2][np.argsort(order[:2, 1])]; right = order[2:][np.argsort(order[2:, 1])]
        boxes.append(np.array([left[0], right[0], right[1], left[1]], "float32"))
    return sorted(boxes, key=lambda b: (float(b[:, 1].mean()), float(b[:, 0].min())))


def cut(image, box):
    import cv2
    import numpy as np
    width = int(max(np.linalg.norm(box[0] - box[1]), np.linalg.norm(box[3] - box[2])))
    height = int(max(np.linalg.norm(box[0] - box[3]), np.linalg.norm(box[1] - box[2])))
    if width < 4 or height < 4: return None
    target = np.array([[0, 0], [width, 0], [width, height], [0, height]], "float32")
    return cv2.warpPerspective(image, cv2.getPerspectiveTransform(box, target), (width, height), borderMode=cv2.BORDER_REPLICATE, flags=cv2.INTER_CUBIC)


# ---------------------------------------------------------------- what is written
def _letters():
    names = _session("text_words.onnx").get_modelmeta().custom_metadata_map["character"].splitlines()
    return ["", *names, " "]


def _decode(chances, letters, blank):
    text = ""; sure = []; before = blank
    for step in chances:
        best = int(step.argmax())
        if best != blank and best != before and best < len(letters): text += letters[best]; sure.append(float(step[best]))
        before = best
    return text, (sum(sure) / len(sure) if sure else 0.0), (min(sure) if sure else 0.0)


def read_words(crop):
    import cv2
    import numpy as np
    width = min(2400, max(48, int(math.ceil(48 * crop.shape[1] / crop.shape[0]))))
    values = (cv2.resize(crop, (width, 48)).astype("float32") / 255 - .5) / .5
    if width < 320: values = np.pad(values, ((0, 0), (0, 320 - width), (0, 0)))
    text, mean, _least = _decode(_run("text_words.onnx", values.transpose(2, 0, 1)[None])[0], _letters(), 0)
    return text.strip(), mean


def number_ink(gray, width=256, height=32):
    """Paper light, ink dark -> only the ink, 0 to 1, in the box the numbers model was taught with."""
    import cv2
    import numpy as np
    gray = np.clip(gray, 0, 255).astype("float32")
    paper = cv2.GaussianBlur(cv2.dilate(gray, np.ones((9, 9))), (0, 0), 9); ink = np.clip((paper - gray) / np.maximum(paper, 1), 0, 1)
    high, low = np.percentile(ink, 99.5), np.percentile(ink, 40); ink = np.clip((ink - low) / max(high - low, .08), 0, 1)
    wide = min(width, max(8, int(round(gray.shape[1] * height / gray.shape[0])))); result = np.zeros((height, width), "float32")
    result[:, :wide] = cv2.resize(ink, (wide, height), interpolation=cv2.INTER_AREA)
    return result


def read_number(crop, model="numbers.onnx"):
    """The digits of an amount or a date, and how sure the least sure digit is."""
    import cv2
    import numpy as np
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY) if crop.ndim == 3 else crop
    if gray.shape[0] < 44: gray = cv2.resize(gray, None, fx=52 / gray.shape[0], fy=52 / gray.shape[0], interpolation=cv2.INTER_CUBIC)
    elif gray.shape[0] > 80: gray = cv2.resize(gray, None, fx=64 / gray.shape[0], fy=64 / gray.shape[0], interpolation=cv2.INTER_AREA)
    wide = number_ink(gray, 4096, gray.shape[0]); columns = np.where(wide.max(0)[:gray.shape[1]] > .45)[0]
    if len(columns): gray = gray[:, max(0, columns[0] - 5):columns[-1] + 6]
    logits = _run(model, number_ink(gray)[None, :, :, None])[0]
    chances = np.exp(logits - logits.max(1, keepdims=True)); chances /= chances.sum(1, keepdims=True)
    text, _mean, least = _decode(chances, NUMBER_CHARACTERS, len(NUMBER_CHARACTERS))
    return text, least


def digits_of(text):
    return re.sub(r"\D", "", text)


def plain_amount(text):
    """1,250,50 / 1.250,50 as written in Arabic -> 1250.50; a date stays as it is."""
    if "/" in text or "-" in text: return text
    parts = [part for part in re.split(r"[.,]", text) if part]
    if len(parts) < 2: return "".join(parts)
    return "".join(parts[:-1]) + ("." + parts[-1] if len(parts[-1]) <= 2 else parts[-1])


def pieces(crop):
    """[(from, to)]: a label and the figure written after it are two pieces, not one line: they are cut at the wide blank."""
    import cv2
    import numpy as np
    height, width = crop.shape[:2]
    if width < height * 3: return [(0, width)]
    ink = number_ink(cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY), 6000, height)[:, :width]
    used = np.where((ink[int(height * .1):int(height * .9)] > .5).sum(0) > 0)[0]
    if not len(used): return [(0, width)]
    found = []; start = before = int(used[0])
    for column in used[1:]:
        if column - before > height * 1.1: found.append((max(0, start - 6), min(width, before + 7))); start = int(column)
        before = int(column)
    return [*found, (max(0, start - 6), min(width, before + 7))]


def _real_date(text):
    match = re.fullmatch(r"(\d{1,2})[/.\-](\d{1,2})[/.\-](20\d\d)", text)
    if not match: return False
    from datetime import date
    try: return bool(date(int(match[3]), int(match[2]), int(match[1])))
    except ValueError: return False


def read_lines(image):
    """Every written line of a BGR picture with its three readings."""
    import cv2
    found = []
    for corners in find_lines(image):
        whole = cut(image, corners)
        if whole is None: continue
        if whole.shape[0] > whole.shape[1] * 1.8: whole = cv2.rotate(whole, cv2.ROTATE_90_COUNTERCLOCKWISE)
        parts = pieces(whole); x1, x2 = float(corners[:, 0].min()), float(corners[:, 0].max()); y1, y2 = float(corners[:, 1].min()), float(corners[:, 1].max())
        for start, stop in parts:
            crop = whole[:, start:stop] if len(parts) > 1 else whole
            if crop.shape[1] < 4: continue
            text, score = read_words(crop); number = digits_of(text)
            line = {"text": text, "score": score, "number": bool(number and NUMBER_LINE.match(text) and len(text) <= 14),
                    "box": [x1 + (x2 - x1) * start / whole.shape[1], y1, x1 + (x2 - x1) * stop / whole.shape[1], y2]}
            line["figure"] = line["number"] or (len(text) <= 14 and (len(number) >= 2 or len(number) * 2 >= max(1, len(text))) and len(number) * 5 >= len(text) * 2)
            if line["number"] or line["figure"] or (score < .85 and crop.shape[1] < crop.shape[0] * 9):
                line["latin"] = read_number(crop); line["arabic"] = read_number(crop, "numbers_arabic.onnx")
            found.append(line)
    return found


def _in_arabic_digits(lines):
    """Is the page written with ٠١٢٣? The lines only the Arabic model is sure of, against those the two Latin readers agree on."""
    arabic = latin = 0
    for line in lines:
        if "arabic" not in line: continue
        size = len(digits_of(line["arabic"][0]))
        if line["number"] and digits_of(line["latin"][0]) == digits_of(line["text"]): latin += len(digits_of(line["text"]))
        elif size >= 2 and line["arabic"][1] > .5: arabic += size
    return arabic >= 6 and arabic > latin * 2.5  # measured: Arabic pages 11+ against 0-4, Latin pages under 1.6 to 1


def read_picture(image):
    """[{text, score, box, doubtful}] of a BGR picture. doubtful: the readers are not sure of every digit."""
    lines = read_lines(image); found = []; arabic_page = _in_arabic_digits(lines)
    for line in lines:
        text, doubtful = line["text"], False
        if arabic_page and "arabic" in line:
            other, least = line["arabic"]
            if digits_of(other) and least > .6:
                found.append({"text": plain_amount(other), "score": max(.5, least), "doubtful": least < SURE, "box": line["box"], "arabic": True}); continue
            if line["number"]: continue  # digits of the other alphabet seen in Arabic ones
        elif "latin" in line:
            other, least = line["latin"]; same = digits_of(other) == digits_of(text)
            if line["figure"] and digits_of(other):  # the numbers model knows handwriting better; the words model confirms it
                text, doubtful = other, not same and (least < SURE or (line["number"] and line["score"] > SURE)); line["score"] = max(line["score"], .6)
                if doubtful and least > .6 and _real_date(text): doubtful = False  # a wrong digit rarely leaves a true date
            elif digits_of(other) and least >= SURE and not (len(text) > 3 and line["score"] > .6): text = other; line["score"] = max(line["score"], .6)
        if text: found.append({"text": text, "score": line["score"], "doubtful": doubtful, "box": line["box"]})
    return _with_printed_arabic(image, found) if arabic_page else found


def _with_printed_arabic(image, numbers):
    """The printed Arabic labels (Tesseract) around the handwritten numbers of the same page."""
    numbers = [line for line in numbers if line.get("arabic")]
    try:
        import pytesseract
        from PIL import Image
        data = pytesseract.image_to_data(Image.fromarray(image[:, :, ::-1]), lang="ara+eng", config="--psm 11", timeout=40, output_type=pytesseract.Output.DICT)
    except (ImportError, OSError, RuntimeError, ValueError):
        log.debug("Printed Arabic labels were not read", exc_info=True)
        return numbers
    def covered(box):
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        return any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in (line["box"] for line in numbers))
    rows = {}
    for index, word in enumerate(data["text"]):
        if not word.strip() or float(data["conf"][index]) < 30: continue
        left, top = data["left"][index], data["top"][index]; box = [left, top, left + data["width"][index], top + data["height"][index]]
        if covered(box): continue
        rows.setdefault((data["block_num"][index], data["par_num"][index], data["line_num"][index]), []).append((word.strip(), box))
    for words in rows.values():
        boxes = [box for _word, box in words]
        numbers.append({"text": " ".join(word for word, _box in words), "score": .8, "doubtful": False,
                        "box": [float(min(b[0] for b in boxes)), float(min(b[1] for b in boxes)), float(max(b[2] for b in boxes)), float(max(b[3] for b in boxes))]})
    return numbers


def _prepare_tesseract():
    """The bundled Tesseract of the installed program, as pdf_import does."""
    import os
    import sys
    import nanza_paths
    root = nanza_paths.ROOT / "ocr"
    if getattr(sys, "frozen", False):
        import pytesseract
        pytesseract.pytesseract.tesseract_cmd = str(root / "engine" / ("tesseract.exe" if sys.platform == "win32" else "tesseract"))
    if (root / "tessdata").is_dir(): os.environ["TESSDATA_PREFIX"] = str(root / "tessdata")


def _pictures(path):
    """The page as a BGR picture: turned as the camera recorded it, and cropped to the paper when its four corners are found."""
    import numpy as np
    from PIL import Image, ImageOps
    if Path(path).suffix.lower() == ".pdf":
        import pypdfium2 as pdfium
        from pdf_lock import PDFIUM
        with PDFIUM:
            document = pdfium.PdfDocument(str(path))
            try:
                page = document[0]; width, height = page.get_size()
                bitmap = page.render(scale=min(3.0, 2400 / max(width, height, 1))); image = bitmap.to_pil().convert("RGB").copy(); bitmap.close(); page.close()
            finally: document.close()
    else:
        with Image.open(path) as original: image = ImageOps.exif_transpose(original).convert("RGB")
    image.thumbnail((2600, 2600))
    from ocr_photo import straighten
    return np.ascontiguousarray(straighten(np.asarray(image))[:, :, ::-1])


def read(path):
    """The readings of one page (more than one when the page may be sideways), as neural_reader gives them."""
    if not ready(): raise LightReaderError("The built-in photo reader is missing from this installation")
    import cv2
    with _LOCK:
        try:
            _prepare_tesseract(); image = _pictures(path); lines = read_picture(image)
            boxes = [line["box"] for line in lines]
            tall = sum((b[3] - b[1]) > (b[2] - b[0]) * 1.5 for b in boxes)
            pages = [lines]
            if boxes and tall > len(boxes) * .35:
                pages += [read_picture(cv2.rotate(image, turn)) for turn in (cv2.ROTATE_90_CLOCKWISE, cv2.ROTATE_90_COUNTERCLOCKWISE)]
        except (ImportError, OSError, ValueError, RuntimeError, ArithmeticError, cv2.error) as exc:
            raise LightReaderError(f"The photo could not be read: {exc}") from exc
    return [{"texts": [x["text"] for x in page], "scores": [x["score"] for x in page], "boxes": [x["box"] for x in page],
             "doubtful": [x["text"] for x in page if x["doubtful"]], "arabic_digits": any(x.get("arabic") for x in page)} for page in pages]


def doubtful_fields(result, doubtful):
    """The fields of a reading whose digits the two readers saw differently."""
    seen = {digits_of(text).lstrip("0") for text in doubtful} - {""}; fields = []
    for field in ("subtotal", "vat", "total"):
        value = result.get(field)
        if value in (None, ""): continue
        cents = f"{float(value):.2f}".replace(".", ""); forms = {cents.lstrip("0"), f"{float(value):g}".replace(".", ""), str(int(float(value)))}
        if forms & seen: fields.append(field)
    for field in ("invoice_number", "invoice_date"):
        digits = digits_of(str(result.get(field) or "")).lstrip("0")
        if digits and any(digits == text or (field == "invoice_date" and len(text) >= 5 and set(text) <= set(digits) and text[-2:] == digits[-2:]) for text in seen): fields.append(field)
    return fields
