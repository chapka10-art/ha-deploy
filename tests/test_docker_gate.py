import unittest
from unittest.mock import Mock, patch
import check_docker as gate


class DockerGateTests(unittest.TestCase):
    def test_build_matrix_and_isolation(self):
        self.assertEqual(gate.PLATFORMS,("linux/amd64","linux/arm64"))
        compile(gate.SMOKE,"smoke","exec")
        for platform in gate.PLATFORMS:
            run=Mock()
            run.return_value.stdout=platform
            tag=gate.check(platform,run)
            build,inspect,smoke=[c.args[0] for c in run.call_args_list]
            self.assertEqual(build[:5],["docker","buildx","build","--platform",platform])
            self.assertIn("--load",build)
            self.assertIn(tag,inspect)
            self.assertIn(tag,smoke)
            self.assertIn("--rm",smoke)
            self.assertIn("no-new-privileges:true",smoke)
            self.assertIn("CapEff",smoke[-1])
            self.assertIn("PRAGMA quick_check",smoke[-1])
            self.assertEqual(smoke[smoke.index("--network")+1],"none")
            for flag in ("--privileged","--push","--mount","-v","-p"):
                self.assertNotIn(flag,build+smoke)

    def test_wrong_architecture_and_build_failure(self):
        run=Mock()
        run.return_value.stdout="linux/amd64"
        with self.assertRaises(RuntimeError):
            gate.check("linux/arm64",run)
        self.assertEqual(run.call_count,2)
        with patch.object(gate,"check",side_effect=[RuntimeError("test"),"ok"]) as check, patch("builtins.print"):
            self.assertEqual(gate.main(),1)
            self.assertEqual(check.call_count,2)

        with patch.object(gate,"check",return_value="ok") as check, patch("builtins.print"):
            self.assertEqual(gate.main(("linux/arm64",)),0)
            check.assert_called_once_with("linux/arm64")

    def test_only_supported_architectures_declared(self):
        text=(gate.APP/"config.yaml").read_text(encoding="utf-8")
        arch=[line.strip()[2:] for line in text.splitlines() if line.startswith("  - ")]
        self.assertEqual(sorted(arch),["aarch64","amd64"])
        self.assertNotIn("armv7",text)
        self.assertIn('mkdir -p /data',(gate.APP/'Dockerfile').read_text())
