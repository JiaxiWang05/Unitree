#!/usr/bin/env bash
# Once, on the lab laptop: gives it its own key to this one GitHub repository (read and write), nothing else of the account.
#   bash scripts/link-github.sh
set -uo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SLUG=JiaxiWang05/Unitree
KEY=~/.ssh/g1-github
mkdir -p ~/.ssh && chmod 700 ~/.ssh
[[ -f $KEY ]] || ssh-keygen -q -t ed25519 -N "" -C "lab laptop $(hostname)" -f "$KEY" || exit 1
SSH="ssh -i $KEY -o IdentitiesOnly=yes -o BatchMode=yes -o ConnectTimeout=8 -o StrictHostKeyChecking=accept-new"
connect() { # some Wi-Fi blocks port 22; GitHub also answers on 443
  local url
  for url in "git@github.com:$SLUG.git" "ssh://git@ssh.github.com:443/$SLUG.git"; do
    if GIT_SSH_COMMAND="$SSH" git ls-remote --heads "$url" >/dev/null 2>&1; then
      git -C "$REPO" remote set-url origin "$url" && git -C "$REPO" config core.sshCommand "$SSH" && return 0
    fi
  done
  return 1
}
if ! connect; then
  echo "Open this page (log in to GitHub):  https://github.com/$SLUG/settings/keys/new"
  echo "Title: lab laptop.  Tick 'Allow write access'.  Key, this whole line:"
  echo; cat "$KEY.pub"; echo
  command -v xdg-open >/dev/null && xdg-open "https://github.com/$SLUG/settings/keys/new" >/dev/null 2>&1
  read -r -p "Press Enter when it is saved " _
  connect || { echo "GitHub does not accept the key yet. Run this again after saving it."; exit 1; }
fi
if git -C "$REPO" push --dry-run origin HEAD:refs/heads/access-test >/dev/null 2>&1; then
  echo "Done: this laptop can get the program and save its recordings."
else
  echo "It can read but not write: delete the key on that page and add it again with 'Allow write access' ticked."; exit 1
fi
