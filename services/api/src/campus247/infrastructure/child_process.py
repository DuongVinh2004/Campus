"""Limits for the child processes that read files from outside."""
import sys


def limit_memory(pid: int, memory: int) -> None:
    """A crafted file can make a parser ask for gigabytes well within its time limit. Linux only: Windows has no such call."""
    if sys.platform == "linux":
        import resource
        try:
            resource.prlimit(pid, resource.RLIMIT_AS, (memory, memory))
        except ProcessLookupError:
            pass  # it has already finished
