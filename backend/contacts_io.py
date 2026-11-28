"""vCard (2.1/3.0/4.0) and CSV parsing/formatting for contact import and export. Pure functions, no I/O."""

import csv
import io
import quopri
import re

MAX_BYTES = 2 * 1024 * 1024
MAX_CARDS = 5000

RawContact = dict  # {"name", "company", "notes", "numbers": [{"label", "number"}]}


def decode_bytes(data: bytes) -> str:
    """UTF-8 (with or without BOM) or UTF-16 with BOM; legacy exports fall back to cp1252."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff")):
        return data.decode("utf-16", errors="replace")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def _unescape(v: str) -> str:
    return re.sub(r"\\(.)", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v)


def _split_unescaped(v: str, sep: str) -> list[str]:
    out, cur, i = [], "", 0
    while i < len(v):
        if v[i] == "\\" and i + 1 < len(v):
            cur += v[i : i + 2]
            i += 2
        elif v[i] == sep:
            out.append(cur)
            cur = ""
            i += 1
        else:
            cur += v[i]
            i += 1
    out.append(cur)
    return out


MAX_LINE = 100_000  # a logical (unfolded) line longer than this is cut off; keeps joining linear


def _unfold(text: str) -> list[str]:
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    out: list[list[str]] = []
    sizes: list[int] = []
    for ln in lines:
        if ln[:1] in (" ", "\t") and out and sizes[-1] < MAX_LINE:
            out[-1].append(ln[1:])
            sizes[-1] += len(ln)
        else:
            out.append([ln])
            sizes.append(len(ln))
    # quoted-printable soft line breaks: a trailing "=" continues on the next physical line
    res: list[str] = []
    i = 0
    while i < len(out):
        ln = "".join(out[i])
        i += 1
        if "QUOTED-PRINTABLE" in ln.split(":", 1)[0].upper() and ln.endswith("="):
            parts, total = [ln], len(ln)
            while parts[-1].endswith("=") and i < len(out) and total < MAX_LINE:
                parts[-1] = parts[-1][:-1]
                nxt = "".join(out[i])
                parts.append(nxt)
                total += len(nxt)
                i += 1
            ln = "".join(parts)
        res.append(ln)
    return res


def _label(types: list[str], value: str) -> str:
    t = {x.lower() for x in types}
    if value.lower().startswith(("sip:", "sips:")):
        return "sip"
    if t & {"cell", "mobile", "iphone", "pref_cell"}:
        return "mobile"
    if "work" in t:
        return "work"
    if "home" in t:
        return "home"
    return "mobile" if not t - {"voice", "pref"} else "other"


def parse_vcard(text: str) -> tuple[list[RawContact], int]:
    """Returns (contacts, skipped_cards). Cards without a name or phone number are skipped. ValueError past the limit."""
    cards: list[RawContact] = []
    skipped = 0
    cur: dict | None = None
    count = 0
    for line in _unfold(text):
        up = line.strip().upper()
        if up == "BEGIN:VCARD":
            cur = {"fn": "", "n": "", "org": "", "note": "", "tels": []}
            count += 1
            if count > MAX_CARDS:
                raise ValueError(f"more than {MAX_CARDS} contacts")
            continue
        if up == "END:VCARD":
            if cur is not None:
                name = cur["fn"] or cur["n"] or cur["org"] or (cur["tels"][0][1] if cur["tels"] else "")
                if cur["tels"] and name:
                    nums = [{"label": lb, "number": n} for lb, n in cur["tels"]]
                    cards.append({"name": name, "company": cur["org"], "notes": cur["note"], "numbers": nums})
                else:
                    skipped += 1
            cur = None
            continue
        if cur is None or ":" not in line:
            continue
        head, value = line.split(":", 1)
        parts = _split_unescaped(head, ";")
        prop = parts[0].rsplit(".", 1)[-1].upper()  # drop "item1." group prefix
        if prop not in ("FN", "N", "ORG", "NOTE", "TEL"):
            continue
        types: list[str] = []
        qp, charset = False, "utf-8"
        for p in parts[1:]:
            k, eq, v = p.partition("=")
            ku = k.upper()
            if not eq:  # vCard 2.1 bare parameter: TEL;CELL;VOICE
                if ku == "QUOTED-PRINTABLE":
                    qp = True
                else:
                    types.append(k)
            elif ku == "TYPE":
                types += [t.strip('" ') for t in v.split(",")]
            elif ku == "ENCODING" and v.upper() in ("QUOTED-PRINTABLE", "Q"):
                qp = True
            elif ku == "CHARSET":
                charset = v.strip().lower()
        if qp:
            raw = quopri.decodestring(value.encode("latin-1", errors="replace"))
            try:
                value = raw.decode(charset)
            except (UnicodeDecodeError, LookupError):
                value = raw.decode("utf-8", errors="replace")
        if prop == "TEL":
            num = value.strip()
            if num.lower().startswith("tel:"):
                num = num[4:]
            num = num.split(";")[0]  # drop tel: URI parameters such as ;ext=
            if num:
                cur["tels"].append((_label(types, num), num))
        elif prop == "FN":
            cur["fn"] = _unescape(value).strip()
        elif prop == "N":
            f = [_unescape(x).strip() for x in _split_unescaped(value, ";")] + [""] * 5
            cur["n"] = " ".join(x for x in (f[3], f[1], f[2], f[0], f[4]) if x)
        elif prop == "ORG":
            cur["org"] = _unescape(_split_unescaped(value, ";")[0]).strip()
        elif prop == "NOTE":
            cur["note"] = _unescape(value).strip()
    return cards, skipped


# ---- CSV ---------------------------------------------------------------------------------------

_NAME_H = ("display name", "full name", "name", "contact")
_FIRST_H = ("first name", "given name", "firstname", "first")
_LAST_H = ("last name", "family name", "surname", "lastname", "last")
_NUM_H = ("phone", "tel", "mobile", "cell", "number", "work", "home", "fax", "sip")
_COMPANY_H = ("company", "organization", "organisation", "org", "organization name")
_NOTES_H = ("notes", "note", "comment")
_LABEL_H = ("label", "type", "phone type")
_LABELS = ("mobile", "work", "home", "other", "sip")


def _is_numberish(v: str) -> bool:
    return bool(re.fullmatch(r"[+()\d\s.\-*#]{3,}", v.strip())) and sum(c.isdigit() for c in v) >= 3


def _hdr(h: str, words: tuple[str, ...]) -> bool:
    return h.strip().lower() in words


def _num_label(h: str) -> str:
    h = h.lower()
    if "mobile" in h or "cell" in h:
        return "mobile"
    if "work" in h:
        return "work"
    if "home" in h:
        return "home"
    if "sip" in h:
        return "sip"
    return "mobile" if "phone" in h or "tel" in h or "number" in h else "other"


def parse_csv(
    text: str, name_col: int | None = None, number_col: int | None = None, label_col: int | None = None
) -> tuple[list[RawContact], int, dict]:
    """Returns (contacts, skipped_rows, info); info = {headers, mapping} so the UI can offer a column mapping."""
    text = text.lstrip("﻿")
    try:
        delim = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|").delimiter
    except csv.Error:
        delim = ","
    rows = [r for r in csv.reader(io.StringIO(text), delimiter=delim) if any(c.strip() for c in r)]
    if not rows:
        return [], 0, {"headers": [], "mapping": {}}
    if len(rows) > MAX_CARDS + 1:
        raise ValueError(f"more than {MAX_CARDS} rows")
    first = rows[0]
    has_header = not any(_is_numberish(c) for c in first)
    body = rows[1:] if has_header else rows
    width = max(len(r) for r in rows)
    headers = [c.strip() for c in first] if has_header else []
    headers += [f"Column {i + 1}" for i in range(len(headers), width)]

    first_col = last_col = company_col = notes_col = None
    num_cols: list[int] = []
    if has_header:
        for i, h in enumerate(headers):
            if name_col is None and _hdr(h, _NAME_H):
                name_col = i
            elif _hdr(h, _FIRST_H):
                first_col = i
            elif _hdr(h, _LAST_H):
                last_col = i
            elif _hdr(h, _COMPANY_H):
                company_col = i
            elif _hdr(h, _NOTES_H):
                notes_col = i
            elif label_col is None and _hdr(h, _LABEL_H):
                label_col = i
            elif any(w in h.lower() for w in _NUM_H):
                num_cols.append(i)
    else:  # no header: the column mostly holding number-ish values is the number, the first other one the name
        score = [sum(_is_numberish(r[i]) for r in body if i < len(r)) for i in range(width)]
        best = max(range(width), key=lambda i: score[i])
        if score[best]:
            num_cols = [best]
            name_col = next((i for i in range(width) if i != best), None)
    if number_col is not None:
        num_cols = [number_col]
    if name_col is None and first_col is None and last_col is None and num_cols:
        name_col = next((i for i in range(width) if i not in num_cols and i != label_col), None)
    mapping = {"name": name_col, "number": num_cols[0] if num_cols else None, "label": label_col}

    def cell(r: list[str], i: int | None) -> str:
        return r[i].strip() if i is not None and i < len(r) else ""

    out: list[RawContact] = []
    skipped = 0
    for r in body:
        name = cell(r, name_col) or " ".join(x for x in (cell(r, first_col), cell(r, last_col)) if x)
        nums = []
        for i in num_cols:
            v = cell(r, i)
            if not v:
                continue
            lb = cell(r, label_col).lower() if label_col is not None and i == num_cols[0] else ""
            nums.append({"label": lb if lb in _LABELS else _num_label(headers[i] if has_header else ""), "number": v})
        if not nums:
            skipped += 1
            continue
        out.append(
            {
                "name": name or nums[0]["number"],
                "company": cell(r, company_col),
                "notes": cell(r, notes_col),
                "numbers": nums,
            }
        )
    return out, skipped, {"headers": headers, "mapping": mapping}


# ---- export ------------------------------------------------------------------------------------


def _esc(v: str) -> str:
    return v.replace("\\", "\\\\").replace("\r", "").replace("\n", "\\n").replace(";", "\\;").replace(",", "\\,")


def _fold(line: str) -> str:
    """RFC 6350 folding at 75 octets, never inside a multi-byte character."""
    out, cur, size = [], "", 0
    for ch in line:
        b = len(ch.encode())
        if size + b > (75 if not out else 74):
            out.append(cur)
            cur, size = "", 0
        cur += ch
        size += b
    out.append(cur)
    return "\r\n ".join(out)


_VCARD_TYPE = {"mobile": "CELL", "work": "WORK", "home": "HOME", "other": "VOICE", "sip": "VOICE"}


def to_vcard(contacts: list[dict]) -> str:
    lines: list[str] = []
    for c in contacts:
        lines += ["BEGIN:VCARD", "VERSION:3.0", f"FN:{_esc(c['name'])}", f"N:{_esc(c['name'])};;;;"]
        if c["company"]:
            lines.append(f"ORG:{_esc(c['company'])}")
        for n in c["numbers"]:
            num = f"sip:{n['number']}" if n["label"] == "sip" and not n["number"].startswith("sip:") else n["number"]
            lines.append(f"TEL;TYPE={_VCARD_TYPE.get(n['label'], 'VOICE')}:{_esc(num)}")
        if c["notes"]:
            lines.append(f"NOTE:{_esc(c['notes'])}")
        lines.append("END:VCARD")
    return "".join(_fold(ln) + "\r\n" for ln in lines)


def _csv_safe(v: str) -> str:
    """Neutralise spreadsheet formula injection (plain phone numbers like +1 555... are left alone)."""
    if v[:1] in ("=", "+", "-", "@", "\t", "\r") and not re.fullmatch(r"\+?[\d\s().\-]+", v):
        return "'" + v
    return v


def to_csv(contacts: list[dict]) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(["Name", "Company", "Label", "Number", "Notes"])
    for c in contacts:
        for n in c["numbers"] or [{"label": "", "number": ""}]:
            row = [c["name"], c["company"], n["label"], n["number"], c["notes"]]
            w.writerow([_csv_safe(x) for x in row])
    return buf.getvalue()
