"""Apply the historical one-second CPU limit to the built program only."""
import os
import resource
import sys

resource.setrlimit(resource.RLIMIT_CPU, (1, 2))
os.execv(sys.argv[1], sys.argv[1:])
