"""preflight · coalesce_probe 시험. docker 는 dockerctl.run 을 가짜로 바꿔 끼우고, gateway 는 이 프로세스 안의 가짜 서버.

    python -I -m unittest discover -s bench/tests -v
"""

from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import coalesce_probe as CP  # noqa: E402
import dockerctl as D  # noqa: E402
import preflight as PF  # noqa: E402

OVERRIDE = HERE.parent.parent / "msa" / "measure.override.yml"
MARK = CP.MARKER


class WideServer(ThreadingHTTPServer):
    """기본 대기열(5)이면 동시 10건 중 일부가 1초쯤 늦게 붙는다. 실제 gateway 처럼 넉넉히."""
    request_queue_size = 128
    daemon_threads = True


class FakeStack:
    """가짜 gateway + 가짜 test-gen 로그.

    코멘트 1건은 엔진 호출 k번(test-gen 로그 k줄)을 남긴다.
    merge=True 면 같은 유저의 진행 중 요청에 붙는다 (Caffeine AsyncCache 흉내). cache=True 면 두 번째부터 엔진을 안 부른다.
    """

    def __init__(self, k=3, merge=False, cache=False, heap=PF.EXPECT_HEAP_BYTES, tracing="0", delay_ms=1000,
                 queue_timeouts=0):
        self.k, self.merge, self.cache = k, merge, cache
        self.heap, self.tracing, self.delay_ms = heap, tracing, delay_ms
        self.queue_timeouts = queue_timeouts  # 엔진 줄에서 마감돼 test-gen 에 닿지 않는 시도 수 (요청마다)
        self.log: list[str] = ["test-gen listening on :9200  DELAY_MS=0  FAIL_RATE=0%  BUSY_LOCK=true"]
        self.engine_log: list[str] = ["c.c.engine.EngineConfiguration : 생성 서버 [http://test-gen:9200]"]
        self.paths: list[str] = []
        self._lock = threading.Lock()
        self._inflight: dict[str, threading.Event] = {}
        self._cached: set[str] = set()
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.paths.append(self.path)
                if self.path.startswith("/api/v1/comment/"):
                    outer._comment(self.path.split("?")[0].rsplit("/", 1)[1])
                body = b'{"ok":true}'
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = WideServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def _engine(self, queued_out=0):
        with self._lock:
            for i in range(self.k - queued_out):
                self.log.append(f"{MARK} 200 3ms")
                self.engine_log.append(f"c.c.engine.GenerationClient : http://test-gen:9200 -> 200 (3ms, try {i + 1})")
            for _ in range(queued_out):
                self.engine_log.append("c.c.engine.GenerationClient : http://test-gen:9200 줄에서 마감 (try 1)")
            self.engine_log.append("c.c.engine.SentenceWriter : [light] 검사 실패 CHARSET (1번째): …")

    def _comment(self, user):
        if self.cache and user in self._cached:
            return
        if not self.merge:
            time.sleep(0.05)
            self._engine(min(self.queue_timeouts, self.k))
        else:
            with self._lock:
                ev = self._inflight.get(user)
                leader = ev is None
                if leader:
                    ev = self._inflight[user] = threading.Event()
            if leader:
                time.sleep(1.0)
                self._engine()
                with self._lock:
                    del self._inflight[user]
                ev.set()
            else:
                ev.wait(5)
        self._cached.add(user)

    # dockerctl.run 자리에 끼우는 가짜
    def run(self, cmd, cwd=None, timeout=180.0):
        j = " ".join(cmd)
        if cmd[:2] == ["docker", "info"]:
            return D.Out(0, "8 17179869184\n")
        if j.startswith("docker compose ps -a --format json"):
            rows = [{"Service": s, "State": "running", "Health": "healthy"} for s in PF.JAVA_SERVICES]
            rows.append({"Service": "test-gen", "State": "running", "Health": "healthy"})
            return D.Out(0, "\n".join(json.dumps(r) for r in rows) + "\n")
        if j.startswith("docker compose ps -q "):
            return D.Out(0, f"cid-{cmd[-1]}\n")
        if cmd[:2] == ["docker", "inspect"]:
            svc = cmd[2][4:]
            if svc == "test-gen":
                return D.Out(0, json.dumps([{"Config": {"Env": [f"DELAY_MS={self.delay_ms}", "BUSY_LOCK=1"]}}]))
            env = ["PATH=/usr/bin", "JAVA_TOOL_OPTIONS=-Xms512m -Xmx512m -XX:+ExitOnOutOfMemoryError",
                   f"MANAGEMENT_TRACING_SAMPLING_PROBABILITY={self.tracing}"]
            env += [f"{k}={v}" for k, v in PF.EXPECT_ENV_BY_SERVICE.get(svc, {}).items()]
            co = PF.expect_coalesce(svc, getattr(self, "s3", None))
            if co is not None:
                env.append(f"LIGHT_CACHE_COALESCE={co}")
            if svc in PF.FAULT_SERVICES:
                env += [f"{k}={v}" for k, v in PF.EXPECT_ENV_FAULT.items()]
                env.append(f"{PF.FAULT_RATE_ENV}={getattr(self, 'rates', {}).get(svc, '0.2')}")
            return D.Out(0, json.dumps([{"Config": {"Env": env},
                                         "HostConfig": {"Memory": PF.EXPECT_MEM_BYTES, "RestartPolicy": {"Name": "no"}}}]))
        if j.startswith("docker compose exec -T ") and "PrintFlagsFinal" in j:
            heap = self.heap if cmd[4] == "finesse-api" else PF.EXPECT_HEAP_BYTES
            return D.Out(0, f"   size_t MaxHeapSize          := {heap}       {{product}} {{command line}}\n",
                         "Picked up JAVA_TOOL_OPTIONS: -Xms512m -Xmx512m -XX:+ExitOnOutOfMemoryError\n")
        if j.startswith("docker compose logs"):
            with self._lock:
                lines = self.log if cmd[-1] == "test-gen" else self.engine_log
                return D.Out(0, "\n".join(lines) + "\n")
        if cmd[0] == "git":
            if "rev-parse" in cmd:
                return D.Out(0, "ef8bac2\n")
            if "describe" in cmd:
                return D.Out(128, "", "fatal: no tag exactly matches\n")
            if "status" in cmd:
                return D.Out(0, "")
        return D.Out(1, "", "unexpected: " + j)

    def close(self):
        self.server.shutdown()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        users = self.dir / "users.json"
        users.write_text(json.dumps({"T1": "real one", "T2": "real_two"}), encoding="utf-8")
        os.environ["MEASURE_USERS_FILE"] = str(users)
        self.stacks: list[FakeStack] = []

    def tearDown(self):
        for s in self.stacks:
            s.close()
        self.tmp.cleanup()
        os.environ.pop("MEASURE_USERS_FILE", None)

    def stack(self, **kw) -> FakeStack:
        s = FakeStack(**kw)
        self.stacks.append(s)
        return s


