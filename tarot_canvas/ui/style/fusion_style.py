"""Fusion style to mimic Breeze for Mac and Windows"""

from PyQt6.QtCore import QMargins, QRect, QRectF, QSize, Qt
from PyQt6.QtGui import (
    QColor,
    QIcon,
    QPainter,
    QPainterPath,
    QPainterPathStroker,
    QPalette,
    QPen,
)
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QProxyStyle,
    QStyle,
    QStyleFactory,
    QStyleOption,
    QStyleOptionButton,
    QStyleOptionTab,
    QStyleOptionTabBarBase,
    QStyleOptionToolButton,
    QStyleOptionViewItem,
    QTabBar,
    QWidget,
)

from tarot_canvas.ui.palette import blend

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
# Breeze's document-mode tabs (breezemetrics.h, breezehelper.cpp renderTabBarTab): an unselected
# tab is the window darkened, a selected one is the window itself, outlined, opening into the page
# below, with a highlight along its outer edge
TAB_MARGIN_WIDTH = 8
TAB_MARGIN_HEIGHT = 4
TAB_MIN_HEIGHT = 30
TAB_OVERLAP = 1
TAB_RADIUS = 5
TAB_HIGHLIGHT = 3
TAB_UNSELECTED_DARKER = 120
FRAME_CONTRAST = 0.2

# Breeze's tab close button
CLOSE_SIZE = 16
CLOSE_GRID = 18
CLOSE_ARM = (5, 13)
CLOSE_PEN = 1.0
CLOSE_REST_MIX = 0.5
CLOSE_HOVER_MIX = 0.5
CLOSE_DOWN_MIX = 0.7
CLOSE_DISABLED_MIX = 0.2
NEGATIVE_TEXT = QColor(218, 68, 83)  # ForegroundNegative, the same in Breeze Light and Dark

# Breeze's push button
BUTTON_MARGIN = 6
BUTTON_FRAME = 2
BUTTON_MIN_WIDTH = 80
BUTTON_RADIUS = 4.5
BUTTON_SHADOW_ALPHA = 0.125
BUTTON_DOWN_MIX = 0.3
BUTTON_DEFAULT_MIX = 0.2
MENU_BUTTON_INDICATOR = 20
BF = QStyleOptionButton.ButtonFeature

Shape = QTabBar.Shape
NORTH = (Shape.RoundedNorth, Shape.TriangularNorth)
SOUTH = (Shape.RoundedSouth, Shape.TriangularSouth)
WEST = (Shape.RoundedWest, Shape.TriangularWest)
EAST = (Shape.RoundedEast, Shape.TriangularEast)
TabPosition = QStyleOptionTab.TabPosition
SelectedPosition = QStyleOptionTab.SelectedPosition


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


def is_document_tab(option: QStyleOption | None) -> bool:
    return isinstance(option, QStyleOptionTab) and option.documentMode


def frame_outline(palette: QPalette) -> QColor:
    """Breeze's frame line: the window, FRAME_CONTRAST of the way to its text"""
    window = palette.color(QPalette.ColorRole.Window)
    return blend(palette.color(QPalette.ColorRole.WindowText), window, FRAME_CONTRAST)


def tab_fill(palette: QPalette, selected: bool) -> QColor:
    window = palette.color(QPalette.ColorRole.Window)
    return QColor(window) if selected else window.darker(TAB_UNSELECTED_DARKER)


def past_open_side(rect: QRectF, shape: QTabBar.Shape) -> QRectF:
    """`rect` run on past the side that opens into the page, so its rounding there is cut off"""
    if shape in NORTH:
        return rect.adjusted(0, 0, 0, TAB_RADIUS)
    if shape in SOUTH:
        return rect.adjusted(0, -TAB_RADIUS, 0, 0)
    if shape in WEST:
        return rect.adjusted(0, 0, TAB_RADIUS, 0)
    return rect.adjusted(-TAB_RADIUS, 0, 0, 0)


