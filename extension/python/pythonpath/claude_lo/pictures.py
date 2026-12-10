"""Pictures the person attaches with the panel's Add picture button, and diagrams Claude draws. Runs inside
LibreOffice.

The picture file never goes to the API: Claude is told its number, file name and size in pixels, and the
tools read the file from disk when they place it. Claude can only place a picture the person chose."""

import os
import tempfile

import uno
from com.sun.star.beans import PropertyValue

from claude_lo.common import DocumentError

EXTENSIONS = ("png", "jpg", "jpeg", "gif", "bmp", "svg", "webp", "tif", "tiff")
MAX_BYTES = 25 * 1024 * 1024
_PIXEL = 26.46  # 1/100 mm in a pixel at 96 dpi, for a picture that doesn't say how big it is


def _provider():
    context = uno.getComponentContext()
    return context.ServiceManager.createInstanceWithContext("com.sun.star.graphic.GraphicProvider", context)


def _query(**values):
    return _provider().queryGraphic(tuple(PropertyValue(Name=k, Value=v) for k, v in values.items()))


def attach(path, number):
    """Check a picture file the person chose and describe it as an entry for the conversation. Raises
    DocumentError when it can't be used."""
    name = os.path.basename(path)
    if name.rsplit(".", 1)[-1].lower() not in EXTENSIONS:
        raise DocumentError("%s isn't a picture LibreOffice can place. Choose a PNG, JPEG, GIF, SVG, BMP, "
                            "WebP or TIFF file." % name)
    if os.path.getsize(path) > MAX_BYTES:
        raise DocumentError("%s is larger than 25 MB. Choose a smaller picture." % name)
    try:
        graphic = _query(URL=uno.systemPathToFileUrl(path))
    except Exception:
        graphic = None
    if graphic is None:
        raise DocumentError("LibreOffice couldn't read %s as a picture." % name)
    pixels = graphic.SizePixel
    return {"number": number, "name": name, "path": path, "width": pixels.Width, "height": pixels.Height}


def describe(entries):
    """The line added to the person's message so Claude knows which pictures it can place."""
    return "[Pictures attached: %s]" % "; ".join(
        "picture %d is %s (%d x %d pixels)" % (e["number"], e["name"], e["width"], e["height"]) for e in entries)


def entry(attached, number):
    """The attached picture with this number, or an error Claude can act on."""
    for item in attached:
        if item["number"] == number:
            return item
    if not attached:
        raise DocumentError("No picture is attached. Ask the person to add one with the Add picture button "
                            "under the message box, then try again.")
    raise DocumentError("There is no picture %d. The attached pictures are: %s." % (
        number, ", ".join("%d (%s)" % (item["number"], item["name"]) for item in attached)))


def load(item):
    try:
        graphic = _query(URL=uno.systemPathToFileUrl(item["path"]))
    except Exception:
        graphic = None
    if graphic is None:
        raise DocumentError("The picture %s can't be read any more. Ask the person to attach it again."
                            % item["name"])
    return graphic


def size(item, graphic, width, largest):
    """(width, height) in 1/100 mm: the width given, or the picture's own size no wider than `largest`,
    with the height that keeps its shape."""
    if not width:
        natural = graphic.Size100thMM.Width if graphic.Size100thMM.Width > 0 else item["width"] * _PIXEL
        width = int(min(natural, largest))
    ratio = float(item["height"]) / item["width"] if item["width"] else 1.0
    return int(width), max(int(round(width * ratio)), 1)


def svg_graphic(svg):
    """A graphic made from SVG text that diagram.check has passed."""
    context = uno.getComponentContext()
    stream = context.ServiceManager.createInstanceWithArgumentsAndContext(
        "com.sun.star.io.SequenceInputStream", (uno.ByteSequence(svg.encode("utf-8")),), context)
    graphic = _query(InputStream=stream)
    if graphic is None:
        raise DocumentError("LibreOffice couldn't draw that SVG.")
    return graphic


def svg_picture(svg, ratio, pixel_width):
    """A PNG graphic drawn from SVG text that diagram.check has passed, pixel_width pixels wide, for artwork
    that covers a page: LibreOffice prints an SVG gradient as many thin stripes, which show as diagonal
    hatching or banding in a PDF, and a picture prints smoothly. `ratio` is the drawing's height over its
    width. Falls back to the SVG when it can't draw it."""
    graphic = svg_graphic(svg)
    context = uno.getComponentContext()
    manager = context.ServiceManager
    handle, path = tempfile.mkstemp(suffix=".png")
    os.close(handle)
    sketch = None
    try:
        desktop = manager.createInstanceWithContext("com.sun.star.frame.Desktop", context)
        sketch = desktop.loadComponentFromURL("private:factory/sdraw", "_blank", 0,
                                              (PropertyValue(Name="Hidden", Value=True),))
        shape = sketch.createInstance("com.sun.star.drawing.GraphicObjectShape")
        sketch.getDrawPages().getByIndex(0).add(shape)
        shape.Graphic = graphic
        shape.setSize(awt_size(10000, max(int(round(10000 * ratio)), 1)))
        height = max(int(round(pixel_width * ratio)), 1)
        export = manager.createInstanceWithContext("com.sun.star.drawing.GraphicExportFilter", context)
        export.setSourceDocument(shape)
        data = uno.Any("[]com.sun.star.beans.PropertyValue", (PropertyValue(Name="PixelWidth", Value=pixel_width),
                                                              PropertyValue(Name="PixelHeight", Value=height)))
        uno.invoke(export, "filter", (uno.Any("[]com.sun.star.beans.PropertyValue", (
            PropertyValue(Name="URL", Value=uno.systemPathToFileUrl(path)),
            PropertyValue(Name="MediaType", Value="image/png"), PropertyValue(Name="FilterData", Value=data))),))
        picture = _query(URL=uno.systemPathToFileUrl(path))
        if picture is not None and picture.SizePixel.Width == pixel_width:
            return picture
    except Exception:
        pass
    finally:
        if sketch is not None:
            try:
                sketch.close(True)
            except Exception:
                pass
        try:
            os.remove(path)
        except OSError:
            pass
    return graphic


def awt_size(width, height):
    value = uno.createUnoStruct("com.sun.star.awt.Size")
    value.Width, value.Height = int(width), int(height)
    return value


def awt_point(x, y):
    value = uno.createUnoStruct("com.sun.star.awt.Point")
    value.X, value.Y = int(x), int(y)
    return value