class HelpersTest(unittest.TestCase):
    def test_ps_json_both_shapes(self):
        rows = [{"Service": "a", "State": "running"}, {"Service": "b", "State": "exited"}]
        self.assertEqual(D.parse_ps_json(json.dumps(rows)), rows)
        self.assertEqual(D.parse_ps_json("\n".join(json.dumps(r) for r in rows)), rows)
        self.assertEqual(D.parse_ps_json(""), [])

    def test_max_heap(self):
        self.assertEqual(D.parse_max_heap("   size_t MaxHeapSize   := 536870912  {product} {command line}"), 536870912)
        self.assertEqual(D.parse_max_heap("   size_t MaxHeapSize   = 268435456  {product} {ergonomic}"), 268435456)
        self.assertIsNone(D.parse_max_heap("OCI runtime exec failed"))

    def test_kinds_and_judge(self):
        lines = [f"{MARK} 200 3ms", f"{MARK} 503 (BUSY_LOCK)", f"{MARK} 503 (BUSY_LOCK)", f"{MARK} 422 bad", "other"]
        self.assertEqual(CP.kinds(lines), {"200": 1, "503 (BUSY_LOCK)": 2, "422": 1})
        self.assertEqual(CP.judge(3, 3, 3, 10, 1000)[0], "merged")
        self.assertEqual(CP.judge(3, 3, 30, 10, 1000)[0], "separate")
        self.assertEqual(CP.judge(3, 3, 30, 10, 0)[0], "unclear")      # 지연이 짧으면 「안 합쳐짐」을 믿지 않는다
        self.assertEqual(CP.judge(3, 3, 3, 10, 0)[0], "merged")        # 합쳐짐은 지연이 짧아도 그대로
        self.assertEqual(CP.judge(3, 0, 0, 10, 1000)[0], "cache-on")
        self.assertEqual(CP.judge(0, 0, 0, 10, 1000)[0], "unknown")
        self.assertEqual(CP.judge(3, 3, 7, 10, 1000)[0], "unclear")

    def test_engine_attempt_lines(self):
        """GenerationClient 의 실제 로그 모양 (commentengine ef8bac2) 을 센다. 다른 줄은 세지 않는다."""
        lines = [
            "2026-12-22 INFO c.c.engine.GenerationClient : http://test-gen:9200 -> 200 (12ms, try 1)",
            "2026-12-22 WARN c.c.engine.GenerationClient : http://test-gen:9200 -> HTTP 503 (3ms, try 2)",
            "2026-12-22 WARN c.c.engine.GenerationClient : http://test-gen:9200 줄에서 마감 (try 1)",
            "2026-12-22 WARN c.c.engine.GenerationClient : http://test-gen:9200 -> 응답 시간 초과 10001ms (try 1)",
            "2026-12-22 ERROR c.c.engine.GenerationClient : http://test-gen:9200 -> 422 엔진이 보낸 몸통이 생성 규약과 다름: …",
            "2026-12-22 INFO c.c.engine.SentenceWriter : [light] 검사 실패 CHARSET (1번째): text",
            "2026-12-22 INFO c.c.engine.EngineConfiguration : 생성 서버 [http://test-gen:9200]",
        ]
        self.assertEqual(CP.engine_attempts(lines), 5)

    def test_expectations_match_override(self):
        """preflight 의 기대값이 msa·mono 측정 덮어쓰기 파일과 같은지 (한쪽만 고치는 실수 막기)."""
        for version, path in (("msa", OVERRIDE), ("mono", OVERRIDE.parent.parent / "mono" / "measure.override.yml")):
            with self.subTest(version=version):
                y = path.read_text(encoding="utf-8")
                want = PF.JAVA_SERVICES_BY_VERSION[version]
                self.assertIn('JAVA_TOOL_OPTIONS: "' + " ".join(PF.EXPECT_JAVA_OPTS) + '"', y)
                for k, v in PF.EXPECT_ENV_ALL.items():
                    self.assertIn(f'{k}: "{v}"', y)
                for svc in want:
                    for k, v in PF.EXPECT_ENV_BY_SERVICE.get(svc, {}).items():
                        block = y.split(f"\n  {svc}:\n", 1)[1].split("\n\n", 1)[0]
                        self.assertIn(f'{k}: "{v}"', block, f"{svc} {k}")
                for domain, svcs in PF.COALESCE_SERVICES.items():
                    for svc in svcs:
                        if svc in want:
                            block = y.split(f"\n  {svc}:\n", 1)[1].split("\n\n", 1)[0]
                            self.assertIn(f'LIGHT_CACHE_COALESCE: "${{{domain.upper()}_COALESCE:-true}}"', block, svc)
                for svc in PF.FAULT_SERVICES:
                    if svc in want:
                        block = y.split(f"\n  {svc}:\n", 1)[1].split("\n\n", 1)[0]
                        for k, v in PF.EXPECT_ENV_FAULT.items():
                            self.assertIn(f'{k}: "{v}"', block, f"{svc} {k}")
                        self.assertIn(f'{PF.FAULT_RATE_ENV}: "${{S6_LEAK_MB_PER_TICK:-0.2}}"', block, svc)
                self.assertTrue(any(s in want for s in PF.FAULT_SERVICES), "엔진이 든 서비스가 없음")
                services = re.findall(r"^  ([a-z-]+):\s*$", y, flags=re.M)
                self.assertEqual(sorted(services), sorted(want))
                self.assertEqual(len(re.findall(r"^\s+mem_limit: 1g\s*$", y, flags=re.M)), len(want))
                self.assertEqual(len(re.findall(r'^\s+restart: "no"\s*$', y, flags=re.M)), len(want))

    def test_coalesce_default_on_and_s3_off(self):
        """합치기는 기본 켬, --s3 로 고른 분야만 끔."""
        self.assertEqual(PF.expect_coalesce("finesse-api", None), "true")
        self.assertEqual(PF.expect_coalesce("chess-app", "tetris"), "true")
        self.assertEqual(PF.expect_coalesce("tetris-app", "tetris"), "false")
        self.assertEqual(PF.expect_coalesce("chess-api", "chess"), "false")
        self.assertIsNone(PF.expect_coalesce("gateway", "tetris"))

    def test_fault_rates_must_match(self):
        """S6 새는 속도는 엔진이 든 서비스끼리 같아야 한다."""
        self.assertEqual(PF.check_fault_rates({"tetris-app": "0.2", "chess-app": "0.2"})[0].result, PF.NOTE)
        self.assertEqual(PF.check_fault_rates({"tetris-app": "0.2", "chess-app": "0.5"})[0].result, PF.FAIL)
        self.assertEqual(PF.check_fault_rates({"gateway": None}), [])

    def test_same_values_for_same_role(self):
        """두 구조에서 같은 역할의 서비스는 같은 측정 값을 받는다 (finesse-api↔tetris-app, chess-api↔chess-app)."""
        E = PF.EXPECT_ENV_BY_SERVICE
        self.assertEqual(E["finesse-api"], E["tetris-app"])
        self.assertEqual(E["chess-api"], E["chess-app"])


