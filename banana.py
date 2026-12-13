"""Read-only GameBanana client for the Counter-Strike: Source map catalog."""
import hashlib
import json
import re
import time
from collections import OrderedDict
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

GAME, MAPS = 2, 5535
ARCHIVES = {".zip", ".rar", ".7z", ".bsp"}
MAX_DOWNLOAD = 768 * 1024**2
SORTS = {
    "Älteste zuerst": "Generic_Oldest",
    "Neueste zuerst": "Generic_Newest",
}
RANK_SORTS = {"Downloads": "Generic_MostDownloaded", "Likes": "Generic_MostLiked"}
STATS_URL = "https://api.gamebanana.com/Core/Item/Data"


def allowed_url(url, kind):
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (parsed.scheme != "https" or parsed.username is not None
            or parsed.password is not None or parsed.port not in (None, 443)):
        return False
    if kind == "api":
        return host == "gamebanana.com" and parsed.path.startswith("/apiv11/")
    if kind == "stats":
        return host == "api.gamebanana.com" and parsed.path == "/Core/Item/Data"
    if kind == "image":
        return host == "images.gamebanana.com" and parsed.path.startswith("/img/ss/")
    return bool(
        (host == "gamebanana.com" and re.fullmatch(r"/dl/[0-9]+", parsed.path))
        or ((host == "files.gamebanana.com" or re.fullmatch(r"filecache[0-9]*\.gamebanana\.com", host))
            and parsed.path.startswith("/mods/"))
    )


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class Banana:
    """Used from one worker. Every upstream request, including redirects, is paced."""

    def __init__(self):
        self.opener = build_opener(NoRedirect())
        self.next_request = 0.0
        self.cooldown = 0.0
        self.cache = OrderedDict()

    def open(self, url, kind):
        for _ in range(5):
            if not allowed_url(url, kind):
                raise ValueError("GameBanana hat eine unerwartete Zieladresse geliefert.")
            cooldown = self.cooldown - time.monotonic()
            if cooldown > 0:
                raise ValueError(f"GameBanana-Pause. Bitte in {int(cooldown) + 1} s erneut versuchen.")
            time.sleep(max(0, self.next_request - time.monotonic()))
            self.next_request = time.monotonic() + 1.0
            request = Request(url, headers={"User-Agent": "CSSMapManager/1.1.1 (Windows desktop)",
                                            "Accept": "application/json" if kind in {"api", "stats"} else "*/*"})
            try:
                return self.opener.open(request, timeout=18)
            except HTTPError as error:
                with error:
                    if error.code in (301, 302, 303, 307, 308) and error.headers.get("Location"):
                        url = urljoin(url, error.headers["Location"])
                        continue
                    retry = error.headers.get("Retry-After")
                    if error.code == 429 or (error.code == 503 and retry):
                        delay = 60
                        if retry:
                            try:
                                delay = int(retry)
                            except ValueError:
                                try:
                                    delay = parsedate_to_datetime(retry).timestamp() - time.time()
                                except (TypeError, ValueError, OverflowError):
                                    pass
                        delay = max(1, delay)
                        self.cooldown = time.monotonic() + delay
                        raise ValueError(f"GameBanana drosselt Anfragen. Bitte in {int(delay) + 1} s erneut versuchen.") from None
                    raise ValueError(f"GameBanana antwortet mit HTTP {error.code}.") from None
            except URLError as error:
                raise ValueError(f"GameBanana nicht erreichbar ({error.reason}).") from None
        raise ValueError("Zu viele GameBanana-Weiterleitungen.")

    def get(self, url, kind, limit, ttl):
        cached = self.cache.get(url)
        if cached and cached[0] > time.monotonic():
            self.cache.move_to_end(url)
            return cached[1]
        with self.open(url, kind) as response:
            data = response.read(limit + 1)
        if len(data) > limit:
            raise ValueError("GameBanana-Antwort zu groß.")
        value = json.loads(data) if kind in {"api", "stats"} else data
        if isinstance(value, dict) and "_sErrorCode" in value:
            raise ValueError(f"GameBanana-API: {value['_sErrorCode']}")
        self.cache[url] = time.monotonic() + ttl, value
        self.cache.move_to_end(url)
        while len(self.cache) > 24:
            self.cache.popitem(last=False)
        return value

    def api(self, path, **query):
        url = f"https://gamebanana.com/apiv11/{path}"
        if query:
            url += "?" + urlencode(query)
        return self.get(url, "api", 4 * 1024**2, 300)

    def categories(self):
        rows = self.api(f"ModCategory/{MAPS}/SubCategories")
        rows = [rows] if isinstance(rows, dict) else rows
        categories = {}
        for row in rows:
            match = re.fullmatch(r"https://gamebanana\.com/mods/cats/([0-9]+)", row.get("_sUrl", ""))
            if match:
                categories[row["_sName"]] = int(match[1])
        return dict(sorted(categories.items(), key=lambda pair: pair[0].casefold()))

    def browse(self, term, category, sort, year, page):
        order = RANK_SORTS.get(sort)
        if term:
            data = self.api("Util/Search/Results", _sSearchString=term,
                            _idGameRow=GAME, _sModelName="Mod", _nPage=page)
        else:
            data = self.api("Mod/Index", **{"_aFilters[Generic_Game]": GAME,
                            "_aFilters[Generic_Category]": category, "_sSort": order or SORTS[sort],
                            "_nPage": page, "_nPerpage": 24})
        records = data["_aRecords"]
        meta = data["_aMetadata"]
        more = bool(records) and not meta.get("_bIsComplete", False)
        if meta.get("_nRecordCount") is not None:
            more = more and page * meta["_nPerpage"] < meta["_nRecordCount"]
        first = (page - 1) * meta["_nPerpage"] + 1
        rows = []
        for position, row in enumerate(records, first):
            if year is not None:
                date = added_year(row)
                if date is None or date > year:
                    continue
            if (is_map(row) and row.get("_bHasFiles")
                    and (not term or category == MAPS or matches_category(row, category))):
                rows.append(dict(row, **({"rank": position} if order and not term else {})))
        warning = ""
        try:
            stats = self.map_stats([row["_idRow"] for row in rows])
        except (OSError, ValueError) as error:
            stats = {}
            warning = f"Downloadzahlen konnten nicht geladen werden: {error}"
        for row in rows:
            row.update(stats.get(row["_idRow"], {}))
        return rows, more, warning

    def map_stats(self, ids):
        if not ids:
            return {}
        query = urlencode({"itemtype[]": ["Mod"] * len(ids), "itemid[]": ids,
                           "fields[]": ["downloads,likes"] * len(ids)}, doseq=True)
        data = self.get(f"{STATS_URL}?{query}", "stats", 128 * 1024, 300)
        if not isinstance(data, list) or len(data) != len(ids):
            raise ValueError("GameBanana hat unerwartete Statistikdaten geliefert.")
        stats = {}
        for map_id, entry in zip(ids, data):
            if not isinstance(entry, list) or len(entry) != 2:
                continue
            stats[map_id] = {key: number for key, number in zip(("_nDownloadCount", "_nLikeCount"), entry)
                             if type(number) is int and number >= 0}
        if not any("_nDownloadCount" in values for values in stats.values()):
            raise ValueError("GameBanana hat keine Downloadzahlen geliefert.")
        return stats

    def profile(self, map_id):
        row = self.api(f"Mod/{int(map_id)}/ProfilePage")
        if not is_map(row) or row.get("_bIsTrashed") or row.get("_bIsWithheld") or row.get("_bIsPrivate"):
            raise ValueError("Dieser öffentliche CS:S-Map-Eintrag ist nicht verfügbar.")
        return row

    def picture(self, url):
        return self.get(url, "image", 6 * 1024**2, 1800)

    def download(self, entry, target, progress):
        url = entry["_sDownloadUrl"]
        expected = int(entry.get("_nFilesize") or 0)
        checksum = entry.get("_sMd5Checksum") or ""
        if not downloadable(entry) or expected < 0 or expected > MAX_DOWNLOAD:
            raise ValueError("Diese Datei ist gesperrt, zu groß oder wird nicht unterstützt.")
        digest = hashlib.md5(usedforsecurity=False)
        count, last = 0, 0.0
        with self.open(url, "download") as response, target.open("xb") as output:
            length = int(response.headers.get("Content-Length", "0"))
            if length > MAX_DOWNLOAD or (expected and length and expected != length):
                raise ValueError("Unerwartete Downloadgröße.")
            if response.headers.get_content_type() == "text/html":
                raise ValueError("GameBanana hat eine Webseite statt des Archivs geliefert.")
            while chunk := response.read(256 * 1024):
                count += len(chunk)
                if count > MAX_DOWNLOAD or (expected and count > expected):
                    raise ValueError("Download überschreitet die erwartete Größe.")
                output.write(chunk)
                digest.update(chunk)
                now = time.monotonic()
                if now - last >= 0.15:
                    progress(count, expected or length)
                    last = now
        if not count or (expected or length) not in (0, count):
            raise ValueError("Download ist unvollständig.")
        if checksum and digest.hexdigest() != checksum.casefold():
            raise ValueError("Download-Prüfsumme stimmt nicht mit GameBanana überein.")
        progress(count, expected or length or count)


