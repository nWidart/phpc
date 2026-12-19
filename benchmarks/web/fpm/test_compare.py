import unittest

from compare import validate_profiles
from costs import phases
from report import aggregate
from client import outcome


class CompareTest(unittest.TestCase):
    def test_overlapping_reply_and_end_and_nested_inflate(self):
        row = [1, 4, 30, 44, 40, 50, 20, 15, 1, 1]
        self.assertEqual(phases(row), dict(request=3, headers=14, completion=10,
                                           loader=20, inflate=15, remainder=5))
        for index, value in [(0, 5), (3, 29), (4, 51), (7, 21)]:
            with self.subTest(index=index), self.assertRaises(AssertionError):
                phases(row[:index] + [value] + row[index+1:])

    def test_only_server_modules_and_cache_mode_may_differ(self):
        common = dict(version="8.4.29", opcache="1", jit_buffer=False)
        profiles = dict(fpm=dict(common, sapi="fpm-fcgi", cached=True, file_only="0",
                                 extensions=["cgi-fcgi", "pdo_sqlite"]),
                        phpc=dict(common, sapi="cgi-fcgi", cached=False, file_only="1",
                                  extensions=["phpc", "pdo_sqlite"]))
        validate_profiles(profiles)
        for key, value in [("version", "8.4.28"), ("extensions", ["phpc"]), ("file_only", "0")]:
            with self.subTest(key=key), self.assertRaises(AssertionError):
                validate_profiles(dict(profiles, phpc={**profiles["phpc"], key: value}))

    def test_exact_errors_are_successes(self):
        expected = 403, b"wrong cart"
        self.assertEqual(outcome(*expected, expected, None), "ok")
        self.assertEqual(outcome(*expected, expected, ["PHPSESSID=new"]), "cookie")
        self.assertEqual(outcome(403, b"other", expected, None), "body")
        self.assertEqual(outcome(200, b"wrong cart", expected, None), "status")
        self.assertEqual(outcome(503, b"", expected, None), "rejected")
        self.assertEqual(outcome(504, b"", expected, None), "timeout")

    def test_counts_failures_and_pools_by_elapsed_time(self):
        def window(a, b):
            return dict(results=[[1, [["cart", 200, "ok", 0, a]], "ok"],
                                 [2, [["cart", 0, "timeout", 1, b]], "body"]],
                        readings=[[[100, 1, 2, 0]] * 3, [[200, 2, 3, 5]] * 3])

        stats = aggregate([window(10, 19), window(39, 79)])
        self.assertEqual(stats["count"], 4)
        self.assertEqual(stats["rps"], 20_000_000)
        self.assertEqual(stats["failures"], 2)
        self.assertEqual(stats["bad_carts"], 2)
        self.assertEqual(stats["p50_us"], .019)
        self.assertEqual(stats["max_us"], .079)
        self.assertEqual(stats["backend"]["us_per_request"], 50)


if __name__ == "__main__":
    unittest.main()
