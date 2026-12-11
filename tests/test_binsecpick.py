import curses
from collections.abc import Sequence

from binsecpick import Backend, Option, Picker, pick


def test_move_up_down():
    title = "Please choose an option: "
    options = ["option1", "option2", "option3"]
    picker = Picker(options, title)
    picker.move_up()
    assert picker.get_selected() == ("option3", 2)
    picker.move_down()
    picker.move_down()
    assert picker.get_selected() == ("option2", 1)


def test_default_index():
    title = "Please choose an option: "
    options = ["option1", "option2", "option3"]
    picker = Picker(options, title, default_index=1)
    assert picker.get_selected() == ("option2", 1)


def test_get_lines():
    title = "Please choose an option: "
    options = ["option1", "option2", "option3"]
    picker = Picker(options, title, indicator="*")
    lines, current_line = picker.get_lines()
    assert lines == [title, "", "* option1", "  option2", "  option3"]
    assert current_line == 3


def test_no_title():
    options = ["option1", "option2", "option3"]
    picker = Picker(options)
    _, current_line = picker.get_lines()
    assert current_line == 1


def test_pick_list_of_non_str_and_option():
    # More details: https://github.com/aisk/pick/issues/120
    options = [{"key1": "value1"}, {"key2": "value2"}]
    picker = Picker(options)  # type: ignore
    lines, _ = picker.get_lines()
    assert lines == ["* {'key1': 'value1'}", "  {'key2': 'value2'}"]


class FakeBackend(Backend):
    """Backend that replays a fixed sequence of key presses."""

    def __init__(self, keys: Sequence[int | str]) -> None:
        self.keys = [ord(k) if isinstance(k, str) else k for k in keys]

    def setup(self) -> None: ...

    def teardown(self) -> None: ...

    def clear(self) -> None: ...

    def getmaxyx(self) -> tuple[int, int]:
        return 24, 80

    def addnstr(self, y: int, x: int, s: str, n: int) -> None: ...

    def getch(self) -> int:
        return self.keys.pop(0)

    def refresh(self) -> None: ...


DOWN = curses.KEY_DOWN
BACKSPACE = curses.KEY_BACKSPACE
LANGUAGES = ["Java", "JavaScript", "Python", "PHP", "C++"]


def test_multiselect_returns_marked_options():
    keys: list[int | str] = [" ", DOWN, DOWN, " ", "\n"]
    selected = pick(LANGUAGES, multiselect=True, backend=FakeBackend(keys))
    assert selected == [("Java", 0), ("Python", 2)]


def test_multiselect_unmark():
    keys: list[int | str] = [" ", DOWN, " ", " ", "\n"]  # mark Java, mark+unmark JavaScript
    selected = pick(LANGUAGES, multiselect=True, backend=FakeBackend(keys))
    assert selected == [("Java", 0)]


def test_multiselect_with_search():
    keys: list[int | str] = [
        "p", "h", "p", " ",          # filter to PHP and mark it
        BACKSPACE, BACKSPACE, BACKSPACE,
        "j", "a", "v", "a", "s", " ",  # filter to JavaScript and mark it
        "\n",
    ]
    selected = pick(LANGUAGES, multiselect=True, backend=FakeBackend(keys))
    # indexes refer to the original options list, not the filtered one
    assert selected == [("PHP", 3), ("JavaScript", 1)]


def test_multiselect_marks_survive_search():
    picker = Picker(LANGUAGES, multiselect=True)
    picker.move_down()
    picker.move_down()
    picker.mark_index()  # Python
    picker.search_string = "java"
    picker.update_search()
    assert picker.get_option_lines() == ["* ( ) Java", "  ( ) JavaScript"]
    picker.move_down()
    picker.mark_index()  # JavaScript
    picker.search_string = ""
    picker.update_search()
    assert picker.get_option_lines() == [
        "  ( ) Java",
        "* (x) JavaScript",
        "  (x) Python",
        "  ( ) PHP",
        "  ( ) C++",
    ]
    assert picker.get_selected() == [("Python", 2), ("JavaScript", 1)]


def test_multiselect_mark_with_no_search_results_is_noop():
    keys: list[int | str] = ["x", "y", "z", " ", "\n"]
    selected = pick(LANGUAGES, multiselect=True, backend=FakeBackend(keys))
    assert selected == []


def test_multiselect_a_and_d_are_search_keys():
    # "a" and "d" used to be select-all / deselect-all; they now type into search
    keys: list[int | str] = ["a", " ", "d", "\n"]
    picker = Picker(LANGUAGES, multiselect=True, backend=FakeBackend(keys))
    assert picker.start() == [("Java", 0)]
    assert picker.search_string == "ad"


def test_multiselect_min_selection_count():
    # first ENTER is ignored because nothing is marked yet
    keys: list[int | str] = ["\n", " ", "\n"]
    selected = pick(
        LANGUAGES, multiselect=True, min_selection_count=1, backend=FakeBackend(keys)
    )
    assert selected == [("Java", 0)]


def test_multiselect_quit_returns_empty_list():
    keys: list[int | str] = [" ", "q"]
    selected = pick(
        LANGUAGES, multiselect=True, quit_keys=[ord("q")], backend=FakeBackend(keys)
    )
    assert selected == []


def test_multiselect_skips_disabled_options():
    options = [Option("a"), Option("b", enabled=False), Option("c")]
    keys: list[int | str] = [" ", DOWN, " ", "\n"]
    selected = pick(options, multiselect=True, backend=FakeBackend(keys))
    assert selected == [(options[0], 0), (options[2], 2)]


def test_single_select_with_search_and_move():
    keys: list[int | str] = ["j", "a", "v", "a", DOWN, "\n"]
    assert pick(LANGUAGES, backend=FakeBackend(keys)) == ("JavaScript", 1)
