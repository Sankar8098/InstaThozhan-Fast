# InstaThozhan Fast

A Tamil Telegram bot for public Instagram videos and carousels. Send a public link directly. A playable MP4 with audio is preferred. Where separate tracks are available, the bot can mux them with FFmpeg. Availability depends on the source and network. A restricted embed or a missing track can prevent playback.

A successful single video can be resent by Telegram file ID to the same requester in the same chat for 15 minutes. The in-process cache holds at most 256 entries. Commands bypass the cache. No credentials or media files belong in this repository.

## Commands

- /start shows the Tamil guide.
- /original followed by a post URL requests individual files.
- /silent followed by a public URL allows a video without audio.
- /fix as a private reply to your video converts it for Telegram.
- Reply to your video with an audio file or a second video and caption it /merge to use its sound.
- /stats, /restart and /broadcast are owner commands.

## Railway

Deploy the Dockerfile on a single worker. Set API_ID, API_HASH, BOT_TOKEN, MONGODB_URI and OWNER_ID in the Railway service. Use an Atlas database user scoped to the application's database. Optional AUTH_CHANNEL lists required Telegram channel IDs separated by spaces. The health endpoint is /health. Do not run two services with the same bot token.

## Tests

Install Python dependencies from requirements.txt and install FFmpeg and ffprobe. Run python -m unittest discover -s tests. The fixtures use local test signals and mock Telegram responses. Passing these checks does not guarantee every remote Reel includes audio.

## Design references

Based on the owner's Instagram-downloader project. The combined format preference and short-lived cache design were independently implemented after reviewing [yukla_bot](https://github.com/zahriddinus/yukla_bot). This is an Instagram-focused implementation without third-party music services. See THIRD_PARTY_NOTICES.md for attribution.
