# Small parts Settings' pages share.

from PyQt6.QtWidgets import QComboBox

COMBO_WIDTH = 160


def _combo(options, current):
    box = QComboBox()
    for value, label in options:
        box.addItem(label, value)
    box.setCurrentIndex(max(0, box.findData(current)))
    return box
