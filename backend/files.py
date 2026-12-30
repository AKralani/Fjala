"""Parse once for mapping and again at export from the untouched original."""
import codecs
import copy
import csv
import io
import json
import re
import zipfile
from pathlib import Path

from lxml import etree
from openpyxl import load_workbook

from .schema import Source
from .subtitles import align
from .languages import CODES

LANGUAGE_FIELDS = {value.lower() for value in (*CODES, *CODES.values())} | {'text','translation','source'}


def local(tag):
    return etree.QName(tag).localname


class Document:
    def __init__(self, name, raw):
        self.name = Path(name).name
        self.ext = Path(name).suffix.lower()
        self.fields = ["text"]
        self.key = ""
        self.fixed = True
        self.rows = []
        self.encoding = "utf-8-sig" if raw.startswith(codecs.BOM_UTF8) else "utf-8"
        if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
            self.encoding = "utf-16"
        if self.ext == ".xlsx":
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                if sum(i.file_size for i in z.infolist()) > 200_000_000:
                    raise ValueError("Workbook too large after decompression.")
            self.book = load_workbook(io.BytesIO(raw), rich_text=True)
            self.sheet = self.book.active
            self.table([[None if cell.data_type == "f" else cell.value for cell in row] for row in self.sheet.rows])
        elif self.ext in (".xlf", ".xliff"):
            self.xml(raw)
        else:
            try:
                body = raw.decode(self.encoding)
            except UnicodeDecodeError:
                if self.ext != ".srt" or self.encoding != "utf-8":
                    raise
                # Legacy Western European SRT. Export as UTF-8.
                body = raw.decode("cp1252")
            self.body = body
            if self.ext == ".csv":
                try:
                    self.dialect = csv.Sniffer().sniff(body[:8192], delimiters=",;\t|")
                except csv.Error:
                    self.dialect = csv.excel
                self.table(list(csv.reader(io.StringIO(body, newline=""), self.dialect)))
            elif self.ext == ".json":
                self.structured(json.loads(body))
            elif self.ext == ".txt":
                self.matches = list(re.finditer(r"[^\r\n]+", body))
                self.rows = [dict(text=m[0]) for m in self.matches]
            elif self.ext == ".srt":
                self.matches = list(re.finditer(
                    r"(?m)^([^\r\n]+)\r?\n[^\r\n]*-->[^\r\n]*\r?\n([\s\S]*?)(?=\r?\n[ \t]*\r?\n|\r?\n?\Z|\n?\Z)", body))
                self.rows = [dict(id=m[1].strip(), text=m[2]) for m in self.matches]
                self.key = "id"
            else:
                raise ValueError("Unsupported file format.")
        if not self.rows:
            raise ValueError("No translatable entries found.")
        if not self.fixed:
            self.key = "$key" if "$key" in self.fields else next((f for f in self.fields if f.lower() in ("id", "key", "uuid")), "")

    def table(self, rows):
        if not rows:
            raise ValueError("Empty table.")
        self.fixed = False
        self.table_rows = rows
        self.fields = [str(x) if x is not None else "" for x in rows[0]]
        if len(set(self.fields)) != len(self.fields) or "" in self.fields:
            raise ValueError("Column headers must be unique and nonempty.")
        self.rows = [dict(zip(self.fields, row)) for row in rows[1:]]

    def structured(self, root):
        self.root = root
        self.keyed = False
        if isinstance(root, dict):
            records = [v for v in root.values() if isinstance(v, list) and v and all(isinstance(r, dict) for r in v)]
            if len(records) == 1:
                root = records[0]
            elif root and all(isinstance(v, dict) for v in root.values()) and any(
                    f.lower() in LANGUAGE_FIELDS for row in root.values() for f in row):
                self.keyed = True
                self.keys = list(root)
                root = [dict(row, **{"$key": key}) for key,row in root.items()]
        if isinstance(root, list) and all(isinstance(v, dict) for v in root):
            self.fixed = False
            self.rows = root
            self.fields = list(dict.fromkeys(k for row in root for k in row))
            return
        self.locations = []
        self.key = "id"

        def visit(node, path):
            if isinstance(node, list):
                self.key = ""  # array positions are never treated as stable source IDs
            pairs = node.items() if isinstance(node, dict) else enumerate(node)
            for key, value in pairs:
                address = path + "/" + str(key).replace("~", "~0").replace("/", "~1")
                if isinstance(value, str) and str(key).lower() not in ("id", "key", "uuid", "url", "code"):
                    self.rows.append(dict(id=address, text=value))
                    self.locations.append((node, key))
                elif isinstance(value, (list, dict)):
                    visit(value, address)
        if isinstance(root, (dict, list)):
            visit(root, "")

    def xml(self, raw):
        self.tree = etree.parse(io.BytesIO(raw), etree.XMLParser(resolve_entities=False, no_network=True))
        self.units = []
        self.key = "id"
        for src in self.tree.xpath("//*[local-name()='source']"):
            parent = src.getparent()
            if local(parent) not in ("trans-unit", "segment") or any(
                    x.get("translate") == "no" for x in src.iterancestors()):
                continue
            ids = [x.get("id") for x in [parent, *parent.iterancestors()] if x.get("id")]
            # Record the order of text slots around inline elements without
            # exposing XML attributes or embedded native codes to translation.
            parts = []
            for node, attr in self.slots(src):
                if parts:
                    parts.append(f"{{{{inline_{len(parts)}}}}}")
                parts.append(getattr(node, attr) or "")
            self.rows.append(dict(id="/".join(reversed(ids)), text="".join(parts)))
            self.units.append(src)

    @classmethod
    def slots(cls, node):
        yield node, "text"
        for child in node:
            if (isinstance(child.tag, str) and local(child) in ("g", "mrk", "pc", "sub")
                    and child.get("translate") != "no"):
                yield from cls.slots(child)
            yield child, "tail"

    def info(self):
        return dict(name=self.name, fields=self.fields, key=self.key, fixed=self.fixed,
                    count=len(self.rows), preview={k: str(v)[:100] for k,v in self.rows[0].items()})

    def render(self, out, results, code="sq"):
        if self.ext in (".txt", ".srt"):
            group = 2 if self.ext == ".srt" else 0
            parts, start = [], 0
            for i, m in enumerate(self.matches):
                parts.extend((self.body[start:m.start(group)], results.get(i, m[group])))
                start = m.end(group)
            return ("".join(parts) + self.body[start:]).encode(self.encoding)
        if self.ext in (".csv", ".xlsx"):
            col = self.fields.index(out) if out in self.fields else len(self.fields)
            if self.ext == ".xlsx":
                self.sheet.cell(1, col+1).value = out
                self.sheet.cell(1, col+1).data_type = "s"
                for i, value in results.items():
                    cell = self.sheet.cell(i+2, col+1)
                    if col == len(self.fields):
                        cell._style = copy.copy(self.sheet.cell(i+2, self.fields.index(self.primary)+1)._style)
                    cell.value = value
                    cell.data_type = "s"
                buf = io.BytesIO()
                self.book.save(buf)
                return buf.getvalue()
            buf = io.StringIO(newline="")
            eol = "\r\n" if "\r\n" in self.body else "\n"
            writer = csv.writer(buf, self.dialect, lineterminator=eol)
            for i, row in enumerate(self.table_rows):
                if i == 0 or i-1 in results:
                    row.extend([""] * (col+1-len(row)))
                    row[col] = results[i-1] if i else out
                elif row and col == len(self.fields):
                    row.append("")
                writer.writerow(row)
            return buf.getvalue().encode(self.encoding)
        if self.ext == ".json":
            for i, text in results.items():
                if self.fixed:
                    parent, key = self.locations[i]
                    parent[key] = text
                elif self.keyed:
                    self.root[self.keys[i]][out] = text
                else:
                    self.rows[i][out] = text
            return json.dumps(self.root, ensure_ascii=False, indent=2).encode(self.encoding)
        for i, text in results.items():
            src = self.units[i]
            target = copy.deepcopy(src)
            target.tag = src.tag.replace("}source", "}target") if "}" in src.tag else "target"
            target.attrib.pop("{http://www.w3.org/XML/1998/namespace}lang", None)
            parts = re.split(r"\{\{inline_\d+\}\}", text)
            for (node, attr), part in zip(self.slots(target), parts, strict=True):
                setattr(node, attr, part)
            old = src.getparent().find(target.tag)
            if old is not None:
                target.attrib.update(old.attrib)
                if "{http://www.w3.org/XML/1998/namespace}lang" in target.attrib:
                    target.set("{http://www.w3.org/XML/1998/namespace}lang", code)
                src.getparent().replace(old, target)
            else:
                src.addnext(target)
        root = self.tree.getroot()
        if root.get("version", "").startswith("2"):
            root.set("trgLang", code)
        else:
            for f in root.xpath("//*[local-name()='file']"):
                f.set("target-language", code)
        return etree.tostring(self.tree, encoding="utf-8", xml_declaration=True)


