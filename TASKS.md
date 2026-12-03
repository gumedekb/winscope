# WinScope — tasks

## Waiting on
- [ ] Watch the daily Telegram digest on real matchdays (international break until ~9 Oct 2026),
      then decide which bot features below to build.

## Next: Telegram bot commands
Make `@WinScopeBot` answer commands, not just send the daily digest.

**How:** a webhook route on Vercel, `web/app/api/telegram/route.ts`. Telegram POSTs each message
there, the route queries Turso and replies. Nothing has to run 24/7.
- Reply only to my chat id; ignore everyone else.
- Check Telegram's secret-token header so nobody can fake calls to the URL.
- One-time setup: `setWebhook` (point Telegram at the route) and `setMyCommands` (the `/` menu).

**Commands** (plain data, no AI):
- [ ] `/top10`: next 10 upcoming matches with the highest model probability
- [ ] `/today`: today's digest, on demand
- [ ] `/perms`: matches to perm (live draw / no clear favourite)
- [ ] `/slip`: today's betslip with lines / stake / chance-all-land
- [ ] `/record`: hit rate + the confidence table from the Track Record
- [ ] `/team <name>`: that team's next fixture and prediction

**Maybe later:**
- [ ] Free-text questions answered by AI (Gemini / OpenRouter via `web/lib/ai.ts`).
      Costs free-tier AI quota per question.

## Setup still to check
- [ ] Vercel env var `WINSCOPE_BACKFILL_KEY` + GitHub secrets `WINSCOPE_WEB_URL`,
      `WINSCOPE_BACKFILL_KEY`, `MODEL_SERVER_URL`. Without these, predictions only happen
      when someone opens the site.
- [ ] `THE_ODDS_API_KEY` on Vercel, then run **WinScope retrain** with mode `full` to train the
      odds model (3.2-club-odds).
