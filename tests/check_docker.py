"""Administrator's isolated Docker Buildx gate. Never pushes or mounts host paths."""
import subprocess
import sys
import uuid
from pathlib import Path

APP = Path(__file__).resolve().parents[1] / "ha_deploy"
PLATFORMS = ("linux/amd64", "linux/arm64")
SMOKE = """
import socket, sqlite3, subprocess, sys, time
from pathlib import Path
from server import ASSETS
from jobs import VERSION
assert VERSION == '0.3.0'
assert all(Path(name).is_file() for name in ASSETS)
subprocess.run(['rclone','version'],check=True)
child=subprocess.Popen([sys.executable,'-B','server.py'])
try:
    db=Path('/data/ha_deploy/deploy.sqlite')
    for _ in range(120):
        if child.poll() is not None:
            raise RuntimeError('server exited')
        if db.exists() and db.stat().st_size>0:
            with sqlite3.connect('file:'+str(db)+'?mode=ro',uri=True) as conn:
                tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if {'journal','packages','settings','reports','scan_items'} <= tables:
                    try:
                        with socket.create_connection(('127.0.0.1',8099),timeout=1):
                            break
                    except OSError:
                        pass
        time.sleep(0.25)
    else:
        raise RuntimeError('storage initialization timeout')
    uid=Path('/proc/'+str(child.pid)+'/status').read_text().split('Uid:')[1].splitlines()[0].split()
    assert all(v=='65534' for v in uid) and db.stat().st_uid==65534
    assert child.poll() is None
finally:
    child.terminate()
    child.wait(timeout=10)
"""


def check(platform, run=subprocess.run):
    tag="ha-deploy:audit-"+platform.split("/")[1]+"-"+uuid.uuid4().hex[:12]
    run(["docker","buildx","build","--platform",platform,"--load","--tag",tag,str(APP)],
        check=True,timeout=1800)
    actual=run(["docker","image","inspect","--format","{{.Os}}/{{.Architecture}}",tag],
               check=True,timeout=30,capture_output=True,text=True).stdout.strip()
    if actual!=platform:
        raise RuntimeError(f"Expected {platform}, got {actual}")
    run(["docker","run","--rm","--network","none","--platform",platform,tag,
         "python","-B","-c",SMOKE],check=True,timeout=120)
    return tag


def main():
    failed=False
    for platform in PLATFORMS:
        try:
            print("PASS",platform,check(platform))
        except (OSError,RuntimeError,subprocess.SubprocessError) as error:
            print("FAIL",platform,error,file=sys.stderr)
            failed=True
    return int(failed)


if __name__=="__main__":
    sys.exit(main())
