"""StatusBar: state icon, message, progress, cancel and the per-page ◀ / next-step buttons."""

import pytest

from videovietdub.core import Progress
from videovietdub.ui import theme
from videovietdub.ui.activity import STATE_ICONS, ActivityStrip, StatusBar
from videovietdub.ui.pages.base import StepPage
from videovietdub.ui.state import StepId, UiState

pytestmark = pytest.mark.gui


@pytest.fixture
def bar(qtbot):
    bar = StatusBar()
    qtbot.addWidget(bar)
    bar.show()
    return bar


def page(step_id):
    return StepPage(step_id, "link", "phụ đề")


def test_alias_keeps_the_old_name():
    assert ActivityStrip is StatusBar


def test_idle_state_is_ready(bar):
    bar.show_progress(Progress("", "Sẵn sàng", detail="Dán liên kết video"), "idle")
    assert bar.status_label.full_text() == "Sẵn sàng" and bar.detail_label.full_text() == "Dán liên kết video"
    assert bar.state_icon.pixmap().isNull() is False
    assert bar.progress.isHidden() and bar.cancel_button.isHidden()


def test_running_without_ratio_is_indeterminate(bar):
    bar.show_progress(Progress("translate", "Đang kết nối"), "running")
    assert bar.progress.isVisible() and bar.progress.minimum() == 0 and bar.progress.maximum() == 0
    assert bar.percent_label.text() == "Đang chạy"


def test_running_with_ratio_shows_percentage(bar):
    bar.show_progress(Progress("translate", "Đang dịch", 0.42, "7/16 đoạn"), "running")
    assert bar.progress.maximum() == 100 and bar.progress.value() == 42
    assert bar.percent_label.text() == "42%" and bar.detail_label.full_text() == "7/16 đoạn"
    assert bar.state_icon.pixmap().isNull() is False


def test_done_and_error_states(bar):
    bar.show_progress(Progress("export", "Đã xuất", 1), "done")
    assert bar.percent_label.text() == "100%" and bar.progress.isVisible()
    bar.show_progress(Progress("voice", "Thao tác bị gián đoạn", detail="xem thông báo"), "error")
    assert bar.status_label.full_text() == "Thao tác bị gián đoạn" and bar.detail_label.full_text() == "xem thông báo"


def test_cancel_button_follows_state(bar, qtbot):
    bar.apply_state(UiState(busy=True, cancel_available=True))
    assert bar.cancel_button.isVisible()
    bar.apply_state(UiState(busy=False, cancel_available=False))
    assert bar.cancel_button.isHidden()
    with qtbot.waitSignal(bar.cancel_clicked):
        bar.cancel_button.click()


def test_next_and_previous_buttons_follow_the_page(bar, qtbot):
    first = page(StepId.SOURCE)
    bar.set_page(first)
    assert bar.next_button.text() == "Chép lời" and bar.next_button.isVisible()
    assert bar.prev_button.isHidden()
    with qtbot.waitSignal(bar.navigate):
        bar.next_button.click()
    last = page(StepId.EXPORT)
    bar.set_page(last)
    assert bar.next_button.isHidden() and bar.prev_button.isVisible()
    with qtbot.waitSignal(bar.navigate) as blocker:
        bar.prev_button.click()
    assert blocker.args == [StepId.REVIEW]


def test_navigation_is_blocked_while_busy(bar):
    bar.set_page(page(StepId.REVIEW))
    bar.apply_state(UiState(busy=True))
    assert not bar.next_button.isEnabled() and not bar.prev_button.isEnabled()
    bar.apply_state(UiState(busy=False))
    assert bar.next_button.isEnabled() and bar.prev_button.isEnabled()


def test_state_icons_are_defined():
    assert set(STATE_ICONS) == {"idle", "done", "waiting", "error", "running"}
    for name, _ in STATE_ICONS.values():
        assert (theme.ICONS_DIR / f"{name}.svg").is_file()
