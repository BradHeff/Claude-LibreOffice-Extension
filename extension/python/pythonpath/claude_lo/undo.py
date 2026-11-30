"""Undo steps for changes LibreOffice doesn't record itself when they are made through the API (Impress
shapes and text, Calc pictures, frozen rows and print settings). Runs inside LibreOffice.

Each change adds an action holding two functions, inside the turn's undo group, so one Edit > Undo
still reverses the whole turn."""

import traceback

import unohelper
from com.sun.star.document import XUndoAction
from com.sun.star.util import XCloseListener


class Action(unohelper.Base, XUndoAction):
    """An undo step made of two functions."""

    # LibreOffice reads the undo action's title as an attribute, not through getTitle().
    Title = "Claude"

    def __init__(self, undo, redo):
        self._undo, self._redo = undo, redo

    def getTitle(self):
        return self.Title

    def undo(self):
        try:
            self._undo()
        except Exception:
            traceback.print_exc()

    def redo(self):
        try:
            self._redo()
        except Exception:
            traceback.print_exc()

    def release(self):
        self._undo = self._redo = _nothing


def _nothing():
    pass


class Releaser(unohelper.Base, XCloseListener):
    """Lets go of the shapes, pages and texts one document's undo actions hold when it closes.

    When LibreOffice drops a Python undo action, a background thread frees it later, which can be
    after the document is gone. Freeing a shape then crashes LibreOffice 26.2, so the references
    are dropped here instead, while the document still exists."""

    def __init__(self, doc):
        self.doc, self.actions = doc, []

    def queryClosing(self, event, ownership):
        pass

    def notifyClosing(self, event):
        self.release()

    def disposing(self, event):
        self.release()

    def release(self):
        actions, self.actions, self.doc = self.actions, [], None
        for action in actions:
            action.release()
        if self in RELEASERS:
            RELEASERS.remove(self)


RELEASERS = []


def keep(doc, action):
    """Add an undo action to the document, to be released when the document closes."""
    doc.getUndoManager().addUndoAction(action)
    for releaser in RELEASERS:
        if releaser.doc == doc:
            break
    else:
        releaser = Releaser(doc)
        doc.addCloseListener(releaser)
        RELEASERS.append(releaser)
    releaser.actions.append(action)


def record(doc, undo, redo):
    """Add an undo step that calls undo() and redo()."""
    keep(doc, Action(undo, redo))
