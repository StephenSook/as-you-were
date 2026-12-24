"""A trial of lane strict and no round that counts: it only starts the trial's own program in the place of a round's."""
import os
import sys

os.execv("/bin/bash", ["bash", os.environ["STRICT_TRIAL"], *sys.argv[1:]])
