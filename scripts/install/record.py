"""The wiring record: whose this home is, what was put into it, and what can be undone.

It is written before the first change (`applying`) and after the last (`ok`), so a stopped
run always leaves a truthful account. What it says to delete is still proven on the disk:
a digest that no longer matches is the user's edit. In the state `declined` nothing of ours stands in
the home but the record, which keeps an owner's no; in the state `agreed` it keeps their yes until there
is something to put there, and beside what was put there the key `agreed` does. What they said of a
home that was not there yet stands in the other one's record, under `left_out` or `let_in`. The key
`leaving` stands from before the first removal to the last: a no holds from the moment it was said, and
a run that stopped half-way is finished by the next one.
"""

import json
from pathlib import Path
from typing import Any, Dict, Optional

from . import files

REL = "minder-memory/.wiring.json"
SCHEMA = 1
DECLINED = "declined"
AGREED = "agreed"           # a state, and the key that outlives it
LEAVING = "leaving"
LEFT_OUT, LET_IN = "left_out", "let_in"     # the homes; a record without the key names none


def empty(clone: Path) -> Dict[str, Any]:
    return {"schema": SCHEMA, "state": "applying", "clone": str(clone), "mode": "link",
            "entries": {}, "displaced": [], "created": [], "separator": "", "entry_copy": None}


def knows(noted: Dict[str, Any], digest: str) -> bool:
    """Is it the digest of what was written, or (`was`) of what a run under way replaces?"""
    return digest in (noted.get("sha256"), noted.get("was"))


def _inside(rel: Any) -> bool:
    return isinstance(rel, str) and bool(rel) and not Path(rel).is_absolute() \
        and ".." not in Path(rel).parts


def _valid(data: Any) -> bool:
    if not isinstance(data, dict) or data.get("schema") != SCHEMA:
        return False
    if set(empty(Path("x"))) - set(data):
        return False
    entries, displaced, copy = data["entries"], data["displaced"], data["entry_copy"]
    named = [data.get(word, []) for word in (LEFT_OUT, LET_IN)]
    return (all(isinstance(homes, list) and all(isinstance(home, str) and home for home in homes)
                for homes in named)
            and all(isinstance(data.get(key, False), bool) for key in (AGREED, LEAVING))
            and data["state"] in ("applying", "ok", DECLINED, AGREED) and data["mode"] in ("link", "copy")
            and isinstance(data["clone"], str) and bool(data["clone"])
            and isinstance(data["separator"], str)
            and isinstance(entries, dict)
            and all(_inside(k) and isinstance(v, dict) for k, v in entries.items())
            and isinstance(displaced, list)
            and all(isinstance(d, dict) and _inside(d.get("backup")) and _inside(d.get("place"))
                    for d in displaced)
            and isinstance(data["created"], list) and all(_inside(c) for c in data["created"])
            and (copy is None or isinstance(copy, dict)
                 and isinstance(copy.get("path"), str) and isinstance(copy.get("sha256"), str)))


def load(home: Path) -> Optional[Dict[str, Any]]:
    """The record, or None when there is none or it cannot be read as one."""
    try:
        data = json.loads((home / REL).read_bytes().decode("utf-8"))
    except (OSError, ValueError):
        return None
    return data if _valid(data) else None


def save(home: Path, data: Dict[str, Any]) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True) + "\n"
    files.write(home / REL, text.encode("utf-8", "surrogateescape"))
