"""Swap a freshly written file into place. Windows refuses for a moment while an antivirus, the indexer or
another thread still has the old file open: wait and try again instead of losing the save (and the phrase)."""
import os
import time


def swap(tmp: str, path: str, tries: int = 40) -> None:
    for i in range(tries):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if i == tries - 1:
                raise
            time.sleep(0.025)
