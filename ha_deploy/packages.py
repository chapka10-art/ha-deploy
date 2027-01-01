"""Strict dashboard ZIP profile. Never extract members to the filesystem."""
import base64
import difflib
import hashlib
import io
import json
import re
import stat
import struct
import zipfile
import zlib
from datetime import date

MIB = 1024**2
ZIP_LIMIT = 22*MIB
MANIFEST = "manifest.json"
IMAGE = {"png", "jpg", "jpeg", "webp", "svg"}
TYPES = IMAGE | {"yaml", "yml", "json", "css", "js"}


class Invalid(ValueError):
    pass


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate")
    return result


def path_check(path, seen, tablet=False):
    require(isinstance(path, str) and len(path) <= 220, "path")
    parts = path.split("/")
    for part in parts:
        require(re.fullmatch(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,79}", part)
                and not part.endswith(".")
                and not re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]",
                                     part.split(".")[0], re.I), "path")
    key = path.lower()
    require(key not in seen, "duplicate")
    require(not any(key.startswith(x+"/") or x.startswith(key+"/") for x in seen), "path")
    seen.add(key)
    require((key.rpartition(".")[2] in TYPES or (tablet and path in TABLET_MODULES)) and "." in parts[-1], "extension")


def version(value):
    require(isinstance(value, str) and re.fullmatch(r"(?:0|[1-9][0-9]{0,8})(?:\.(?:0|[1-9][0-9]{0,8})){2}", value), "version")
    return tuple(map(int, value.split(".")))


def check_manifest(raw, files):
    m = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    require(isinstance(m, dict) and set(m) == {"project","version","date","changes","files"}, "manifest")
    for field, limit in (("project",80), ("changes",2000)):
        v = m[field]
        require(isinstance(v,str) and v.strip() and len(v)<=limit
                and all(c.isprintable() or c=="\n" for c in v), "manifest")
    require("\n" not in m["project"], "manifest")
    version(m["version"])
    require(date.fromisoformat(m["date"]).isoformat()==m["date"], "manifest")
    require(isinstance(m["files"],list) and 1 <= len(m["files"]) <= 100, "count")
    seen = {MANIFEST}
    for item in m["files"]:
        require(isinstance(item,dict) and set(item)=={"path","size","sha256"}, "manifest")
        name = item["path"]
        path_check(name,seen)
        require(name in files, "missing")
        require(type(item["size"]) is int and item["size"]==len(files[name]), "size")
        require(item["sha256"]==digest(files[name]), "checksum")
    require(len(files)==len(m["files"]), "extra")
    return m


def member(raw, info, end):
    # Verify both headers. Do not rely on ZipExtFile truncation at a declared size.
    offset = info.header_offset
    sig, _, flags, method, _, _, crc, packed, size, n, extra = struct.unpack_from(
        "<4s5H3I2H", raw, offset)
    require(sig == b"PK\x03\x04" and flags == info.flag_bits and not flags & ~0x806
            and method == info.compress_type and method in (0,8)
            and (crc,packed,size)==(info.CRC,info.compress_size,info.file_size), "structure")
    start = offset+30+n+extra
    require(raw[offset+30:offset+30+n] == info.filename.encode("ascii")
            and start+packed == end and not extra and not info.extra, "structure")
    require(size <= max(packed,1)*200, "ratio")
    data = raw[start:end]
    if method == 8:
        decoder = zlib.decompressobj(-15)
        data = decoder.decompress(data, size+1)
        require(decoder.eof and not decoder.unused_data, "structure")
    require(len(data)==size and zlib.crc32(data)==crc, "size")
    return data


# The signed-in administrator may review this known release, never execute its modules.
TABLET_ARCHIVE = "14fb512552dacda798515dbb3a12e2fd69693fa84c49d4fa69531170731a22ab"
TABLET_MODULES = {"payload/custom_components/dacha_directory/__init__.py",
                  "payload/custom_components/dacha_directory/storage.py"}


def tablet_manifest(raw, files):
    m = json.loads(raw.decode("utf8"), object_pairs_hook=unique)
    require(m["schema"] == 1 and m["version"] == "1.3.1", "manifest")
    require(len(m["files"]) == len(files) and {e["path"] for e in m["files"]} == files.keys(), "manifest")
    for entry in m["files"]:
        data = files[entry["path"]]
        require(entry["sha256"] == digest(data), "checksum")
        entry["size"] = len(data)
    return dict(project="Dacha Tablet", version=m["version"], date="2026-12-31",
                changes="Планшетный дашборд · предварительный пакет", files=m["files"])


