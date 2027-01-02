"""Development experiment on one public physical preflight and a supplied draft."""

# The independent guest bundle contains a sibling search.py. Local callers
# use exactly that source via its original package, without copying the file.
if __name__ == "copperloop.revisionlab":
    from ..fieldwork import search as search
