"""Checks the SVG Claude writes for a diagram before LibreOffice draws it. No UNO in here.

Only plain drawing is let through: shapes, lines, paths, text, gradients and markers. Anything that could
load another file or address, or run a script (images, links outside the drawing, styles that fetch,
event attributes, entity declarations), is refused, so a diagram can't reach anything outside itself."""

import math
import re
import xml.etree.ElementTree as ElementTree

MAX_LENGTH = 60000
MAX_DEPTH = 50
MAX_ELEMENTS = 5000
MAX_SIDE = 1e6  # the drawing's width or height, in its own units
MIN_RATIO, MAX_RATIO = 0.02, 50  # height to width
_SVG = "{http://www.w3.org/2000/svg}"
_XLINK = "{http://www.w3.org/1999/xlink}"
_ALLOWED = frozenset([
    "svg", "g", "defs", "title", "desc", "rect", "circle", "ellipse", "line", "polyline", "polygon", "path",
    "text", "tspan", "linearGradient", "radialGradient", "stop", "marker"])  # no <use>: nested copies multiply
_URL = re.compile(r"url\(\s*(?!['\"]?#)", re.I)
_BAD_VALUE = re.compile(r"javascript:|@import|expression\s*\(", re.I)
_NUMBER = re.compile(r"^\s*([0-9]*\.?[0-9]+)\s*(px)?\s*$")


def _tag(element):
    return element.tag[len(_SVG):] if element.tag.startswith(_SVG) else element.tag


def _walk(root):
    """Every element with its depth, counting them: a drawing over the limit is refused while it is read."""
    stack, count = [(root, 1)], 0
    while stack:
        element, depth = stack.pop()
        count += 1
        if count > MAX_ELEMENTS:
            raise ValueError("The SVG has too many elements (limit %d). Draw something simpler." % MAX_ELEMENTS)
        yield element, depth
        stack.extend((child, depth + 1) for child in element)


MAX_MARKER_ELEMENTS = 10
_MARKER_ATTRIBUTES = ("marker", "marker-start", "marker-mid", "marker-end")


def _check_markers(root):
    """A marker is drawn at every point of a line. One that uses markers itself multiplies the work at each
    level, so a marker may not use another, and it stays small."""
    for marker in root.iter(_SVG + "marker"):
        inside = list(marker.iter())[1:]
        if len(inside) > MAX_MARKER_ELEMENTS:
            raise ValueError("A <marker> may hold at most %d elements. Draw a simple arrowhead."
                             % MAX_MARKER_ELEMENTS)
        for element in inside:
            if (any(key in element.attrib for key in _MARKER_ATTRIBUTES)
                    or "marker" in element.get("style", "").lower()):
                raise ValueError("A <marker> can't use markers itself.")


def check(svg):
    """Return (width, height) of the drawing, in its own units, or raise ValueError saying what isn't
    allowed."""
    if len(svg) > MAX_LENGTH:
        raise ValueError("The SVG is too long (limit %d characters). Draw something simpler." % MAX_LENGTH)
    if re.search(r"<!DOCTYPE|<!ENTITY|<\?(?!xml\s)", svg, re.I):
        raise ValueError("The SVG can't have a DOCTYPE, entities or processing instructions.")
    declared = re.match(r"\s*<\?xml[^>]*?encoding\s*=\s*[\"']([^\"']+)[\"']", svg, re.I)
    if declared and declared.group(1).lower().replace("_", "-") not in ("utf-8", "utf8"):
        raise ValueError("The SVG must be UTF-8 (leave out the encoding in <?xml ?>).")
    try:
        root = ElementTree.fromstring(svg)
    except ElementTree.ParseError as problem:
        raise ValueError("The SVG isn't well-formed XML (%s)." % problem)
    if root.tag != _SVG + "svg":
        raise ValueError('The SVG must start with <svg xmlns="http://www.w3.org/2000/svg">.')
    for element, depth in _walk(root):
        if depth > MAX_DEPTH:
            raise ValueError("The SVG is nested too deeply (limit %d levels). Draw something simpler." % MAX_DEPTH)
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
    _check_markers(root)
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
    if not (math.isfinite(width) and math.isfinite(height)) or width <= 0 or height <= 0:
        raise ValueError("The drawing's width and height must be numbers more than 0.")
    if width > MAX_SIDE or height > MAX_SIDE or not MIN_RATIO <= height / width <= MAX_RATIO:
        raise ValueError("The drawing's shape is too extreme. Its height should be between %s and %s times its "
                         "width." % (MIN_RATIO, MAX_RATIO))
    return width, height
