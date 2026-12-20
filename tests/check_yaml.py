"""Run separately with PyYAML 6 installed in the test environment."""
from pathlib import Path
import yaml

root=Path(__file__).resolve().parents[1]
repo,app=(yaml.safe_load((root/path).read_text(encoding="utf-8"))
          for path in ["repository.yaml","ha_deploy/config.yaml"])
assert repo["name"]==app["name"]=="HA Deploy"
assert repo["url"]==app["url"]=="https://github.com/chapka10-art/ha-deploy"
assert app["slug"]=="ha_deploy" and app["version"]=="0.3.0"
assert app["ingress"] is True and app["ingress_port"]==8099 and app["panel_admin"] is True
assert set(app["arch"])=={"aarch64","amd64","armv7"}
assert not set(app).intersection({"map","privileged","devices","docker_api","hassio_api",
                                  "homeassistant_api","host_network","full_access","ports"})
print("PASS repository.yaml, config.yaml",app["version"],app["slug"],app["arch"])
