"""Private package for the two audited children, without executing pyatmos.__init__.

The upstream initializer loads unrelated COESA76 and MSISE resource helpers and
may access IERS. A package-local search path preserves the kernel's relative
import of utils.Const without changing sys.path, public modules or environment.
"""

from thermodensity.models.jb2008_backend import verified_root

__path__ = [str(verified_root())]
