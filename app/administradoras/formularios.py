"""Shared pieces of the panel forms."""


class SinDosPuntos:
    """Labels without the ":" Django adds ("Nombre", not "Nombre:").

    The panel shows each label above its field, in bold: the colon only adds
    noise (round 2 of task 1B.2). Put it first in the bases of a form.
    """

    def __init__(self, *args, **kwargs):
        kwargs.setdefault("label_suffix", "")
        super().__init__(*args, **kwargs)
