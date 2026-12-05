"""The Mac's widget style: Fusion with Breeze's scrollbars, push buttons, document-mode tabs and close cross."""

import pytest
from PyQt6.QtCore import QMargins, QRect, QSize, Qt
from PyQt6.QtGui import QColor, QImage, QPainter, QPalette
from PyQt6.QtWidgets import (
    QMenu,
    QPushButton,
    QScrollBar,
    QStyle,
    QStyleFactory,
    QStyleOption,
    QStyleOptionButton,
    QStyleOptionSlider,
    QStyleOptionTab,
    QStyleOptionTabBarBase,
    QStyleOptionViewItem,
    QTabBar,
    QToolButton,
)

from tarot_canvas.ui.style import fusion_style
from tarot_canvas.ui.style.fusion_style import (
    HANDLE_MIN,
    SCROLLBAR_EXTENT,
    breeze_fusion,
)

SC = QStyle.SubControl
CC = QStyle.ComplexControl


@pytest.fixture
def style(qapp):
    return breeze_fusion()


@pytest.fixture
def bar(qtbot, style):
    bar = QScrollBar(Qt.Orientation.Vertical)
    bar.setStyle(style)
    bar.setRange(0, 900)
    bar.setPageStep(100)
    bar.resize(SCROLLBAR_EXTENT, 400)
    qtbot.addWidget(bar)
    return bar


def rect_of(bar, sub):
    option = QStyleOptionSlider()
    bar.initStyleOption(option)
    return bar.style().subControlRect(CC.CC_ScrollBar, option, sub, bar)


def test_it_is_fusion_underneath(style):
    assert style.baseStyle().name().lower() == "fusion"


def test_the_bar_is_thin_and_has_no_arrows(bar):
    assert bar.sizeHint().width() == SCROLLBAR_EXTENT
    assert rect_of(bar, SC.SC_ScrollBarAddLine).isEmpty()
    assert rect_of(bar, SC.SC_ScrollBarSubLine).isEmpty()
    assert rect_of(bar, SC.SC_ScrollBarGroove) == bar.rect()


def test_the_handle_is_sized_by_the_page_and_moves_with_the_value(bar):
    top = rect_of(bar, SC.SC_ScrollBarSlider)
    assert top.top() == 0
    assert top.height() == 400 * 100 // 1000

    bar.setValue(bar.maximum())
    bottom = rect_of(bar, SC.SC_ScrollBarSlider)
    assert bottom.bottom() == bar.rect().bottom()
    assert bottom.height() == top.height()


def test_a_long_document_keeps_a_grabbable_handle(bar):
    bar.setRange(0, 1_000_000)

    assert rect_of(bar, SC.SC_ScrollBarSlider).height() == HANDLE_MIN


def test_the_pages_lie_either_side_of_the_handle(bar):
    bar.setValue(450)
    slider = rect_of(bar, SC.SC_ScrollBarSlider)

    assert rect_of(bar, SC.SC_ScrollBarSubPage).bottom() == slider.top() - 1
    assert rect_of(bar, SC.SC_ScrollBarAddPage).top() == slider.bottom() + 1


def test_a_click_above_the_handle_pages_up(bar):
    bar.setValue(bar.maximum())
    option = QStyleOptionSlider()
    bar.initStyleOption(option)
    hit = bar.style().hitTestComplexControl(CC.CC_ScrollBar, option, bar.rect().topLeft(), bar)

    assert hit == SC.SC_ScrollBarSubPage


