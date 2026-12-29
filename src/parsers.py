"""Parsers for the two imported enterprise databases.

Sources:
  * tyc    —— 天眼查导出（200万天眼查.tar.gz 内的 Elasticsearch.txt，UTF-8 CSV）
  * cn148  —— 148万中国企业.csv（GBK，无引号的变长字段 CSV）

Both parsers are streaming generators producing normalized record dicts so
that importers can feed them into SQLite in batches.
"""
from __future__ import annotations

import csv
import io
import os
import re
import tarfile
from typing import Dict, Iterator, Optional

CJK_RE = re.compile(r"[\u4e00-\u9fff]")
PHONE_RE = re.compile(r"\d{7,}")
EMPTY_VALUES = {"", "-", "null", "NULL", "None", "none", "--"}

SOURCE_TYC = "tyc"
SOURCE_CN148 = "cn148"
SOURCE_SF = "sf"
SOURCE_WX = "wx"
SOURCE_LABELS = {
    SOURCE_TYC: "天眼查（200万）",
    SOURCE_CN148: "148万中国企业",
    SOURCE_SF: "顺丰快递数据",
    SOURCE_WX: "微信开放社区（230万）",
}


def clean(value: Optional[str]) -> str:
    if value is None:
        return ""
    value = str(value).strip().strip("\ufeff")
    if value in EMPTY_VALUES:
        return ""
    return value


def _split_multi(value: str) -> list[str]:
    """Split a multi-value cell (comma/semicolon/slash separated)."""
    if not value:
        return []
    parts = re.split(r"[;,/|、，]+", value)
    return [p.strip() for p in parts if p.strip() and p.strip() not in EMPTY_VALUES]


# ---------------------------------------------------------------------------
# 天眼查
# ---------------------------------------------------------------------------

def iter_tyc(path: str, progress_cb=None) -> Iterator[Dict[str, str]]:
    """Yield normalized records from a 天眼查 tar.gz archive or extracted .txt."""
    total = os.path.getsize(path)
    if not _is_tar(path):
        with open(path, "r", encoding="utf-8", errors="replace", newline="") as fh:
            reader = csv.DictReader(fh)
            rows = 0
            for row in reader:
                rows += 1
                yield _normalize_tyc_row(row)
                if progress_cb and rows % 2000 == 0:
                    progress_cb(rows, fh.buffer.tell() if hasattr(fh, "buffer") else rows, total)
            return
    with open(path, "rb") as raw:
        counter = _CountingReader(raw)

        with tarfile.open(fileobj=counter, mode="r|gz") as tf:
            member = None
            for m in tf:
                if m.isfile() and (m.name.lower().endswith(".txt") or member is None):
                    member = m
                    break
            if member is None:
                return
            fh = tf.extractfile(member)
            if fh is None:
                return
            reader = csv.DictReader(_DecodedLineReader(fh, "utf-8"))
            rows = 0
            for row in reader:
                rows += 1
                yield _normalize_tyc_row(row)
                if progress_cb and rows % 2000 == 0:
                    progress_cb(rows, min(counter.n, total), total)


def _is_tar(path: str) -> bool:
    """Fast magic-byte check for gzip/tar archives."""
    try:
        with open(path, "rb") as f:
            return f.read(2) == b"\x1f\x8b"
    except OSError:
        return False


class _DecodedLineReader:
    """Line-iterator over a non-seekable binary stream (tarfile r|gz member)."""

    def __init__(self, fh, encoding: str = "utf-8"):
        import codecs

        self.fh = fh
        self.decoder = codecs.getincrementaldecoder(encoding)(errors="replace")
        self.buf = ""
        self.eof = False

    def readline(self) -> str:
        while "\n" not in self.buf and not self.eof:
            chunk = self.fh.read(1 << 16)
            if not chunk:
                self.eof = True
                self.buf += self.decoder.decode(b"", final=True)
                break
            self.buf += self.decoder.decode(chunk)
        if "\n" in self.buf:
            line, self.buf = self.buf.split("\n", 1)
            return line + "\n"
        if self.buf:
            line, self.buf = self.buf, ""
            return line
        return ""

    def __iter__(self):
        return self

    def __next__(self):
        line = self.readline()
        if not line:
            raise StopIteration
        return line


class _CountingReader:
    """File-like wrapper counting compressed bytes consumed (for progress)."""

    def __init__(self, fh):
        self.fh = fh
        self.n = 0

    def read(self, size=-1):
        data = self.fh.read(size)
        self.n += len(data)
        return data

    def readinto(self, b):
        n = self.fh.readinto(b)
        self.n += n or 0
        return n


