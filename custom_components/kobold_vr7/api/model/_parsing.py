"""Utilidades para construir los modelos a partir de las respuestas de la API.

La API de Vorwerk puede añadir o retirar campos sin previo aviso. Construir los
dataclasses con ``Clase(**datos)`` lanza ``TypeError`` en ambos casos, así que
aquí se filtran los campos desconocidos y se rellenan con ``None`` los que
falten y no tengan valor por defecto.
"""

from dataclasses import MISSING, fields, is_dataclass
from typing import Any, Dict, Optional, Type, TypeVar

T = TypeVar("T")


def dataclass_from_dict(cls: Type[T], data: Optional[Dict[str, Any]]) -> T:
    """Crea ``cls`` ignorando campos desconocidos y tolerando campos ausentes."""

    if not is_dataclass(cls):
        raise TypeError(f"{cls!r} no es un dataclass")

    data = data or {}
    kwargs: Dict[str, Any] = {}
    for field in fields(cls):
        if not field.init:
            continue
        if field.name in data:
            kwargs[field.name] = data[field.name]
        elif field.default is MISSING and field.default_factory is MISSING:
            kwargs[field.name] = None
    return cls(**kwargs)