class PreflightTest(Base):
    def run_pf(self, s: FakeStack, *extra):
        out = self.dir / "pf.md"
        buf = io.StringIO()
        with mock.patch.object(D, "run", s.run), redirect_stdout(buf):
            rc = PF.main(["--version", "msa", "--pc", "pc24", "--workdir", str(self.dir),
                          "--base-url", s.url, "--out", str(out), *extra])
        return rc, out.read_text(encoding="utf-8")

    def test_all_pass(self):
        s = self.stack()
        rc, report = self.run_pf(s)
        self.assertEqual(rc, 0, report)
        self.assertIn("**판정: 통과**", report)
        self.assertIn(f"MaxHeapSize 512MB 서비스 {len(PF.JAVA_SERVICES)}/{len(PF.JAVA_SERVICES)}", report)
        self.assertIn("test-gen", report)
        self.assertIn("/api/v1/stats/T1", report)
        self.assertNotIn("real one", report)          # 보고서에는 가명만
        self.assertIn("/api/v1/stats/real%20one", s.paths)  # 실제 요청은 실제 이름으로
        self.assertNotIn("PATH=", report)             # 환경 변수를 통째로 적지 않는다

    def test_wrong_heap_and_tracing_fail(self):
        s = self.stack(heap=256 * 1024 * 1024, tracing="1.0")
        rc, report = self.run_pf(s)
        self.assertEqual(rc, 1)
        self.assertIn("finesse-api 힙", report.split("**판정:")[1])
        self.assertIn("MANAGEMENT_TRACING_SAMPLING_PROBABILITY=1.0", report)

    def test_skip_conditions_for_build_steps(self):
        s = self.stack(heap=1)
        rc, report = self.run_pf(s, "--skip-conditions", "--step", "C1 엔진 호출")
        self.assertEqual(rc, 0, report)
        self.assertIn("| msa | ef8bac2 | C1 엔진 호출 | 통과 | 통과 | pf.md | |", report)


