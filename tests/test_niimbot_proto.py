# -*- coding: utf-8 -*-
"""Unit tests for scripts/niimbot_proto.py (stdlib unittest only)."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import niimbot_proto as P  # noqa: E402


class TestFrames(unittest.TestCase):
    def test_connect_prefix(self):
        self.assertEqual(P.connect_frame().hex(), "035555c10101c1aaaa")

    def test_simple_frames(self):
        self.assertEqual(P.frame(0x40, [0x0B]).hex(), "555540010b4aaaaa")
        self.assertEqual(P.set_density(5).hex(), "555521010525aaaa")
        self.assertEqual(P.heartbeat(1).hex(), "5555dc0101dcaaaa")
        self.assertEqual(P.heartbeat(4).hex(), "5555dc0104d9aaaa")
        self.assertEqual(P.xor_bcc(bytes([0x40, 0x01, 0x0B])), 0x4A)
        self.assertEqual(P.page_start().hex(), "555503010103aaaa")
        self.assertEqual(P.page_end().hex(), "5555e30101e3aaaa")
        self.assertEqual(P.print_end().hex(), "5555f30101f3aaaa")

    def test_print_start_variants(self):
        self.assertEqual(P.print_start(7, 1).hex(), "555501070001000000000007aaaa")
        self.assertEqual(P.print_start(1).hex(), "555501010101aaaa")
        self.assertEqual(P.print_start(9, 1).hex(), "5555010900010000000000000009aaaa")
        self.assertEqual(P.print_start(2, 3).hex(), "55550102000300aaaa")

    def test_page_size(self):
        self.assertEqual(P.set_page_size(384, 40, 1).hex(), "55551306018000280001bdaaaa")
        p9 = P.set_page_size(354, 144, 1, variant=9)
        self.assertEqual(p9[2], P.TX.SetPageSize)
        self.assertEqual(p9[3], 9)
        self.assertEqual(p9[4:13], bytes([0x01, 0x62, 0x00, 0x90, 0x00, 0x01, 0x00, 0x00, 0x00]))

    def test_empty_rows(self):
        self.assertEqual(P.print_empty_rows(0, 2).hex(), "5555840300000285aaaa")

    def test_bitmap_row_counts_total(self):
        f = P.print_bitmap_row(0, bytes.fromhex("ff00df0f"), 19, 1)
        # payload: row(2) + counts(3) + repeats(1) + data
        self.assertEqual(f[2], P.TX.PrintBitmapRow)
        self.assertEqual(f[4:6], b"\x00\x00")
        self.assertEqual(f[6:9], bytes([0x00, 0x13, 0x00]))  # total = [0, low, high]
        self.assertEqual(f[9], 1)
        self.assertEqual(f[10:14], bytes.fromhex("ff00df0f"))

    def test_indexed_row(self):
        f = P.print_bitmap_row_indexed(3, [10, 320], repeats=2)
        self.assertEqual(f[2], P.TX.PrintBitmapRowIndexed)
        self.assertEqual(f[4:6], b"\x00\x03")
        self.assertEqual(f[6:9], bytes([0, 2, 0]))
        self.assertEqual(f[9], 2)
        self.assertEqual(f[10:14], bytes([0x00, 0x0A, 0x01, 0x40]))
        with self.assertRaises(ValueError):
            P.print_bitmap_row_indexed(0, list(range(7)))

    def test_gray_frames(self):
        self.assertEqual(P.gray_blank_rows(4, 2).hex(), "55558d000584000402000aaaaa")
        self.assertEqual(
            P.gray_row(0x0102, 1, [1, 2, 3, 4, 5, 6, 7, 8]).hex(),
            "55558d000986010201001234567808aaaa",
        )
        self.assertEqual(P.pack_gray_row([15, 0, 1, 2]).hex(), "f012")

    def test_pack_1bit_row(self):
        self.assertEqual(P.pack_1bit_row([1, 0, 0, 0, 0, 0, 0, 1, 0, 0]).hex(), "8100")

    def test_firmware_crc_frames(self):
        self.assertEqual(
            P.firmware_crc(0x12345678).hex(),
            "5555910000041234567818c51c42aaaa",
        )
        self.assertEqual(
            P.firmware_chunk(0, b"\x01\x02\x03\x04").hex(),
            "55559b000004010203047530f5dfaaaa",
        )

    def test_oversize_payload_rejected(self):
        with self.assertRaises(ValueError):
            P.frame(0x85, bytes(256))
        with self.assertRaises(ValueError):
            P.frame(P.TX.PrintStart, bytes(70000), length16=True)


class TestParser(unittest.TestCase):
    def test_parse_frames(self):
        f, used = P.parse_one(P.connect_frame()[1:])
        self.assertIsNotNone(f)
        self.assertEqual((f.cmd, f.payload, f.kind), (0xC1, b"\x01", "main"))
        self.assertEqual(used, 8)

    def test_stream_parser_resync_and_split(self):
        f1 = P.frame(0x40, [0x0B])
        f2 = P.frame(0xDC, [0x04])
        gray = P.gray_row(0x0102, 1, [1, 2, 3, 4, 5, 6, 7, 8])
        stream = b"\x00\x00\x12" + f1 + f2 + gray
        p = P.StreamParser()
        frames = p.feed(stream[:5]) + p.feed(stream[5:11]) + p.feed(stream[11:])
        self.assertEqual([x.cmd for x in frames], [0x40, 0xDC, 0x8D])
        self.assertEqual(frames[2].kind, "len16")
        self.assertEqual(frames[2].payload.hex(), "860102010012345678")

    def test_bad_checksum_resync(self):
        good = P.frame(0x40, [0x0B])
        bad = bytearray(good)
        bad[-3] ^= 0xFF
        p = P.StreamParser()
        frames = p.feed(bytes(bad) + good)
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].cmd, 0x40)

    def test_crc32_parse(self):
        fw = P.firmware_chunk(3, b"\xAA" * 10)
        f, used = P.parse_one(fw)
        self.assertEqual((f.cmd, f.kind, f.index), (0x9B, "crc32", 3))
        self.assertEqual(len(f.payload), 10)
        self.assertEqual(used, len(fw))


if __name__ == "__main__":
    unittest.main()
