"""Fusion style to mimic Breeze for Mac and Windows"""

from PyQt6.QtCore import QMargins, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QProxyStyle,
    QStyle,
    QStyleFactory,
    QStyleOption,
    QStyleOptionToolButton,
    QStyleOptionViewItem,
    QWidget,
)

CC = QStyle.ComplexControl
SC = QStyle.SubControl
PM = QStyle.PixelMetric
PE = QStyle.PrimitiveElement
CE = QStyle.ControlElement
CT = QStyle.ContentsType

SCROLLBAR_EXTENT = 10
HANDLE_INSET = 2
HANDLE_MIN = 24
HANDLE_RADIUS = 3
HANDLE_ALPHA = 0.30
HANDLE_HOVER_ALPHA = 0.50
# Breeze pads an item view's row on every side, and fills a selected one part way to Highlight
ITEM_MARGIN = 3
SELECTION_RADIUS = 3
SELECTION_MIX = 0.3
# A menu tool button's chevron sits beside its label, centred, as Breeze draws it, not in the
# bottom corner as Fusion's mini arrow
CHEVRON_GAP = 6
CHEVRON_WIDTH = 9
CHEVRON_HEIGHT = 5
CHEVRON_PAD = 3
INDICATOR_WIDTH = CHEVRON_GAP + CHEVRON_WIDTH + CHEVRON_PAD
TBF = QStyleOptionToolButton.ToolButtonFeature
# Plasma's tabs show a plain cross; Breeze's tab-close is a document with a red one
TAB_CLOSE_ICON = "window-close"


def handle_colour(palette, hovered):
    colour = QColor(palette.color(QPalette.ColorRole.WindowText))
    colour.setAlphaF(HANDLE_HOVER_ALPHA if hovered else HANDLE_ALPHA)
    return colour


def _slider_rect(option):
    """The handle's span of the whole bar: a scrollbar here has no arrow buttons"""
    groove = option.rect
    horizontal = option.orientation == Qt.Orientation.Horizontal
    length = groove.width() if horizontal else groove.height()
    span = option.maximum - option.minimum
    whole = span + option.pageStep
    handle = length * option.pageStep // whole if span > 0 else length
    handle = min(length, max(HANDLE_MIN, handle))
    offset = QStyle.sliderPositionFromValue(
        option.minimum, option.maximum, option.sliderPosition, length - handle, option.upsideDown
    )
    if horizontal:
        return QRect(groove.x() + offset, groove.y(), handle, groove.height())
    return QRect(groove.x(), groove.y() + offset, groove.width(), handle)


def has_inline_menu(option: QStyleOption | None) -> bool:
    """A tool button whose whole face opens its menu: no split arrow beside it"""
    return (
        isinstance(option, QStyleOptionToolButton)
        and bool(option.features & TBF.HasMenu)
        and not option.features & TBF.MenuButtonPopup
    )


def selection_colour(palette: QPalette, group: QPalette.ColorGroup) -> QColor:
    """The view's base, SELECTION_MIX of the way to its highlight"""
    base = palette.color(group, QPalette.ColorRole.Base)
    highlight = palette.color(group, QPalette.ColorRole.Highlight)
    mix = SELECTION_MIX
    return QColor.fromRgbF(
        base.redF() + (highlight.redF() - base.redF()) * mix,
        base.greenF() + (highlight.greenF() - base.greenF()) * mix,
        base.blueF() + (highlight.blueF() - base.blueF()) * mix,
    )