def is_map(row):
    category = row.get("_aRootCategory") or row.get("_aSuperCategory") or row.get("_aCategory") or {}
    return ((row.get("_aGame") or {}).get("_idRow") == GAME
            and category.get("_sProfileUrl") == "https://gamebanana.com/mods/cats/5535")


def matches_category(row, category):
    return (row.get("_aSubCategory") or {}).get("_sProfileUrl") == f"https://gamebanana.com/mods/cats/{category}"


def added_year(row):
    timestamp = row.get("_tsDateAdded")
    if type(timestamp) is not int or timestamp <= 0:
        return None
    try:
        return datetime.fromtimestamp(timestamp, UTC).year
    except (OSError, OverflowError, ValueError):
        return None


def screenshots(row):
    result = []
    for image in (row.get("_aPreviewMedia") or {}).get("_aImages") or ():
        name = image.get("_sFile530") or image.get("_sFile")
        base = image.get("_sBaseUrl", "")
        if image.get("_sType") == "screenshot" and name and base:
            url = base.rstrip("/") + "/" + quote(name, safe="")
            if allowed_url(url, "image"):
                result.append(url)
    return result


def downloadable(entry):
    name = entry.get("_sFile") or ""
    url = entry.get("_sDownloadUrl") or ""
    return (
        Path(name).suffix.lower() in ARCHIVES
        and re.fullmatch(r"https://gamebanana\.com/dl/[0-9]+", url) is not None
        and (entry.get("_sAnalysisResult") or "").casefold() not in {"malicious", "unsafe", "failed", "error"}
        and (entry.get("_sAvResult") or "").casefold() in {"", "clean"}
    )
