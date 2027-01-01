#!/bin/bash
# the Mac's find has no -printf: size and name in the form the program asks for
if [[ $* == *-printf* ]]; then /usr/bin/find . -type f -exec /usr/bin/stat -f '%z %N' {} + | /usr/bin/sed 's# \./# #'; else exec /usr/bin/find "$@"; fi
