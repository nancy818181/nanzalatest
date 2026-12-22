# Models of the built-in photo reader (nanza/documents/light_reader.py)

- `text_lines.onnx`, `text_words.onnx`: PP-OCRv4 mobile detection and recognition, PaddlePaddle / PaddleOCR, Apache License 2.0
  (https://github.com/PaddlePaddle/PaddleOCR), converted to ONNX by RapidOCR 1.4.4 (Apache License 2.0). Unchanged.
- `numbers.onnx`: made for Nanza, 372,000 weights. Taught with the MNIST training digits and 25 open handwriting fonts (Google Fonts).
- `numbers_arabic.onnx`: the same network, taught with strokes drawn by a program and Arabic fonts. No Arabic data set was used to teach it.