def _normalize_tyc_row(row: Dict[str, str]) -> Dict[str, str]:
    company = clean(row.get("comname")) or clean(row.get("name"))
    legal = clean(row.get("fadingdaibiao"))
    phones = _split_multi(clean(row.get("mobile")))
    emails = _split_multi(clean(row.get("email")))
    return {
        "company": company,
        "legal_person": legal,
        "phone": "; ".join(phones),
        "email": "; ".join(emails),
        "reg_no": clean(row.get("xinyongdaima")) or clean(row.get("gongshanghao")),
        "status": clean(row.get("jingyingstatus")),
        "reg_cap": clean(row.get("zhucemoney")) or clean(row.get("zhuce_money")),
        "industry": clean(row.get("comindustry")),
        "province": clean(row.get("province")),
        "city": clean(row.get("cityname")),
        "address": clean(row.get("zhuceaddress")),
        "insured": clean(row.get("insured")),
        "company_type": clean(row.get("comtype")),
        "scope": clean(row.get("jingyingfanwei")),
    }


# ---------------------------------------------------------------------------
# 148万中国企业.csv
# ---------------------------------------------------------------------------

def parse_cn148_parts(parts: list[str]) -> Optional[Dict[str, str]]:
    """Parse one split CSV row into a normalized record.

    The file has no quoting and a variable number of leading e-mail / phone
    fields.  Layout of the meaningful tail is fixed:

        [emails..., phones...], company, reg_no, legal, oldname, taxno,
        licenseno, lat, lon

    Returns None when the row cannot be parsed.
    """
    # locate the company field: first CJK field (e-mails / phones contain no CJK)
    ei = None
    for i, p in enumerate(parts[:40]):
        p = p.strip()
        if p and "@" not in p and CJK_RE.search(p):
            ei = i
            break
    if ei is None:
        return None

    seg = parts[ei:ei + 8]
    while len(seg) < 8:
        seg.append("")

    emails, phones = [], []
    for p in parts[:ei]:
        p = p.strip()
        if not p or p in EMPTY_VALUES:
            continue
        if "@" in p:
            emails.append(p)
        elif PHONE_RE.search(p):
            for ph in _split_multi(p):
                if PHONE_RE.search(ph):
                    phones.append(ph)

    return {
        "company": clean(seg[0]),
        "reg_no": clean(seg[1]),
        "legal_person": clean(seg[2]),
        "phone": "; ".join(phones[:5]),
        "email": "; ".join(emails[:5]),
        "old_name": clean(seg[3]),
        "tax_no": clean(seg[4]),
        "license_no": clean(seg[5]),
        "lat": clean(seg[6]),
        "lon": clean(seg[7]),
    }


def parse_cn148_line(line: str) -> Optional[Dict[str, str]]:
    line = line.rstrip("\r\n")
    if not line or line.startswith("email,tel,"):
        return None
    return parse_cn148_parts(line.split(","))


def iter_cn148(path: str, progress_cb=None) -> Iterator[Dict[str, str]]:
    total = os.path.getsize(path)
    with open(path, "rb") as f:
        first = True
        rows = 0
        for raw in f:
            if first:
                first = False
                continue  # header
            rows += 1
            line = raw.decode("gbk", errors="replace")
            rec = parse_cn148_line(line)
            if rec:
                yield rec
            if progress_cb and rows % 2000 == 0:
                progress_cb(rows, f.tell(), total)


# ---------------------------------------------------------------------------
# 顺丰快递 SQL（SQL Server INSERT 脚本，UTF-16LE；也可直接读 7z 压缩包 .001/.7z）
# ---------------------------------------------------------------------------

_SF_VALUES_RE = re.compile(r"VALUES\s*\((.*)\)\s*;?\s*$", re.IGNORECASE)
_SF_TOKEN_RE = re.compile(r"(?:N?'((?:[^']|'')*)'|(NULL))", re.IGNORECASE)


def _parse_sf_values(values_str: str):
    """Parse the VALUES (...) payload into 6 fields (name, phone, province, city, dist, addr)."""
    fields = []
    for m in _SF_TOKEN_RE.finditer(values_str):
        if m.group(1) is not None:
            fields.append(m.group(1).replace("''", "'"))
        else:
            fields.append("")
    if len(fields) < 6:
        fields += [""] * (6 - len(fields))
    return fields[:6]


def parse_sf_line(line: str) -> Optional[Dict[str, str]]:
    """Parse one INSERT line of the 顺丰 dump into a normalized record."""
    if "INSERT" not in line or "VALUES" not in line:
        return None
    m = _SF_VALUES_RE.search(line.rstrip("\r\n"))
    if not m:
        return None
    name, phone, province, city, dist, addr = _parse_sf_values(m.group(1))
    name = clean(name)
    phone = clean(phone)
    if phone and set(phone) <= {"0"}:
        phone = ""
    prefix = "".join(clean(x) for x in (province, city, dist))
    addr_clean = clean(addr)
    if addr_clean and (clean(province) and clean(province) in addr_clean):
        full_addr = addr_clean
    else:
        full_addr = prefix + addr_clean
    if not name and not phone and not full_addr:
        return None
    return {
        "name": name,
        "phone": phone,
        "role": "顺丰收件人",
        "address": full_addr,
        "wxid": "",
        "company": "",
    }


def _find_7z() -> Optional[str]:
    import shutil

    for exe in ("7zz", "7z", "7za"):
        found = shutil.which(exe)
        if found:
            return found
    return None


