import unittest

from valhalla.common.get_config import ReleaseDescriptionConfig
from valhalla.release.description import Description


class DescriptionTest(unittest.TestCase):

    def test_output_of_successful_command_is_the_description(self):
        # given:
        description = Description(ReleaseDescriptionConfig(from_command="echo notes"))

        # when:
        result = description.get()

        # then:
        self.assertEqual("notes\n", result)

    def test_output_of_failed_command_is_not_published(self):
        # given:
        description = Description(ReleaseDescriptionConfig(from_command="echo leaked; exit 1"))

        # when:
        result = description.get()

        # then:
        self.assertEqual("error, check valhalla release logs", result)
