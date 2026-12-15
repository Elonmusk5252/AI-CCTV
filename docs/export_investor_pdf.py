from pathlib import Path
import sys

from PyQt6.QtGui import QGuiApplication, QPageSize, QPdfWriter, QTextDocument
from PyQt6.QtCore import QMarginsF, QSizeF


ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / (sys.argv[1] if len(sys.argv) > 1 else "NightWatch-Investor-Architecture.html")
TARGET = ROOT / (sys.argv[2] if len(sys.argv) > 2 else "NightWatch-Investor-Architecture.pdf")


app = QGuiApplication(sys.argv)
document = QTextDocument()
document.setHtml(SOURCE.read_text(encoding="utf-8"))
document.setPageSize(QSizeF(595, 842))

writer = QPdfWriter(str(TARGET))
writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
writer.setResolution(96)
writer.setPageMargins(QMarginsF(0, 0, 0, 0))
document.print(writer)
print(TARGET)