class CoalesceTest(Base):
    def run_cp(self, s: FakeStack, n=10):
        out = self.dir / "cp.jsonl"
        buf = io.StringIO()
        with mock.patch.object(D, "run", s.run), redirect_stdout(buf):
            CP.main(["--version", "msa", "--base-url", s.url, "--n", str(n), "--settle", "0.05", "--out", str(out)])
        return json.loads(out.read_text(encoding="utf-8").splitlines()[-1]), buf.getvalue()

    def test_merged(self):
        rec, text = self.run_cp(self.stack(k=3, merge=True))
        self.assertEqual(rec["verdict"], "merged", text)
        self.assertEqual((rec["single"], rec["concurrent"]), (3, 3))
        self.assertNotIn("real one", json.dumps(rec, ensure_ascii=False))

    def test_separate(self):
        rec, text = self.run_cp(self.stack(k=3, merge=False))
        self.assertEqual(rec["verdict"], "separate", text)
        self.assertEqual(rec["concurrent"], 30)

    def test_cache_on(self):
        rec, _ = self.run_cp(self.stack(k=3, cache=True))
        self.assertEqual(rec["verdict"], "cache-on")

    def test_queue_timeouts_still_counted(self):
        """합쳐지지 않았는데 엔진 줄에서 마감돼 test-gen 에 덜 닿아도, 엔진 시도로 세므로 「안 합쳐짐」."""
        rec, text = self.run_cp(self.stack(k=3, merge=False, queue_timeouts=2))
        self.assertEqual(rec["verdict"], "separate", text)
        self.assertEqual(rec["test_gen_kinds"], {"200": 10})   # test-gen 만 셌다면 10 → 애매했을 것

    def test_short_delay_downgrades_separate(self):
        rec, text = self.run_cp(self.stack(k=3, merge=False, delay_ms=0))
        self.assertEqual(rec["verdict"], "unclear", text)

    def test_n_raised_when_k_large(self):
        rec, text = self.run_cp(self.stack(k=6, merge=False), n=10)
        self.assertEqual(rec["concurrent_n"], 13, text)
        self.assertEqual(rec["verdict"], "separate")


if __name__ == "__main__":
    unittest.main()
