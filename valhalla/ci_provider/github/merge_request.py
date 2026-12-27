import os

from valhalla.ci_provider.get_token import get_valhalla_token
from valhalla.ci_provider.github.common import get_author, get_default_branch_fallback, GitHubClient
from valhalla.commit.commit import GitRepository
from valhalla.common.get_config import MergeRequestConfig
from valhalla.common.logger import info, warn
from valhalla.common.resolver import resolve


from valhalla.ci_provider.merge_request_hook import MergeRequestHook

EMPTY_COMMIT_MSG = "Empty commit to create PR to start release"


class GitHubValhallaPullRequest:
    def __init__(self):
        self.client = GitHubClient()
        self.repo = self.client.repo

    def create(self, merge_request_config: MergeRequestConfig):
        source_branch = os.environ.get('GITHUB_REF_NAME')

        if merge_request_config.target_branch:
            info("Target branch for pull request:")
            target_branch = resolve(merge_request_config.target_branch)
        else:
            info("target_branch not set, using default instead")
            # GitHub doesn't expose default branch in env by default. Use fallback env or main.
            target_branch = get_default_branch_fallback()

        info(f"Creating pull request from {source_branch} to {target_branch}")

        title = resolve(merge_request_config.title)
        description = resolve(merge_request_config.description)

        url = f"{self.client.api_url}/repos/{self.repo}/pulls"
        payload = {
            'title': title,
            'head': source_branch,
            'base': target_branch,
            'body': description
        }

        resp = self.client.post(url, json=payload)
        # GitHub does not allow empty pull requests, see:
        # https://stackoverflow.com/questions/46577500/why-cant-i-create-an-empty-pull-request-for-discussion-prior-to-developing-chan
        if resp.status_code == 422 and "No commits between" in resp.text:
            info("GitHub does not allow creating pull request without commits, creating empty commit")
            git = GitRepository(None, None)
            git.commit_empty(EMPTY_COMMIT_MSG)
            git.push(get_valhalla_token())
            resp = self.client.post(url, json=payload)

        if resp.status_code >= 300:
            warn(f"Failed to create pull request: {resp.status_code} {resp.text}")
            return MergeRequestHook.Skip()

        pr = resp.json()
        info(f"Created pull request: {pr.get('html_url')}")

        pr_number = pr.get('number')
        self.__assign_release_author(pr_number)

        reviewers = merge_request_config.reviewers or []
        if reviewers:
            self.__request_reviewers(pr_number, reviewers, pr.get('user', {}).get('login', ''))

        def _add_comment(comment: str):
            try:
                comment_url = f"{self.client.api_url}/repos/{self.repo}/issues/{pr_number}/comments"
                info(f"Adding comment to pull request: {comment_url}")
                self.client.post(comment_url, json={"body": comment})
            except Exception as e:
                # not warn, because it adds a comment as well, so it would fail again and never end
                info(f"Could not add comment to pull request because: {e}")

        pr_node_id = pr.get('node_id')

        def _enable_auto_merge():
            try:
                graphql_url = os.getenv("GITHUB_GRAPHQL_URL", f"{self.client.api_url}/graphql")
                query = "mutation($id: ID!) { enablePullRequestAutoMerge(input: {pullRequestId: $id}) { clientMutationId } }"
                resp = self.client.post(graphql_url, json={"query": query, "variables": {"id": pr_node_id}})
                if resp.status_code >= 300 or resp.json().get('errors'):
                    warn(f"Could not enable auto-merge for pull request: {resp.status_code} {resp.text}")
                else:
                    info("Auto-merge enabled, pull request will be merged when approvals and checks succeed")
            except Exception as e:
                warn(f"Could not enable auto-merge for pull request because: {e}")

        return MergeRequestHook(pr_number, _add_comment, _enable_auto_merge if merge_request_config.auto_merge else None)

    def __assign_release_author(self, pr_number: int):
        author = get_author()
        if not author:
            return

        try:
            info(f"Assigning pull request to {author}")
            url = f"{self.client.api_url}/repos/{self.repo}/issues/{pr_number}/assignees"
            resp = self.client.post(url, json={"assignees": [author]})
            if resp.status_code >= 300:
                warn(f"Could not assign pull request to {author}: {resp.status_code} {resp.text}")
        except Exception as e:
            warn(f"Error while assigning pull request to {author}: {e}")

    def __request_reviewers(self, pr_number: int, reviewers, author: str):
        try:
            # GitHub rejects the whole request when the pull request author is among the reviewers
            reviewers = [reviewer for reviewer in reviewers if reviewer.lower() != author.lower()]
            if not reviewers:
                info(f"No reviewers to request, {author} is the pull request author")
                return

            url = f"{self.client.api_url}/repos/{self.repo}/pulls/{pr_number}/requested_reviewers"
            payload = {"reviewers": reviewers}
            resp = self.client.post(url, json=payload)
            if resp.status_code >= 300:
                warn(f"Could not add reviewers: {resp.status_code} {resp.text}")
            else:
                info(f"Requested reviewers: {', '.join(reviewers)}")
        except Exception as e:
            warn(f"Error while requesting reviewers: {e}")


def __get_description(description: str):
    if not description:
        info("merge_request.description not specified, using default")
        return "Created by Valhalla! Visit https://github.com/logchange/valhalla and leave a star!"

    return description
