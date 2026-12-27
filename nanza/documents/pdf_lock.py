"""2.9.155: PDFium is not thread-safe. A page drawn for the screen while another page is drawn for the reader (in its own thread)
could close the program: every use of PDFium in this program holds this lock."""
import threading

PDFIUM = threading.RLock()
