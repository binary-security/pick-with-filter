import curses
import textwrap
from collections import namedtuple
from collections.abc import Container, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Any, Generic, TypeVar

import cadule

from .backend import Backend
from .blessed_backend import BlessedBackend
from .curses_backend import CursesBackend

__all__ = [
    "Picker",
    "pick",
    "Option",
    "Position",
    "Backend",
    "CursesBackend",
    "BlessedBackend",
    "__call__",
    "SYMBOL_CIRCLE_FILLED",
    "SYMBOL_CIRCLE_EMPTY",
]


@dataclass
class Option:
    label: str
    value: Any = None
    description: str | None = None
    enabled: bool = True


KEYS_ENTER = (curses.KEY_ENTER, ord("\n"), ord("\r"))
KEYS_UP = (curses.KEY_UP,)
KEYS_DOWN = (curses.KEY_DOWN,)
KEYS_SELECT = (curses.KEY_RIGHT, ord(" "))

KEYS_SEARCH = tuple(range(ord("a"), ord("z") + 1)) + tuple(range(ord("A"), ord("Z") + 1)) + tuple(range(ord("0"), ord("9") + 1))
KEYS_BACKSPACE = (curses.KEY_BACKSPACE, ord("\b"), 127)

SYMBOL_CIRCLE_FILLED = "(x)"
SYMBOL_CIRCLE_EMPTY = "( )"

OPTION_T = TypeVar("OPTION_T", str, Option)
PICK_RETURN_T = tuple[OPTION_T, int]

Position = namedtuple('Position', ['y', 'x'])


