"""Quick short enum names under PySide6.

PySide6 keeps an enum's members on the enum, ``QtCore.Qt.ItemDataRole
.DisplayRole``, and finds the short name ``QtCore.Qt.DisplayRole`` by
searching for it each time it is asked, about 3 microseconds a lookup. The
editor uses the short names, as PySide2 needs, in code that runs for every
cell and every graph item each time something paints, and dragging a
splitter beside the graph and the tables spent much of its time looking
them up.

``hoist`` puts each short name on its class once, as the very object the
search finds, so a lookup is an ordinary attribute again. A name two of a
class's enums share is left to the search, which keeps its own answer for
it, and nothing a class already has is covered over. PySide2's enums are
already on their classes, so there is nothing to do there.
"""
# Builtin
import enum


def hoist(*modules):
    """Put the short names of the enums of every class in modules on the
    class.

    :return: how many names were added
    """
    added = 0
    for module in modules:
        for class_name in dir(module):
            cls = getattr(module, class_name, None)
            if isinstance(cls, type):
                added += _hoist_class(cls)
    return added


def _hoist_class(cls):
    members = {}
    for value in list(vars(cls).values()):
        if isinstance(value, type) and issubclass(value, enum.Enum):
            for name, member in value.__members__.items():
                members.setdefault(name, []).append(member)
    added = 0
    for name, found in members.items():
        if len(found) != 1:
            continue
        if any(name in vars(base) for base in cls.__mro__):
            continue
        try:
            setattr(cls, name, found[0])
        except (AttributeError, TypeError):
            return added
        added += 1
    return added
