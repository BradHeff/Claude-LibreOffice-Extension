"""Checks the SVG Claude writes for a diagram before LibreOffice draws it. No UNO in here.

Only plain drawing is let through: shapes, lines, paths, text, gradients and markers. Anything that could
load another file or address, or run a script (images, links outside the drawing, styles that fetch,
event attributes, entity declarations), is refused, so a diagram can't reach anything outside itself."""

import re
import xml.etree.ElementTree as ElementTree

MAX_LENGTH = 200000
_SVG = "{http://www.w3.org/2000/svg}"
_XLINK = "{http://www.w3.org/1999/xlink}"
_ALLOWED = frozenset([
    "svg", "g", "defs", "title", "desc", "rect", "circle", "ellipse", "line", "polyline", "polygon", "path",
    "text", "tspan", "linearGradient", "radialGradient", "stop", "marker", "use"])
_URL = re.compile(r"url\(\s*(?!['\"]?#)", re.I)
_BAD_VALUE = re.compile(r"javascript:|@import|expression\s*\(", re.I)
_NUMBER = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*(px)?\s*$")


def _tag(element):
    return element.tag[len(_SVG):] if element.tag.startswith(_SVG) else element.tag


def check(svg):
    """Return (width, height) of the drawing, in its own units, or raise ValueError saying what isn't
    allowed."""
    if len(svg) > MAX_LENGTH:
        raise ValueError("The SVG is too long (limit %d characters). Draw something simpler." % MAX_LENGTH)
    if re.search(r"<!DOCTYPE|<!ENTITY|<\?(?!xml\s)", svg, re.I):
        raise ValueError("The SVG can't have a DOCTYPE, entities or processing instructions.")
    try:
        root = ElementTree.fromstring(svg)
    except ElementTree.ParseError as problem:
        raise ValueError("The SVG isn't well-formed XML (%s)." % problem)
    if root.tag != _SVG + "svg":
        raise ValueError('The SVG must start with <svg xmlns="http://www.w3.org/2000/svg">.')
    for element in root.iter():
        name = _tag(element)
        if name not in _ALLOWED:
            raise ValueError("<%s> isn't allowed in a diagram. Use shapes, paths, lines, text, gradients and "
                             "markers." % name)
        for key, value in element.attrib.items():
            local = key.split("}")[-1]
            if local.lower().startswith("on"):
                raise ValueError("Event attributes such as %s aren't allowed." % local)
            if local == "href" and not value.startswith("#"):
                raise ValueError("A link inside the SVG may only point inside it (#id).")
            if _URL.search(value) or _BAD_VALUE.search(value):
                raise ValueError("A value that loads something from outside the drawing isn't allowed (%s)." % local)
    box = root.get("viewBox")
    if box:
        parts = re.split(r"[\s,]+", box.strip())
        try:
            width, height = float(parts[2]), float(parts[3])
        except (IndexError, ValueError):
            raise ValueError("The viewBox must be four numbers, such as 0 0 400 200.")
    else:
        sizes = [_NUMBER.match(root.get(name, "")) for name in ("width", "height")]
        if not all(sizes):
            raise ValueError("Give the <svg> a viewBox (such as 0 0 400 200), or a width and height in pixels.")
        width, height = float(sizes[0].group(1)), float(sizes[1].group(1))
    if width <= 0 or height <= 0:
        raise ValueError("The drawing's width and height must be more than 0.")
    return width, height
