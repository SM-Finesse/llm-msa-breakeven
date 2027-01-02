"""bench 스크립트 시험. 표준 라이브러리만 쓴다.

    python -I -m unittest discover -s bench/tests -v

통계 함수는 손으로 셈한 값과 비교한다 (12/19 작성 때 numpy·scipy 결과와도 맞춰 봄: 분위수, Mann-Whitney U·p, HL).
끝-끝 시험은 가짜 HTTP 서버를 이 프로세스 안에 띄워 h3_latency · warmup_probe · h2_fault · analyze 를 실제로 돌린다.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

import analyze as A  # noqa: E402
import common as C  # noqa: E402
import h2_fault  # noqa: E402
import h3_latency  # noqa: E402
import warmup_probe as W  # noqa: E402


class StatsTest(unittest.TestCase):
    def test_percentile_linear(self):
        xs = [1, 2, 3, 4]
        self.assertEqual(A.percentile(xs, 50), 2.5)
        self.assertAlmostEqual(A.percentile(xs, 95), 3.85)
        self.assertEqual(A.percentile([7], 95), 7)

    def test_hodges_lehmann(self):
        # 모든 차이: 1-0,1-2,3-0,3-2 = 1,-1,3,1 → 중앙값 1
        self.assertEqual(A.hodges_lehmann([1, 3], [0, 2]), 1)

    def test_mann_whitney_separated(self):
        u, p = A.mann_whitney([10, 11, 12, 13, 14], [1, 2, 3, 4, 5])
        self.assertEqual(u, 25)          # x 가 전부 큼 → U = n1*n2
        self.assertLess(p, 0.02)

    def test_mann_whitney_all_tied(self):
        u, p = A.mann_whitney([5, 5, 5], [5, 5])
        self.assertEqual(p, 1.0)

    def test_bootstrap_deterministic_and_covers(self):
        x = [100 + (i % 7) for i in range(60)]
        y = [90 + (i % 5) for i in range(60)]
        a = A.bootstrap_ci(x, y, A.statistics.median, b=2000)
        b = A.bootstrap_ci(x, y, A.statistics.median, b=2000)
        self.assertEqual(a, b)                     # 같은 시드 → 같은 구간
        d = A.statistics.median(x) - A.statistics.median(y)
        self.assertLessEqual(a[0], d)
        self.assertGreaterEqual(a[1], d)


class WarmupRuleTest(unittest.TestCase):
    def test_stable_after_slow_start(self):
        lat = [500.0] * 130 + [100.0] * 370      # 130번까지 느림, 그 뒤 안정
        r = W.decide_warmup(lat)
        # 창(20)의 중앙값이 100으로 내려오는 첫 창: 끝 번호 = 130 + 11 = 141 (창 안에서 100이 과반)
        self.assertEqual(r["stable_from"], 141)
        self.assertEqual(r["warmup"], 150)        # 50 단위 올림

    def test_minimum_100(self):
        r = W.decide_warmup([100.0] * 500)
        self.assertEqual(r["stable_from"], 20)
        self.assertEqual(r["warmup"], 100)

    def test_unstable_tail_returns_none(self):
        lat = [100.0] * 480 + [300.0] * 20       # 마지막 창이 범위 밖
        self.assertIsNone(W.decide_warmup(lat)["warmup"])

    def test_too_short(self):
        with self.assertRaises(ValueError):
            W.decide_warmup([1.0] * 50)


class FakeGateway:
    """/api/v1/stats/<user> 와 /api/v1/comment/<user> 에 답하는 가짜. down=True 면 코멘트만 503."""

    def __init__(self):
        self.down = False
        self.seen_users: list[str] = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.seen_users.append(self.path)
                if self.path.startswith("/api/v1/comment/") and outer.down:
                    code, body = 503, b'{"error_code":"ENGINE_UNAVAILABLE"}'
                else:
                    time.sleep(0.002)
                    code, body = 200, b'{"ok":true}'
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()


class EndToEndTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        users = self.dir / "users.json"
        users.write_text(json.dumps({"T1": "real one", "T2": "real_two", "C1": "real chess"}), encoding="utf-8")
        os.environ["MEASURE_USERS_FILE"] = str(users)
        self.gw = FakeGateway()

    def tearDown(self):
        self.gw.close()
        self.tmp.cleanup()
        os.environ.pop("MEASURE_USERS_FILE", None)

    def run_h3(self, version, set_no, n, out, conc=1):
        with redirect_stdout(io.StringIO()):
            h3_latency.main(["--version", version, "--rq", "rq3", "--scenario", "latency", "--domain", "tetris",
                             "--set", str(set_no), "--base-url", self.gw.url,
                             "--path", "/api/v1/comment/{user}?scope=light", "--n", str(n),
                             "--warmup", "3", "--concurrency", str(conc), "--out", str(out)])

    def test_h3_writes_aliases_not_real_names(self):
        out = self.dir / "a.csv"
        self.run_h3("msa", 1, 10, out, conc=4)
        rows = list(csv.DictReader(out.open(encoding="utf-8")))
        self.assertEqual(len(rows), 10)
        self.assertEqual(list(rows[0].keys()), C.CSV_COLUMNS)
        text = out.read_text(encoding="utf-8")
        self.assertNotIn("real", text)                       # 실제 이름이 CSV에 없다
        self.assertIn("/api/v1/comment/T1?scope=light", text)
        self.assertTrue(any("real%20one" in p for p in self.gw.seen_users))   # 서버에는 실제 이름(인코딩)
        self.assertTrue(all(r["status"] == "200" for r in rows))
        self.assertNotIn("C1", text)                          # --users 없이 tetris 면 T 가명만
        self.assertFalse(any("chess" in p for p in self.gw.seen_users))

    def test_aliases_for_domain(self):
        users = {"T01": "a", "T02": "b", "C01": "c"}
        self.assertEqual(C.aliases_for_domain(users, "tetris"), ["T01", "T02"])
        self.assertEqual(C.aliases_for_domain(users, "chess"), ["C01"])
        self.assertEqual(C.aliases_for_domain(users, "tetris", "T02"), ["T02"])
        with self.assertRaises(SystemExit):
            C.aliases_for_domain(users, "tetris", "T01,C01")   # 다른 분야 가명
        with self.assertRaises(SystemExit):
            C.aliases_for_domain(users, "tetris", "T09")       # 대응표에 없음
        with self.assertRaises(SystemExit):
            C.aliases_for_domain({"T01": "a"}, "chess")        # 그 분야 가명이 없음

    def test_analyze_compare_runs(self):
        out = self.dir / "b.csv"
        for s in (1, 2):
            self.run_h3("msa", s, 30, out)
            self.run_h3("mono", s, 30, out)
        buf = io.StringIO()
        with redirect_stdout(buf):
            A.main(["compare", str(out), "--rq", "rq3", "--scenario", "latency", "--domain", "tetris", "--boot", "300"])
        s = buf.getvalue()
        self.assertIn("중앙값 차이", s)
        self.assertIn("세트별 차이 표준편차", s)

    def test_h2_fault_phases_and_recovery(self):
        out = self.dir / "s2.csv"
        flag = self.dir / "down"
        # 장애·복구 명령은 이 파이썬으로 가짜 서버 상태를 바꾼다 (실제로는 docker compose stop/start)
        gw = self.gw

        def watch_flag():
            while not getattr(self, "_stop", False):
                gw.down = flag.exists()
                time.sleep(0.05)
        threading.Thread(target=watch_flag, daemon=True).start()
        py = sys.executable
        down_cmd = f'"{py}" -c "open(r\'{flag}\', \'w\').close()"'
        up_cmd = f'"{py}" -c "import os; os.remove(r\'{flag}\')"'
        with redirect_stdout(io.StringIO()):
            h2_fault.main(["--version", "msa", "--scenario", "s2", "--set", "1", "--base-url", self.gw.url,
                           "--domain-path", "tetris=/api/v1/stats/{user}",
                           "--comment-path", "tetris=/api/v1/comment/{user}?scope=light",
                           "--rate", "20", "--comment-rate", "20", "--baseline", "0.5",
                           "--fault-cmd", down_cmd, "--fault-seconds", "0.5",
                           "--recover-cmd", up_cmd, "--tail", "0.3", "--out", str(out)])
        self._stop = True
        rows = list(csv.DictReader(out.open(encoding="utf-8")))
        phases = {r["note"].split(";")[0] for r in rows}
        self.assertTrue({"phase=normal", "phase=fault", "phase=recovered"} <= phases)
        fault_comment = [r for r in rows if "phase=fault" in r["note"] and "kind=comment" in r["note"]]
        # fault 구간은 t0(명령 시작)부터라, 장애가 실제로 걸리기 전 첫 몇 건은 200일 수 있다 (실제 docker stop도 같음)
        n503 = sum(r["status"] == "503" for r in fault_comment)
        self.assertGreater(n503, len(fault_comment) / 2)
        fault_domain = [r for r in rows if "phase=fault" in r["note"] and "kind=domain" in r["note"]]
        self.assertTrue(fault_domain and all(r["status"] == "200" for r in fault_domain))
        ev = json.loads(out.with_suffix(".events.json").read_text(encoding="utf-8"))
        self.assertIn("tetris", ev["recovery_seconds"])
        self.assertLess(ev["recovery_seconds"]["tetris"], 2.0)


if __name__ == "__main__":
    unittest.main()
