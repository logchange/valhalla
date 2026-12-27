import os
import tempfile
import unittest
from unittest.mock import Mock, patch, call

from git import Repo
from git.exc import GitCommandError

from valhalla.commit.commit import is_ignored, GitRepository
from valhalla.common import resolver


class IsIgnoredTest(unittest.TestCase):
    def test_is_ignored_true_for_m2(self):
        self.assertTrue(is_ignored(".m2/repository/file.jar"))
        self.assertTrue(is_ignored(".m2/cache/anything"))

    def test_is_ignored_false_other_paths(self):
        self.assertFalse(is_ignored("src/main.py"))
        self.assertFalse(is_ignored("README.md"))


class GitRepositoryInitTest(unittest.TestCase):
    @patch('valhalla.commit.commit.info')
    @patch('valhalla.commit.commit.Repo')
    def test_init_sets_defaults_and_writes_config(self, mock_repo_cls: Mock, mock_info: Mock):
        repo = Mock()
        mock_repo_cls.init.return_value = repo

        config_writer = Mock()
        # config_writer().set_value().release() pattern
        repo.config_writer.return_value = config_writer
        config_writer.set_value.return_value = config_writer

        GitRepository(git_username=None, git_email=None)

        # Defaults should be logged
        mock_info.assert_any_call("Git username not set, using default valhalla-bot")
        mock_info.assert_any_call("Git email not set, using default valhalla-bot@logchange.dev")

        # Config should be written twice: name and email
        expected_calls = [
            call.set_value("user", "name", "valhalla-bot"),
            call.release(),
            call.set_value("user", "email", "valhalla-bot@logchange.dev"),
            call.release(),
        ]
        self.assertEqual(expected_calls, config_writer.method_calls)


class GitRepositoryStatusTest(unittest.TestCase):
    @patch('valhalla.commit.commit.info')
    @patch('valhalla.commit.commit.Repo')
    def test_status_logs_untracked_and_modified(self, mock_repo_cls: Mock, mock_info: Mock):
        repo = Mock()
        mock_repo_cls.init.return_value = repo
        # Untracked files
        repo.untracked_files = ['a.txt', 'dir/b.txt']
        # Modified files: provide objects with a_path
        modified_1 = Mock(a_path='m1.txt')
        modified_2 = Mock(a_path='dir/m2.txt')
        repo.index.diff.return_value = [modified_1, modified_2]

        gr = GitRepository('u', 'e')
        gr.status()

        # Ensure logs for untracked and modified
        mock_info.assert_any_call('a.txt is untracked')
        mock_info.assert_any_call('dir/b.txt is untracked')
        mock_info.assert_any_call('m1.txt is modified')
        mock_info.assert_any_call('dir/m2.txt is modified')


class GitRepositoryCommitTest(unittest.TestCase):
    @patch('valhalla.commit.commit.resolve', side_effect=lambda x: x)
    @patch('valhalla.commit.commit.warn')
    @patch('valhalla.commit.commit.info')
    @patch('valhalla.commit.commit.Repo')
    def test_commit_adds_untracked_and_modified_and_commits(self, mock_repo_cls: Mock, mock_info: Mock, mock_warn: Mock, mock_resolve: Mock):
        repo = Mock()
        mock_repo_cls.init.return_value = repo
        # Provide git facade
        repo.git = Mock()
        # One ignored file and one regular file
        repo.untracked_files = ['.m2/repository/x', 'new.txt']
        # Modified files
        modified = Mock(a_path='mod.txt')
        repo.index.diff.return_value = [modified]

        gr = GitRepository('u', 'e')
        result = gr.commit('My message')

        # Should skip the .m2 file and warn once
        mock_warn.assert_any_call("Skipping untracked file: .m2/repository/x check your .gitignore! see: https://github.com/logchange/valhalla/blob/master/README.md#-gitignore")
        # Should add new.txt and mod.txt to stage
        repo.git.add.assert_any_call('new.txt')
        repo.git.add.assert_any_call('mod.txt')
        # Should commit with appended marker and resolved message
        repo.index.commit.assert_called_once_with('My message [VALHALLA SKIP]')
        self.assertTrue(result)

    @patch('valhalla.commit.commit.resolve', side_effect=lambda x: x)
    @patch('valhalla.commit.commit.warn')
    @patch('valhalla.commit.commit.info')
    @patch('valhalla.commit.commit.Repo')
    def test_commit_when_no_changes_returns_false(self, mock_repo_cls: Mock, mock_info: Mock, mock_warn: Mock, mock_resolve: Mock):
        repo = Mock()
        mock_repo_cls.init.return_value = repo
        repo.git = Mock()
        repo.untracked_files = []
        repo.index.diff.return_value = []

        gr = GitRepository('u', 'e')
        result = gr.commit('Nothing')

        mock_warn.assert_any_call('There is noting to commit!')
        repo.index.commit.assert_not_called()
        self.assertFalse(result)

    @patch('valhalla.commit.commit.resolve', side_effect=lambda x: x)
    @patch('valhalla.commit.commit.info')
    @patch('valhalla.commit.commit.Repo')
    def test_commit_with_add_false_only_modified_are_added(self, mock_repo_cls: Mock, mock_info: Mock, mock_resolve: Mock):
        repo = Mock()
        mock_repo_cls.init.return_value = repo
        repo.git = Mock()
        repo.untracked_files = ['untracked.txt']
        modified = Mock(a_path='changed.txt')
        repo.index.diff.return_value = [modified]

        gr = GitRepository('u', 'e')
        result = gr.commit('Msg', add=False)

        # untracked should not be added
        repo.git.add.assert_called_once_with('changed.txt')
        repo.index.commit.assert_called_once_with('Msg [VALHALLA SKIP]')
        self.assertTrue(result)


