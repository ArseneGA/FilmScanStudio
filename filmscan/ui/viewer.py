"""Visionneuse : zoom fluide, 100 %, déplacement, comparaisons, recadrage, pipette."""
from __future__ import annotations
import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF, Signal, QTimer
from PySide6.QtGui import QColor, QPainter, QPen, QImage, QPixmap, QCursor
from PySide6.QtWidgets import QGraphicsView, QGraphicsScene, QGraphicsPixmapItem
from .session import to_qimage
from . import theme

ASPECTS = {"3:2": 3 / 2, "2:3": 2 / 3, "1:1": 1.0, "4:5": 4 / 5}


class Viewer(QGraphicsView):
    zoomChanged = Signal(float)
    cropCommitted = Signal(list)
    cropChanging = Signal(list)
    picked = Signal(float, float)           # pipette : position normalisée dans l'image affichée
    needFull = Signal(bool)                 # vrai quand le zoom dépasse la résolution de l'aperçu
    splitMoved = Signal()

    def __init__(self):
        super().__init__()
        self.scene_ = QGraphicsScene(self); self.setScene(self.scene_)
        self.item = QGraphicsPixmapItem(); self.item.setTransformationMode(Qt.SmoothTransformation)
        self.scene_.addItem(self.item)
        self.setBackgroundBrush(QColor("#151618")); self.setFrameShape(QGraphicsView.NoFrame)
        self.setRenderHints(QPainter.SmoothPixmapTransform | QPainter.Antialiasing)
        self.setDragMode(QGraphicsView.ScrollHandDrag)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse); self.setResizeAnchor(QGraphicsView.AnchorViewCenter)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.mode = "positive"          # positive | negative | split | side | negpos
        self.main: QImage | None = None; self.before: QImage | None = None; self.neg: QImage | None = None
        self.full_w = 1.0               # largeur pleine résolution (pixels) de l'image affichée
        self.fit_mode = True
        self.split = 0.5
        self.crop_mode = False; self.crop = [0.0, 0.0, 1.0, 1.0]; self.aspect = None
        self.pick_mode = False
        self._drag = None; self.show_grid = True
        self.message = ""
        self._anim = QTimer(self); self._anim.setInterval(16); self._anim.timeout.connect(self._step_zoom)
        self._target = None

    # ---------------- contenu
    def set_images(self, main: QImage | None, before=None, neg=None, full_w: float | None = None):
        first = self.main is None
        same = self.main is not None and main is not None and self.main.size() == main.size()
        self.main, self.before, self.neg = main, before, neg
        if full_w:
            self.full_w = full_w
        self._compose()
        if first or (self.fit_mode and not same):
            self.fit()

    def set_mode(self, mode):
        self.mode = mode; self._compose()
        if self.fit_mode:
            self.fit()

    def _compose(self):
        if self.main is None:
            self.item.setPixmap(QPixmap()); self.viewport().update(); return
        img = self.main
        if self.mode == "negative" and self.neg is not None:
            img = self.neg
        elif self.mode == "side" and self.before is not None:
            img = self._hstack(self.before, self.main)
        elif self.mode == "negpos" and self.neg is not None:
            img = self._hstack(self.neg, self.main)
        elif self.mode == "split" and self.before is not None:
            img = self._split(self.before, self.main, self.split)
        self.item.setPixmap(QPixmap.fromImage(img))
        s = self.full_w / max(1, self.main.width())
        self.item.setScale(s if self.mode not in ("side", "negpos") else s)
        self.scene_.setSceneRect(self.item.mapRectToScene(self.item.boundingRect()))
        self.viewport().update()

    @staticmethod
    def _hstack(a: QImage, b: QImage) -> QImage:
        a = a.convertToFormat(QImage.Format_RGB888); b = b.convertToFormat(QImage.Format_RGB888)
        h = max(a.height(), b.height())
        a = a.scaledToHeight(h, Qt.SmoothTransformation); b = b.scaledToHeight(h, Qt.SmoothTransformation)
        out = QImage(a.width() + b.width() + 6, h, QImage.Format_RGB888); out.fill(QColor("#151618"))
        p = QPainter(out); p.drawImage(0, 0, a); p.drawImage(a.width() + 6, 0, b); p.end(); return out

    @staticmethod
    def _split(a: QImage, b: QImage, frac: float) -> QImage:
        a = a.convertToFormat(QImage.Format_RGB888); b = b.convertToFormat(QImage.Format_RGB888)
        out = QImage(b.size(), QImage.Format_RGB888); p = QPainter(out)
        x = int(b.width() * frac)
        p.drawImage(0, 0, a.scaled(b.size()), 0, 0, x, b.height()); p.drawImage(x, 0, b, x, 0)
        p.setPen(QPen(QColor("#ffffff"), max(2, b.width() // 500))); p.drawLine(x, 0, x, b.height()); p.end()
        return out

    # ---------------- zoom
    def zoom(self):
        return self.transform().m11()

    def fit(self):
        self.fit_mode = True
        r = self.scene_.sceneRect()
        if r.isEmpty():
            return
        self.resetTransform(); self.fitInView(r, Qt.KeepAspectRatio); self.zoomChanged.emit(self.zoom()); self._check_full()

    def set_zoom(self, z: float, animate=True):
        self.fit_mode = False
        if not animate:
            self.resetTransform(); self.scale(z, z); self.zoomChanged.emit(z); self._check_full(); return
        self._target = z; self._anim.start()

    def _step_zoom(self):
        cur = self.zoom(); t = self._target
        if t is None or abs(cur - t) / t < 0.01:
            f = t / cur if t else 1; self.scale(f, f); self._anim.stop(); self._target = None
            self.zoomChanged.emit(self.zoom()); self._check_full(); return
        f = (t / cur) ** 0.35; self.scale(f, f); self.zoomChanged.emit(self.zoom())

    def wheelEvent(self, e):
        d = e.angleDelta().y()
        if d == 0:
            return
        self.fit_mode = False
        f = 1.0015 ** d
        z = self.zoom() * f
        base = self.fitScale()
        if z < base * 0.9 or z > 16:
            return
        self.scale(f, f); self.zoomChanged.emit(self.zoom()); self._check_full()

    def fitScale(self):
        r = self.scene_.sceneRect()
        if r.isEmpty(): return 1.0
        return min(self.viewport().width() / r.width(), self.viewport().height() / r.height())

    def _check_full(self):
        # l'aperçu fait ~1600 px ; au-delà de son échelle, on réclame le rendu pleine résolution
        if self.main is None:
            return
        prev_scale = self.main.width() / max(1.0, self.full_w)
        self.needFull.emit(self.zoom() > prev_scale * 1.05)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.fit_mode:
            self.fit()

    # ---------------- recadrage
    def set_crop_mode(self, on: bool, rect=None):
        self.crop_mode = on; self.crop = list(rect) if rect else [0, 0, 1, 1]
        self.setDragMode(QGraphicsView.NoDrag if on else QGraphicsView.ScrollHandDrag); self.viewport().update()

    def set_pick_mode(self, on):
        self.pick_mode = on
        self.viewport().setCursor(Qt.CrossCursor if on else Qt.ArrowCursor)
        self.setDragMode(QGraphicsView.NoDrag if (on or self.crop_mode) else QGraphicsView.ScrollHandDrag)

    def _img_rect(self) -> QRectF:
        return self.mapFromScene(self.item.mapRectToScene(self.item.boundingRect())).boundingRect() \
            if False else self.item.mapRectToScene(self.item.boundingRect())

    def _crop_scene(self) -> QRectF:
        r = self._img_rect(); x0, y0, x1, y1 = self.crop
        return QRectF(r.left() + x0 * r.width(), r.top() + y0 * r.height(), (x1 - x0) * r.width(), (y1 - y0) * r.height())

    def drawForeground(self, p: QPainter, rect):
        if not self.crop_mode or self.main is None:
            return
        full = self._img_rect(); c = self._crop_scene()
        p.setPen(Qt.NoPen); p.setBrush(QColor(0, 0, 0, 150))
        for r in (QRectF(full.left(), full.top(), full.width(), c.top() - full.top()),
                  QRectF(full.left(), c.bottom(), full.width(), full.bottom() - c.bottom()),
                  QRectF(full.left(), c.top(), c.left() - full.left(), c.height()),
                  QRectF(c.right(), c.top(), full.right() - c.right(), c.height())):
            p.drawRect(r)
        lw = 1.0 / self.zoom()
        p.setBrush(Qt.NoBrush); p.setPen(QPen(QColor("#ffffff"), 1.5 * lw)); p.drawRect(c)
        p.setPen(QPen(QColor(255, 255, 255, 90), lw))
        for i in (1, 2):
            p.drawLine(QPointF(c.left() + c.width() * i / 3, c.top()), QPointF(c.left() + c.width() * i / 3, c.bottom()))
            p.drawLine(QPointF(c.left(), c.top() + c.height() * i / 3), QPointF(c.right(), c.top() + c.height() * i / 3))
        p.setBrush(QColor("#ffffff")); p.setPen(Qt.NoPen); s = 5 * lw
        for q in self._handles(c).values():
            p.drawRect(QRectF(q.x() - s, q.y() - s, 2 * s, 2 * s))

    @staticmethod
    def _handles(c: QRectF):
        mx, my = c.center().x(), c.center().y()
        return {"tl": c.topLeft(), "tr": c.topRight(), "bl": c.bottomLeft(), "br": c.bottomRight(),
                "t": QPointF(mx, c.top()), "b": QPointF(mx, c.bottom()), "l": QPointF(c.left(), my), "r": QPointF(c.right(), my)}

    def _hit_handle(self, sp: QPointF):
        c = self._crop_scene(); tol = 12 / self.zoom()
        for k, q in self._handles(c).items():
            if abs(q.x() - sp.x()) < tol and abs(q.y() - sp.y()) < tol:
                return k
        return "move" if c.contains(sp) else None

    def mousePressEvent(self, e):
        sp = self.mapToScene(e.position().toPoint())
        if self.mode == "split" and e.button() == Qt.LeftButton and not self.crop_mode and not self.pick_mode:
            self._drag_split(sp)
            self._drag = ("split", None); return
        if self.pick_mode and e.button() == Qt.LeftButton and self.main is not None:
            r = self._img_rect()
            nx, ny = (sp.x() - r.left()) / r.width(), (sp.y() - r.top()) / r.height()
            if 0 <= nx <= 1 and 0 <= ny <= 1:
                self.picked.emit(nx, ny)
            return
        if self.crop_mode and e.button() == Qt.LeftButton:
            h = self._hit_handle(sp)
            if h:
                self._drag = (h, sp, list(self.crop)); return
        super().mousePressEvent(e)

    def _drag_split(self, sp):
        r = self._img_rect(); self.split = min(max((sp.x() - r.left()) / r.width(), 0.02), 0.98); self._compose()

    def mouseMoveEvent(self, e):
        sp = self.mapToScene(e.position().toPoint())
        if self._drag and self._drag[0] == "split":
            self._drag_split(sp); return
        if self._drag and self.crop_mode:
            self._update_crop(sp); return
        if self.crop_mode:
            h = self._hit_handle(sp)
            cur = {"tl": Qt.SizeFDiagCursor, "br": Qt.SizeFDiagCursor, "tr": Qt.SizeBDiagCursor, "bl": Qt.SizeBDiagCursor,
                   "t": Qt.SizeVerCursor, "b": Qt.SizeVerCursor, "l": Qt.SizeHorCursor, "r": Qt.SizeHorCursor,
                   "move": Qt.SizeAllCursor}.get(h, Qt.ArrowCursor)
            self.viewport().setCursor(cur)
        super().mouseMoveEvent(e)

    def _update_crop(self, sp):
        h, p0, c0 = self._drag
        r = self._img_rect(); W, H = r.width(), r.height()
        dx, dy = (sp.x() - p0.x()) / W, (sp.y() - p0.y()) / H
        x0, y0, x1, y1 = c0
        if h == "move":
            w, hh = x1 - x0, y1 - y0
            nx = min(max(x0 + dx, 0), 1 - w); ny = min(max(y0 + dy, 0), 1 - hh)
            self.crop = [nx, ny, nx + w, ny + hh]
        else:
            if "l" in h: x0 = min(max(x0 + dx, 0), x1 - 0.02)
            if "r" in h: x1 = max(min(x1 + dx, 1), x0 + 0.02)
            if "t" in h: y0 = min(max(y0 + dy, 0), y1 - 0.02)
            if "b" in h: y1 = max(min(y1 + dy, 1), y0 + 0.02)
            if self.aspect and len(h) == 2:      # coins : ratio imposé (en pixels)
                ratio = self.aspect * 1.0
                w = (x1 - x0) * W; hh = w / ratio
                if "t" in h: y0 = y1 - hh / H
                else: y1 = y0 + hh / H
                if y0 < 0 or y1 > 1:
                    y0, y1 = max(y0, 0), min(y1, 1); hh = (y1 - y0) * H; w = hh * ratio
                    if "l" in h: x0 = x1 - w / W
                    else: x1 = x0 + w / W
            self.crop = [x0, y0, x1, y1]
        self.viewport().update(); self.cropChanging.emit(self.crop)

    def mouseReleaseEvent(self, e):
        if self._drag:
            was = self._drag[0]; self._drag = None
            if was != "split" and self.crop_mode:
                self.cropCommitted.emit(list(self.crop))
            return
        super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Space:
            return
        super().keyPressEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if self.main is None:
            p = QPainter(self.viewport()); p.setPen(QColor(theme.MUTED))
            p.drawText(self.viewport().rect(), Qt.AlignCenter, self.message or "Aucune image")
