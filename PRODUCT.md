# ClipForge: first paid version

## Customer and promise

Start with small gaming streamers who already record their streams and publish shorts. Focus the first evaluation on one game to make quality measurable. The proposed promise: “Turn your own gaming recording into a shortlist you can trim and share.” Do not promise viral clips or a guaranteed number of great moments.

The current output is an MP4 and a shortlist, rather than a fully automated channel. Test whether the shortlist actually saves editing time before expanding the feature set.

## Paid beta experiment

Proposed test price: **$12 for a one-time founder pilot** covering up to 60 uploaded minutes and 10 exports. This is a pricing hypothesis, not an established market price or an implemented checkout. Keep limits visible; do not offer unlimited processing. Ask five creators to try one recording each and offer a refund if the service does not save them time. Contacting creators, accepting payments, and deploying a hosted service have not been performed.

Show each creator the source recording, suggested timestamps and exported clips. Measure:

- How many of the top five candidates they would actually publish.
- Minutes spent finding and editing three usable clips, compared with their normal process.
- Corrections needed for timing, context, framing and game-event accuracy.
- Real compute, AI, storage and transfer cost per processed minute and per accepted clip.
- Whether they pay for a second batch after seeing the output.

Suggested internal continuation gates: three of five creators find at least two useful candidates in the first five; median editing time falls by at least half; three creators pay for another batch; and measured variable costs stay below 30% of the pilot price. These are proposed decision rules, not achieved results or revenue forecasts.

## Close the gap to the requested link workflow

The prototype supports **paste a YouTube link → import video + original audio → suggestions → preview → export** for accessible completed videos. No separate video upload is needed. It preserves source audio in previews and MP4 exports and can restore audio to earlier silent projects without downloading their video again. The importer analyzes 5, 15 or 30 minute sections of longer recordings and shows persistent failures when YouTube refuses access or source audio cannot be obtained. It currently downloads the full source tracks temporarily, with a combined 750 MB limit, before trimming; efficient partial network import remains future work.

For a paid product, source acquisition must become a reliable, supported creator import flow that preserves the media the creator is authorized to provide. Investigate creator-authorized source-file access. An embedded preview is not a successful import. Do not market this beta as full-length or universally reliable YouTube ingestion; validate real-world import success, audio synchronization and processing time across a creator pilot.

## Build in this order

1. Evaluate real recordings from consenting creators in one game. Improve peak scoring, context and dead-time filtering using their selections. Current scores reflect audio/motion intensity, and scene changes or loud background audio can produce poor candidates.
2. Extend the durable local queue to multi-hour livestreams through chunked ingestion and finer processing checkpoints. The first reliability milestone already preserves source versions, saved edit revisions, export history and retriable jobs. Measure cost and latency before setting quotas.
3. Add speech transcription, captions, and game-aware event recognition. Current AI only sees sampled frames. It cannot establish a full narrative or hear reactions.
4. Improve vertical layouts for gameplay and facecam. Both phone-filling center crop and padded full-frame vertical exports are implemented. Automatic subject tracking and custom facecam layouts remain future work.
5. Add creator accounts, private storage, per-user authorization, job ownership, deletion/retention controls, resource limits, upload quotas and monitoring. Run an abuse and deployment review before exposing the service publicly.
6. Integrate hosted checkout, verified payment webhooks, usage metering and enforced paid quotas. Test successful, failed, duplicate and refunded payments. Add customer support and clear cancellation/refund handling.
7. Recruit a small paid pilot, review accepted clips manually, then decide whether a subscription makes sense based on repeat usage and measured margins.

## Practical position

“Gaming highlights you can quickly review” is the initial product hypothesis. There is no evidence yet that customers will pay for this build. A working export pipeline reduces implementation uncertainty; real creator tests and repeat purchases must establish business demand.
