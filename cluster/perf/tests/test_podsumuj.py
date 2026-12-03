"""Testy podsumowania wyników fio (cluster/perf/podsumuj.py) na syntetycznych plikach JSON."""
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
import podsumuj  # noqa: E402


def lat(p50_ms, p99_ms):
    return {"percentile": {"50.000000": p50_ms * 1e6, "99.000000": p99_ms * 1e6}}


def job(read=None, write=None, sync=None):
    return {"jobs": [{"read": read or {}, "write": write or {}, "sync": sync or {}}]}


class PodsumujTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, name, data, prefix=""):
        (self.dir / f"{name}.json").write_text(prefix + json.dumps(data))

    def test_tabela_lokalny_i_drbd(self):
        self.write("lokalny-zapis-sekw", job(write={"bw_bytes": 400e6}))
        self.write("drbd-zapis-sekw", job(write={"bw_bytes": 200e6}))
        self.write("lokalny-wal-fdatasync", job(write={"iops": 1000}, sync={"lat_ns": lat(0.5, 2.0)}))
        self.write("drbd-wal-fdatasync", job(write={"iops": 400}, sync={"lat_ns": lat(1.5, 4.0)}))
        out = podsumuj.table(self.dir)
        self.assertIn("| zapis-sekw | przepustowość [MB/s] | 400 | 200 | 0,50 |", out)
        self.assertIn("| wal-fdatasync | zapisów 8 KiB z fdatasync na sekundę | 1000 | 400 | 0,40 |", out)
        self.assertIn("| wal-fdatasync | fdatasync, mediana [ms] | 0,50 | 1,50 | 3,00 |", out)
        self.assertIn("| wal-fdatasync | fdatasync, 99. percentyl [ms] | 2,00 | 4,00 | 2,00 |", out)

    def test_brak_pliku_lub_sekcji(self):
        self.write("lokalny-odczyt-los-4k", job(read={"iops": 5000, "clat_ns": lat(0.1, 1.0)}))
        self.write("drbd-zapis-los-4k", job(write={}))  # brak pól: wartość nieznana, nie wyjątek
        out = podsumuj.table(self.dir)
        self.assertIn("| odczyt-los-4k | IOPS (kolejka 32) | 5000 | brak | brak |", out)
        self.assertIn("| zapis-los-4k | IOPS (kolejka 32) | brak | brak | brak |", out)

    def test_komunikat_przed_json(self):
        self.write("lokalny-zapis-sekw", job(write={"bw_bytes": 1e6}), prefix="fio: laying out IO file\n")
        self.assertEqual(podsumuj.load(self.dir, "lokalny", "zapis-sekw")["write"]["bw_bytes"], 1e6)


if __name__ == "__main__":
    unittest.main()
