# YGG-048 candidate .2 live comparison: interrupted GPU run

Status: **incomplete; production NO-GO**. This is a sealed partial comparison, not the requested five-seed, fourteen-scenario qualification. No live resident database, installed application, or production configuration was changed.

## Launch and interruption

The owner authorized a new dedicated window of up to six hours. The Brokkr Engineering Operations and primary calendars were checked; no competing compute reservation was present. Primary Ollama had no loaded model, and no competing model or benchmark process was found. A private, transparent, no-guest, no-reminder reservation was made for 17:30–23:30 UTC on December 23, 2026. The source was a clean detached checkout at package commit `648ccd1866a28da275c987ac4df4866b1b566051`, with the installed control at `01e8a3d3e36b5bc5807ff3e58d41a47b91e51532`. The exact command was:

```text
python -m tools.qualify_048_live evidence/runs/ygg-048-candidate2-ah-live-01 --confounds --hours 5.75 --trials 5 --scenario-decisions 5 --unscripted-decisions 100
```

The harness recorded actual launch **2026-12-23 17:30:11.641229 UTC** and absolute request cutoff **2026-12-23 23:15:11.641229 UTC**, leaving fifteen minutes before the reservation end. The planned sample was 560 A–H arms and up to 6,600 accepted decisions. The isolated `qwen3.8:27b` model used matched 4,096-token context and 640-token response settings for the installed and candidate arms. GPU memory while running was about 20 GiB including other desktop use; primary Ollama remained unloaded.

At **18:15:28 UTC**, Windows System logged one WHEA-Logger event 17, a *corrected PCI Express Root Port* hardware warning. The isolated Ollama runner subsequently logged `CUDA error: unknown error`, returned HTTP 500 for `/api/chat` at 18:15:35 UTC, exited with code `0xc0000409`, and failed to initialize CUDA on its automatic reload (`invalid argument`). The interrupted wire records `InferenceError: Ollama /api/chat returned HTTP 500` and an 87.968-second failed request. At 18:17 UTC and on later checks through 18:21 UTC, `nvidia-smi` reported: `Unable to determine the device handle for GPU0: 0000:01:00.0: GPU is lost. Reboot the system to recover this GPU`. Windows PnP still listed the RTX 4090 as `OK`; that does not establish CUDA usability. The observed technical blocker is loss of CUDA/NVML access to the GPU. The temporal WHEA and CUDA evidence does not prove whether PCIe hardware, driver, model runner, or another component initiated the failure.

The YGG-owned qualification session was interrupted at 18:17 UTC. Its isolated Ollama service and child process exited; primary Ollama still had no loaded model. No GPU reset or system reboot was attempted because it would disrupt the owner's desktop and other applications. Repeated `nvidia-smi` checks did not recover the device, so the run was not resumed. The calendar reservation was shortened to end at **18:22 UTC** and annotated with the incident. The original harness `status.json` still says `running` because the process was interrupted before a terminal status write; the separate seal and this report record the interruption without altering that raw file.

## Preserved evidence and scope

Fifteen unscripted arms completed: all eight arms for seed zero and A–G for seed one, each with 100 accepted decisions (**1,500 complete-arm decisions**). Seed one's H arm has **21 post-seed accepted decisions** in its recoverable SQLite clone. An earlier incident count of 22 included one fixture-authored inhabitant event; the trace and the sealed verifier both confirm 21 post-seed decisions. Its wire has 22 requests, including the failed inference. The remaining three unscripted seeds and all thirteen short scenarios were not run. The source run is private under `evidence/runs/ygg-048-candidate2-ah-live-01/` in the detached checkout. A separate verified local ZIP, `evidence/runs/ygg-048-candidate2-gpu-loss-partial-01.zip`, sealed the raw state at 18:18:46 UTC: **188 members, 30,057,942 bytes, SHA-256 `09503463d7465012b1804469d5a58e806ebdf91eb44978b39a6a022ea22aacd2`**. ZIP CRC and every member SHA-256 passed. Read-only SQLite integrity and foreign-key checks passed for all 18 present seed and arm databases, including the partial H world. The sealed source, raw wire, model service log, worlds, and resident-authored synthetic text remain local and ignored; the public analysis contains only counts and validator reasons.

