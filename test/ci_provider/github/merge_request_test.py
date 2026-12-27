import os
import unittest
from unittest.mock import patch, MagicMock

from valhalla.ci_provider.github.merge_request import GitHubValhallaPullRequest
from valhalla.common.get_config import MergeRequestConfig

environment = patch.dict('os.environ')


def setUpModule():
    # GitHub Actions sets GITHUB_ACTOR also for the job that runs these tests
    environment.start()
    os.environ.pop('GITHUB_ACTOR', None)


def tearDownModule():
    environment.stop()


class GitHubMergeRequestTest(unittest.TestCase):

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_create_pr_with_reviewers(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            # simulate successful PR creation response
            pr_response = MagicMock()
            pr_response.status_code = 201
            pr_response.json.return_value = {"html_url": "https://github.com/owner/repo/pull/1", "number": 1}
            # response for reviewers request
            reviewers_response = MagicMock()
            reviewers_response.status_code = 201

            def post_side_effect(url, json=None):
                if url.endswith("/pulls"):
                    return pr_response
                if url.endswith("/pulls/1/requested_reviewers"):
                    return reviewers_response
                raise AssertionError("Unexpected URL " + url)

            mock_client.post.side_effect = post_side_effect
            mock_client_cls.return_value = mock_client

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="develop", title="My PR", description="desc", reviewers=["r1", "r2"])

            # when
            pr.create(config)

            # then
            expected_payload = {
                'title': 'My PR',
                'head': 'feature-branch',
                'base': 'develop',
                'body': 'desc'
            }
            mock_client.post.assert_any_call("https://api.github.com/repos/owner/repo/pulls", json=expected_payload)
            mock_info.assert_any_call("Created pull request: https://github.com/owner/repo/pull/1")
            mock_info.assert_any_call("Requested reviewers: r1, r2")
            mock_warn.assert_not_called()

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_create_pr_with_default_description_and_fallback_target(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch', 'GITHUB_DEFAULT_BRANCH': 'main'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            pr_response = MagicMock()
            pr_response.status_code = 201
            pr_response.json.return_value = {"html_url": "https://github.com/owner/repo/pull/2", "number": 2}

            reviewers_response = MagicMock()
            reviewers_response.status_code = 201

            mock_client.post.side_effect = [pr_response, reviewers_response]
            mock_client_cls.return_value = mock_client

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="", title="Title", description="Created by Valhalla!", reviewers=[])

            # when
            pr.create(config)

            # then
            # default description is used and no reviewers added (empty list)
            expected_payload = {
                'title': 'Title',
                'head': 'feature-branch',
                'base': 'main',
                'body': "Created by Valhalla!"
            }
            mock_client.post.assert_any_call("https://api.github.com/repos/owner/repo/pulls", json=expected_payload)
            # Only one post call (to create PR), because reviewers list is empty
            self.assertEqual(mock_client.post.call_count, 1)
            mock_warn.assert_not_called()
            mock_info.assert_any_call("target_branch not set, using default instead")

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_create_pr_failure_warns(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            pr_response = MagicMock()
            pr_response.status_code = 422
            pr_response.text = "validation failed"
            mock_client.post.return_value = pr_response
            mock_client_cls.return_value = mock_client

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="develop", title="Title", description="", reviewers=["u1"]) 

            # when
            pr.create(config)

            # then
            mock_warn.assert_any_call("Failed to create pull request: 422 validation failed")

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_release_author_is_assigned(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        rejected = MagicMock(status_code=403, text="Forbidden")
        cases = [
            (MagicMock(status_code=201), None),
            (rejected, "Could not assign pull request to releaser: 403 Forbidden"),
            (Exception("Network error"), "Error while assigning pull request to releaser: Network error"),
        ]
        for assign_response, expected_warning in cases:
            with self.subTest(expected_warning=expected_warning), \
                    patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch', 'GITHUB_ACTOR': 'releaser'}):
                # given
                mock_warn.reset_mock()
                mock_resolve.side_effect = lambda x: x
                mock_client = MagicMock()
                mock_client.api_url = "https://api.github.com"
                mock_client.repo = "owner/repo"

                pr_response = MagicMock()
                pr_response.status_code = 201
                pr_response.json.return_value = {"html_url": "url", "number": 123, "user": {"login": "token-owner"}}
                mock_client.post.side_effect = [pr_response, assign_response]
                mock_client_cls.return_value = mock_client

                config = MergeRequestConfig(enabled=True, target_branch="main", title="T", description="D", reviewers=[])

                # when
                GitHubValhallaPullRequest().create(config)

                # then
                mock_client.post.assert_called_with("https://api.github.com/repos/owner/repo/issues/123/assignees",
                                                    json={"assignees": ["releaser"]})
                self.assertEqual([call.args[0] for call in mock_warn.call_args_list],
                                 [expected_warning] if expected_warning else [])

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_add_comment_to_pull_request(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            pr_response = MagicMock()
            pr_response.status_code = 201
            pr_response.json.return_value = {"html_url": "url", "number": 123}

            mock_client.post.return_value = pr_response
            mock_client_cls.return_value = mock_client

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="main", title="T", description="D", reviewers=[])

            # when
            hook = pr.create(config)
            hook.add_comment("My comment")

            # then
            expected_comment_url = "https://api.github.com/repos/owner/repo/issues/123/comments"
            mock_client.post.assert_any_call(expected_comment_url, json={"body": "My comment"})
            mock_info.assert_any_call(f"Adding comment to pull request: {expected_comment_url}")

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("builtins.print")
    def test_failed_comment_is_only_logged(self, mock_print, mock_resolve, mock_client_cls):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            pr_response = MagicMock()
            pr_response.status_code = 201
            pr_response.json.return_value = {"html_url": "url", "number": 123}

            # First call (create PR) succeeds, second call (add comment) raises exception
            mock_client.post.side_effect = [pr_response, Exception("Network error")]
            mock_client_cls.return_value = mock_client

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="main", title="T", description="D", reviewers=[])

            # when
            hook = pr.create(config)
            with patch("valhalla.common.logger.MR_HOOK", hook):
                hook.add_comment("My comment")

            # then
            # one call creates the pull request and one tries to add the comment, the failure is not reported in next comments
            self.assertEqual(mock_client.post.call_count, 2)
            mock_print.assert_any_call("[INFO] Could not add comment to pull request because: Network error")

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_request_reviewers_failure(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            pr_response = MagicMock()
            pr_response.status_code = 201
            pr_response.json.return_value = {"html_url": "url", "number": 123}

            rev_response = MagicMock()
            rev_response.status_code = 404
            rev_response.text = "Not found"

            mock_client.post.side_effect = [pr_response, rev_response]
            mock_client_cls.return_value = mock_client

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="main", title="T", description="D", reviewers=["user1"])

            # when
            pr.create(config)

            # then
            mock_warn.assert_any_call("Could not add reviewers: 404 Not found")

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_pull_request_author_is_not_requested_as_reviewer(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        cases = [
            (["Author", "user1"], [["user1"]]),
            (["author"], []),
        ]
        for reviewers, expected_requests in cases:
            with self.subTest(reviewers=reviewers), patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch'}):
                # given
                mock_resolve.side_effect = lambda x: x
                mock_client = MagicMock()
                mock_client.api_url = "https://api.github.com"
                mock_client.repo = "owner/repo"

                response = MagicMock()
                response.status_code = 201
                response.json.return_value = {"html_url": "url", "number": 123, "user": {"login": "author"}}
                mock_client.post.return_value = response
                mock_client_cls.return_value = mock_client

                config = MergeRequestConfig(enabled=True, target_branch="main", title="T", description="D", reviewers=reviewers)

                # when
                GitHubValhallaPullRequest().create(config)

                # then
                requested = [call.kwargs["json"]["reviewers"] for call in mock_client.post.call_args_list
                             if call.args[0].endswith("/pulls/123/requested_reviewers")]
                self.assertEqual(requested, expected_requests)
                mock_warn.assert_not_called()

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_enable_auto_merge(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch',
                                       'GITHUB_GRAPHQL_URL': 'https://api.github.com/graphql'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            pr_response = MagicMock()
            pr_response.status_code = 201
            pr_response.json.return_value = {"html_url": "url", "number": 7, "node_id": "PR_node7"}

            graphql_response = MagicMock()
            graphql_response.status_code = 200
            graphql_response.json.return_value = {"data": {}}

            mock_client.post.side_effect = [pr_response, graphql_response]
            mock_client_cls.return_value = mock_client

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="main", title="T", description="D", reviewers=[],
                                        auto_merge=True)

            # when
            hook = pr.create(config)
            hook.enable_auto_merge()

            # then
            url, kwargs = mock_client.post.call_args[0][0], mock_client.post.call_args[1]
            self.assertEqual(url, "https://api.github.com/graphql")
            self.assertIn("enablePullRequestAutoMerge", kwargs['json']['query'])
            self.assertEqual(kwargs['json']['variables'], {"id": "PR_node7"})
            mock_warn.assert_not_called()

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_enable_auto_merge_graphql_error_warns(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            pr_response = MagicMock()
            pr_response.status_code = 201
            pr_response.json.return_value = {"html_url": "url", "number": 7, "node_id": "PR_node7"}

            graphql_response = MagicMock()
            graphql_response.status_code = 200
            graphql_response.text = "auto-merge is not allowed"
            graphql_response.json.return_value = {"errors": [{"message": "auto-merge is not allowed"}]}

            mock_client.post.side_effect = [pr_response, graphql_response]
            mock_client_cls.return_value = mock_client

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="main", title="T", description="D", reviewers=[],
                                        auto_merge=True)

            # when
            hook = pr.create(config)
            hook.enable_auto_merge()

            # then
            mock_warn.assert_any_call("Could not enable auto-merge for pull request: 200 auto-merge is not allowed")

    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_enable_auto_merge_exception(self, mock_warn, mock_info, mock_resolve, mock_client_cls):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'feature-branch'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            pr_response = MagicMock()
            pr_response.status_code = 201
            pr_response.json.return_value = {"html_url": "url", "number": 7, "node_id": "PR_node7"}

            mock_client.post.side_effect = [pr_response, Exception("Network error")]
            mock_client_cls.return_value = mock_client

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="main", title="T", description="D", reviewers=[],
                                        auto_merge=True)

            # when
            hook = pr.create(config)
            hook.enable_auto_merge()

            # then
            mock_warn.assert_any_call("Could not enable auto-merge for pull request because: Network error")


