import os
import unittest

os.environ["QT_QPA_PLATFORM"] = "offscreen"

from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication

from window import MarqueeLabel


class MarqueeLabelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_scrolls_only_when_title_exceeds_available_width(self) -> None:
        label = MarqueeLabel()
        label.setFixedSize(180, 36)
        label.setFont(QFont("Sans Serif", 19, QFont.Bold))
        label.set_marquee_scale(1)
        label.setText("A very long music title that should scroll")

        self.assertTrue(label._overflow)
        self.assertTrue(label._timer.isActive())
        label._hold_ticks = 0
        label._advance()
        self.assertGreater(label._offset, 0)
        offset = label._offset
        label.setText("A very long music title that should scroll")
        self.assertEqual(label._offset, offset)

        label.setText("Short title")
        self.assertFalse(label._overflow)
        self.assertFalse(label._timer.isActive())
        label.deleteLater()
        self.app.processEvents()


if __name__ == "__main__":
    unittest.main()