def index_by_id(doc, field):
    if not field or (doc.fixed and (field != doc.key or not doc.key)):
        raise ValueError("Separate files require an explicit ID field on both sides.")
    result = {}
    for row in doc.rows:
        key = str(row.get(field) if row.get(field) is not None else "").strip()
        if not key or key in result:
            raise ValueError(f"Missing or duplicate IDs in {doc.name}.")
        result[key] = row
    return result


def aligned(docs, mapping):
    main = docs[0]
    p = mapping.primary
    if p.field not in main.fields or p.field == p.key:
        raise ValueError("Select a primary text field distinct from the ID.")
    if not main.fixed and (not mapping.output.strip() or mapping.output in
            {p.field, p.key, main.key, *(s.field for s in mapping.secondary if not s.file)}):
        raise ValueError("Choose a separate output field.")
    indexes = {}
    timed = {}
    for s in mapping.secondary:
        if s.file < 0 or s.file >= len(docs) or s.field not in docs[s.file].fields:
            raise ValueError("Unknown source field.")
        if (s.file == 0 and s.field == p.field) or s.field == s.key:
            raise ValueError("Select a separate text field for each secondary language.")
        if s.file:
            if main.ext == docs[s.file].ext == ".srt":
                timed[s.file] = align(main, docs[s.file])
                if not timed[s.file]:
                    raise ValueError("No reliable time matches. Check the subtitle cut and offset.")
                continue
            base = index_by_id(main, p.key)
            index = index_by_id(docs[s.file], s.key)
            if not base.keys() & index.keys():
                raise ValueError("No shared IDs between files.")
            indexes[s.file, s.key] = index
    for i, row in enumerate(main.rows):
        value = row.get(p.field)
        if not isinstance(value, str) or not value.strip():
            continue
        refs = []
        for s in mapping.secondary:
            if s.file in timed:
                if i in timed[s.file]:
                    n, _ = timed[s.file][i]
                    text = docs[s.file].rows[n]["text"]
                    text = re.sub(r"<[^>]*>|\{[^}]*\}", "", text).replace("\r\n", " ").replace("\n", " ")
                    if text.strip():
                        refs.append(Source(language=s.language, text=text))
                continue
            match = indexes[s.file, s.key].get(str(row[p.key]).strip(), {}) if s.file else row
            ref = match.get(s.field)
            if isinstance(ref, str) and ref.strip():
                refs.append(Source(language=s.language, text=ref))
        yield i, dict(primary=Source(language=p.language, text=value).model_dump(),
                      secondary=[r.model_dump() for r in refs])