class GitHubMergeRequestEmptyCommitTest(unittest.TestCase):

    @patch("valhalla.ci_provider.github.merge_request.get_valhalla_token", return_value="token")
    @patch("valhalla.ci_provider.github.merge_request.GitRepository")
    @patch("valhalla.ci_provider.github.merge_request.GitHubClient")
    @patch("valhalla.ci_provider.github.merge_request.resolve")
    @patch("valhalla.ci_provider.github.merge_request.info")
    @patch("valhalla.ci_provider.github.merge_request.warn")
    def test_create_empty_commit_and_retry_when_no_commits_between(self, mock_warn, mock_info, mock_resolve,
                                                                   mock_client_cls, mock_git_cls, mock_token):
        # given
        with patch.dict('os.environ', {'GITHUB_REF_NAME': 'release-1.0.0'}):
            mock_resolve.side_effect = lambda x: x
            mock_client = MagicMock()
            mock_client.api_url = "https://api.github.com"
            mock_client.repo = "owner/repo"

            no_commits_response = MagicMock()
            no_commits_response.status_code = 422
            no_commits_response.text = '{"errors":[{"message":"No commits between main and release-1.0.0"}]}'
            pr_response = MagicMock()
            pr_response.status_code = 201
            pr_response.json.return_value = {"html_url": "https://github.com/owner/repo/pull/3", "number": 3}

            mock_client.post.side_effect = [no_commits_response, pr_response]
            mock_client_cls.return_value = mock_client
            mock_git = mock_git_cls.return_value

            pr = GitHubValhallaPullRequest()
            config = MergeRequestConfig(enabled=True, target_branch="main", title="t", description="d", reviewers=[])

            # when
            pr.create(config)

            # then
            mock_git.commit_empty.assert_called_once()
            mock_git.push.assert_called_once_with("token")
            self.assertEqual(2, mock_client.post.call_count)
            mock_info.assert_any_call("Created pull request: https://github.com/owner/repo/pull/3")
            mock_warn.assert_not_called()
