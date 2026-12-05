"""Python source models for Smog policies."""

from smog_py.domain import syntax
from smog_py.domain.places import Place, Span
from smog_py.domain.python import Class, File, Function, Module, Python
from smog_py.infrastructure.data import python

__all__ = ["Class", "File", "Function", "Module", "Place", "Python", "Span", "python", "syntax"]
