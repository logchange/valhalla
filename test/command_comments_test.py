import os
import unittest
from unittest.mock import MagicMock, patch

from valhalla.ci_provider.merge_request_hook import MergeRequestHook
from valhalla.commit.before import execute
from valhalla.common import logger, resolver
from valhalla.common.get_config import ReleaseDescriptionConfig, VersionConfig
from valhalla.release.description import Description
from valhalla.version.version_to_release import ReleaseKind, VersionToRelease


@patch.dict(os.environ, {"MY_SECRET": "env-secret", "CI_JOB_URL": "https://gitlab.example.com/job/1"})
class CommandCommentsTest(unittest.TestCase):
    """Runs real commands, because comments in the pull/merge request are what users see."""

    def setUp(self):
        self.comments = []
        logger.PENDING_MR_COMMENTS = []
        logger.MR_HOOK_COMMENTS_COUNT = 0
        resolver.init_str_resolver("token123", "octocat")
        resolver.init_str_resolver_custom_variables({"MY_CUSTOM": "custom-secret"})
        logger.init_logger_mr_hook(MergeRequestHook(1, self.comments.append))

    def tearDown(self):
        resolver.VALHALLA_TOKEN = "not_set"
        resolver.CUSTOM_VARIABLES_DICT.clear()
        logger.MR_HOOK = None
        logger.MR_HOOK_COMMENTS_COUNT = 0
        logger.PENDING_MR_COMMENTS = []

    def assert_no_secrets(self):
        for comment in self.comments:
            self.assertNotIn("env-secret", comment)
            self.assertNotIn("custom-secret", comment)

    def test_failed_command_is_reported_as_written_in_config(self):
        for command in ("test -z {MY_SECRET}{MY_CUSTOM}", "test -z ${MY_SECRET}x"):
            with self.subTest(command):
                # given:
                self.comments.clear()

                # when:
                with self.assertRaises(SystemExit) as e:
                    execute([command])

                # then:
                self.assertEqual(1, e.exception.code)
                self.assertEqual(1, len(self.comments))
                self.assert_no_secrets()
                self.assertIn(f"Executing command {command} finished with code: 1", self.comments[0])
                self.assertIn("https://gitlab.example.com/job/1", self.comments[0])

    def test_error_output_of_failed_command_is_only_in_job_log(self):
        # when:
        with patch('builtins.print') as mock_print, self.assertRaises(SystemExit):
            execute(['echo "leaked $MY_SECRET" >&2; exit 3'])

        # then:
        self.assert_no_secrets()
        self.assertEqual(1, len(self.comments))
        mock_print.assert_any_call("[INFO] leaked env-secret")

    def test_failed_description_command_is_reported_as_written_in_config(self):
        # when:
        Description(ReleaseDescriptionConfig(from_command="cat /none/{MY_SECRET}")).get()

        # then:
        self.assertEqual(["[ERROR] Executing command 'cat /none/{MY_SECRET}' finished with code: 1. "
                          "See the job log for the output of the command: https://gitlab.example.com/job/1"],
                         self.comments)

    def test_output_of_failed_version_command_is_not_used_as_version(self):
        # given: the version is a part of comments, and e.g. Maven prints errors to stdout
        version_to_release = VersionToRelease('', ReleaseKind('valhalla.yml', '', '.'))
        command = 'echo "leaked $MY_SECRET"; exit 1'

        # when:
        version_to_release.from_config(MagicMock(version_config=VersionConfig(command)))

        # then:
        self.assertEqual('', version_to_release.version_number_to_release)
        self.assert_no_secrets()
        self.assertEqual(1, len(self.comments))
        self.assertIn(f"Executing command '{command}' finished with code: 1", self.comments[0])

    def test_successful_command_adds_no_comment(self):
        # when:
        execute(["echo progress {MY_SECRET} >&2"])

        # then:
        self.assertEqual([], self.comments)
