---
name: daily-nba-schedule
description: List a day's NBA games with tip times, where each game can be watched, and each team's win probability. Use when the user asks for today's or tomorrow's NBA schedule and viewing options, or for a recurring daily NBA update.
---

# Daily NBA schedule

Produce a tight, complete list of one day's NBA games: tip time, matchup, each team's win probability, and where the game can be watched.

## Input

One thing only: the user's home market (the NBA team or teams whose territory they live in). It decides one thing: for those teams' games, League Pass is blacked out locally, so list the team's local broadcaster instead. Everything else is fixed.

## Procedure

1. Find ALL games scheduled for the target day. Search for "NBA schedule [date]" and verify matchups, tip times, and TV/streaming listings against NBA.com or ESPN if needed.
2. Assign each game a channel using the rules below.
3. Pull win probabilities from Kalshi (primary), Polymarket (fallback):
   - Kalshi API (public, no key): GET https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=KXNBAGAME&status=open&limit=200 - paginate with the returned cursor until all markets are fetched. Filter to markets whose event_ticker contains the target date code (e.g. 26OCT24 for Oct 24, 2026). Each game has 2 markets, one per team; yes_sub_title names the team.
   - Win % for a team = midpoint of yes_bid_dollars and yes_ask_dollars (fallback: last_price_dollars if no ask). Normalize the two teams' midpoints so they sum to 100, then round to whole %.
   - Do NOT use Kalshi occurrence_datetime for tip times; it is not tip time.
   - If a game is missing on Kalshi, try the Polymarket Gamma API (https://gamma-api.polymarket.com), searching for that matchup's game market, and use its outcome prices as %.
   - If neither has the game, leave the % off that line. Never invent odds.

## Channel rules

Every game is covered by exactly one of these:

- National game on ESPN, Peacock, or Amazon Prime: list that channel. National games are exclusive; League Pass blacks them out, even for the home-market team.
- Game on NBA TV: list League Pass. League Pass includes the NBA TV stream.
- Home-market team's game, not national: list the team's local broadcaster, by its actual name from the listing. League Pass blacks these out locally.
- Any other game: League Pass.

Label League Pass exactly as "League Pass", never "NBA League Pass".

## Format

Tight and bulleted, no fluff:

- Title line: "NBA [today/tomorrow] - [Weekday, Month Day]" for the target day.
- One bullet per game, sorted by tip time, times converted to the user's timezone with no timezone label:
  "- [Time] - [Away] [Away%] @ [Home] [Home%] ([Channel])"
  Examples:
  "- 1:00 PM - Bulls 50% @ Bucks 50% (League Pass)"
  "- 4:00 PM - Knicks 44% @ Celtics 56% (Amazon Prime)"
  "- 7:00 PM - Trail Blazers 76% @ Kings 24% (League Pass)"
- Use "@", not "at". Use short team names.
- Do NOT add the word "only" after a channel name.
- Do NOT add extra lines or commentary: no notes about which channels have no games, no summaries, no highlights, no emojis, no odds source line.
- If there are no games that day, output the title line and one bullet: "- No games"

## Optional: daily automation

For a recurring update, schedule this skill to run daily at 10:00 PM in the user's timezone, targeting the following day's games, titled "NBA tomorrow - [date]". The evening preview means the list is waiting in the morning.
