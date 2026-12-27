import os
import subprocess
from dataclasses import dataclass
from typing import Optional

from valhalla.common.logger import info, error


@dataclass
class ExecutionResult:
    returncode: int
    stdout: str
    stderr: str


def see_job_log() -> str:
    url = os.getenv("CI_JOB_URL")
    if not url and os.getenv("GITHUB_RUN_ID"):
        url = f"{os.getenv('GITHUB_SERVER_URL')}/{os.getenv('GITHUB_REPOSITORY')}/actions/runs/{os.getenv('GITHUB_RUN_ID')}"
    return "See the job log for the output of the command" + (f": {url}" if url else "")


class Executor:
    @staticmethod
    def run(command: str, check: bool = True, template: Optional[str] = None) -> Optional[ExecutionResult]:
        """
        check: report a failed command as an error.
        template: the command as written in valhalla.yml. Errors are published as pull/merge request comments, where
        CI does not mask secrets, so they contain neither the resolved command nor its output.
        """
        template = template or command
        try:
            result = subprocess.run(command, shell=True, executable='/bin/bash', capture_output=True, text=True)

            if result.stdout:
                info(f"Output for command '{template}':\n{result.stdout}")
            if result.stderr:
                info(f"Error output for command '{template}':\n{result.stderr}")
            if check and result.returncode != 0:
                error(f"Executing command '{template}' finished with code: {result.returncode}. {see_job_log()}")

            return ExecutionResult(result.returncode, result.stdout, result.stderr)
        except Exception as e:
            error(f"Error occurred during executing command '{template}': {str(e)}")
            return None
