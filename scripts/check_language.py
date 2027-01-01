"""What a language file lacks and what in it nothing uses any more.

    python scripts/check_language.py            # every language
    python scripts/check_language.py es

A text of the interface is written in the code in English, as ``tr("…")`` or ``counted("…",
"…")``.  Names that the program uses itself, such as "Cuboid", are shown with ``tr(name)``;
they are listed in :func:`names`, because no search in the code can find them.
"""

import ast
import importlib
import json
import os
import string
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PARTS = "ui", "models", "processing", "export", "utils", "lab"


def files():
    return [ROOT / "main.py", ROOT / "config.py",
            *sorted(path for part in PARTS for path in (ROOT / part).rglob("*.py"))]


def written():
    """``{key: (file, line)}`` of every text in the code, and ``[(file, line)]`` of the names."""
    found, by_name = {}, []
    for path in files():
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            name = call.func.id if isinstance(call, ast.Call) and isinstance(
                call.func, ast.Name) else ""
            if name not in ("tr", "counted"):
                continue
            place = f"{path.relative_to(ROOT)}:{call.lineno}"
            sense = next((word.value.value for word in call.keywords if word.arg == "sense"), None)
            for given in call.args[:1] if name == "tr" else call.args[1:3]:
                texts = _texts(given)
                if texts is None:
                    by_name.append(place)
                for text in texts or ():
                    found.setdefault(f"{text}|{sense}" if sense else text, place)
    return found, by_name


def _texts(node):
    if isinstance(node, ast.Constant):
        return [node.value]
    if isinstance(node, ast.IfExp):
        first, second = _texts(node.body), _texts(node.orelse)
        return first + second if first and second else None
    return None


def choices():
    """``{place: names}`` of every ``Choice([…])`` in the code; a Choice shows names."""
    found = {}
    for path in (ROOT / "ui").rglob("*.py"):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not (isinstance(call, ast.Call) and call.args and isinstance(call.func, ast.Name)
                    and call.func.id == "Choice"):
                continue
            place = path.relative_to(ROOT)
            module = importlib.import_module(".".join(place.with_suffix("").parts))
            made = compile(ast.Expression(call.args[0]), str(place), "eval")
            found[f"{place}:{call.lineno}"] = list(eval(made, vars(module)))
    return found


def lists():
    """``{where: names}`` of all that is shown with ``tr(name)``."""
    from lab import figures, methods, model, tables
    from lab.sound import MEASURES
    from models import presets, recipe
    from ui.lab import chart_style, figure, import_dialog, marks_list, tables_panel
    from ui.preview import look, move_presets, render_dialog, render_video, scan_model
    from ui.widgets.view_panels import SpinPanel
    from utils import language

    columns = {*tables.OBSERVATIONS, *tables.SHOTS, *tables.THEMES, *MEASURES, "unit_id"}
    fixed = {*model.TRANSITIONS, *model.ORIGINS, *model.MEMBER_TYPES, *model.GEOMETRY}
    return choices() | {
        "directions of a slit": ["L→R", "R→L", "T→B", "B→T"],
        "kinds of file": render_dialog._KINDS,
        "modes": recipe.FIELDS,
        "presets": {name for made in presets.BUILT_IN.values() for name in made},
        "looks": look.BUILT_IN,
        "moves": move_presets.PRESETS,
        "sizes": render_video.SIZES,
        "grounds": render_dialog._BACKGROUNDS,
        "grounds of a figure": figure.GROUNDS,
        "speeds": SpinPanel.PRESETS,
        "scans": scan_model.MODES,
        "colours of a chart": chart_style._PARTS,
        "sections of the methods": methods.SECTIONS,
        "marks": marks_list.HEADINGS,
        "import": [text for texts in import_dialog._WORDS.values() for text in texts],
        "counted in a chart": [text for texts in figures._THINGS.values() for text in texts],
        "columns": {tables_panel.heading(name) for name in columns
                    if name not in tables_panel._TITLES},
        "values": {f"{name}|value" for name in fixed},
        "tables": {f"{name}|table" for name in tables_panel._FIRST},
        "fields": {f"{name}|field" for name in (
            "label", "note", "tags", "category", "title", "director", "archive", "year")},
        "ways to combine": {f"{name}|combine" for name in tables.COMBINE},
        "anything else": ["Picture", "{n} chosen shots", "{n} chosen sections",
                          "{n} chosen items",
                          "KinoVolume uses this language the next time that you open it",
                          "KinoVolume opens again to speak {language}.",
                          "What is open now comes back.", "Later"],
        "months": language._MONTHS,
    }


def names():
    """Every key that is shown with ``tr(name)``."""
    return {name for found in lists().values() for name in found}


def fields(text):
    """The places for values in a text."""
    return {name for _, name, _, _ in string.Formatter().parse(text) if name is not None}


def differences(code):
    """``(missing, unused, wrong)`` of a language: keys, keys, and why keys are wrong."""
    words = json.loads((ROOT / f"resources/language/{code}.json").read_text(encoding="utf-8"))
    needed = {**{name: "" for name in names()}, **written()[0]}
    wrong = {}
    for key, text in words.items():
        if key not in needed:
            continue
        there, here = fields(key), fields(text)
        # "1 film" and "un segundo" need no number
        if here - there or (there - here) - {"n"}:
            wrong[key] = f"{sorted(there)} is not {sorted(here)}"
        elif (key[:1].isspace(), key.split("|")[0][-1:].isspace()) != (
                text[:1].isspace(), text[-1:].isspace()):
            wrong[key] = "the spaces at the ends differ"
    return ({key: place for key, place in needed.items() if key not in words},
            [key for key in words if key not in needed], wrong)


def main(codes):
    good = True
    for code in codes or sorted(path.stem for path in (ROOT / "resources/language").glob("*.json")):
        missing, unused, wrong = differences(code)
        for key, place in missing.items():
            print(f"{code}: no translation of {key!r}  {place}")
        for key in unused:
            print(f"{code}: nothing uses {key!r}")
        for key, why in wrong.items():
            print(f"{code}: {key!r}: {why}")
        good = good and not (missing or unused or wrong)
        print(f"{code}: {len(missing)} missing, {len(unused)} unused, {len(wrong)} wrong")
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
