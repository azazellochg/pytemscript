# Configuration file for the Sphinx documentation builder.
#
# This file only contains a selection of the most common options. For a full
# list see the documentation:
# https://www.sphinx-doc.org/en/master/usage/configuration.html

# -- Path setup --------------------------------------------------------------

# If extensions (or modules to document with autodoc) are in another directory,
# add these directories to sys.path here. If the directory is relative to the
# documentation root, use os.path.abspath to make it absolute, like shown here.
#
import os
import sys
sys.path.insert(0, os.path.abspath('..'))

# -- Project information -----------------------------------------------------

project = 'pytemscript'
copyright = '2012-2021, Tore Niermann; 2022-2026, Grigory Sharov'
author = 'Tore Niermann, Grigory Sharov'

# The full version, including alpha/beta/rc tags
from pytemscript import __version__
release = __version__
version = release

# -- General configuration ---------------------------------------------------
# If your documentation needs a minimal Sphinx version, state it here.
needs_sphinx = '8.0'

# Add any Sphinx extension module names here, as strings. They can be
# extensions coming with Sphinx (named 'sphinx.ext.*') or your custom
# ones.
extensions = [
    'sphinx.ext.autodoc',
    'sphinx.ext.viewcode',
    'enum_tools.autoenum'
]

# Add any paths that contain templates here, relative to this directory.
source_suffix = {'.rst': 'restructuredtext'}
master_doc = 'index'
language = 'en'

# List of patterns, relative to source directory, that match files and
# directories to ignore when looking for source files.
# This pattern also affects html_static_path and html_extra_path.
exclude_patterns = ['_build']

# The name of the Pygments (syntax highlighting) style to use.
pygments_style = 'sphinx'

# -- Options for HTML output -------------------------------------------------

# The theme to use for HTML and HTML Help pages.  See the documentation for
# a list of builtin themes.
#
html_theme = 'sphinx_rtd_theme'
html_theme_options = {'sticky_navigation': False, 'collapse_navigation': False, 'navigation_depth': 2}
html_context = {
    "display_github": True,
    "github_user": "azazellochg",
    "github_repo": "pytemscript",
    "github_version": "master",
    "conf_py_path": "/docs/"
}
