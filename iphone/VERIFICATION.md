# iPhone service verification — 2026-11-29

The private `video-button-iphone` Worker and its single `basic` Container are deployed
to the account already used by the existing Songaday sites. The installation file is
an Apple-signed, 55-action Shortcut. Its share-sheet inputs are URLs, text and Safari
webpages. Its final media action is `is.workflow.actions.savetocameraroll`, followed
by server-copy deletion and a success notification.

## Checks completed

- Existing Chrome suite: 5 Node + 7 Python checks pass.
- New service suite: 5 Worker routing/authentication checks + 4 Python engine checks
  pass. These include refusing private targets before starting a container, protecting
  the installation file, avoiding container starts for setup/health/unauthenticated
  requests, sanitized errors, and concurrent fragmented-download progress writes.
- The actual `linux/amd64` container image was built and run locally. Its real
  yt-dlp/FFmpeg pipeline downloaded a public MP4 and produced H.264/AAC output.
- Cloudflare rejects unauthenticated API requests and private-address inputs. Real
  jobs were created, polled, fetched as MP4 and explicitly deleted through the deployed
  Worker/Container routes, using the same protocol as the Shortcut.
- The private setup download was fetched and its SHA-256 compared with the locally
  Apple-signed file; the bytes match. The personal credentials and generated Shortcut
  are ignored by git and were checked for absence from public source.
- No browser cookies, account sign-ins or private posts were used in public-site tests.

## Actual deployed downloads

These results apply to the listed public examples, not all content on a platform.

| Source | Public fixture | Result |
| --- | --- | --- |
| Direct MP4 | W3Schools `html/mov_bbb.mp4` | 585,901 bytes; H.264 + AAC; 10.027 s |
| X | `CTVJLaidlaw/status/1600649710662213632/video/2` | 14,940,833 bytes; H.264 + AAC; 102.236 s |
| TikTok | `@patroxofficial/video/6742501081818877190` | 2,748,475 bytes; H.264 + AAC; 27.467 s |
| YouTube | `jNQXAC9IVRw` | 1,049,359 bytes; H.264 + AAC; 19.013 s |
| Instagram | `reel/Chunk8-jurw/` | 1,949,831 bytes; H.264; 4.967 s; downloaded source had no audio track |

The first X attempt exposed a progress-file race between parallel HLS fragment
callbacks. Progress JSON now uses unique atomic temporary files and throttled writes;
the regression check and the real X download pass. Initial Cloudflare container
provisioning took several minutes after the Worker URL became available.

## Device verification still required

The Shortcut compiles and passes Apple's signing command. No tool in this session
can operate the user's iPhone. **A real iPhone import, share-sheet invocation, first-use
Photos permission, and final save into Photos have not yet been confirmed.**
The user was sent the private installation link and asked to check import. The direct
signed-file install route is available if Safari first downloads the installation file.
The runtime video workflow itself does not contain a Save to Files action.

The actual video bytes/codecs and network protocol were verified; the Photos UI is
not being represented as tested. Login-required videos, DRM, site anti-bot behavior,
longer/larger inputs and interruption while the Shortcut runs remain limitations.
