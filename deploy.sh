#!/usr/bin/env bash
# Nasazení hlídače na GitHub s notifikacemi do Slacku.
# Vyžaduje přihlášené `gh` (gh auth login).
#
# Předem ve Slacku vytvoř Incoming Webhook:
#   1. Vytvoř aplikaci ze slack-manifest.json (odkaz je v README).
#   2. Install to Workspace → vyber kanál.
#   3. Incoming Webhooks → zkopíruj Webhook URL.
# Pak spusť: ./deploy.sh
set -euo pipefail
cd "$(dirname "$0")"

REPO="${REPO:-adamstys/duna-70mm-watch}"

gh auth status >/dev/null

URL="${SLACK_WEBHOOK_URL:-}"
if [ -z "$URL" ]; then
  read -r -s -p "Slack Webhook URL: " URL; echo
fi
URL="$(printf '%s' "$URL" | tr -d '[:space:]')"
if ! [[ "$URL" =~ ^https://hooks\.slack\.com/services/T[A-Z0-9]+/B[A-Z0-9]+/[A-Za-z0-9]+$ ]]; then
  echo "To není celá Webhook URL (https://hooks.slack.com/services/T…/B…/…)." >&2
  exit 1
fi

if [ ! -d .git ]; then
  git init -q -b main
  # Repozitář je veřejný: do commitů dej noreply adresu GitHubu, ne osobní e-mail.
  git config user.name "$(gh api user --jq .login)"
  git config user.email "$(gh api user --jq '"\(.id)+\(.login)@users.noreply.github.com"')"
  git add -A
  git commit -q -m "Duna 70mm – hlídač lístků"
fi

if gh repo view "$REPO" >/dev/null 2>&1; then
  git remote get-url origin >/dev/null 2>&1 || git remote add origin "https://github.com/$REPO.git"
  git pull -q --rebase origin main   # hlídač si sám commituje state.json
  git push -u origin main
else
  gh repo create "$REPO" --public --source=. --remote=origin --push
fi

gh secret set SLACK_WEBHOOK_URL --repo "$REPO" --body "$URL"
sleep 5
gh workflow run check.yml --repo "$REPO" || echo "Workflow spusť ručně v záložce Actions."

echo
echo "Hotovo: https://github.com/$REPO"
echo "První přehled termínů přijde do Slacku během pár minut."
