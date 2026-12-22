"""Use the system C compiler even when the Python build host used clang."""

import os

from setuptools import Extension, setup

os.environ.setdefault("CC", "cc")
setup(ext_modules=[Extension("airlanelog._unique", ["src/airlanelog/_unique.c"])])
