#! python3  # noqa: E265


# ##############################################################################
# ########## Libraries #############
# ##################################

# Standard library
import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from functools import wraps
from typing import ParamSpec, TypeVar

# 3rd party libraries
from osgeo import gdal, ogr, osr


# #############################################################################
# ########## Globals ###############
# ##################################

logger = logging.getLogger(__name__)

# modules of the GDAL bindings whose exceptions mode is switched during a read
GDAL_MODULES = (gdal, ogr, osr)

_P = ParamSpec("_P")
_R = TypeVar("_R")

# ##############################################################################
# ########## Classes ###############
# ##################################


class GdalErrorHandler:
    """Callable error handler.

    See:

    - https://gdal.org/en/stable/api/python/python_gotchas.html
    - http://pcjericks.github.io/py-gdalogr-cookbook/gdal_general.html#install-gdal-ogr-error-handler
    - https://gis.stackexchange.com/a/91393
    """

    def __init__(self):
        """Object initialization."""
        self.err_level = gdal.CE_None
        self.err_type = 0
        self.err_msg = ""

    def reset(self) -> None:
        """Forget the last message: a reader going through several datasets or
        layers mustn't blame the next one for the message of the previous one."""
        self.err_level = gdal.CE_None
        self.err_type = 0
        self.err_msg = ""

    def handler(self, err_level: int, err_type: int, err_msg: str):
        """Make errors messages more readable."""

        # propagating
        self.err_level = err_level
        self.err_type = err_type
        self.err_msg = err_msg


# ##############################################################################
# ########## Functions #############
# ##################################


@contextmanager
def gdal_errors_captured(
    handler: Callable[[int, int, str], None],
) -> Iterator[None]:
    """Raise GDAL errors as exceptions and pass its messages to a handler, for the
    time of a block only.

    Both are global to the thread: set once for all, as DicoGIS used to, they also
    changed how GDAL behaves for QGIS and its other plugins when DicoGIS runs as a
    plugin. The exceptions mode of each module of the bindings is given back as it
    was, and the handler removed, even if the block raises.

    Args:
        handler: GDAL error handler, called with the level, number and message of
            each error

    Yields:
        nothing: the block runs with exceptions on and the handler installed
    """
    previous_modes = {module: module.GetUseExceptions() for module in GDAL_MODULES}
    for module in GDAL_MODULES:
        module.UseExceptions()
    gdal.PushErrorHandler(handler)
    try:
        yield
    finally:
        gdal.PopErrorHandler()
        for module, used_exceptions in previous_modes.items():
            if not used_exceptions:
                module.DontUseExceptions()


def gdal_scoped(method: Callable[_P, _R]) -> Callable[_P, _R]:
    """Run a method of a reader within gdal_errors_captured(), with the reader's own
    error handler (its `gdal_err` attribute).

    Args:
        method: reader method calling GDAL

    Returns:
        the method, wrapped
    """

    @wraps(method)
    def wrapper(*args: _P.args, **kwargs: _P.kwargs) -> _R:
        reader = args[0]
        with gdal_errors_captured(reader.gdal_err.handler):
            return method(*args, **kwargs)

    return wrapper


if __name__ == "__main__":
    logging.basicConfig(
        format="%(levelname)s:%(asctime)s %(message)s",
        level=logging.INFO,
    )

    err_handler = GdalErrorHandler()
    # exceptions get raised on anything >= gdal.CE_Failure, within the block only
    with gdal_errors_captured(err_handler.handler):
        try:
            gdal.Error(gdal.CE_Failure, 42, "Test error message")
        except Exception as err:
            logger.error(err)
