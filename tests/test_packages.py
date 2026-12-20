import io
import json
import stat
import unittest
import warnings
import zipfile
from packages import build, verify, compare, lines, version, Invalid, MIB, legacy

FILES = {"views/main.yaml":b"title: Demo\n","styles/theme.css":b"body { color: teal; }\n"}


def sample(v="1.0.0", files=None):
    return build("Demo",v,"2026-12-20","Demo dashboard",files or FILES)


def archive(entries):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",compression=8) as z, warnings.catch_warnings():
        warnings.simplefilter("ignore",UserWarning)
        for k,v in entries:
            z.writestr(k,v)
    return buf.getvalue()


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.m = verify(sample())[0]

    def test_roundtrip(self):
        self.assertEqual(verify(sample())[1],FILES)
        self.assertGreater(version("1.10.0"),version("1.9.9"))
        self.assertEqual(verify(archive([("manifest.json",json.dumps(self.m)),*FILES.items()]))[1],FILES)

    def test_invalid_manifest(self):
        for key,value in (("project",""),("version","latest"),("date","2026-02-31"),("changes",[]),("files",[])):
            with self.subTest(key=key),self.assertRaises(Invalid):
                verify(archive([("manifest.json",json.dumps({**self.m,key:value})),*FILES.items()]))
        for field,value,code in (("path","lost.js","missing"),("size",True,"size"),("sha256","bad","checksum")):
            obj=json.loads(json.dumps(self.m))
            obj["files"][0][field]=value
            with self.assertRaisesRegex(Invalid,code):
                verify(archive([("manifest.json",json.dumps(obj)),*FILES.items()]))

    def test_unsafe_members(self):
        for name in ("../x.js","/x.js","C:/x.js","a\\b.js","a//x.js","a/./b.png",
                     "COM1.yaml","x.exe","a.zip","a.yaml/"):
            with self.subTest(name=name),self.assertRaises(Invalid):
                verify(archive([(name,b"x")]))
        for mode in (stat.S_IFLNK,stat.S_IFIFO,stat.S_IFBLK,stat.S_IFSOCK,stat.S_IFCHR):
            info=zipfile.ZipInfo("a.yaml")
            info.external_attr=mode<<16
            with self.assertRaisesRegex(Invalid,"special"):
                verify(archive([(info,b"x")]))

    def test_duplicates_and_structure(self):
        for name in ("a.js","A.js","a.js/b.js"):
            with self.assertRaises(Invalid):
                verify(archive([("a.js",b"a"),(name,b"b")]))
        for data in (b"not a zip",sample()[:-1],archive(FILES.items()),sample().replace(b"Demo",b"Domo")):
            with self.assertRaises(Invalid):
                verify(data)
        with self.assertRaisesRegex(Invalid,"extra"):
            verify(archive([("manifest.json",json.dumps(self.m)),*FILES.items(),("more.js",b"")]))

    def test_limits(self):
        for data,code in [(archive([("x.js",b"a"*MIB)]),"ratio"),
                          (archive([("x.js",b"a"*(8*MIB+1))]),"size"),
                          (archive([(str(i)+".js",b"x") for i in range(102)]),"count"),
                          (b"a"*(22*MIB+1),"size")]:
            with self.assertRaisesRegex(Invalid,code):
                verify(data)

    def test_differences(self):
        rows=compare({"a.js":b"1","b.css":b"","d.png":b"old"},
                     {"a.js":b"2","b.css":b"","c.jpg":b"new"})
        self.assertEqual([r["status"] for r in rows],["changed","same","added","removed"])
        self.assertTrue(rows[-1]["image"])
        self.assertIn("+new",lines(b"old",b"new")["lines"])
        with self.assertRaises(Invalid):
            legacy(b"{}")

    def test_complete_diff_pages(self):
        original=("текст "*110+"\n")*1400
        a=(original+"прежний").encode()
        b=(original+"новый"+"€"*30000).encode()
        left,right=[],[]
        cursor=None
        for _ in range(200):
            result=lines(a,b,cursor)
            self.assertLessEqual(len(result["lines"]),320)
            for row,lf in zip(result["lines"],result["endings"]):
                text=row[1:]+("\n" if lf else "")
                if row[0]!="+": left.append(text)
                if row[0]!="-": right.append(text)
            if result["next"] is None: break
            self.assertNotEqual(result["next"],cursor)
            cursor=result["next"]
        self.assertEqual("".join(left).encode(),a)
        self.assertEqual("".join(right).encode(),b)
        for wrong in (True,[-1,0],[0,len(b)+1],[False,0],[0],{}):
            with self.assertRaises(Invalid):
                lines(a,b,wrong)
