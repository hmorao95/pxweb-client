"""
This module is the entry point, so that ``python -m pxweb`` works.

Delegates to :func:`pxweb.cli.cli`, the Fire command line, as the ``pxweb``
command installed by the package does.
"""

from __future__ import annotations  # For postponed evaluation of annotations

from pxweb.cli import cli  # For the command line it runs

if __name__ == "__main__":
    cli()