def highlight_rect(rect: QRectF, shape: QTabBar.Shape) -> QRectF:
    """The strip along the selected tab's outer edge"""
    if shape in NORTH:
        return QRectF(rect.left(), rect.top(), rect.width(), TAB_HIGHLIGHT)
    if shape in SOUTH:
        return QRectF(rect.left(), rect.bottom() - TAB_HIGHLIGHT, rect.width(), TAB_HIGHLIGHT)
    if shape in WEST:
        return QRectF(rect.left(), rect.top(), TAB_HIGHLIGHT, rect.height())
    return QRectF(rect.right() - TAB_HIGHLIGHT, rect.top(), TAB_HIGHLIGHT, rect.height())


def unselected_tab_rect(option: QStyleOptionTab) -> QRect:
    """Breeze's unselected tab runs under its selected neighbour's rounded corner, and one pixel
    into the next tab, so the row reads as one band"""
    rect = QRect(option.rect)
    vertical = option.shape in WEST or option.shape in EAST
    left_of_selected = option.selectedPosition == SelectedPosition.NextIsSelected
    right_of_selected = option.selectedPosition == SelectedPosition.PreviousIsSelected
    last = option.position in (TabPosition.End, TabPosition.OnlyOneTab) and not left_of_selected
    if not vertical and option.direction == Qt.LayoutDirection.RightToLeft:
        left_of_selected, right_of_selected = right_of_selected, left_of_selected
    before, after = (QMargins(0, TAB_RADIUS, 0, 0), QMargins(0, 0, 0, TAB_RADIUS))
    overlap = QMargins(0, 0, 0, TAB_OVERLAP)
    if not vertical:
        before, after = QMargins(TAB_RADIUS, 0, 0, 0), QMargins(0, 0, TAB_RADIUS, 0)
        overlap = QMargins(0, 0, TAB_OVERLAP, 0)
    if right_of_selected:
        rect = rect.marginsAdded(before)
    if left_of_selected:
        rect = rect.marginsAdded(after)
    elif not last:
        rect = rect.marginsAdded(overlap)
    return rect


def close_colour(palette: QPalette, state: QStyle.StateFlag) -> tuple[QColor, bool]:
    """The close cross's colour, and whether it is cut out of a disc of that colour"""
    window = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.Window)
    text = palette.color(QPalette.ColorGroup.Active, QPalette.ColorRole.WindowText)
    if not state & QStyle.StateFlag.State_Enabled:
        return blend(text, window, CLOSE_DISABLED_MIX), False
    if state & QStyle.StateFlag.State_Sunken:
        return blend(NEGATIVE_TEXT, window, CLOSE_DOWN_MIX), True
    if state & (QStyle.StateFlag.State_Raised | QStyle.StateFlag.State_MouseOver):
        return blend(NEGATIVE_TEXT, window, CLOSE_HOVER_MIX), True
    return blend(text, window, CLOSE_REST_MIX), False


