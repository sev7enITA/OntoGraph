# SPDX-FileCopyrightText: 2026 OnToGraPh contributors
# SPDX-License-Identifier: MIT
"""Cell value conversions shared by the workbook reader and writer."""

import json
import math
import re

from .model import Rejected, require

MAX_CELL = 32767
EXCEL_ESCAPE = re.compile(r"_x([0-9a-fA-F]{4})_")
CONTROL_TEXT = re.compile(r"[\x00-\x08\x0b-\x0d\x0e-\x1f\ufffe\uffff]")
XML_ESCAPE = re.compile(rf"_x[0-9a-fA-F]{{4}}_|{CONTROL_TEXT.pattern}")


def _check_text(value):
    try:
        length = len(value.encode("utf-16-le")) // 2
    except UnicodeEncodeError as error:
        raise Rejected("Workbook contains invalid Unicode") from error
    require(length <= MAX_CELL, "Workbook cell is too long for Excel")


def _encode_text(value):
    _check_text(value)
    return XML_ESCAPE.sub(lambda match: ("_x005F_" + match[0][1:]) if len(match[0]) > 1
                          else f"_x{ord(match[0]):04X}_", value)


def _decode_text(value):
    decoded = EXCEL_ESCAPE.sub(lambda match: chr(int(match[1], 16)), value)
    try:
        # Excel can spell astral characters as two escaped UTF-16 code units.
        decoded = decoded.encode("utf-16-le", errors="surrogatepass").decode("utf-16-le")
    except UnicodeError as error:
        raise Rejected("Workbook contains invalid Unicode") from error
    _check_text(decoded)
    return decoded


def _scalar(kind, value, representation):
    if kind in {"object", "array", "null"}:
        require(not value, "Workbook container or null must have an empty Value")
        return {"object": {}, "array": [], "null": None}[kind]
    if kind in {"string", "json-string"}:
        require(representation in {"text", "blank"}, "Set workbook string values to Text in Excel")
        if kind == "json-string":
            try:
                value = json.loads(value)
            except ValueError as error:
                raise Rejected("Invalid JSON-escaped workbook string") from error
            require(type(value) is str, "Invalid JSON-escaped workbook string")
            _check_text(value)
        return value
    if kind == "boolean":
        require(representation in {"text", "boolean"} and value in {"true", "false"},
                "Workbook boolean must be true or false")
        return value == "true"
    require(kind == "number" and representation in {"text", "number"}, "Invalid workbook JSON type")
    try:
        parsed = json.loads(value)
    except ValueError as error:
        raise Rejected("Invalid workbook JSON number") from error
    require(type(parsed) in {int, float} and (type(parsed) is int or math.isfinite(parsed)),
            "Workbook requires finite JSON numbers")
    return parsed