class BreezeFusionStyle(QProxyStyle):
    """Fusion with Breeze's thin, arrowless scrollbars, plain tab close cross, and item views'
    small icons, padded rows and soft selection"""

    def sizeFromContents(
        self,
        contents: QStyle.ContentsType,
        option: QStyleOption | None,
        size: QSize,
        widget: QWidget | None = None,
    ) -> QSize:
        size = super().sizeFromContents(contents, option, size, widget)
        if contents == CT.CT_ItemViewItem:
            size = size.grownBy(QMargins(ITEM_MARGIN, ITEM_MARGIN, ITEM_MARGIN, ITEM_MARGIN))
        elif contents == CT.CT_ToolButton and has_inline_menu(option):
            size.setWidth(size.width() + INDICATOR_WIDTH)
        return size

    def drawControl(
        self,
        element: QStyle.ControlElement,
        option: QStyleOption | None,
        painter: QPainter | None,
        widget: QWidget | None = None,
    ) -> None:
        if element == CE.CE_ItemViewItem and isinstance(option, QStyleOptionViewItem):
            # On a soft selection the text keeps its own colour, as Breeze's does
            option = QStyleOptionViewItem(option)
            palette = option.palette
            for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
                text = palette.color(group, QPalette.ColorRole.Text)
                palette.setColor(group, QPalette.ColorRole.HighlightedText, text)
            option.palette = palette
        super().drawControl(element, option, painter, widget)

    def pixelMetric(
        self,
        metric: QStyle.PixelMetric,
        option: QStyleOption | None = None,
        widget: QWidget | None = None,
    ) -> int:
        if metric == PM.PM_ListViewIconSize:
            # Fusion's is 24, Breeze's the small icon size
            return super().pixelMetric(PM.PM_SmallIconSize, option, widget)
        if metric == PM.PM_ScrollBarExtent:
            return SCROLLBAR_EXTENT
        if metric == PM.PM_ScrollBarSliderMin:
            return HANDLE_MIN
        return super().pixelMetric(metric, option, widget)

    def subControlRect(self, control, option, sub, widget=None):
        if control != CC.CC_ScrollBar:
            return super().subControlRect(control, option, sub, widget)
        groove = option.rect
        slider = _slider_rect(option)
        horizontal = option.orientation == Qt.Orientation.Horizontal
        if sub in (SC.SC_ScrollBarAddLine, SC.SC_ScrollBarSubLine):
            rect = QRect()
        elif sub == SC.SC_ScrollBarSlider:
            rect = slider
        elif sub == SC.SC_ScrollBarSubPage:
            rect = (
                QRect(groove.topLeft(), slider.bottomLeft()).adjusted(0, 0, -1, 0)
                if horizontal
                else QRect(groove.topLeft(), slider.topRight()).adjusted(0, 0, 0, -1)
            )
        elif sub == SC.SC_ScrollBarAddPage:
            rect = (
                QRect(slider.topRight(), groove.bottomRight()).adjusted(1, 0, 0, 0)
                if horizontal
                else QRect(slider.bottomLeft(), groove.bottomRight()).adjusted(0, 1, 0, 0)
            )
        else:  # groove, first, last
            rect = QRect(groove)
        if horizontal:
            rect = QStyle.visualRect(option.direction, groove, rect)
        return rect

    def drawComplexControl(self, control, option, painter, widget=None):
        if control == CC.CC_ToolButton and has_inline_menu(option):
            self._draw_menu_tool_button(option, painter, widget)
            return
        if control != CC.CC_ScrollBar:
            super().drawComplexControl(control, option, painter, widget)
            return
        if option.maximum == option.minimum:
            return  # nothing to scroll: a bare trough
        hovered = bool(option.state & QStyle.StateFlag.State_Sunken) or (
            bool(option.state & QStyle.StateFlag.State_MouseOver)
            and bool(option.activeSubControls & SC.SC_ScrollBarSlider)
        )
        rect = QRectF(self.subControlRect(control, option, SC.SC_ScrollBarSlider, widget))
        inset = HANDLE_INSET
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(handle_colour(option.palette, hovered))
        painter.drawRoundedRect(
            rect.adjusted(inset, inset, -inset, -inset), HANDLE_RADIUS, HANDLE_RADIUS
        )
        painter.restore()

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == PE.PE_PanelItemViewItem and option.state & QStyle.StateFlag.State_Selected:
            self._draw_selection(option, painter)
            return
        if element == PE.PE_FrameFocusRect and isinstance(widget, QAbstractItemView):
            return  # a selected row is its own focus mark, as in Breeze
        if element != PE.PE_IndicatorTabClose:
            super().drawPrimitive(element, option, painter, widget)
            return
        state = option.state
        painter.save()
        if state & QStyle.StateFlag.State_MouseOver and state & QStyle.StateFlag.State_Enabled:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(handle_colour(option.palette, hovered=False))
            painter.drawRoundedRect(QRectF(option.rect), HANDLE_RADIUS, HANDLE_RADIUS)
        mode = QIcon.Mode.Normal if state & QStyle.StateFlag.State_Enabled else QIcon.Mode.Disabled
        QIcon.fromTheme(TAB_CLOSE_ICON).paint(
            painter, option.rect, Qt.AlignmentFlag.AlignCenter, mode
        )
        painter.restore()

    def _draw_menu_tool_button(
        self, option: QStyleOptionToolButton, painter: QPainter, widget: QWidget | None
    ) -> None:
        """Fusion's face with the label beside a chevron, in place of its corner mini arrow"""
        face = QStyleOptionToolButton(option)
        face.features &= ~TBF.HasMenu
        face.text = ""
        face.icon = QIcon()
        super().drawComplexControl(CC.CC_ToolButton, face, painter, widget)

        frame = self.pixelMetric(PM.PM_DefaultFrameWidth, option, widget)
        inner = option.rect.adjusted(frame, frame, -frame, -frame)
        label_rect = inner.adjusted(0, 0, -INDICATOR_WIDTH, 0)
        arrow_rect = QRect(label_rect.right() + 1, inner.top(), INDICATOR_WIDTH, inner.height())
        label = QStyleOptionToolButton(option)
        label.features &= ~TBF.HasMenu
        label.rect = QStyle.visualRect(option.direction, option.rect, label_rect)
        self.drawControl(CE.CE_ToolButtonLabel, label, painter, widget)

        arrow_rect = QStyle.visualRect(option.direction, option.rect, arrow_rect)
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        group = QPalette.ColorGroup.Normal if enabled else QPalette.ColorGroup.Disabled
        draw_chevron(
            painter, arrow_rect, option.palette.color(group, QPalette.ColorRole.ButtonText)
        )

    @staticmethod
    def _draw_selection(option: QStyleOption, painter: QPainter) -> None:
        active = option.state & QStyle.StateFlag.State_Active
        group = QPalette.ColorGroup.Active if active else QPalette.ColorGroup.Inactive
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(selection_colour(option.palette, group))
        painter.drawRoundedRect(QRectF(option.rect), SELECTION_RADIUS, SELECTION_RADIUS)
        painter.restore()


def draw_chevron(painter: QPainter, rect: QRect, colour: QColor) -> None:
    """A downward chevron, centred in the room left of `rect`'s right padding"""
    x = rect.center().x() + 1 + (CHEVRON_GAP - CHEVRON_PAD) / 2 - CHEVRON_WIDTH / 2
    y = rect.top() + (rect.height() - CHEVRON_HEIGHT) / 2
    path = QPainterPath()
    path.moveTo(x, y)
    path.lineTo(x + CHEVRON_WIDTH / 2, y + CHEVRON_HEIGHT)
    path.lineTo(x + CHEVRON_WIDTH, y)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(QPen(colour, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)
    painter.restore()


def breeze_fusion():
    """A fresh style each time: QApplication.setStyle takes and deletes the last one"""
    return BreezeFusionStyle(QStyleFactory.create("Fusion"))
