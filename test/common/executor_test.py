import unittest
from unittest.mock import patch, MagicMock

from valhalla.common.executor import Executor


class ExecutorTest(unittest.TestCase):
    
    @patch('subprocess.run')
    def test_run_success(self, mock_run):
        # given:
        mock_result = MagicMock()
        mock_result.returncode = 0
        mock_result.stdout = "output"
        mock_result.stderr = ""
        mock_run.return_value = mock_result
        
        # when:
        result = Executor.run("ls", check=True)
        
        # then:
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout, "output")
        self.assertEqual(result.stderr, "")
        mock_run.assert_called_once_with("ls", shell=True, executable='/bin/bash', capture_output=True, text=True)

    @patch.dict('os.environ', {"GITHUB_SERVER_URL": "https://github.com", "GITHUB_REPOSITORY": "org/repo", "GITHUB_RUN_ID": "7"})
    @patch('valhalla.common.executor.error')
    @patch('valhalla.common.executor.info')
    def test_run_error(self, mock_info, mock_error):
        # when:
        result = Executor.run("echo out secret; echo err secret >&2; exit 3", template="cat {FILE}")

        # then:
        self.assertEqual(result.returncode, 3)
        self.assertEqual(result.stdout, "out secret\n")
        self.assertEqual(result.stderr, "err secret\n")
        mock_info.assert_any_call("Output for command 'cat {FILE}':\nout secret\n")
        mock_info.assert_any_call("Error output for command 'cat {FILE}':\nerr secret\n")
        mock_error.assert_called_once_with(
            "Executing command 'cat {FILE}' finished with code: 3. "
            "See the job log for the output of the command: https://github.com/org/repo/actions/runs/7")

    @patch('valhalla.common.executor.error')
    @patch('subprocess.run')
    def test_run_exception(self, mock_run, mock_error):
        # given:
        mock_run.side_effect = Exception("unexpected error")
        
        # when:
        result = Executor.run("ls secret", template="ls {FILE}")
        
        # then:
        self.assertIsNone(result)
        mock_error.assert_called_once_with("Error occurred during executing command 'ls {FILE}': unexpected error")
