"""2.9.166: in a narrow window nothing is cut on the right - rows of buttons and forms continue on a second line."""
import tkinter as tk
import unittest

from desktop_common import flow_cut_rows, flow_pairs


class NarrowWindow(unittest.TestCase):
    def setUp(self):
        self.root = tk.Tk(); self.root.geometry("900x400+0+0"); self.addCleanup(self.root.destroy)

    def size(self, width):
        self.root.geometry(f"{width}x400+0+0")
        for _ in range(5): self.root.update()

    def test_columns_of_a_form(self):
        frame = tk.Frame(self.root); frame.pack(fill="x"); pairs = []
        for index in range(9):
            pair = tk.Frame(frame, width=100, height=20), tk.Frame(frame, width=100, height=20)
            for side, widget in enumerate(pair): widget.grid(row=index // 3, column=index % 3 * 2 + side, padx=(0, 10))
            pairs.append(pair)
        flow_pairs(frame, pairs, 3)
        # a pair needs 100 + 10 + 100 + 10 = 220: three in 900, two in 500, one in 300, and three again
        for width, count in ((900, 3), (500, 2), (300, 1), (900, 3)):
            self.size(width)
            self.assertEqual([(int(b.grid_info()["row"]), int(b.grid_info()["column"])) for _a, b in pairs], [(n // count, n % count * 2 + 1) for n in range(9)])
            self.assertTrue(all(b.winfo_x() + 100 <= width for _a, b in pairs))

    def test_a_cut_row_of_buttons(self):
        frame = tk.Frame(self.root); frame.pack(fill="x")
        buttons = [tk.Frame(frame, width=200, height=30) for _ in range(4)]
        for button in buttons: button.pack(side="left")
        self.size(900); self.assertEqual(flow_cut_rows(self.root), 0)  # 800 fit in 900: left as it was
        self.size(500); self.assertEqual(flow_cut_rows(self.root), 1); self.size(501)
        self.assertTrue(all(b.winfo_width() == 200 and b.winfo_x() + 200 <= 501 for b in buttons))
        self.assertGreater(buttons[2].winfo_y(), buttons[1].winfo_y())


if __name__ == "__main__":
    unittest.main()
