# Video Button for iPhone

**See a video → Share → Save Video to Photos → find it in Photos.**

This optional version uses an Apple share-sheet Shortcut and a private Cloudflare
Worker/Container running yt-dlp and FFmpeg. The iPhone receives a finished MP4 and
uses Shortcuts' **Save to Photo Album** action. There is no Save to Files step in
the download workflow, and your Mac doesn't need to stay on.

## Install on your iPhone

Use the private setup link supplied to you. Open it in **Safari on your iPhone**,
download the signed Shortcut, open it, and tap **Add Shortcut**. If Safari puts the
installation file in Downloads, open it using Safari's downloads arrow; this is a
one-time installation step. The Shortcut is already configured for the share sheet.

In X, Instagram, TikTok, YouTube, or Safari, share the individual video's/post's link
and tap **Save Video to Photos**. You may need the app's **Share via… / More…** button
to reach Apple's share sheet. Approve the first-use connection and Photos permission
requests, then keep the Shortcut running until it finishes.

The Shortcut's name and Photos action are built into its signed file. No account
sign-in or copying an API key is needed during installation. The private setup link
and signed file contain access to your downloader: keep them private.

## What it supports

- Public links supported by the installed yt-dlp version, plus ordinary video URLs.
- Highest available video/audio selection, exported as H.264 or HEVC video with AAC
  sound for Photos compatibility. Other codecs are converted. Silent sources remain silent.
- One running conversion and up to two waiting requests. Current limits: 200 MB per
  finished video, 20-minute source duration, 7-minute processing timeout, 40 job
  requests per UTC day. The Shortcut polls for up to eight minutes.
- Login-required posts, DRM, anti-bot checks, unavailable videos and site changes can
  prevent downloads. Public-site examples are evidence for those particular videos,
  not a promise that every post will work.

The service requires **Cloudflare Workers Paid**, with normal Worker, Durable Object,
Container and KV billing. It uses one `basic` container and a 90-second inactivity
timeout; it does not keep a Mac or an always-on VM running. There is no monthly cost
ceiling implied by the plan's base fee. See [Cloudflare's current pricing](https://developers.cloudflare.com/containers/platform/pricing/).

## Privacy and lifecycle

API routes require a personal bearer credential; unauthenticated requests cannot
start the container. Setup-file access uses a separate unguessable installation
link. Credentials live in Worker secrets and a git-ignored local `.secrets/iphone/`
directory, never in this source template. The signed Shortcut contains its own API
credential and is uploaded to a private KV value behind the installation link.

Video links and downloads pass through your Cloudflare container and the source
site/CDN. Browser cookies and Chrome profiles are never uploaded. Access logging and
stored Worker observability are disabled. Source links are not logged by the server.
The container itself receives no Cloudflare API or installation credentials.

Source files are temporary. After Photos saves a video, the Shortcut deletes the
server copy. Unclaimed completed/error jobs are cleaned up after ten minutes while
the container runs; idle shutdown discards the whole ephemeral disk after 90 seconds.
If you leave the Shortcut for long enough that the container sleeps, share the link
again to restart the download.

URL validation rejects local schemes, private IPs, credentials and unusual ports.
The downloader also checks resolved Python network addresses. This is a private
personal service, not an open public download endpoint or a general network sandbox.

## Build and deploy your own

Requirements: Node.js 22+, Python 3.11+, FFmpeg/FFprobe, current Wrangler, a working
Docker daemon supporting `linux/amd64`, and a Workers Paid account. Compiling/signing
the Shortcut needs macOS, Apple's Shortcuts CLI, and [Cherri v2.4.0](https://github.com/electrikmilk/cherri/releases/tag/v2.4.0).

1. Copy/edit `cloudflare/wrangler.jsonc` with your account ID and a unique Worker name.
2. Create a KV namespace with `wrangler kv namespace create INSTALL` and set its
   `INSTALL` binding in the configuration.
3. Generate two independent random credentials of at least 32 characters. Set Worker
   secrets `DOWNLOAD_TOKEN` and `INSTALL_TOKEN` using `wrangler secret bulk` over stdin
   or the dashboard. Keep a local copy outside version control.
4. Deploy with `wrangler deploy` from `iphone/cloudflare/`. First provisioning can take
   several minutes even after the Worker is available.
5. Build the personal Shortcut using the deployed HTTPS endpoint:

```sh
python3 iphone/shortcuts/build.py \
  --endpoint 'https://YOUR-WORKER.YOUR-SUBDOMAIN.workers.dev' \
  --token-file '.secrets/iphone/DOWNLOAD_TOKEN' \
  --compiler '/path/to/cherri'
```

6. Upload the signed file to the Worker namespace:

```sh
wrangler kv key put photos.shortcut --binding INSTALL --remote \
  --path '../../.secrets/iphone/shortcut/Save Video to Photos.shortcut'
```

7. Open `https://YOUR-ENDPOINT/setup/YOUR-INSTALL-TOKEN` on your iPhone. Treat this
   URL as private. The real personal URL and credentials are deliberately absent from
   the public source.

The optional build VM used for this deployment is a local Colima profile, not a login
service or part of the running downloader. The deployed service runs entirely on Cloudflare.

## Verification and updates

```sh
npm test
python3 iphone/check_service.py \
  --endpoint 'https://YOUR-ENDPOINT' \
  --token-file '.secrets/iphone/DOWNLOAD_TOKEN' --sites
```

The service check exercises real public fixtures and checks MP4 codecs, sound where
present, authorization, private-target rejection and cleanup. It never writes to a
Photos library. A successful cloud check does not replace a real iPhone import/save
test. See [VERIFICATION.md](VERIFICATION.md) for the recorded scope.

Update yt-dlp/site fixes by increasing the minimum version in `container/requirements.txt`
before rebuilding and redeploying, so Docker doesn't reuse the old dependency layer. If an API credential
is exposed, rotate `DOWNLOAD_TOKEN`, rebuild/sign the personal Shortcut and replace
the private KV file; existing installed copies must be replaced. Rotate `INSTALL_TOKEN`
too if the installation link was exposed. Don't publish credential-bearing build files,
downloaded videos or diagnostic logs.
