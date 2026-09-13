# Playback timeline — 14/09/2026

## User report
The recording UI permits 10 minutes, but the native audio seek bar stays near
the right edge even while playback shows 3:22.

## Confirmed evidence
FFmpeg inspection of the existing Chrome recording reports `Duration: N/A`.
The current endpoint serves the raw MediaRecorder WebM. Missing duration and
seek metadata explain an unreliable native seek bar; the screenshot alone
does not establish the exact total length.

## Fix on fix/media-playback-duration
- Preserve original media for STT and recovery.
- Create finalized `playback.m4a` with duration and faststart metadata for the player.
- Write to a temporary file and atomically replace only after successful conversion.
- Serve via FileResponse with audio/mp4 and byte-range support.
- Existing recordings are converted on first playback; subsequent requests use cache.
- Capture's 10-minute maximum is a separate limit, not the player's duration.

## Validation
- 13 backend tests passed, including durationless WebM finalization, original
  preservation, caching, conversion failure cleanup and HTTP 206 byte ranges.
- Actual recording copy finalized to 599.99 seconds; original untouched.
- Browser seek check with FastAPI FileResponse: 3:22 / 9:59, progress 33.7%,
  native slider visibly near one third. A plain http.server without byte-range
  support was insufficient for seeking; the application uses FileResponse.

## Isolation
Implemented in `.worktrees/media-playback-duration`. The user's active main
checkout, recording database and running servers are unchanged. Activate only
after the ongoing test ends. This fix does not introduce streaming STT.