def verify(raw):
    try:
        require(22 <= len(raw) <= ZIP_LIMIT, "size")
        sig,disk,first,count,total,length,start,comment = struct.unpack_from("<4s4H2IH",raw,len(raw)-22)
        require(sig==b"PK\x05\x06" and not (disk or first or comment) and count==total
                and start+length==len(raw)-22 and length<=65536, "structure")
        require(1 <= count <= 101, "count")
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            items = sorted(archive.infolist(),key=lambda i:i.header_offset)
            require(len(items)==count and items[0].header_offset==0 and archive.start_dir==start, "structure")
            tablet = digest(raw) == TABLET_ARCHIVE
            seen, files = set(), {}
            size = 0
            for i, info in enumerate(items):
                name = info.filename
                require(name == info.orig_filename and not info.is_dir()
                        and stat.S_IFMT(info.external_attr>>16) in (0,stat.S_IFREG)
                        and not info.external_attr & 0x458, "special")
                path_check(name,seen,tablet)
                if name == MANIFEST:
                    require(info.file_size<=65536,"manifest")
                else:
                    size += info.file_size
                    require(info.file_size<=8*MIB and size<=20*MIB, "size")
                end = items[i+1].header_offset if i+1<count else start
                files[name] = member(raw,info,end)
        require(MANIFEST in files,"manifest")
        manifest = (tablet_manifest if tablet else check_manifest)(files.pop(MANIFEST),files)
        return manifest,files
    except Invalid:
        raise
    except (ValueError,TypeError,KeyError,RecursionError,OverflowError):
        raise Invalid("manifest") from None
    except Exception:
        raise Invalid("structure") from None


def build(project, revision, created, changes, files):
    manifest = dict(project=project,version=revision,date=created,changes=changes,
                    files=[dict(path=k,size=len(v),sha256=digest(v)) for k,v in files.items()])
    output = io.BytesIO()
    with zipfile.ZipFile(output,"w") as archive:
        for name,data in [(MANIFEST,json.dumps(manifest,ensure_ascii=False,indent=2).encode()),*files.items()]:
            archive.writestr(zipfile.ZipInfo(name),data)
    raw = output.getvalue()
    verify(raw)
    return raw


def legacy(raw):
    try:
        obj = json.loads(raw.decode(),object_pairs_hook=unique)
        require(obj["format"]=="ha_deploy/1" and 1<=len(obj["entries"])<=100,"manifest")
        files,seen = {},{MANIFEST}
        for entry in obj["entries"]:
            name = entry["name"]
            path_check(name,seen)
            data = base64.b64decode(entry["data"],validate=True)
            require(len(data)<=8*MIB and digest(data)==obj["hashes"][name],"checksum")
            files[name]=data
        require(set(files)==set(obj["hashes"]) and sum(map(len,files.values()))<=20*MIB,"size")
        return files
    except Invalid:
        raise
    except Exception:
        raise Invalid("manifest") from None


def compare(old,new):
    result = []
    for path in sorted(old.keys() | new.keys()):
        a,b = old.get(path),new.get(path)
        status = "added" if a is None else "removed" if b is None else "same" if a==b else "changed"
        row = dict(path=path,status=status,image=path.split(".")[-1].lower() in IMAGE)
        for key,data in (("before",a),("after",b)):
            if data is not None:
                row[key]=dict(size=len(data),sha256=digest(data))
        result.append(row)
    return result


PAGE_ROWS = 160
PAGE_BYTES = 16384


def window(data, offset):
    require(type(offset) is int and 0 <= offset <= len(data), "cursor")
    rows, ends = [], [offset]
    stop = min(len(data), offset+PAGE_BYTES)
    while offset < stop and len(rows) < PAGE_ROWS:
        newline = data.find(b"\n",offset,stop)
        if newline < 0 and stop < len(data) and rows:
            break
        end = newline+1 if newline >= 0 else stop
        if end == stop and end < len(data):
            # Leave a split UTF-8 character for the next chunk.
            for _ in range(3):
                if end <= offset+1 or data[end] & 0xC0 != 0x80:
                    break
                end -= 1
        rows.append(data[offset:end])
        ends.append(end)
        offset=end
    return rows,ends


def lines(a,b,cursor=None):
    """Bounded alignment with byte offsets into immutable verified files."""
    if cursor is None:
        cursor=[0,0]
    require(isinstance(cursor,list) and len(cursor)==2,"cursor")
    left,x=window(a,cursor[0])
    right,y=window(b,cursor[1])
    ops=difflib.SequenceMatcher(None,left,right,autojunk=False).get_opcodes()
    # Defer an unmatched tail after an aligned block to preserve shifted lines.
    if len(ops)>1 and ops[-1][0]!="equal" and (x[-1]<len(a) or y[-1]<len(b)):
        ops.pop()
    result=[]
    i=j=0
    for op,start,i,other,j in ops:
        if op=="equal":
            result.extend((" ",row) for row in left[start:i])
        else:
            result.extend(("-",row) for row in left[start:i])
            result.extend(("+",row) for row in right[other:j])
    following = [x[i],y[j]] if x[i]<len(a) or y[j]<len(b) else None
    return dict(lines=[prefix+row.removesuffix(b"\n").decode("utf8","backslashreplace")
                       for prefix,row in result],
                endings=[row.endswith(b"\n") for _,row in result],
                next=following,offsets=cursor)