@dataclass
class Picker(Generic[OPTION_T]):
    options: Sequence[OPTION_T]
    title: str | None = None
    indicator: str = "*"
    default_index: int = 0
    multiselect: bool = False
    min_selection_count: int = 0
    selected_indexes: list[int] = field(init=False, default_factory=list)
    index: int = field(init=False, default=0)
    screen: curses.window | None = None
    position: Position = Position(0, 0)
    clear_screen: bool = True
    quit_keys: Container[int] | Iterable[int] | None = None
    search_string: str = ""
    backend: str | Backend = "curses"

    def __post_init__(self) -> None:
        if len(self.options) == 0:
            raise ValueError("options should not be an empty list")

        if self.default_index < -len(self.options) or self.default_index >= len(self.options):
            raise ValueError("default_index is out of range of options")

        if self.default_index < 0:
            self.default_index += len(self.options)

        if all(isinstance(option, Option) and not option.enabled for option in self.options):
            raise ValueError(
                "all given options are disabled, you must at least have one enabled option."
            )

        # Indexes (into self.options) of the options matching the search string.
        # self.index is a position in this list, not in self.options.
        self.filtered_indexes: list[int] = list(range(len(self.options)))
        self.index = self.default_index
        if not self._is_enabled(self.options[self.index]):
            self.move_down()

    @property
    def filtered_options(self) -> list[OPTION_T]:
        return [self.options[i] for i in self.filtered_indexes]

    @staticmethod
    def _is_enabled(option: OPTION_T) -> bool:
        return not isinstance(option, Option) or option.enabled

    @staticmethod
    def _label(option: OPTION_T) -> str:
        return option.label if isinstance(option, Option) else str(option)

    def _move(self, step: int) -> None:
        if not any(self._is_enabled(o) for o in self.filtered_options):
            return
        while True:
            self.index = (self.index + step) % len(self.filtered_indexes)
            if self._is_enabled(self.filtered_options[self.index]):
                break

    def move_up(self) -> None:
        self._move(-1)

    def move_down(self) -> None:
        self._move(1)

    def current_option_index(self) -> int | None:
        """Index (into self.options) of the highlighted option, or None if the
        search matches nothing."""
        if not self.filtered_indexes:
            return None
        return self.filtered_indexes[self.index]

    def mark_index(self) -> None:
        if not self.multiselect:
            return
        index = self.current_option_index()
        if index is None or not self._is_enabled(self.options[index]):
            return
        if index in self.selected_indexes:
            self.selected_indexes.remove(index)
        else:
            self.selected_indexes.append(index)

    def select_all(self) -> None:
        """Select all enabled options in multiselect mode."""
        if not self.multiselect:
            return
        self.selected_indexes = [
            i for i, option in enumerate(self.options) if self._is_enabled(option)
        ]

    def deselect_all(self) -> None:
        """Deselect all options in multiselect mode."""
        if not self.multiselect:
            return
        self.selected_indexes.clear()

    def get_selected(self) -> list[PICK_RETURN_T] | PICK_RETURN_T:
        """return the current selected option as a tuple: (option, index)
        or as a list of tuples (in case multiselect==True), in the order the
        options were marked. Indexes refer to the original options list.
        """
        if self.multiselect:
            return [(self.options[i], i) for i in self.selected_indexes]
        index = self.current_option_index()
        if index is None:
            raise IndexError("no option matches the current search")
        return self.options[index], index

    def get_title_lines(self, *, max_width: int = 80) -> list[str]:
        if not self.title:
            return []
        return self.get_lines_from_string(self.title, max_width=max_width)

    def get_lines_from_string(self, line: str, *, max_width: int = 80) -> list[str]:
        if "\n" in line:
            lines = line.split("\n")
        else:
            lines = textwrap.fill(line, max_width - 2, drop_whitespace=False).split("\n")
        return lines + [""]

    def get_option_lines(self) -> list[str]:
        lines: list[str] = []
        for index, option in enumerate(self.filtered_options):
            if index == self.index:
                prefix = self.indicator
            else:
                prefix = len(self.indicator) * " "

            if self.multiselect:
                symbol = (
                    SYMBOL_CIRCLE_FILLED
                    if self.filtered_indexes[index] in self.selected_indexes
                    else SYMBOL_CIRCLE_EMPTY
                )
                prefix = f"{prefix} {symbol}"

            lines.append(f"{prefix} {self._label(option)}")

        return lines

    def get_lines(self, *, max_width: int = 80) -> tuple[list[str], int]:
        title_lines = self.get_title_lines(max_width=max_width)
        option_lines = self.get_option_lines()
        lines = title_lines + option_lines
        current_line = self.index + len(title_lines) + 1
        return lines, current_line

    def draw(self, screen: Backend) -> None:
        """draw the UI on the screen, handle scroll if needed"""
        if self.clear_screen:
            screen.clear()

        max_y, max_x = screen.getmaxyx()
        if self.search_string:
            search_line = f"Search: {self.search_string}"
            search_lines = self.get_lines_from_string(search_line, max_width=max_x)
        else:
            search_lines = []
        y, x = self.position  # start point

        max_rows = max_y - y - len(search_lines) # the max rows we can draw for options, making space for search string

        lines, current_line = self.get_lines(max_width=max_x)

        # calculate how many lines we should scroll, relative to the top
        scroll_top = 0
        if current_line > max_rows:
            scroll_top = current_line - max_rows

        lines_to_draw = lines[scroll_top : scroll_top + max_rows] + search_lines

        description_present = False
        for option in self.options:
            if isinstance(option, Option) and option.description is not None:
                description_present = True
                break

        title_length = len(self.get_title_lines(max_width=max_x))

        for i, line in enumerate(lines_to_draw):
            if description_present and scroll_top + i >= title_length:
                screen.addnstr(y, x, line, max_x // 2 - 2)
            else:
                screen.addnstr(y, x, line, max_x - 2)
            y += 1

        current = self.current_option_index()
        current_option = self.options[current] if current is not None else None
        if isinstance(current_option, Option) and current_option.description is not None:
            description_lines = textwrap.fill(current_option.description, max_x // 2 - 2).split('\n')
            description_top = max(title_length - scroll_top, 0)

            for i, line in enumerate(description_lines):
                screen.addnstr(i + description_top, max_x // 2, line, max_x - 2)

        screen.refresh()

    def run_loop(
        self, screen: Backend, position: Position
    ) -> list[PICK_RETURN_T] | PICK_RETURN_T:
        while True:
            self.draw(screen)
            c = screen.getch()
            if self.quit_keys is not None and c in self.quit_keys:
                if self.multiselect:
                    return []
                return None, -1
            elif c in KEYS_UP:
                self.move_up()
            elif c in KEYS_DOWN:
                self.move_down()
            elif c in KEYS_SEARCH:
                self.search_string += chr(c)
                self.update_search()
            elif c in KEYS_BACKSPACE:
                self.search_string = self.search_string[:-1]
                self.update_search()
            elif c in KEYS_ENTER:
                if self.multiselect:
                    if len(self.selected_indexes) < self.min_selection_count:
                        continue
                elif self.current_option_index() is None:
                    continue  # nothing matches the search, nothing to return
                return self.get_selected()
            elif c in KEYS_SELECT and self.multiselect:
                self.mark_index()

    def update_search(self) -> None:
        current = self.current_option_index()
        needle = self.search_string.lower()
        self.filtered_indexes = [
            i for i, option in enumerate(self.options)
            if needle in self._label(option).lower()
        ]
        if current in self.filtered_indexes:
            self.index = self.filtered_indexes.index(current)
        else:
            self.index = 0
            if self.filtered_indexes and not self._is_enabled(self.filtered_options[0]):
                self.move_down()

    def _resolve_backend(self) -> Backend:
        if isinstance(self.backend, Backend):
            return self.backend
        if self.backend == "curses":
            return CursesBackend(screen=self.screen)
        if self.backend == "blessed":
            return BlessedBackend()
        raise ValueError(
            f"Unknown backend: {self.backend!r}. "
            "Use 'curses', 'blessed', or a Backend instance."
        )

    def config_curses(self) -> None:
        try:
            # use the default colors of the terminal
            curses.use_default_colors()
            # hide the cursor
            curses.curs_set(0)
        except Exception:
            # Curses failed to initialize color support, eg. when TERM=vt100
            curses.initscr()

    def _start(self, screen: curses.window):
        self.config_curses()
        return self.run_loop(CursesBackend(screen=screen), self.position)

    def start(self):
        backend = self._resolve_backend()
        if isinstance(backend, CursesBackend) and backend._screen is not None:
            # Embedded in an existing curses application (backward-compatible)
            last_cur = curses.curs_set(0)
            ret = self.run_loop(backend, self.position)
            if last_cur:
                curses.curs_set(last_cur)
            return ret
        elif isinstance(backend, CursesBackend):
            # Standalone curses mode
            def _curses_main(screen: curses.window):
                backend._screen = screen
                backend.setup()
                return self.run_loop(backend, self.position)
            return curses.wrapper(_curses_main)
        else:
            # Other backends (e.g. blessed)
            backend.setup()
            try:
                return self.run_loop(backend, self.position)
            finally:
                backend.teardown()


def pick(
    options: Sequence[OPTION_T],
    title: str | None = None,
    indicator: str = "*",
    default_index: int = 0,
    multiselect: bool = False,
    min_selection_count: int = 0,
    screen: curses.window | None = None,
    position: Position = Position(0, 0),
    clear_screen: bool = True,
    quit_keys: Container[int] | Iterable[int] | None = None,
    backend: str | Backend = "curses",
):
    picker: Picker = Picker(
        options=options,
        title=title,
        indicator=indicator,
        default_index=default_index,
        multiselect=multiselect,
        min_selection_count=min_selection_count,
        screen=screen,
        position=position,
        clear_screen=clear_screen,
        quit_keys=quit_keys,
        backend=backend,
    )
    return picker.start()


@cadule
def __call__(
    options: Sequence[OPTION_T],
    title: str | None = None,
    indicator: str = "*",
    default_index: int = 0,
    multiselect: bool = False,
    min_selection_count: int = 0,
    screen: curses.window | None = None,
    position: Position = Position(0, 0),
    clear_screen: bool = True,
    quit_keys: Container[int] | Iterable[int] | None = None,
    backend: str | Backend = "curses",
):
    return pick(
        options,
        title,
        indicator,
        default_index,
        multiselect,
        min_selection_count,
        screen,
        position,
        clear_screen,
        quit_keys,
        backend,
    )
