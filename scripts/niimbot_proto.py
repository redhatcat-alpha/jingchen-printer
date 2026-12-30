#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
NIIMBOT label-printer protocol codec (frames / command builders).

Cross-checked against the public reverse-engineering references:
  * MultiMote/niimbluelib  (commands.ts, packet_generator.ts)
  * eigger/hass-niimbot    (docs/protocol.md, printing.md)
  * MultiMote/niimbot-wiki (docs/interfacing/proto.md)

The same protocol family is implemented by com.gengcon.www.jcprintersdk inside
the 精臣云打印 6.7.4 APK (classes: NiimbotSppPacket, AbstractPacket, DataCheck,
DataGenerator, ProtocolV2PrinterTask ... ProtocolV6PrinterTask, HeartbeatThread).

Usage:
  python niimbot_proto.py demo
  python niimbot_proto.py decode "55 55 1a 01 01 1a aa aa"
  python niimbot_proto.py build-density 5
"""
from __future__ import annotations

import argparse
import struct
import sys
import zlib
from dataclasses import dataclass
from enum import IntEnum

HEAD = b"\x55\x55"
TAIL = b"\xaa\xaa"

# --------------------------------------------------------------------------
# Command IDs (niimbluelib: src/packets/commands.ts)
# --------------------------------------------------------------------------
class TX(IntEnum):
    Connect = 0xC1
    CancelPrint = 0xDA
    GetPaperInfo = 0x59
    Heartbeat = 0xDC
    LabelPositioningCalibration = 0x8E
    PageEnd = 0xE3
    PrinterLog = 0x05
    PageStart = 0x03
    PrintBitmapRow = 0x85
    PrintBitmapRowIndexed = 0x83
    PrintClear = 0x20
    PrintEmptyRow = 0x84
    PrintEnd = 0xF3
    PrinterInfo = 0x40
    GetPrinterCapabilities = 0xAF
    PrinterStatusData = 0xA5
    PrinterReset = 0x28
    PrintQuantity = 0x15
    PrintStart = 0x01
    PrintStatus = 0xA3
    RfidInfo = 0x1A
    RfidInfo2 = 0x1C
    RfidSuccessTimes = 0x54
    SetAutoShutdownTime = 0x27
    SetDensity = 0x21
    SetPrintSpeed = 0x22
    SetLabelType = 0x23
    SetLanguageType = 0x26
    SetVolumeLevel = 0x2E
    SetAntiSetter = 0x2F
    SetPageSize = 0x13
    SetReversePrinterFeedOrMarginTop = 0x1E
    SoundSettings = 0x58
    AntiFake = 0x0B
    GetVolumeLevel = 0x70
    PrintTestPage = 0x5A
    StartFirmwareUpgrade = 0xF5
    FirmwareCrc = 0x91
    FirmwareCommit = 0x92
    FirmwareChunk = 0x9B
    FirmwareNoMoreChunks = 0x9C
    PrinterCheckLine = 0x86
    SetCurrentTimeFormat = 0x11
    GetCurrentTimeFormatOrTemplateInfo = 0x12
    PrinterConfig2 = 0x07
    GetKeyFunction = 0x09
    GetPrintQuality = 0x0D
    GetPrinterConfigurationWifi = 0xA2
    TubeTypeAndWidth = 0x0F
    HalfCut = 0x5C
    GetPrinterUsage = 0x19
    GetTemplateHistory = 0x17
    GetCompress = 0x89
    GetPrinterFree = 0xC3
    PrintBitmapRowDoubleColor = 0x8A
    PrintBitmapRowGray = 0x8D
    SetLabelMaterial = 0x2D
    TubeSettings = 0x0E
    Pause = 0xA6


class RX(IntEnum):
    In_NotSupported = 0x00
    In_Connect = 0xC2
    In_GetPaperInfo = 0x69
    In_CancelPrint = 0xD0
    In_AntiFake = 0x0C
    In_HeartbeatAdvanced1 = 0xDD
    In_HeartbeatBasic = 0xDE
    In_HeartbeatPrinterInfo = 0xDF
    In_HeartbeatAdvanced2 = 0xD9
    In_LabelPositioningCalibration = 0x8F
    In_PageStart = 0x04
    In_PrintClear = 0x30
    In_PrinterCheckLine = 0xD3
    In_PrintEnd = 0xF4
    In_GetPrinterCapabilities = 0xBF
    In_PrinterLog = 0x06
    In_PrinterInfoDensity = 0x41
    In_PrinterInfoSpeed = 0x42
    In_PrinterInfoLabelType = 0x43
    In_PrinterInfoLanguage = 0x46
    In_PrinterInfoAutoShutDownTime = 0x47
    In_PrinterInfoPrinterCode = 0x48
    In_PrinterInfoSoftWareVersion = 0x49
    In_PrinterInfoChargeLevel = 0x4A
    In_PrinterInfoSerialNumber = 0x4B
    In_PrinterInfoHardWareVersion = 0x4C
    In_PrinterInfoBluetoothAddress = 0x4D
    In_PrinterInfoPrintMode = 0x4E
    In_PrinterInfoArea = 0x4F
    In_PrinterStatusData = 0xB5
    In_PrinterReset = 0x38
    In_PrintStatus = 0xB3
    In_PrintError = 0xDB
    In_PrintQuantity = 0x16
    In_PrintStart = 0x02
    In_RfidInfo = 0x1B
    In_RfidInfo2 = 0x1D
    In_RfidSuccessTimes = 0x64
    In_SetAutoShutdownTime = 0x37
    In_SetDensity = 0x31
    In_SetPrintSpeed = 0x32
    In_SetLabelType = 0x33
    In_SetLanguageType = 0x36
    In_SetVolumeLevel = 0x3E
    In_SetAntiSetter = 0x3F
    In_SetPageSize = 0x14
    In_PrintMarginTop = 0x1F
    In_SetReversePrinterFeed = 0x1E
    In_SoundSettings = 0x68
    In_PageEnd = 0xE4
    In_PrinterPageIndex = 0xE0
    In_PrintTestPage = 0x6A
    In_GetVolumeLevel = 0x71
    In_StartFirmwareUpgrade = 0xF6
    In_RequestFirmwareCrc = 0x90
    In_RequestFirmwareChunk = 0x9A
    In_FirmwareCheckResult = 0x9D
    In_FirmwareResult = 0x9E
    In_ResetTimeout = 0xC6
    In_SetCurrentTimeFormat = 0x11
    In_GetCurrentTimeFormatOrTemplateInfo = 0x12
    In_PrinterConfig2 = 0x08
    In_GetKeyFunction = 0x0A
    In_GetPrintQuality = 0x0D
    In_GetPrinterConfigurationWifi = 0xB2
    In_TubeTypeAndWidth = 0x0F
    In_HalfCut = 0x6C
    In_GetPrinterUsage = 0x19
    In_GetTemplateHistory = 0x17
    In_GetCompress = 0x88
    In_GetPrinterFree = 0xC4
    In_SetLabelMaterial = 0x3D
    In_TubeSettings = 0x0E
    In_Pause = 0xB6


# Frames that use the CRC32 firmware layout (55 55 cmd idx:u16 len data crc32:u32 AA AA)
CRC32_CMDS = {0x91, 0x92, 0x9B, 0x9C, 0x90, 0x9A, 0x9D, 0x9E}
# Frames that use the 16-bit length layout (55 55 cmd len:u16 data bcc AA AA)
LEN16_CMDS = {0x8D}

# Heartbeat request payload type bytes
HEARTBEAT_ADVANCED1 = 0x01
HEARTBEAT_PRINTER_INFO = 0x03
HEARTBEAT_ADVANCED2 = 0x04


def u16(n: int) -> bytes:
    return struct.pack(">H", n & 0xFFFF)


def xor_bcc(body: bytes) -> int:
    b = 0
    for x in body:
        b ^= x
    return b


def frame(cmd: int, payload: bytes | bytearray | list[int] = b"", *,
          length16: bool = False, crc32: bool = False, index: int = 0) -> bytes:
    """Build a standard frame.

    length16=True -> 55 55 cmd len_hi len_lo payload bcc AA AA
    crc32=True    -> 55 55 cmd idx_hi idx_lo len payload crc32_be AA AA
    (normal)      -> 55 55 cmd len payload bcc AA AA
    """
    payload = bytes(payload)
    cmd &= 0xFF
    if crc32:
        if len(payload) > 0xFF:
            raise ValueError("crc32 frame payload too long (max 255)")
        body = bytes([cmd]) + u16(index) + bytes([len(payload)]) + payload
        crc = zlib.crc32(body) & 0xFFFFFFFF
        return HEAD + body + struct.pack(">I", crc) + TAIL
    if length16:
        if len(payload) > 0xFFFF:
            raise ValueError("payload too long (max 65535)")
        body = bytes([cmd]) + u16(len(payload)) + payload
    else:
        if len(payload) > 0xFF:
            raise ValueError("payload too long for standard frame (max 255), "
                             "use length16=True for command 0x8D")
        body = bytes([cmd]) + bytes([len(payload)]) + payload
    return HEAD + body + bytes([xor_bcc(body)]) + TAIL


def connect_frame() -> bytes:
    """Connect (0xC1) is the only packet prefixed with 0x03 before 55 55."""
    return b"\x03" + frame(TX.Connect, b"\x01")


@dataclass
class Frame:
    cmd: int
    payload: bytes
    kind: str = "main"       # main | len16 | crc32
    index: int = 0
    raw: bytes = b""

    @property
    def cmd_name(self) -> str:
        try:
            return RX(self.cmd).name
        except ValueError:
            try:
                return TX(self.cmd).name
            except ValueError:
                return f"0x{self.cmd:02X}"

    def __repr__(self) -> str:
        return (f"<Frame cmd=0x{self.cmd:02X}({self.cmd_name}) len={len(self.payload)} "
                f"kind={self.kind} payload={self.payload.hex(' ')}>")


def parse_one(buf: bytes):
    """Parse one frame at the start of buf.

    Returns (Frame, consumed). Returns (None, 0) if more bytes are needed.
    Raises ValueError if the bytes do not start with a valid frame.
    """
    if len(buf) < 2:
        return None, 0
    if buf[:2] != HEAD:
        raise ValueError("missing 55 55 header")
    if len(buf) < 3:
        return None, 0
    cmd = buf[2]

    if cmd in CRC32_CMDS:
        # 55 55 cmd idx(2) len(1) data len crc(4) aa aa
        if len(buf) < 6:
            return None, 0
        idx = (buf[3] << 8) | buf[4]
        ln = buf[5]
        total = ln + 12
        if len(buf) < total:
            return None, 0
        body = buf[2:6 + ln]
        crc_got = struct.unpack(">I", buf[6 + ln:10 + ln])[0]
        if (zlib.crc32(body) & 0xFFFFFFFF) != crc_got:
            raise ValueError("bad crc32")
        if buf[10 + ln:12 + ln] != TAIL:
            raise ValueError("bad tail")
        return Frame(cmd, bytes(buf[6:6 + ln]), "crc32", idx, bytes(buf[:total])), total

    if cmd in LEN16_CMDS:
        # 55 55 cmd len(2) data len bcc aa aa
        if len(buf) < 5:
            return None, 0
        ln = (buf[3] << 8) | buf[4]
        total = ln + 8
        if len(buf) < total:
            return None, 0
        body = buf[2:5 + ln]
        if buf[5 + ln] != xor_bcc(body):
            raise ValueError("bad bcc")
        if buf[6 + ln:8 + ln] != TAIL:
            raise ValueError("bad tail")
        return Frame(cmd, bytes(buf[5:5 + ln]), "len16", 0, bytes(buf[:total])), total

    # normal
    if len(buf) < 4:
        return None, 0
    ln = buf[3]
    total = ln + 7
    if len(buf) < total:
        return None, 0
    body = buf[2:4 + ln]
    if buf[4 + ln] != xor_bcc(body):
        raise ValueError("bad bcc")
    if buf[5 + ln:7 + ln] != TAIL:
        raise ValueError("bad tail")
    return Frame(cmd, bytes(buf[4:4 + ln]), "main", 0, bytes(buf[:total])), total


class StreamParser:
    """Feed notification bytes, get complete frames; resyncs on 55 55."""

    def __init__(self) -> None:
        self.buf = bytearray()

    def feed(self, data: bytes | bytearray) -> list[Frame]:
        self.buf += data
        out: list[Frame] = []
        while True:
            i = self.buf.find(HEAD)
            if i < 0:
                # keep a trailing 0x55, it may be the first half of the next header
                self.buf = bytearray(self.buf[-1:]) if self.buf and self.buf[-1] == 0x55 else bytearray()
                break
            if i:
                del self.buf[:i]
            try:
                f, used = parse_one(bytes(self.buf))
            except ValueError:
                del self.buf[0]
                continue
            if f is None:
                break
            out.append(f)
            del self.buf[:used]
        return out


# --------------------------------------------------------------------------
# Request builders
# --------------------------------------------------------------------------
def simple(cmd: int) -> bytes:
    return frame(cmd, b"\x01")


def connect() -> bytes:
    return connect_frame()


def get_printer_status_data() -> bytes:
    return simple(TX.PrinterStatusData)


def heartbeat(kind: int = HEARTBEAT_ADVANCED1) -> bytes:
    return frame(TX.Heartbeat, bytes([kind]))


def get_printer_info(key: int) -> bytes:
    """key: 1 density, 2 speed, 3 label type, 4 head width, 5 accuracy, 6 language,
    7 auto shutdown, 8 model id, 9 software version, 10 battery, 11 serial,
    12 hardware version, 13 bt address, 14 print mode, 15 area."""
    return frame(TX.PrinterInfo, bytes([key & 0xFF]))


def set_density(v: int) -> bytes:           return frame(TX.SetDensity, bytes([v & 0xFF]))
def set_speed(v: int) -> bytes:             return frame(TX.SetPrintSpeed, bytes([v & 0xFF]))
def set_label_type(v: int) -> bytes:        return frame(TX.SetLabelType, bytes([v & 0xFF]))
def set_language(v: int) -> bytes:          return frame(TX.SetLanguageType, bytes([v & 0xFF]))
def set_auto_shutdown(v: int) -> bytes:     return frame(TX.SetAutoShutdownTime, bytes([v & 0xFF]))
def set_volume(v: int) -> bytes:            return frame(TX.SetVolumeLevel, bytes([v & 0xFF]))
def print_quantity(copies: int) -> bytes:   return frame(TX.PrintQuantity, u16(copies))
def print_clear() -> bytes:                 return simple(TX.PrintClear)
def page_start() -> bytes:                  return simple(TX.PageStart)
def page_end() -> bytes:                    return simple(TX.PageEnd)
def print_end() -> bytes:                   return simple(TX.PrintEnd)
def cancel_print() -> bytes:                return simple(TX.CancelPrint)
def printer_reset() -> bytes:               return simple(TX.PrinterReset)
def rfid_info() -> bytes:                   return simple(TX.RfidInfo)
def rfid_info2() -> bytes:                  return simple(TX.RfidInfo2)


def check_line(row: int) -> bytes:
    return frame(TX.PrinterCheckLine, u16(row) + b"\x01")


def print_start(variant: int = 7, pages: int = 1, color: int = 0,
                speed: int = 0, flag: int = 0) -> bytes:
    """variant: 1, 2, 7 or 9 bytes (depends on printer generation)."""
    if variant == 1:
        p = b"\x01"
    elif variant == 2:
        p = u16(pages)
    elif variant == 7:
        p = u16(pages) + b"\x00\x00\x00\x00" + bytes([color & 0xFF])
    elif variant == 9:
        p = u16(pages) + b"\x00\x00\x00\x00" + bytes([color & 0xFF, speed & 0xFF, flag & 0xFF])
    else:
        raise ValueError("variant must be 1, 2, 7 or 9")
    return frame(TX.PrintStart, p)


def set_page_size(rows: int, cols: int | None = None, copies: int | None = None,
                  variant: int | None = None) -> bytes:
    """Build SetPageSize (0x13).

    variant 2: rows
    variant 4: rows, cols
    variant 6: rows, cols, copies
    variant 9: rows, cols, copies, size(u16), divide(1 byte=0)
    """
    if variant is None:
        variant = 2 if cols is None else (4 if copies is None else 6)
    if variant == 2:
        p = u16(rows)
    elif variant == 4:
        p = u16(rows) + u16(cols)
    elif variant == 6:
        p = u16(rows) + u16(cols) + u16(copies if copies is not None else 1)
    elif variant == 9:
        p = u16(rows) + u16(cols) + u16(copies if copies is not None else 1) + u16(0) + b"\x00"
    else:
        raise ValueError("variant must be 2, 4, 6 or 9 here")
    return frame(TX.SetPageSize, p)


def _count_parts(black_count: int, mode: str = "total",
                 chunk_counts: tuple[int, int, int] | None = None) -> bytes:
    """3-byte black pixel count section.

    total mode: [0x00, low, high]  (niimbluelib / hass-niimbot implementations)
    split mode: [c0, c1, c2]       (black pixels per third of the printhead)
    """
    if mode == "split":
        if chunk_counts is None:
            raise ValueError("split mode needs chunk_counts=(c0,c1,c2)")
        return bytes([chunk_counts[0] & 0xFF, chunk_counts[1] & 0xFF, chunk_counts[2] & 0xFF])
    if not (0 <= black_count <= 0xFFFF):
        raise ValueError("black_count out of range")
    return bytes([0, black_count & 0xFF, (black_count >> 8) & 0xFF])


def print_empty_rows(row: int, repeats: int) -> bytes:
    if not (1 <= repeats <= 255):
        raise ValueError("repeats must be 1..255")
    return frame(TX.PrintEmptyRow, u16(row) + bytes([repeats]))


def pack_1bit_row(bits: list[int] | bytes | bytearray) -> bytes:
    """bits: 0/1 per pixel, MSB first, padded to whole bytes."""
    out = bytearray((len(bits) + 7) // 8)
    for x, v in enumerate(bits):
        if v:
            out[x >> 3] |= 0x80 >> (x & 7)
    return bytes(out)


def print_bitmap_row(row: int, row_bytes: bytes, black_count: int, repeats: int = 1,
                     mode: str = "total", chunk_counts=None) -> bytes:
    """0x85 full bitmap row: row:u16, counts:3B, repeats:u8, pixels."""
    if not (1 <= repeats <= 255):
        raise ValueError("repeats must be 1..255")
    parts = _count_parts(black_count, mode, chunk_counts)
    return frame(TX.PrintBitmapRow, u16(row) + parts + bytes([repeats]) + bytes(row_bytes))


def print_bitmap_row_indexed(row: int, black_positions: list[int], repeats: int = 1,
                             mode: str = "total", chunk_counts=None) -> bytes:
    """0x83 indexed row (<= 6 black pixels)."""
    if len(black_positions) > 6:
        raise ValueError("indexed row supports at most 6 black pixels; use 0x85")
    parts = _count_parts(len(black_positions), mode, chunk_counts)
    idx = b"".join(u16(x) for x in black_positions)
    return frame(TX.PrintBitmapRowIndexed, u16(row) + parts + bytes([repeats]) + idx)


def gray_blank_rows(row: int, repeats: int) -> bytes:
    if not (1 <= repeats <= 255):
        raise ValueError("repeats must be 1..255")
    return frame(TX.PrintBitmapRowGray, b"\x84" + u16(row) + bytes([repeats, 0]), length16=True)


def pack_gray_row(levels: list[int]) -> bytes:
    """Pack 4-bit gray levels (0 white .. 15 black) two per byte, high nibble first."""
    if len(levels) % 2:
        levels = levels + [0]
    out = bytearray()
    for i in range(0, len(levels), 2):
        a, b = levels[i] & 0x0F, levels[i + 1] & 0x0F
        out.append((a << 4) | b)
    return bytes(out)


def gray_row(row: int, repeats: int, levels: list[int]) -> bytes:
    """0x8D grayscale data row, RC=0 (no RLE). Valid, slightly larger frames."""
    if not (1 <= repeats <= 255):
        raise ValueError("repeats must be 1..255")
    data = pack_gray_row(levels)
    payload = b"\x86" + u16(row) + bytes([repeats, 0]) + data
    return frame(TX.PrintBitmapRowGray, payload, length16=True)


def firmware_chunk(index: int, data: bytes) -> bytes:
    return frame(TX.FirmwareChunk, data, crc32=True, index=index)


def firmware_crc(crc: int) -> bytes:
    return frame(TX.FirmwareCrc, struct.pack(">I", crc & 0xFFFFFFFF), crc32=True, index=0)


def fw_start(major: int, minor: int) -> bytes:
    return frame(TX.StartFirmwareUpgrade, bytes([major & 0xFF, minor & 0xFF]))


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def _hex(s: str) -> bytes:
    s = s.replace("0x", "").replace(",", " ").replace("\n", " ")
    return bytes.fromhex("".join(s.split()))


def cmd_demo() -> int:
    samples = [
        ("Connect (prefix 0x03 + C1)", connect()),
        ("Get serial number (PrinterInfo key 0x0B)", get_printer_info(0x0B)),
        ("Set density 5", set_density(5)),
        ("Heartbeat Advanced1 (v<3)", heartbeat(HEARTBEAT_ADVANCED1)),
        ("Heartbeat Advanced2 (v>=3)", heartbeat(HEARTBEAT_ADVANCED2)),
        ("PrintStart 7 bytes, 1 page", print_start(7, 1)),
        ("PageStart", page_start()),
        ("SetPageSize 6 bytes rows=384 cols=40 copies=1", set_page_size(384, 40, 1)),
        ("PrintEmptyRow row=0 x2", print_empty_rows(0, 2)),
        ("Bitmap row: row=0, 8 black, 1 repeat, 384 px -> 48 bytes",
         print_bitmap_row(0, bytes([0xFF, 0x00] + [0]*46), 8, 1)),
        ("Gray blank rows row=4 x2", gray_blank_rows(4, 2)),
        ("Gray data row row=0x0102, levels 1..8", gray_row(0x0102, 1, [1,2,3,4,5,6,7,8])),
        ("PageEnd", page_end()),
        ("PrintEnd", print_end()),
        ("FirmwareCrc", firmware_crc(0x12345678)),
        ("FirmwareChunk idx=0, 4 bytes", firmware_chunk(0, b"\x01\x02\x03\x04")),
    ]
    for name, data in samples:
        print(f"{name}\n  {data.hex(' ').upper()}")
    return 0


def cmd_decode(hexstr: str) -> int:
    p = StreamParser()
    frames = p.feed(_hex(hexstr))
    if not frames:
        print("no complete frame found; trailing bytes:", p.buf.hex(" "))
        return 1
    for f in frames:
        print(f)
    if p.buf:
        print("unparsed trailing bytes:", p.buf.hex(" "))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="NIIMBOT protocol codec")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo")
    d = sub.add_parser("decode")
    d.add_argument("hex")
    b = sub.add_parser("build-density")
    b.add_argument("value", type=int)
    a = ap.parse_args(argv)
    if a.cmd == "demo":
        return cmd_demo()
    if a.cmd == "decode":
        return cmd_decode(a.hex)
    if a.cmd == "build-density":
        print(set_density(a.value).hex(" ").upper())
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
