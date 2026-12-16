# Duna 70mm – hlídač lístků (Cinema City Flora)

GitHub Actions každých 10 minut zkontroluje program Cinema City Flora a pošle
do Slacku jednu zprávu, když přibudou nová 70mm představení filmu
Duna: část třetí nebo se u vyprodaného uvolní místa. Co řádek, to termín:
datum a čas – počet volných míst – odkaz „Koupit“.

## Zprovoznění

1. [Vytvoř Slack aplikaci z manifestu](https://api.slack.com/apps?new_app=1&manifest_json=%7B%22display_information%22%3A%7B%22name%22%3A%22Duna%2070mm%22%2C%22description%22%3A%22Hl%C3%ADda%C4%8D%20l%C3%ADstk%C5%AF%20na%2070mm%20projekce%20v%20Cinema%20City%20Flora%22%7D%2C%22features%22%3A%7B%22bot_user%22%3A%7B%22display_name%22%3A%22Duna%2070mm%22%2C%22always_online%22%3Afalse%7D%7D%2C%22oauth_config%22%3A%7B%22scopes%22%3A%7B%22bot%22%3A%5B%22incoming-webhook%22%5D%7D%7D%2C%22settings%22%3A%7B%22org_deploy_enabled%22%3Afalse%2C%22socket_mode_enabled%22%3Afalse%2C%22token_rotation_enabled%22%3Afalse%7D%7D): vyber workspace a potvrď Create.
   (Ručně: https://api.slack.com/apps → Create New App → From a manifest →
   vlož obsah `slack-manifest.json`.)
2. Dej Install to Workspace, vyber kanál a povol. V sekci Incoming Webhooks
   pak zkopíruj Webhook URL.
3. Spusť `./deploy.sh` (potřebuje přihlášené `gh`) a vlož URL.

Skript vytvoří veřejný repozitář `adamstys/duna-70mm-watch`, uloží secret
`SLACK_WEBHOOK_URL` a spustí první běh, který pošle přehled všech termínů
v prodeji.

Repozitář je veřejný, protože Actions jsou pak zdarma; kontrola každých
10 minut by u soukromého překročila bezplatný limit 2 000 minut měsíčně.
Webhook URL zůstává skrytá jako secret, kód a `state.json` vidí kdokoli.

Volitelně jde přidat ntfy (secret `NTFY_TOPIC`) nebo Telegram
(`TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`).

## Počet volných míst

API vrací jen poměr volných míst, ne přesný počet. Skript ho násobí kapacitou
sálu (výchozí 409, uprav přes Actions variable `HALL_CAPACITY`), takže číslo
je odhad označený `~`.