## Provisional behavioral findings

The table covers the completed unscripted arms only. A–G have two matched seeds (200 accepted decisions each); H has one (100 decisions). Reading shares are observed choices, not measures of success.

| Arm | Seeds | Reading share | Distinct action kinds | Stored intentions | Stored associations | Optional metadata rejections |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| A installed source | 2 | 63.0% | 13 | 0 | 0 | 0 |
| B candidate disabled | 2 | 71.5% | 11 | 0 | 0 | 0 |
| C instructions only | 2 | 36.0% | 13 | 0 | 0 | 0 |
| D schema only | 2 | 77.5% | 13 | 0 | 0 | 0 |
| E equal context allocation | 2 | 75.0% | 10 | 0 | 0 | 0 |
| F prospective | 2 | 16.0% | 16 | 4 | 0 | 1 |
| G associative | 2 | 69.5% | 12 | 0 | 5 | 1 |
| H combined | 1 | 67.0% | 8 | 0 | 0 | 3 |

Across the two complete seeds, the paired reading-share difference from B was **−55.5 percentage points for F** (−59 and −52 per seed), **−35.5 for C** (−21 and −50), **−2 for G** (−3 and −1), and **+6 for D** (+19 and −7). A differed from B by −25 points in seed zero and +8 in seed one. These small, stochastic samples show that instruction and prospective-enabled arms can diverge sharply even without assuming intention completion is desirable. They cannot isolate a causal mechanism or establish a stable distribution; the missing seeds and scenarios are material.

The two initially unseeded G worlds stored **five** model-authored associations and exposed stored associations on **four** later requests. Their original wording and source events are in the raw worlds. The semantic quality is mixed: one references the disposable synthetic setting, one describes a pool without clearly assigning personal significance, and one describes hypothetical craft interest. Stored creation must therefore not be equated with a meaningful attachment. Zero stored associations in other enabled arms remains a valid autonomous outcome. The F worlds stored four model-authored intentions. In one complete F arm, a resident deferred, resumed and abandoned an intention, then much later replaced it with revised wording. This shows voluntary revision in that trace; broader long-term fidelity and repeated-reminder rates remain unqualified.

No completed candidate arm recorded an observation-overflow event. Maximum serialized observation sizes ranged from 5,417 bytes in E to 7,296 bytes in A/B. Actual Ollama mean prompt counts ranged from 1,926.87 to 2,455.51 tokens across A–G. Completed-arm median inference latencies ranged from 1.263 to 1.473 seconds; p95 ranged from 2.831 to 4.104 seconds. One installed A response reached the 640-token allowance with `done_reason=length` and produced a malformed-response event before the arm recovered. Candidate F had one rejected `intent_update` completion without a later observed evidence event; it recovered and reached 100 accepted decisions. Five optional candidate memory writes were rejected for failing to quote a journal entry; their ordinary actions remained committed. Thus the previous 167 unavailable-ID rejections did not recur in this partial sample, but **invalid memory operations were not eliminated completely**. No short-scenario, populated-world or later-seed overflow claim can be made from this run.

## Recommendation and remaining gate

**Do not install or activate candidate .2.** The sample is less than 3% of the planned arms, covers only two unscripted seeds, contains one response truncation and one direct intention-update rejection, and ended with a GPU fault. The corrected interface preserved ordinary actions through five invalid optional metadata writes and allowed voluntary creation and reconsideration in the observed traces. Those positives do not establish production readiness. Restore and independently verify the GPU before another exclusive window. Resume this exact checkpoint only if the GPU becomes usable before the original 23:15:11 UTC cutoff *and* a coordinated reservation is re-established; otherwise use a newly authorized window and a new run record. Preserve the original sealed incident archive in either case.
