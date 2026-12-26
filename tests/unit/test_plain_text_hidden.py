"""What counts as a hidden character: the joiner inside a composed emoji is typed by every phone, anywhere else it hides something."""
import pytest
from campus247.domain.shared.plain_text import has_hidden


@pytest.mark.parametrize("text, hidden", [
    ("Gia đình em có việc \U0001f468\u200d\U0001f469\u200d\U0001f467", False), ("Em đi khám \U0001f9d1\U0001f3fb\u200d\u2695\ufe0f", False), ("\u2764\ufe0f\u200d\U0001f525", False),
    ("Em\u200dbị ốm", True), ("Em bị ốm\u200b", True), ("\U0001f468\u200dốm", True), ("ốm\u200d\U0001f468", True), ("\u202eốm", True), ("Dòng một\nDòng hai\t.", False), ("a\x00b", True)])
def test_only_a_joiner_between_two_pictures_is_let_through(text, hidden):
    assert has_hidden(text) is hidden