def iter_sf_sql(path: str, progress_cb=None) -> Iterator[Dict[str, str]]:
    """Stream records from a 顺丰 SQL dump (.sql) or a 7z archive (.001/.7z) via 7z -so."""
    import subprocess
    import sys

    lower = path.lower()
    is_archive = lower.endswith((".001", ".7z", ".7zz"))
    proc = None
    if is_archive:
        exe = _find_7z()
        if not exe:
            raise RuntimeError("读取压缩包需要 7z（7-Zip）工具；请先解压出 .sql 文件再导入")
        proc = subprocess.Popen([exe, "x", "-so", path], stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL)
        stream = proc.stdout
    else:
        stream = open(path, "rb")

    total = os.path.getsize(path) if not is_archive else 0
    buf = b""
    consumed = 0
    rows = 0
    # 检测 UTF-16LE BOM；逐块按 UTF-16LE 解码成行
    first = True
    decoder_text = ""
    try:
        while True:
            chunk = stream.read(1 << 20)
            if not chunk:
                break
            consumed += len(chunk)
            if first:
                first = False
                if chunk[:2] == b"\xff\xfe":
                    chunk = chunk[2:]
                elif chunk[:2] == b"\xfe\xff":
                    chunk = chunk[2:]
            decoder_text += chunk.decode("utf-16-le", errors="replace")
            parts = decoder_text.split("\n")
            decoder_text = parts.pop()
            for line in parts:
                rec = parse_sf_line(line)
                if rec:
                    rows += 1
                    yield rec
            if progress_cb and rows and rows % 2000 == 0:
                progress_cb(rows, consumed, total)
        if decoder_text:
            rec = parse_sf_line(decoder_text)
            if rec:
                rows += 1
                yield rec
        if progress_cb:
            progress_cb(rows, total or consumed, total or consumed)
    finally:
        try:
            stream.close()
        except Exception:
            pass
        if proc is not None:
            try:
                proc.kill()
            except Exception:
                pass


# ---------------------------------------------------------------------------
# 微信开放社区 230w数据 TXT（无表头 CSV，UTF-8，14 列）
# ---------------------------------------------------------------------------

# 列位置：
# 0 微信号/别名, 1 来源群, 2 昵称, 3 时间, 4 群成员 id, 5 头像URL,
# 6 数字id, 7 is_deleted, 8 备注名, 9 类型, 10 数字, 11 wxid, 12 数字, 13 wxid2
def parse_wx_row(cols: list[str]) -> Optional[Dict[str, str]]:
    while len(cols) < 14:
        cols.append("")
    alias = clean(cols[0])
    nickname = clean(cols[2])
    remark = clean(cols[8])
    wxid = clean(cols[11])
    wxid2 = clean(cols[13])
    name = nickname or remark
    if not name:
        return None
    ids = []
    for x in (wxid, wxid2, alias):
        if x and x not in ids:
            ids.append(x)
    return {
        "name": name,
        "phone": "",
        "role": "微信",
        "wxid": "; ".join(ids),
        "address": ("备注: " + remark) if remark and remark != nickname else "",
        "company": "",
    }


def iter_wx_txt(path: str, progress_cb=None) -> Iterator[Dict[str, str]]:
    """Stream records from the 微信开放社区 CSV/TXT dump (14 columns, no header)."""
    total = os.path.getsize(path)
    rows = 0
    with open(path, "r", encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        for cols in reader:
            if not cols:
                continue
            rows += 1
            rec = parse_wx_row(cols)
            if rec:
                yield rec
            if progress_cb and rows % 2000 == 0:
                progress_cb(rows, f.buffer.tell() if hasattr(f, "buffer") else rows, total)


# ---------------------------------------------------------------------------
# Detection
# ---------------------------------------------------------------------------

def detect_source(path: str) -> Optional[str]:
    """Guess which source a file belongs to based on name and magic bytes."""
    name = os.path.basename(path)
    lower = name.lower()
    if lower.endswith((".001", ".7z", ".7zz")):
        return SOURCE_SF
    if lower.endswith(".sql"):
        return SOURCE_SF
    if lower.endswith((".tar.gz", ".tgz", ".gz")) or "天眼" in name or "tyc" in lower:
        return SOURCE_TYC
    if lower.endswith(".csv"):
        try:
            with open(path, "rb") as f:
                head = f.read(4096).decode("gbk", errors="replace")
            if "email,tel" in head.replace(" ", "") or "entity" in head.split("\n")[0]:
                return SOURCE_CN148
        except OSError:
            return None
        if "148" in name or "中国企业" in name:
            return SOURCE_CN148
    if lower.endswith(".txt"):
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                head = f.readline()
            if "comname" in head or "canban_num" in head:
                return SOURCE_TYC
            if head.count(",") >= 10 and "wxid" in head:
                return SOURCE_WX
            if head.count(",") >= 10:
                # 微信数据首行未必带 wxid，按名字/列数兜底
                if "微信" in name:
                    return SOURCE_WX
        except OSError:
            return None
        if "微信" in name:
            return SOURCE_WX
    if "148" in name or "中国企业" in name:
        return SOURCE_CN148
    return None
