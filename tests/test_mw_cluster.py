from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import shutil
import unittest
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import mw_cluster as cluster  # noqa: E402


class ClusterValidationAndPathTests(unittest.TestCase):
    def test_validation_rejects_flag_injection_and_bad_identifiers(self):
        for bad_node in ("-oProxyCommand=evil", "--help", "bad host", "a/b", "", "node\nid"):
            with self.subTest(bad_node=bad_node), self.assertRaises(ValueError):
                cluster.validate_node_name(bad_node)
        for bad_id in ("../escape", ".", "..", "has space", "", "bad/id"):
            with self.subTest(bad_id=bad_id), self.assertRaises(ValueError):
                cluster.validate_run_id(bad_id)
        for bad_gpu in ("", "0,,1", "-1", "0;rm -rf /", "0 $(id)", "0,"):
            with self.subTest(bad_gpu=bad_gpu), self.assertRaises(ValueError):
                cluster.validate_gpu_spec(bad_gpu)

        self.assertEqual(cluster.validate_node_name("genesis"), "genesis")
        self.assertEqual(cluster.validate_run_id("exp-2026_r1.a"), "exp-2026_r1.a")
        self.assertEqual(cluster.validate_gpu_spec("0,2"), "0,2")
        self.assertEqual(cluster.validate_gpu_spec("GPU-1234abcd-0000"), "GPU-1234abcd-0000")

    def test_remote_path_expr_and_rsync_spec_preserve_tilde_expansion(self):
        self.assertEqual(cluster.remote_path_expr("~"), '"$HOME"')
        self.assertEqual(cluster.remote_path_expr("~/scratch/proj"), '"$HOME"/scratch/proj')
        self.assertEqual(cluster.remote_path_expr("~/dir with spaces/a"), '"$HOME"/\'dir with spaces/a\'')
        self.assertEqual(cluster.remote_path_expr("/lv01/work/my dir"), "'/lv01/work/my dir'")
        with self.assertRaises(ValueError):
            cluster.remote_path_expr("")
        with self.assertRaises(ValueError):
            cluster.remote_path_expr("~/bad\nline")

        self.assertEqual(cluster.rsync_remote_spec("genesis", "~"), "genesis:~")
        self.assertEqual(cluster.rsync_remote_spec("genesis", "~/scratch/my proj"), r"genesis:~/scratch/my\ proj")
        self.assertEqual(cluster.rsync_remote_spec("enoch", "/lv01/work"), "enoch:/lv01/work")

    def test_parse_node_path(self):
        self.assertEqual(cluster.parse_node_path("genesis:~/scratch/ckpt"), ("genesis", "~/scratch/ckpt"))
        with self.assertRaises(ValueError):
            cluster.parse_node_path("no-colon")
        with self.assertRaises(ValueError):
            cluster.parse_node_path("-evil:/tmp")
        with self.assertRaises(ValueError):
            cluster.parse_node_path("ark:")


class ClusterConfigAndProbeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.project = self.base / "proj"
        self.project.mkdir()
        self.fake_home = self.base / "home"
        self.fake_home.mkdir()

    def test_layered_config_merges_defaults_global_project_and_explicit(self):
        global_cfg = self.fake_home / ".mary-workflow" / "cluster.json"
        global_cfg.parent.mkdir(parents=True)
        global_cfg.write_text(json.dumps({
            "hub": "komeijisuika",
            "nodes": {"genesis": {"user": "shenby", "port": 22112}},
        }), encoding="utf-8")
        proj_cfg = self.project / ".mary-workflow" / "cluster.json"
        proj_cfg.parent.mkdir(parents=True)
        proj_cfg.write_text(json.dumps({
            "nodes": {
                "genesis": {"default_remote_root": "~/scratch/team"},
                "custom-node": {"ssh": "custom.local", "kind": "nvidia"},
            },
        }), encoding="utf-8")
        extra_cfg = self.base / "extra.json"
        extra_cfg.write_text(json.dumps({"hub": "local-ctrl"}), encoding="utf-8")

        with mock.patch("pathlib.Path.home", return_value=self.fake_home):
            merged = cluster.load_config(self.project, extra_cfg)
        self.assertEqual(merged["hub"], "local-ctrl")
        self.assertEqual(merged["nodes"]["genesis"]["user"], "shenby")
        self.assertEqual(merged["nodes"]["genesis"]["port"], 22112)
        self.assertEqual(merged["nodes"]["genesis"]["default_remote_root"], "~/scratch/team")
        self.assertEqual(merged["nodes"]["custom-node"]["ssh"], "custom.local")
        self.assertIn("shinar", merged["nodes"])

    def test_init_config_adds_gitignore_and_requires_force_on_overwrite(self):
        with mock.patch("pathlib.Path.home", return_value=self.fake_home):
            created = cluster.init_config(self.project, nodes=["genesis", "shinar"])
            self.assertTrue(created.is_file())
            self.assertIn("/.mary-workflow/", (self.project / ".gitignore").read_text(encoding="utf-8"))
            data = json.loads(created.read_text(encoding="utf-8"))
            self.assertEqual(sorted(data["nodes"]), ["genesis", "shinar"])
            with self.assertRaisesRegex(ValueError, "already exists"):
                cluster.init_config(self.project)
            cluster.init_config(self.project, force=True)

    def test_parse_probe_output_for_gpu_fpga_and_unreachable(self):
        genesis_out = """===HOST===
genesis
===LOAD===
1.25 1.10 0.90 2/384 12345
===MEM===
512000 32000 470000
===DISK===
Filesystem 1M-blocks Used Available Capacity Mounted on
/dev/nvme0n1p1 3800000M 1000000M 2800000M 27% /scratch
===NVIDIA===
0, NVIDIA GeForce RTX 5090, 32607, 30000, 2607, 92, GPU-aaa
1, NVIDIA GeForce RTX 5090, 32607, 10, 32597, 0, GPU-bbb
2, NVIDIA GeForce RTX 5090, 32607, 500, 32107, 2, GPU-ccc
===ROCM===
===XRT===
===TOOLS===
tmux=1 python3=1 git=1
"""
        shinar_out = """===HOST===
shinar
===LOAD===
0.12 0.15 0.10 1/64 999
===MEM===
192000 8000 180000
===DISK===
Filesystem 1M-blocks Used Available Capacity Mounted on
/dev/nvme0n1p2 1900000M 400000M 1500000M 22% /
===NVIDIA===
===ROCM===
===XRT===
  [0000:01:00.1] : xilinx_u250_gen3x16_xdma_shell_4_1
  [0000:21:00.1] : xilinx_u50lv_gen3x4_xdma_base_2
===TOOLS===
tmux=1 python3=1 git=1
"""

        def fake_run_ssh(node_cfg, remote_cmd, **kwargs):
            name = node_cfg["name"]
            if name == "genesis":
                return subprocess.CompletedProcess([], 0, genesis_out, "")
            if name == "shinar":
                return subprocess.CompletedProcess([], 0, shinar_out, "")
            raise subprocess.TimeoutExpired(["ssh"], 10)

        with mock.patch("mw_cluster.run_ssh", side_effect=fake_run_ssh), \
                mock.patch("pathlib.Path.home", return_value=self.fake_home):
            report = cluster.probe_nodes(self.project, nodes=["genesis", "shinar", "ark"])

        by_node = {item["node"]: item for item in report["nodes"]}
        self.assertTrue(by_node["genesis"]["reachable"])
        self.assertEqual(by_node["genesis"]["free_gpus"], [1, 2])
        self.assertTrue(by_node["shinar"]["reachable"])
        self.assertEqual(len(by_node["shinar"]["xrt_devices"]), 2)
        self.assertEqual(by_node["shinar"]["xrt_devices"][0]["bdf"], "0000:01:00.1")
        self.assertFalse(by_node["ark"]["reachable"])
        self.assertEqual(
            [(g["node"], g["index"]) for g in report["recommended_free_gpus"]],
            [("genesis", 1), ("genesis", 2)],
        )
        table = cluster.format_probe_table(report)
        self.assertIn("UNREACHABLE", table)
        self.assertIn("free=[1, 2]", table)


class ClusterExecutionAndRelayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.project = self.base / "repo"
        self.project.mkdir()
        self.fake_home = self.base / "home"
        self.fake_home.mkdir()

    def test_wrapper_script_preserves_literal_argv_and_env(self):
        script = cluster.build_remote_wrapper_script(
            run_id="r1",
            remote_dir="~/scratch/repo",
            remote_run_dir="~/scratch/repo/.mary-cluster/r1",
            remote_output_dir="~/scratch/repo/.mary-cluster/r1/output",
            argv=["python", "-c", "print(1)", "$(touch nope); $HOME"],
            gpu="2,3",
            env_cmd="source /opt/xilinx/setup_shinar.sh",
            timeout_seconds=120,
        )
        self.assertIn("export MARY_RUN_ID=r1", script)
        self.assertIn('export MARY_OUTPUT_DIR="$OUT_DIR"', script)
        self.assertIn("export CUDA_VISIBLE_DEVICES=2,3", script)
        self.assertIn("source /opt/xilinx/setup_shinar.sh", script)
        self.assertIn("'$(touch nope); $HOME'", script)
        self.assertIn("timeout --signal=TERM --kill-after=5 120", script)
        self.assertIn("USER_STOP", script)
        self.assertIn("exit_code.tmp", script)

    def test_run_status_stop_logs_list_and_compare_lifecycle(self):
        calls: list[tuple[str, str, str | None]] = []

        def fake_run_ssh(node_cfg, remote_cmd, stdin_text=None, **kwargs):
            calls.append((node_cfg["name"], remote_cmd, stdin_text))
            if stdin_text and "cat <<'" in stdin_text:
                return subprocess.CompletedProcess([], 0, "LAUNCHER=tmux\n", "")
            if stdin_text and "dir_exists=" in stdin_text:
                if getattr(self, "_phase", "running") == "running":
                    return subprocess.CompletedProcess([], 0, (
                        "dir_exists=1\nexit_code=\nstarted_at=2026-12-20T09:00:00Z\n"
                        "ended_at=\nuser_stop=0\npid=4242\npgid=4242\n"
                        "pid_alive=1\ntmux_alive=1\nstdout_bytes=120\nstderr_bytes=0\n"
                    ), "")
                if getattr(self, "_phase", "") == "completed":
                    return subprocess.CompletedProcess([], 0, (
                        "dir_exists=1\nexit_code=0\nstarted_at=2026-12-20T09:00:00Z\n"
                        "ended_at=2026-12-20T09:05:00Z\nuser_stop=0\npid=4242\npgid=4242\n"
                        "pid_alive=0\ntmux_alive=0\nstdout_bytes=512\nstderr_bytes=0\n"
                    ), "")
                if getattr(self, "_phase", "") == "unknown":
                    return subprocess.CompletedProcess([], 0, (
                        "dir_exists=1\nexit_code=\nstarted_at=2026-12-20T09:00:00Z\n"
                        "ended_at=\nuser_stop=0\npid=4242\npgid=4242\n"
                        "pid_alive=0\ntmux_alive=0\nstdout_bytes=50\nstderr_bytes=10\n"
                    ), "")
            if stdin_text and "tail -n" in stdin_text:
                return subprocess.CompletedProcess([], 0, "===STDOUT===\nepoch 1\n===STDERR===\nwarn\n", "")
            if stdin_text and 'USER_STOP"' in stdin_text:
                return subprocess.CompletedProcess([], 0, "exit_code=143\nended_at=2026-12-20T09:01:00Z\n", "")
            if "metrics.json" in remote_cmd:
                if node_cfg["name"] == "genesis":
                    return subprocess.CompletedProcess([], 0, '{"loss": 0.125, "psnr": 31.4}', "")
                if node_cfg["name"] == "ark":
                    return subprocess.CompletedProcess([], 0, '{"loss": NaN}', "")
                return subprocess.CompletedProcess([], 45, "", "")
            return subprocess.CompletedProcess([], 0, "", "")

        with mock.patch("mw_cluster.run_ssh", side_effect=fake_run_ssh), \
                mock.patch("pathlib.Path.home", return_value=self.fake_home):
            rec1 = cluster.start_remote_run(
                self.project, "genesis", ["python", "train.py"],
                run_id="run-gen", gpu="2",
            )
            self.assertEqual(rec1["execution_status"], "running")
            self.assertEqual(rec1["launcher"], "tmux")
            self.assertIn("tmux attach -t mw-run-gen", rec1["attach_cmd"])
            self.assertIn("/.mary-workflow/", (self.project / ".gitignore").read_text(encoding="utf-8"))

            # Duplicate run ID must fail closed
            with self.assertRaises(FileExistsError):
                cluster.start_remote_run(self.project, "genesis", ["python", "train.py"], run_id="run-gen")

            # list reads locally with no SSH calls
            before_calls = len(calls)
            listed = cluster.list_runs(self.project)
            self.assertEqual(len(listed), 1)
            self.assertEqual(len(calls), before_calls)

            # logs
            logs = cluster.tail_logs(self.project, "run-gen", lines=20)
            self.assertEqual(logs["stdout"], "epoch 1")
            self.assertEqual(logs["stderr"], "warn")

            # status running -> unreachable -> unknown -> completed
            self._phase = "running"
            self.assertEqual(cluster.status_runs(self.project, ["run-gen"])[0]["execution_status"], "running")

            with mock.patch("mw_cluster.run_ssh", side_effect=OSError("network down")):
                unreach = cluster.status_runs(self.project, ["run-gen"])[0]
                self.assertFalse(unreach["reachable"])
                self.assertEqual(unreach["execution_status"], "running")

            self._phase = "unknown"
            self.assertEqual(cluster.status_runs(self.project, ["run-gen"])[0]["execution_status"], "unknown")

            self._phase = "completed"
            done = cluster.status_runs(self.project, ["run-gen"])[0]
            self.assertEqual(done["execution_status"], "completed")
            self.assertEqual(done["exit_code"], 0)
            self.assertEqual(done["assessment_status"], "unreviewed")

            # Launch second run on ark to test stop and compare (NaN + >1 MiB rejection)
            rec2 = cluster.start_remote_run(self.project, "ark", ["python", "eval.py"], run_id="run-ark")
            stopped = cluster.stop_remote_run(self.project, rec2["run_id"])
            self.assertEqual(stopped["execution_status"], "stopped")
            self.assertEqual(stopped["stop_reason"], "USER_STOP")

            rec3 = cluster.start_remote_run(self.project, "enoch", ["python", "big.py"], run_id="run-enoch")
            cluster.stop_remote_run(self.project, rec3["run_id"])

            cmp_res = cluster.compare_runs(self.project, ["run-gen", "run-ark", "run-enoch"])
            self.assertEqual(cmp_res["assessment_status"], "unreviewed")
            self.assertEqual(cmp_res["runs"][0]["metrics"], {"loss": 0.125, "psnr": 31.4})
            self.assertEqual(cmp_res["runs"][1]["metrics_status"], "unavailable")
            self.assertEqual(cmp_res["runs"][2]["metrics_status"], "unavailable")
            self.assertIn("1 MiB", cmp_res["runs"][2]["metrics_error"])

    def test_sync_rsync_and_git_and_no_spoke_to_spoke_relay(self):
        rsync_calls: list[dict] = []
        ssh_cmds: list[tuple[str, str]] = []

        def fake_run_ssh(node_cfg, remote_cmd, **kwargs):
            ssh_cmds.append((node_cfg["name"], remote_cmd))
            return subprocess.CompletedProcess([], 0, "ok\n", "")

        def fake_run_rsync(src, dst, **kwargs):
            rsync_calls.append({"src": src, "dst": dst, **kwargs})
            return subprocess.CompletedProcess([], 0, "sent 100 bytes\n", "")

        with mock.patch("mw_cluster.run_ssh", side_effect=fake_run_ssh), \
                mock.patch("mw_cluster.run_rsync", side_effect=fake_run_rsync), \
                mock.patch("pathlib.Path.home", return_value=self.fake_home):
            subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
            (self.project / "train.py").touch()
            subprocess.run(["git", "add", "train.py"], cwd=self.project, check=True)
            res_rsync = cluster.sync_code(self.project, "genesis", mode="rsync")
            self.assertEqual(res_rsync["remote_dir"], f"~/scratch/{self.project.name}")
            self.assertEqual(rsync_calls[0]["files"], ["train.py"])
            self.assertIn(".git/", rsync_calls[0]["excludes"])
            self.assertIn(".mary-workflow/", rsync_calls[0]["excludes"])

            res_git = cluster.sync_code(self.project, "enoch", remote_dir="~/work", mode="git", branch="exp/test")
            self.assertEqual(res_git["target"], "exp/test")
            self.assertTrue(any("fetch origin --prune" in cmd and "exp/test" in cmd for _, cmd in ssh_cmds))

            # Staged two-hop relay passes only through Hub; no node mentions peer node
            relay_staged = cluster.relay_artifacts(
                self.project, src_spec="genesis:~/scratch/ckpt", dst_spec="ark:~/scratch/ckpt", mode="staged",
            )
            self.assertEqual(relay_staged["mode"], "staged")
            self.assertTrue(rsync_calls[1]["src"].startswith("genesis:"))
            self.assertFalse(rsync_calls[1]["dst"].startswith("ark:"))
            self.assertTrue(rsync_calls[2]["dst"].startswith("ark:"))
            self.assertFalse(rsync_calls[2]["src"].startswith("genesis:"))

    @unittest.skipUnless(shutil.which("rsync"), "requires rsync")
    def test_code_sync_selects_tracked_worktree_and_named_files_only(self):
        subprocess.run(["git", "init", "-q"], cwd=self.project, check=True)
        (self.project / ".gitignore").write_text("pictures/\n.env\n")
        (self.project / "pictures").mkdir()
        (self.project / "pictures/private.jpg").touch()
        for name in ("train.py", ".env", "extra config", "other", "secret.pem"):
            (self.project / name).touch()
        subprocess.run(["git", "add", "-f", "train.py", ".env", "secret.pem"],
                       cwd=self.project, check=True)
        (self.project / "train.py").write_text("modified")
        dst = self.base / "copy"
        files = cluster.code_files(self.project, ["extra config"])
        result = cluster.run_rsync(f"{self.project}/", f"{dst}/", files=files,
                                   excludes=cluster.DEFAULT_RSYNC_EXCLUDES)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({p.name for p in dst.iterdir()}, {"train.py", "extra config"})
        self.assertEqual((dst / "train.py").read_text(), "modified")
        for bad in ("pictures", "../escape", "/tmp"):
            with self.assertRaises(ValueError):
                cluster.code_files(self.project, [bad])

    def local_shell(self, cfg, command, stdin_text=None, **kwargs):
        proc = subprocess.run(["bash", "-c", command], input=stdin_text, text=True,
                              capture_output=True, timeout=5)
        if getattr(self, "lose_reply", False) and stdin_text and "cat <<'" in stdin_text:
            self.assertEqual(proc.returncode, 0, proc.stderr)
            raise subprocess.TimeoutExpired("lost acknowledgement", 30)
        return proc

    def test_stop_reaches_timed_child_group(self):
        spoke = self.base / "spoke"
        spoke.mkdir()
        with mock.patch.object(cluster, "run_ssh", side_effect=self.local_shell), \
                mock.patch("pathlib.Path.home", return_value=self.fake_home):
            rec = cluster.start_remote_run(self.project, "ark",
                ["bash", "-c", "touch ready; sleep 0.6; touch survived"],
                remote_dir=str(spoke), launcher="nohup", timeout=5)
            for _ in range(100):
                if (spoke / "ready").exists():
                    break
                time.sleep(.02)
            self.assertTrue((spoke / "ready").exists())
            stopped = cluster.stop_remote_run(self.project, rec["run_id"])
            self.assertEqual(stopped["execution_status"], "stopped", stopped)
            time.sleep(.7)
            self.assertFalse((spoke / "survived").exists())

    def test_lost_reply_preserves_run_and_recovers_remote_revision(self):
        spoke = self.base / "spoke"
        spoke.mkdir()
        def git(*args):
            return subprocess.check_output(["git", *args], cwd=spoke, text=True).strip()
        git("init", "-q")
        git("-c", "user.name=test", "-c", "user.email=test@example.com", "commit",
            "-qm", "spoke", "--allow-empty", "--no-gpg-sign")
        (spoke / "untracked").touch()
        self.lose_reply = True
        with mock.patch.object(cluster, "run_ssh", side_effect=self.local_shell), \
                mock.patch("pathlib.Path.home", return_value=self.fake_home):
            with self.assertRaisesRegex(RuntimeError, "lost-run"):
                cluster.start_remote_run(self.project, "ark", ["printf", "done"],
                                         remote_dir=str(spoke), launcher="nohup", run_id="lost-run")
            record, = cluster.list_runs(self.project)
            self.assertEqual(record["execution_status"], "unknown")
            with self.assertRaises(FileExistsError):
                cluster.start_remote_run(self.project, "ark", ["false"], run_id="lost-run")
            folder = Path(record["remote_run_dir"])
            for _ in range(100):
                if (folder / "exit_code").exists():
                    break
                time.sleep(.02)
            recovered, = cluster.status_runs(self.project)
            self.assertEqual(recovered["execution_status"], "completed", recovered)
            self.assertEqual(recovered["remote_commit"], git("rev-parse", "HEAD"))
            self.assertEqual(recovered["git_commit"], recovered["remote_commit"])
            self.assertIs(recovered["remote_dirty"], True)
            self.assertEqual(recovered["sync_mode"], "none")
            self.assertEqual(cluster.tail_logs(self.project, "lost-run")["stdout"].strip(), "done")
            (folder / "launch_id").write_text("other")
            mismatch, = cluster.status_runs(self.project, refresh=True)
            self.assertEqual(mismatch["execution_status"], "unknown")
            cluster.stop_remote_run(self.project, "lost-run")
            self.assertFalse((folder / "USER_STOP").exists())

    def test_stream_relay_checks_both_pipe_endpoints(self):
        popen_cmds: list[list[str]] = []

        class FakeProc:
            def __init__(self, rc: int, err: bytes = b""):
                self.stdout = mock.MagicMock()
                self.stderr = mock.MagicMock()
                self.stderr.read.return_value = err
                self.returncode = rc

            def communicate(self, timeout=None):
                return ("", self.stderr.read().decode())

            def wait(self, timeout=None):
                return self.returncode

        def make_popen_factory(src_rc: int, dst_rc: int):
            procs = [FakeProc(src_rc, b"src boom" if src_rc else b""),
                     FakeProc(dst_rc, b"dst boom" if dst_rc else b"")]

            def fake_popen(cmd, **kwargs):
                popen_cmds.append(cmd)
                return procs.pop(0)

            return fake_popen

        with mock.patch("pathlib.Path.home", return_value=self.fake_home):
            with mock.patch("mw_cluster.subprocess.Popen", side_effect=make_popen_factory(0, 0)):
                ok = cluster.relay_artifacts(
                    self.project, src_spec="genesis:~/scratch/out", dst_spec="ark:~/scratch/out",
                    mode="stream", compress=True,
                )
            self.assertEqual(ok["mode"], "stream")
            # Neither SSH command references the peer node
            self.assertNotIn("ark", " ".join(popen_cmds[0]))
            self.assertNotIn("genesis", " ".join(popen_cmds[1]))

            # Failure in source must raise even if destination exited 0
            with mock.patch("mw_cluster.subprocess.Popen", side_effect=make_popen_factory(2, 0)):
                with self.assertRaisesRegex(RuntimeError, "src_rc=2"):
                    cluster.relay_artifacts(
                        self.project, src_spec="genesis:~/scratch/out", dst_spec="ark:~/scratch/out", mode="stream",
                    )

            # Failure in destination must raise even if source exited 0
            with mock.patch("mw_cluster.subprocess.Popen", side_effect=make_popen_factory(0, 1)):
                with self.assertRaisesRegex(RuntimeError, "dst_rc=1"):
                    cluster.relay_artifacts(
                        self.project, src_spec="genesis:~/scratch/out", dst_spec="ark:~/scratch/out", mode="stream",
                    )


if __name__ == "__main__":
    unittest.main()