def draw_close(painter: QPainter, rect: QRect, colour: QColor, disc: bool) -> None:
    """Breeze's close glyph, centred in `rect` at CLOSE_SIZE"""
    side = min(CLOSE_SIZE, rect.width(), rect.height())
    box = QRectF(0, 0, side, side)
    box.moveCenter(QRectF(rect).center())
    scale = side / CLOSE_GRID
    low, high = (box.left() + CLOSE_ARM[0] * scale, box.left() + CLOSE_ARM[1] * scale)
    top, bottom = (box.top() + CLOSE_ARM[0] * scale, box.top() + CLOSE_ARM[1] * scale)
    cross = QPainterPath()
    cross.moveTo(low, top)
    cross.lineTo(high, bottom)
    cross.moveTo(high, top)
    cross.lineTo(low, bottom)
    pen = QPen(colour, CLOSE_PEN, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    if disc:
        # The cross is a gap in the disc, so the tab shows through it
        disc_path = QPainterPath()
        disc_path.addEllipse(box)
        gap = QPainterPathStroker(pen).createStroke(cross)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(colour)
        painter.drawPath(disc_path.subtracted(gap))
    else:
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(cross)
    painter.restore()


def button_colours(option: QStyleOption) -> tuple[QColor, QColor]:
    """A push button's fill and outline, for its state"""
    palette = option.palette
    state = option.state
    enabled = bool(state & QStyle.StateFlag.State_Enabled)
    group = QPalette.ColorGroup.Active if enabled else QPalette.ColorGroup.Disabled
    button = palette.color(group, QPalette.ColorRole.Button)
    text = palette.color(group, QPalette.ColorRole.ButtonText)
    highlight = palette.color(group, QPalette.ColorRole.Highlight)
    default = isinstance(option, QStyleOptionButton) and bool(option.features & BF.DefaultButton)
    down = bool(state & QStyle.StateFlag.State_Sunken)
    outline = blend(text, button, FRAME_CONTRAST)
    if down and enabled:
        fill = blend(highlight, button, BUTTON_DOWN_MIX)
    elif state & QStyle.StateFlag.State_On:
        fill = blend(text, button, 0.125)
    elif default:
        fill = blend(highlight, button, BUTTON_DEFAULT_MIX)
        outline = blend(highlight, outline, 0.5)
    else:
        fill = button
    focused = bool(state & QStyle.StateFlag.State_HasFocus) and bool(
        state & QStyle.StateFlag.State_KeyboardFocusChange
    )
    if enabled and (down or focused or state & QStyle.StateFlag.State_MouseOver):
        outline = highlight
    return fill, outline


def push_button_size(option: QStyleOptionButton, contents: QSize) -> QSize:
    """Breeze's: the label (and menu chevron) in BUTTON_MARGIN, at least BUTTON_MIN_WIDTH wide,
    inside the frame"""
    inner = contents.grownBy(QMargins(*[BUTTON_MARGIN] * 4))
    if option.text:
        inner.setWidth(max(inner.width(), BUTTON_MIN_WIDTH))
    return inner.grownBy(QMargins(*[BUTTON_FRAME] * 4))


def draw_button_frame(painter: QPainter, option: QStyleOption) -> None:
    fill, outline = button_colours(option)
    # One pixel in for the shadow, half more so the outline lands on whole pixels
    frame = QRectF(option.rect).adjusted(1.5, 1.5, -1.5, -1.5)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    raised = not option.state & (QStyle.StateFlag.State_Sunken | QStyle.StateFlag.State_On)
    if raised and option.state & QStyle.StateFlag.State_Enabled:
        painter.setPen(QPen(QColor.fromRgbF(0, 0, 0, BUTTON_SHADOW_ALPHA), 1.0))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(frame.translated(0, 1), BUTTON_RADIUS, BUTTON_RADIUS)
    painter.setPen(QPen(outline, 1.0))
    painter.setBrush(fill)
    painter.drawRoundedRect(frame, BUTTON_RADIUS, BUTTON_RADIUS)
    painter.restore()


class BreezeFusionStyle(QProxyStyle):
    """Fusion with Breeze's thin, arrowless scrollbars, document-mode tabs and their close cross,
    and item views' small icons, padded rows and soft selection"""

    def sizeFromContents(
        self,
        contents: QStyle.ContentsType,
        option: QStyleOption | None,
        size: QSize,
        widget: QWidget | None = None,
    ) -> QSize:
        if contents == CT.CT_PushButton and isinstance(option, QStyleOptionButton):
            return push_button_size(option, size)
        size = super().sizeFromContents(contents, option, size, widget)
        if contents == CT.CT_ItemViewItem:
            size = size.grownBy(QMargins(ITEM_MARGIN, ITEM_MARGIN, ITEM_MARGIN, ITEM_MARGIN))
        elif contents == CT.CT_ToolButton and has_inline_menu(option):
            size.setWidth(size.width() + INDICATOR_WIDTH)
        elif contents == CT.CT_TabBarTab and is_document_tab(option):
            if option.shape in WEST or option.shape in EAST:
                size.setWidth(max(size.width(), TAB_MIN_HEIGHT))
            else:
                size.setHeight(max(size.height(), TAB_MIN_HEIGHT))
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
        elif element == CE.CE_PushButtonBevel and isinstance(option, QStyleOptionButton):
            self._draw_push_button_bevel(option, painter)
            return
        elif element == CE.CE_TabBarTabShape and is_document_tab(option):
            self._draw_tab(option, painter)
            return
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
        if metric == PM.PM_MenuButtonIndicator and isinstance(option, QStyleOptionButton):
            return MENU_BUTTON_INDICATOR
        if metric in (PM.PM_ButtonShiftHorizontal, PM.PM_ButtonShiftVertical):
            return 0  # Fusion nudges a pressed button's label; Breeze's stays put
        if metric in (PM.PM_TabCloseIndicatorWidth, PM.PM_TabCloseIndicatorHeight):
            return CLOSE_SIZE
        if metric in (PM.PM_TabBarTabShiftVertical, PM.PM_TabBarTabShiftHorizontal):
            return 0  # Fusion nudges the selected tab's label; Breeze's stays put
        if metric == PM.PM_TabBarTabOverlap:
            return TAB_OVERLAP
        if metric == PM.PM_TabBarTabHSpace:
            return 2 * TAB_MARGIN_WIDTH
        if metric == PM.PM_TabBarTabVSpace:
            return 2 * TAB_MARGIN_HEIGHT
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
        if (
            element == PE.PE_FrameTabBarBase
            and isinstance(option, QStyleOptionTabBarBase)
            and option.documentMode
        ):
            return  # the selected tab opens into the page; nothing underlines the row
        if element == PE.PE_PanelButtonCommand:
            draw_button_frame(painter, option)
            return
        if element != PE.PE_IndicatorTabClose:
            super().drawPrimitive(element, option, painter, widget)
            return
        colour, disc = close_colour(option.palette, option.state)
        draw_close(painter, option.rect, colour, disc)

    def _draw_push_button_bevel(self, option: QStyleOptionButton, painter: QPainter) -> None:
        """The frame, and for a menu button Breeze's chevron in place of Fusion's arrow"""
        pressed = option.state & (QStyle.StateFlag.State_Sunken | QStyle.StateFlag.State_On)
        if pressed or not option.features & BF.Flat:  # a flat button is bare until pressed
            draw_button_frame(painter, option)
        if not option.features & BF.HasMenu:
            return
        inner = option.rect.adjusted(BUTTON_FRAME, 0, -BUTTON_FRAME - BUTTON_MARGIN, 0)
        arrow = QRect(
            inner.right() - INDICATOR_WIDTH + 1, inner.top(), INDICATOR_WIDTH, inner.height()
        )
        arrow = QStyle.visualRect(option.direction, option.rect, arrow)
        enabled = bool(option.state & QStyle.StateFlag.State_Enabled)
        group = QPalette.ColorGroup.Normal if enabled else QPalette.ColorGroup.Disabled
        draw_chevron(painter, arrow, option.palette.color(group, QPalette.ColorRole.ButtonText))

    @staticmethod
    def _draw_tab(option: QStyleOptionTab, painter: QPainter) -> None:
        """Breeze's renderTabBarTab, for a document-mode tab"""
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        shape = option.shape
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not selected:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(tab_fill(option.palette, selected=False))
            painter.drawRect(unselected_tab_rect(option))
            painter.restore()
            return
        # Half a pixel in, so the outline lands on whole pixels; the open side runs on past the
        # edge so neither it nor its rounded corners show
        rect = past_open_side(QRectF(option.rect).adjusted(0.5, 0.5, -0.5, -0.5), shape)
        painter.setClipRect(option.rect)
        painter.setPen(QPen(frame_outline(option.palette), 1.0))
        painter.setBrush(tab_fill(option.palette, selected=True))
        painter.drawRoundedRect(rect, TAB_RADIUS - 0.5, TAB_RADIUS - 0.5)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(option.palette.color(QPalette.ColorRole.Highlight))
        strip = QPainterPath()
        strip.addRoundedRect(past_open_side(QRectF(option.rect), shape), TAB_RADIUS, TAB_RADIUS)
        band = QPainterPath()
        band.addRect(highlight_rect(QRectF(option.rect), shape))
        painter.drawPath(strip.intersected(band))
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
