"""Read the 'repo:' line of a piece of text and resolve it against known repos."""


def read_repo_line(text: str, known_repos) -> str:
    """Return the repo named on the first 'repo:' line, or '' if it is not known.

    The first line whose case-folded form starts with 'repo:' is used. Its first
    whitespace-separated token is taken, with one trailing '.' or ',' stripped.
    The name is returned only when it is in known_repos; otherwise ''.
    """
    known = set(known_repos)
    for line in text.splitlines():
        if line.casefold().startswith("repo:"):
            parts = line[len("repo:"):].split()
            if not parts:
                return ""
            token = parts[0].rstrip(".,")
            return token if token in known else ""
    return ""