def painted(draw, side=24):
    image = QImage(side, side, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    draw(painter, QRect(0, 0, side, side))
    painter.end()
    return image


def opaque(image):
    return sum(
        1
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha()
    )


DARK = QPalette(QColor(32, 35, 38))
DARK.setColor(QPalette.ColorRole.WindowText, QColor(252, 252, 252))
DARK.setColor(QPalette.ColorRole.Highlight, QColor(61, 174, 233))


def close_button(style: QStyle, state: QStyle.StateFlag) -> QImage:
    def draw(painter: QPainter, rect: QRect) -> None:
        option = QStyleOption()
        option.rect = rect
        option.palette = DARK
        option.state = state
        style.drawPrimitive(QStyle.PrimitiveElement.PE_IndicatorTabClose, option, painter)

    return painted(draw, side=fusion_style.CLOSE_SIZE)


def test_the_tab_close_cross_is_small_and_half_way_to_the_window(style: QStyle) -> None:
    image = close_button(style, QStyle.StateFlag.State_Enabled)

    inked = [
        (x, y)
        for x in range(image.width())
        for y in range(image.height())
        if image.pixelColor(x, y).alpha() > 64  # past the antialiased fringe
    ]
    xs, ys = [x for x, _ in inked], [y for _, y in inked]
    # Breeze's arms run 5..13 of 18; the cross fills about half the button
    assert max(xs) - min(xs) <= fusion_style.CLOSE_SIZE // 2 + 1
    assert max(ys) - min(ys) <= fusion_style.CLOSE_SIZE // 2 + 1
    centre = image.pixelColor(fusion_style.CLOSE_SIZE // 2, fusion_style.CLOSE_SIZE // 2)
    assert centre.red() < 200  # grey, not the label's near-white


def test_a_hovered_tab_close_is_a_red_disc_with_the_cross_cut_out(style: QStyle) -> None:
    state = QStyle.StateFlag.State_Enabled | QStyle.StateFlag.State_Raised
    image = close_button(style, state)

    middle = fusion_style.CLOSE_SIZE // 2
    rim = image.pixelColor(middle, 1)
    assert rim.alpha() and rim.red() > rim.green()
    assert image.pixelColor(middle, middle).alpha() < 128  # the cross shows the tab through it


def tab_option(
    shape: QTabBar.Shape = QTabBar.Shape.RoundedNorth, selected: bool = False
) -> QStyleOptionTab:
    option = QStyleOptionTab()
    option.rect = QRect(0, 0, 60, 30)
    option.palette = DARK
    option.shape = shape
    option.documentMode = True
    option.position = QStyleOptionTab.TabPosition.Middle
    option.state = QStyle.StateFlag.State_Enabled
    if selected:
        option.state |= QStyle.StateFlag.State_Selected
    return option


def tab_image(style: QStyle, option: QStyleOptionTab) -> QImage:
    image = QImage(option.rect.size(), QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    style.drawControl(QStyle.ControlElement.CE_TabBarTabShape, option, painter)
    painter.end()
    return image


def test_an_unselected_tab_is_darker_than_the_window(style: QStyle) -> None:
    image = tab_image(style, tab_option())

    fill = image.pixelColor(30, 15)
    assert (
        fill.rgb()
        == DARK.color(QPalette.ColorRole.Window).darker(fusion_style.TAB_UNSELECTED_DARKER).rgb()
    )


@pytest.mark.parametrize(
    "shape, outer, open_edge",
    [
        (QTabBar.Shape.RoundedNorth, (30, 1), (30, 29)),
        (QTabBar.Shape.RoundedSouth, (30, 28), (30, 0)),
        (QTabBar.Shape.RoundedWest, (1, 15), (59, 15)),
        (QTabBar.Shape.RoundedEast, (58, 15), (0, 15)),
    ],
)
def test_a_selected_tab_is_highlit_outside_and_opens_into_the_page(
    style: QStyle, shape: QTabBar.Shape, outer: tuple[int, int], open_edge: tuple[int, int]
) -> None:
    image = tab_image(style, tab_option(shape, selected=True))

    assert image.pixelColor(*outer).rgb() == DARK.color(QPalette.ColorRole.Highlight).rgb()
    # The page's edge is the window itself: no outline between tab and page
    assert image.pixelColor(*open_edge).rgb() == DARK.color(QPalette.ColorRole.Window).rgb()


def test_a_document_mode_row_has_no_base_line(style: QStyle) -> None:
    option = QStyleOptionTabBarBase()
    option.rect = QRect(0, 0, 60, 4)
    option.palette = DARK
    option.documentMode = True
    image = QImage(60, 4, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    painter = QPainter(image)
    style.drawPrimitive(QStyle.PrimitiveElement.PE_FrameTabBarBase, option, painter)
    painter.end()

    assert not opaque(image)


def test_the_selected_tabs_label_stays_put(style: QStyle) -> None:
    PM = QStyle.PixelMetric
    assert style.pixelMetric(PM.PM_TabBarTabShiftVertical) == 0
    assert style.pixelMetric(PM.PM_TabBarTabShiftHorizontal) == 0


def test_the_handle_darkens_on_hover():
    palette = QPalette(QColor("white"))
    rest = fusion_style.handle_colour(palette, hovered=False)
    hover = fusion_style.handle_colour(palette, hovered=True)

    assert rest.rgb() == hover.rgb() == palette.color(QPalette.ColorRole.WindowText).rgb()
    assert hover.alphaF() > rest.alphaF()


def test_a_list_view_draws_small_icons_as_breeze_does(style: QStyle) -> None:
    PM = QStyle.PixelMetric
    assert style.pixelMetric(PM.PM_ListViewIconSize) == style.pixelMetric(PM.PM_SmallIconSize)


def test_an_item_view_row_is_padded_on_every_side(style: QStyle) -> None:
    fusion = QStyleFactory.create("Fusion")
    option = QStyleOptionViewItem()
    contents = QSize(100, 16)
    bare = fusion.sizeFromContents(QStyle.ContentsType.CT_ItemViewItem, option, contents)

    padded = style.sizeFromContents(QStyle.ContentsType.CT_ItemViewItem, option, contents)

    assert padded == bare.grownBy(QMargins(*[fusion_style.ITEM_MARGIN] * 4))


def test_a_selection_is_part_way_from_base_to_highlight() -> None:
    palette = QPalette()
    group = QPalette.ColorGroup.Active
    palette.setColor(group, QPalette.ColorRole.Base, QColor(0, 0, 0))
    palette.setColor(group, QPalette.ColorRole.Highlight, QColor(100, 200, 250))

    colour = fusion_style.selection_colour(palette, group)

    mix = fusion_style.SELECTION_MIX
    assert (colour.red(), colour.green(), colour.blue()) == (
        round(100 * mix),
        round(200 * mix),
        round(250 * mix),
    )


@pytest.mark.parametrize(
    "mode, widened",
    [
        (QToolButton.ToolButtonPopupMode.InstantPopup, True),
        (QToolButton.ToolButtonPopupMode.MenuButtonPopup, False),
    ],
)
def test_a_menu_button_makes_room_for_its_chevron(
    qtbot, style: QStyle, mode: QToolButton.ToolButtonPopupMode, widened: bool
) -> None:
    def width(with_style: QStyle) -> int:
        button = QToolButton()
        qtbot.addWidget(button)
        button.setStyle(with_style)
        button.setText("Rider-Waite-Smith Tarot")
        button.setMenu(QMenu(button))
        button.setPopupMode(mode)
        return button.sizeHint().width()

    extra = width(style) - width(QStyleFactory.create("Fusion"))

    assert extra == (fusion_style.INDICATOR_WIDTH if widened else 0)


def test_a_push_button_is_breezes_height_and_minimum_width(qtbot, style: QStyle) -> None:
    button = QPushButton("OK")
    qtbot.addWidget(button)
    button.setStyle(style)
    line = button.fontMetrics().height()
    frame = 2 * (fusion_style.BUTTON_MARGIN + fusion_style.BUTTON_FRAME)

    hint = button.sizeHint()

    assert hint.height() == line + frame
    assert hint.width() == fusion_style.BUTTON_MIN_WIDTH + 2 * fusion_style.BUTTON_FRAME


def button_option(state: QStyle.StateFlag) -> QStyleOptionButton:
    option = QStyleOptionButton()
    option.palette = DARK
    option.state = QStyle.StateFlag.State_Enabled | state
    return option


def test_a_button_at_rest_is_its_fill_in_a_faint_outline() -> None:
    fill, outline = fusion_style.button_colours(button_option(QStyle.StateFlag.State_None))

    assert fill.rgb() == DARK.color(QPalette.ColorRole.Button).rgb()
    assert outline.rgb() not in (fill.rgb(), DARK.color(QPalette.ColorRole.Highlight).rgb())


@pytest.mark.parametrize("state", [QStyle.StateFlag.State_MouseOver, QStyle.StateFlag.State_Sunken])
def test_a_hovered_or_pressed_button_is_outlined_in_highlight(state: QStyle.StateFlag) -> None:
    _, outline = fusion_style.button_colours(button_option(state))

    assert outline.rgb() == DARK.color(QPalette.ColorRole.Highlight).rgb()


def test_a_menu_button_draws_a_chevron_beside_its_label(qtbot, style: QStyle) -> None:
    def chevron_column(with_menu: bool) -> list[int]:
        button = QPushButton("New Reading")
        qtbot.addWidget(button)
        button.setStyle(style)
        button.setPalette(DARK)
        if with_menu:
            button.setMenu(QMenu(button))
        button.setFixedSize(200, 32)
        image = button.grab().toImage()
        scale = image.devicePixelRatio()
        # The chevron's middle, clear of the centred label
        inner_right = 200 - fusion_style.BUTTON_FRAME - fusion_style.BUTTON_MARGIN
        x = round((inner_right - fusion_style.INDICATOR_WIDTH / 2) * scale)
        return [image.pixelColor(x, y).rgb() for y in range(image.height())]

    assert chevron_column(with_menu=True) != chevron_column(with_menu=False)
