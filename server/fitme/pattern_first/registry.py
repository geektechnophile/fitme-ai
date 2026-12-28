"""Archetype registration, intentionally fail-closed for unimplemented blocks."""
from abc import ABC, abstractmethod


class BaseGarmentBlock(ABC):
    @abstractmethod
    def build(self, measurements, design):
        """Return a complete pattern document or raise; never infer missing inputs."""
        raise NotImplementedError


_BLOCKS = {}
KNOWN_ARCHETYPES = frozenset({'top', 'button_shirt', 'bottom', 'skirt', 'dress', 'outerwear', 'draped'})


def register(name, block):
    if not isinstance(name, str) or not name or name in _BLOCKS:
        raise ValueError('block name must be nonempty and unique')
    if not isinstance(block, BaseGarmentBlock):
        raise TypeError('block must implement BaseGarmentBlock')
    _BLOCKS[name] = block


def get(name):
    if name not in _BLOCKS:
        raise NotImplementedError(f'Pattern-first block {name!r} is not implemented; no production pattern generated')
    return _BLOCKS[name]


def available():
    return tuple(sorted(_BLOCKS))
