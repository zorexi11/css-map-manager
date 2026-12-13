"""A local bookmark list with a lightweight offline snapshot for each map."""
import json
import os
import tempfile
from pathlib import Path


def favorite_snapshot(row):
    return {
        "_idRow": row["_idRow"],
        "_sName": row["_sName"],
        "_tsDateAdded": row.get("_tsDateAdded"),
        "_aSubCategory": {"_sName": ((row.get("_aSubCategory") or row.get("_aCategory") or {})
                                    .get("_sName") or "Maps")},
        "_aSubmitter": {"_sName": (row.get("_aSubmitter") or {}).get("_sName") or "Unbekannt"},
        **{key: row[key] for key in ("_nDownloadCount", "_nLikeCount", "_nViewCount") if key in row},
    }


class Favorites:
    def __init__(self, path=None):
        self.path = path or Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "CSS Map Manager/favorites.json"
        self.rows = {}
        self.load_error = ""
        try:
            entries = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(entries, list) or any(
                not isinstance(row, dict) or type(row.get("_idRow")) is not int
                or row["_idRow"] <= 0 or not isinstance(row.get("_sName"), str) for row in entries
            ):
                raise ValueError("Unerwartetes Dateiformat")
            self.rows = {str(row["_idRow"]): favorite_snapshot(row) for row in entries}
        except FileNotFoundError:
            pass
        except (OSError, UnicodeError, ValueError, AttributeError) as error:
            self.load_error = f"Favoritendatei konnte nicht gelesen werden: {error}"

    def toggle(self, row):
        if self.load_error:
            raise ValueError(self.load_error)
        rows = self.rows.copy()
        key = str(row["_idRow"])
        added = key not in rows
        if added:
            rows[key] = favorite_snapshot(row)
        else:
            del rows[key]
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=self.path.parent,
                                             prefix="favorites-", suffix=".tmp", delete=False) as file:
                temporary = Path(file.name)
                json.dump(list(rows.values()), file, ensure_ascii=False, indent=2)
            temporary.replace(self.path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
        self.rows = rows
        return added

    def matching(self, term):
        folded = term.casefold()
        return [row for row in reversed(tuple(self.rows.values()))
                if folded in row["_sName"].casefold()]
