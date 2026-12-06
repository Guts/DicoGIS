#! python3  # noqa E265

"""
Usage from the repo root folder:

.. code-block:: bash
    # for whole tests
    python -m unittest tests.test_utils_formatters
    # for specific test
    python -m unittest tests.test_utils_formatters.TestUtilsFormatters.test_convert_octets
"""

# standard library
import unittest

# project
from dicogis.utils.formatters import convert_octets, repair_gdal_text


# ############################################################################
# ########## Classes #############
# ################################


class TestUtilsFormatters(unittest.TestCase):
    """Test package utilities."""

    def test_repair_gdal_text(self):
        """Bytes GDAL couldn't decode as UTF-8 (Latin-1), surrogates in Python, are
        decoded again in Windows-1252; a valid text is left as is."""
        self.assertEqual(repair_gdal_text("D\udce9signation"), "D\u00e9signation")
        self.assertEqual(repair_gdal_text("D\u00e9signation"), "D\u00e9signation")
        self.assertIsNone(repair_gdal_text(None))

    def test_convert_octets(self):
        """Test file size formatter."""
        self.assertEqual(
            convert_octets(1024),
            "1.0 Ko",
        )

        self.assertEqual(
            convert_octets(2097152),
            "2.0 Mo",
        )


# ############################################################################
# ####### Stand-alone run ########
# ################################
if __name__ == "__main__":
    unittest.main()
