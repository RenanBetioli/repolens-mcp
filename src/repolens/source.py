"""Python physical lines: universal CR/LF newlines, never Unicode separators."""

from io import StringIO


def source_lines(source, keepends=False):
    with StringIO(source, newline="") as stream:
        lines = stream.readlines()
    if keepends:
        return lines
    return [line.removesuffix("\n").removesuffix("\r") for line in lines]