class GitRepositoryPushTest(unittest.TestCase):
    @patch('valhalla.commit.commit.info')
    @patch('valhalla.commit.commit.Repo')
    @patch.dict(os.environ, {"CI_COMMIT_BRANCH": "other"})
    def test_push_uses_computed_url_and_branch(self, mock_repo_cls: Mock, mock_info: Mock):
        repo = Mock()
        mock_repo_cls.init.return_value = repo
        repo.git = Mock()
        # Simulate active branch stringable
        repo.active_branch = 'main'
        repo.head.is_detached = False

        # remote url without creds
        origin = Mock()
        origin.url = 'https://github.com/org/repo.git'
        repo.remote.return_value = origin

        gr = GitRepository('u', 'e')
        gr.push('abc')

        expected_push_url = 'https://valhalla-bot:abc@github.com/org/repo.git'
        repo.git.push.assert_called_once_with(expected_push_url, 'HEAD:refs/heads/main')

    @patch('valhalla.commit.commit.error')
    @patch('valhalla.commit.commit.Repo')
    def test_push_from_detached_head_without_branch_reports_error_and_exits(self, mock_repo_cls: Mock, mock_error: Mock):
        # given:
        repo = mock_repo_cls.init.return_value
        repo.head.is_detached = True

        # when:
        with patch.dict(os.environ), self.assertRaises(SystemExit) as ctx:
            os.environ.pop('CI_COMMIT_BRANCH', None)
            GitRepository('u', 'e').push('abc')

        # then:
        self.assertEqual(-1, ctx.exception.code)
        mock_error.assert_called_once()
        repo.git.push.assert_not_called()

    @patch.dict(os.environ, {"CI_COMMIT_BRANCH": "release-1.0.0"})
    def test_push_from_detached_head_goes_to_the_branch_from_ci(self):
        # given: a commit checked out like in GitLab CI/CD
        with tempfile.TemporaryDirectory() as tmp:
            remote = Repo.init(f"{tmp}/remote.git", bare=True)
            repo = Repo.init(f"{tmp}/work")
            repo.config_writer().set_value("user", "name", "test").release()
            repo.config_writer().set_value("user", "email", "test@example.com").release()
            repo.git.commit("--allow-empty", "--no-gpg-sign", "-m", "Release")
            repo.git.checkout("--detach")

            with patch('valhalla.commit.commit.Repo.init', return_value=repo), \
                    patch.object(GitRepository, '_GitRepository__get_push_url', return_value=remote.git_dir):
                # when:
                GitRepository('u', 'e').push('abc')

            # then:
            self.assertEqual(repo.head.commit.hexsha, remote.commit('refs/heads/release-1.0.0').hexsha)

    @patch('valhalla.commit.commit.error')
    @patch('valhalla.commit.commit.info')
    @patch('valhalla.commit.commit.Repo')
    def test_push_failure_reports_error_and_exits(self, mock_repo_cls: Mock, mock_info: Mock, mock_error: Mock):
        repo = Mock()
        mock_repo_cls.init.return_value = repo
        repo.git = Mock()
        repo.active_branch = 'release-26.2.0'
        repo.head.is_detached = False

        origin = Mock()
        origin.url = 'https://gitlab.example.com/group/project.git'
        repo.remote.return_value = origin

        # Simulate a push rejection from a pre-receive hook
        stderr_msg = (
            "remote: GitLab: You cannot push commits for 'botnet@softnet.pl'. "
            "You can only push commits if the committer email is one of your own verified emails.\n"
            " ! [remote rejected] release-26.2.0 -> release-26.2.0 (pre-receive hook declined)"
        )
        repo.git.push.side_effect = GitCommandError(
            ['git', 'push'], status=1, stderr=stderr_msg, stdout=''
        )

        resolver.init_str_resolver('abc', 'octocat')
        self.addCleanup(resolver.init_str_resolver, 'not_set', 'not_set')
        gr = GitRepository('u', 'e')

        with self.assertRaises(SystemExit) as ctx:
            gr.push('abc')

        self.assertEqual(ctx.exception.code, -1)
        # Ensure error was reported (this is what posts a comment to MR)
        self.assertTrue(mock_error.called)
        args, _ = mock_error.call_args
        logged = args[0]
        self.assertIn("Failed to push to remote", logged)
        self.assertIn("pre-receive hook declined", logged)
        self.assertIn("CC @octocat", logged)

    @patch('valhalla.commit.commit.info')
    @patch('valhalla.commit.commit.Repo')
    def test__get_push_url_various_remote_formats(self, mock_repo_cls: Mock, mock_info: Mock):
        repo = Mock()
        mock_repo_cls.init.return_value = repo
        gr = GitRepository('u', 'e')

        origin = Mock()
        repo.remote.return_value = origin

        # Case 1: http URL
        origin.url = 'http://gitlab.com/group/project.git'
        self.assertEqual(
            'https://valhalla-bot:tok@gitlab.com/group/project.git',
            gr._GitRepository__get_push_url('tok')
        )

        # Case 2: https URL with user part
        origin.url = 'https://user@bitbucket.org/team/repo.git'
        self.assertEqual(
            'https://valhalla-bot:tok@bitbucket.org/team/repo.git',
            gr._GitRepository__get_push_url('tok')
        )

        # Case 3: SSH-like URL (it will trim part before @)
        origin.url = 'git@github.com:org/repo.git'
        self.assertEqual(
            'https://valhalla-bot:tok@github.com:org/repo.git',
            gr._GitRepository__get_push_url('tok')
        )


if __name__ == '__main__':
    unittest.main()
