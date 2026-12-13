# Incident candidates (input for `labels/incidents.csv`, track B)

Web research of 12 Dec 2026 from news sources only, done **without access to any detector output**. Track B checks each row, opens the sources, and copies the confirmed ones into `labels/incidents.csv` before the freeze (planned Sun 13 Dec, 20:00; it waits for the Valve screen, see `docs/issues.md`).

**Inclusion rule, fixed before the freeze:** every candidate whose start day is confirmed by a source enters the list. A candidate is dropped only for the reasons written here (no source for the start day, or reviews on another appid), **never because of what the detector shows**.

Dates are the first **UTC** day of the wave. Several triggers happened in the US evening, so the UTC day is the next one (marked †). Facts marked *(snippet)* come from search summaries and must be checked in a browser.

## Six core games

| id | game | start (UTC) | end (approx.) | cause | topic_type (proposal) | launch | Valve flag | sources | status |
|---|---|---|---|---|---|---|---|---|---|
| hd2_psn_2024 | Helldivers 2 | 2024-05-03 † (Sony post 8:33 PM ET on 2 May) | 2024-05-06 (reversal late 5 May US time) | PSN account requirement, delisting in ~177 countries | off_topic | no | none found | yahoo.com/entertainment/helldivers-2-hit-wave-negative-185840783.html · kotaku.com/helldivers-2-steam-reviews-apology-psn-login-1851455150 · shacknews.com/article/139774/helldivers-2-psn-pc-account-link-update-canceled | confirmed |
| hd2_eof_2024 | Helldivers 2 | 2024-08-06 (update "Escalation of Freedom") | late Aug 2024 | weapon nerfs, bugs | on_topic | no | none found | ggrecon.com/articles/helldivers-2-review-bombed-after-escalation-of-freedom-update-nerfs-it-into-oblivion · opencritic.com/news/3752 | confirmed |
| hd2_super_earth_2025 | Helldivers 2 | ~2025-05-29/30 | – | Battle for Super Earth event: a defence mission that could not be won | on_topic | no | none found | tribune.com.pk/story/2548593/helldivers-2-is-being-review-bombed-again · Game Rant via AOL *(snippet)* | **verify the start day** |
| hd2_warbond_2026 | Helldivers 2 | late Apr – early May 2026 (exact start not found) | 2026-05-09 still Mostly Negative | Exo Experts Warbond monetisation, updates, bugs | on_topic | no | none found | pushsquare.com/news/2026/05/stop-ruining-this-game-helldivers-2-in-damage-control-as-user-reviews-hit-mostly-negative | **drop unless a source dates the start** |
| hd2_anticheat_2026 | Helldivers 2 | 2026-10-20 (update 7.2.0, Easy Anti-Cheat) | – | anti-cheat broke mods, crashes, lockouts | on_topic (it broke the game; Valve's 2019 rule would call DRM complaints off-topic: decide and note) | no | none found | insider-gaming.com/helldivers-2-gets-review-bombed-after-moving-to-easy-anti-cheat · digitalcitizen.life *(snippet)* | verify |
| hd2_roadmap_2026 | Helldivers 2 | ~2026-11-11/12 | – | roadmap promises not delivered | on_topic | no | none found | frvr.com/blog/news/helldivers-2-drops-down-to-mostly-negative-reviews-on-steam-again-as-fans-grow-tired-of-weak-updates | **verify the start day** |
| ow2_launch_2023 | Overwatch 2 | 2023-08-10 (Steam release 18:30 UTC) | sustained | monetisation, cancelled PvE; about two thirds of reviews in Simplified Chinese, linked to the China service shutdown *(snippet)* | on_topic (mixed: note it) | **yes** | none found | videogameschronicle.com/news/overwatch-2-is-released-on-steam-is-immediately-review-bombed · gamedeveloper.com/business/-i-overwatch-2-i-enters-steam-as-a-review-bombed-top-seller | confirmed |
| cs2_launch_2023 | Cities: Skylines II | 2023-10-24 | sustained | performance, crashes | on_topic | **yes** | none found | gamepressure.com/newsroom/cities-skylines-2-gets-only-47-positive-reviews-on-steam/z56258 | confirmed |
| cp77_launch_2020 | Cyberpunk 2077 | 2020-12-10 (unlock 00:00 UTC) | sustained | bugs, technical state | on_topic | **yes** | none found | gamepressure.com/newsroom/cyberpunk-2077-launches-tons-of-player-feedback/z729d8 · pcgamer.com/cyberpunk-2077-release-date-unlock-time | confirmed |
| cp77_russia_2022 | Cyberpunk 2077 | 2022-03-03 (sales halted in Russia and Belarus; some reviews may start ~25 Feb) | ~2022-03-07 | war in Ukraine, CD Projekt's sales halt | off_topic | no | **yes** (Kotaku): dates to take from `silver/valve_daily.parquet` | kotaku.com/cyberpunk-2077-cd-projekt-red-steam-review-bomb-russia-1848618764 · thegamer.com/cyberpunk-2077-review-bomb-steam-ukraine | confirmed; set start/end from Valve's removed days |
| nms_launch_2016 | No Man's Sky | 2016-08-12 | sustained | performance, crashes, missing features | on_topic | **yes** | none found | gameinformer.com/b/news/archive/2016/08/12/no-mans-sky-is-having-a-rough-start-on-pc | confirmed |
| nms_waypoint_2022 | No Man's Sky | ~2022-10-07 (update 4.0) | – | inventory and upgrade changes; small wave, score stayed Mostly Positive | on_topic | no | none found | gamerant.com/no-mans-sky-update-4-0-players-unhappy | verify |
| bg3_tga_2024 | Baldur's Gate 3 | 2024-12-13 † (The Game Awards, evening of 12 Dec in Los Angeles) | a few days | studio head's speech; Black Myth: Wukong fans | off_topic | no | none found | pushsquare.com/news/2024/12/black-myth-wukong-fans-swing-at-swen-vincke-speech-review-bomb-baldurs-gate-3 · opencritic.com/news/9745 | confirmed. **BG3 is then not a clean control: report it** |

Not usable: the Cities: Skylines II "Beach Properties" DLC (25 Mar 2024) has its reviews on the DLC's own appid (2427740), not in our series. The Valve-removed reviews of Cities: Skylines II (1,623 *(probe)*) have no press source: find their days in `silver/valve_daily.parquet` and add them as `off_topic` with Valve's flag as the source if they form a wave.

## Extra games (plan D3)

| id | game (appid) | start (UTC) | cause | topic_type | Valve flag | sources | status |
|---|---|---|---|---|---|---|---|
| bl2_epic_2019 | Borderlands 2 (49520) | 2019-04-03 (Borderlands 3 Epic exclusivity announced) ; flagged spike 3–6 Apr *(snippet)* | Epic exclusivity of the sequel | off_topic | **yes**: first game flagged, more than 4,000 reviews excluded | gamedeveloper.com/business/steam-users-review-bomb-i-borderlands-i-in-response-to-epic-exclusivity-deal · comicbook.com/gaming/2019/04/06/steam-off-topic-borderlands-review-bombs · kotaku.com/two-days-after-the-borderlands-3-epic-store-exclusivity-1833852097 | confirmed |
| firewatch_dmca_2017 | Firewatch (383870) | ~2017-09-11 (the day after the DMCA tweets of 10 Sep) | DMCA against PewDiePie | off_topic | no (before 2019) | comicbook.com/gaming/news/pewdiepie-takedown-firewatch-steam-reviews · thenextweb.com/news/steam-reviews-battleground-following-pewdiepie-controversy | verify the start day |
| rome2_generals_2018 | Total War: ROME II (214950) | ~2018-09-23 *(snippet)* | claims about female generals, a moderator's reply (no change to the game per the studio) | off_topic (politically motivated; note it) | no | gameinformer.com/2018/09/25/creative-assembly-issues-statement-on-total-war-rome-iis-recent-controversy-over-female · wccftech.com/tw-rome-ii-review-bombed-female-generals | verify the start day |
| gta5_openiv_2017 | Grand Theft Auto V Legacy (271590) | 2017-06-14/15 (OpenIV shutdown announced 14 Jun) ; ends ~23 Jun | cease-and-desist against the OpenIV modding tool | off_topic | no | kotaku.com/popular-gta-v-modding-tool-shuts-down-community-explod-1796112893 · gameinformer.com/b/news/archive/2017/06/23/take-two-shuts-down-popular-grand-theft-auto-modding-tool | verify the start day (14 or 15) |
| metro_epic_2019 | Metro 2033 Redux (286690) and Metro: Last Light Redux (287390) | 2019-01-28 (Metro Exodus Epic exclusivity, Steam pre-orders halted that afternoon; maybe 29 Jan UTC) | Epic exclusivity of the sequel | off_topic | no (before 15 Mar 2019) | kotaku.com/after-epic-store-deal-steam-users-review-bomb-metro-ga-1832209151 · shacknews.com/article/109661 | verify the start day; one row per appid |

## On-topic collapses in other games (plan D13)

Second web research of 12 Dec, same rules: base-game page, wave starting more than 28 days after the Steam release, start day dated by a source. All are `on_topic`, `launch = false`. Windows crawled: 150 days before to 60 days after the start.

| id | game (appid) | start (UTC) | cause | sources | status |
|---|---|---|---|---|---|
| tf2_bots_2024 | Team Fortress 2 (440) | 2024-06-03 (coordinated #FixTF2 day; a trickle from 26 May) | bots and cheaters on official servers | dexerto.com/gaming/team-fortress-2-review-bombed-on-steam-as-players-protest-valves-silence-2760284 · kotaku.com/tf2-team-fortress-bots-valve-fan-petition-fix-pc-fixtf2-1851519583 | confirmed |
| apex_battlepass_2024 | Apex Legends (1172470) | 2024-07-08 (EA post that day) | battle pass split, no longer bought with Apex Coins | videogameschronicle.com/news/apex-legends-players-criticise-plans-to-shake-up-how-battle-passes-works · kotaku.com/apex-legends-steam-reviews-battle-pass-controversy-1851595270 | confirmed |
| warthunder_economy_2023 | War Thunder (236390) | 2023-05-17 (update 16 May) | repair and research costs seen as pay-to-win | gameworldobserver.com/2023/05/24/war-thunder-review-bombing-monetization-economy-gaijin · pcgamesn.com/war-thunder/review-bombs | confirmed. Note: WePC reports Valve moved the reviews of 20–24 May to the off-topic tab although they were about the game: a case where Valve's flag and our definition disagree |
| tekken8_season2_2025 | TEKKEN 8 (1778820) | 2025-04-01 (Season 2; maintenance from 31 Mar 21:30 UTC *(snippet)*) | Season 2 balance changes | pushsquare.com/news/2025/04/tekken-8-reveals-emergency-patches-as-player-backlash-spirals-out-of-control · gfinityesports.com (Season 2 backlash) | confirmed |
| payday2_microtransactions_2015 | PAYDAY 2 (218620) | 2015-10-15 (Black Market update; GameSpot says 16 Oct) | paid drills after a promise of no microtransactions | gameinformer.com/b/news/archive/2015/10/15/payday-2-s-new-microtransactions-are-the-only-way-to-unlock-cosmetic-stat-boosting-items.aspx · pcgamesn.com/payday-2/payday-2-microtransactions-trigger-backlash-in-steams-criminal-community | confirmed (2015: no store-wide controls that year) |
| fallout4_anniversary_2025 | Fallout 4 (377160) | 2025-11-10 (Anniversary Edition update) | update broke mods, crashes, corrupted saves; Creations bundle | pcgamesn.com/fallout-4/anniversary-edition-update-roadmap · gamingbolt.com/fallout-4-drops-to-mostly-negative-recent-reviews-on-steam-after-disastrous-anniversary-update | confirmed |

Dropped, with the reason: Counter-Strike 2 (730, 27–28 Sep 2023) and Hunt: Showdown 1896 (594650, 15 Aug 2024) are relaunches on the same appid, so the history before belongs to another game (Hunt also had a server shutdown and a free weekend those days); Total War: WARHAMMER III (Aug 2023) has no source that dates the start; Destiny 2's waves were on DLC pages.

## Valve-flagged periods (plan D13)

Found by the crawler, not chosen by us: `python -m radar.crawl valve-screen` screens SteamSpy's top-100 lists, finds the days with ≥ 10 reviews removed by Valve's filter and writes `labels/valve_periods.csv` (periods with ≥ 100 removed reviews). Every period enters `incidents.csv` as `off_topic` with `source_type = valve` and the source "Valve off-topic flag (our filter comparison)". A period that overlaps a news incident of the same game is merged into it (`source_type = both`).

Reference: Valve, *User Reviews Revisited* (15 Mar 2019), steamcommunity.com/games/593110/announcements/detail/1808664240333155775 — defines off-topic review activity (DRM and EULA complaints count as off-topic) and was not applied retroactively.

Count if all confirmed: about 10 post-launch incidents in the six games, 5–6 off-topic in the extra games and 6 on-topic in other games (target ≥ 10), 4 launch incidents evaluated apart (D4), plus the Valve-flagged periods.

## Verification of 13 Dec (news rows of `incidents.csv`, draft for track B)

Articles read on 13 Dec, without access to any data or detector output. The day comes from the article's publish time plus wording such as "earlier today", so it holds to about ±1 day. The URLs are in `incidents.csv` (`source_url`, `notes`). Research note: `steam-review-bombing-incidents-start-days-from-news-sources` (research server).

- **Changed:** `hd2_super_earth_2025` starts 2025-05-28 (GamesRadar counts 62 / 301 / 2,630 negatives on 27 / 28 / 29 May). `gta5_openiv_2017` starts 2017-06-15 and has no end date (no source dates the ~23 Jun end). `cp77_russia_2022` starts 2022-03-03 (TechRaptor: "kicked off earlier today"); no source dates reviews on 25 Feb.
- **Confirmed:** `hd2_anticheat_2026` (1,667 negatives on 20 Oct, 19 the day before), `nms_waypoint_2022`, `firewatch_dmca_2017`, `rome2_generals_2018` (could be 22 Sep), `metro_epic_2019` (28 Jan = trigger day, the bulk falls on 29–30 Jan; one row per appid: `metro2033_epic_2019`, `metrolastlight_epic_2019`), `tekken8_season2_2025` (the maintenance time is confirmed by Bandai Namco), and the Overwatch 2 claim that about two thirds of the reviews were in Simplified Chinese.
- **Check by hand before the freeze:** `hd2_roadmap_2026` has a single source (FRVR), and it was read only through a summariser.
- **Dropped:** `hd2_warbond_2026`. No source dates the start; GameLuster gives only the peak (7 May 2026).
- **Deep crawl:** after the move to 28 May, `hd2_super_earth_2025` needs 2025-05-27 (its S − 1) in `deep_days_candidates.csv`.
