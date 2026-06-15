# arcpy-batch-clip-agol

Clip a large ArcGIS Online (AGOL) hosted feature layer against a polygon boundary without hitting REST service timeouts.

Tested on a **~30 million feature** hosted layer.

---

## The Problem

Running `Clip` on an AGOL hosted feature layer with millions of features in ArcGIS Pro almost always results in a timeout error. The REST service that backs the layer cannot return that volume of features in a single request.

## The Solution

This script splits the operation into small OID-range batches, clipping and saving each one individually to a local geodatabase. If the script is interrupted or crashes, re-running it automatically skips completed batches and resumes from where it left off.

---

## Requirements

- **ArcGIS Pro** 2.x or 3.x
- The input online layer must be loaded into the active ArcGIS Pro map
- Python is included with ArcGIS Pro — no separate installation needed

---

## Quick Start

1. Clone or download this repository
2. Open ArcGIS Pro and load your online feature layer into the map
3. Download your clip boundary to a **local** shapefile or GDB feature class
4. Edit the `CONFIGURATION` section at the top of `batch_clip.py`:

```python
INPUT_LAYER = "YourLayerName"                         # As shown in the ArcGIS Pro Contents pane
CLIP_LAYER  = r"C:\Path\To\Your\ClipBoundary.shp"    # Local file — not an online layer
OUTPUT_GDB  = r"C:\Path\To\Your\Output.gdb"          # Folder must exist; .gdb is created automatically
BATCH_SIZE  = 2000                                    # Start low; increase once stable
MAX_OID     = 31_000_000                              # Set higher than your layer's actual max OID
```

5. Run in the **ArcGIS Pro Python window**:

```python
exec(open(r"C:\Path\To\arcpy-batch-clip-agol\batch_clip.py").read())
```

6. After the run completes, merge all batches into a single layer using `merge_chunks.py` (edit the same configuration paths, then run it the same way).

---

## Configuration Reference

| Parameter | Description | Default |
|-----------|-------------|---------|
| `INPUT_LAYER` | Layer name as shown in ArcGIS Pro Contents pane | `"TitleInfo"` |
| `CLIP_LAYER` | Full local path to clip boundary shapefile or feature class | — |
| `OUTPUT_GDB` | Full path to output geodatabase (created automatically if missing) | — |
| `BATCH_SIZE` | Features per batch — keep at 2,000 until confirmed stable, then raise | `2000` |
| `MAX_OID` | Upper OID bound — safe to set higher than the actual layer maximum | `31_000_000` |
| `MAX_RETRIES` | Retry attempts per batch before moving on | `3` |
| `RETRY_WAIT` | Seconds between retries (doubles each attempt: 20s → 40s → 80s) | `20` |

---

## How Resuming Works

Each completed batch is saved as a named feature class in the output GDB (e.g. `clip_0_2000`, `clip_2000_4000`). At the start of each loop iteration, the script checks whether that feature class already exists — if it does, the batch is skipped immediately.

This means you can safely:
- Stop the script at any time with `Ctrl+C`
- Let it run overnight and continue the next day
- Recover from a crash or network dropout by simply re-running the script

If the script crashes **mid-clip** on a particular batch, any partial output for that batch is deleted so it will be retried cleanly on the next run.

---

## How It Avoids Timeouts

Three strategies work together:

1. **OID-range batching** — each request asks for only `BATCH_SIZE` features at a time, staying within REST service record limits
2. **Spatial pre-filtering** — the clip boundary's bounding box is set as `arcpy.env.extent` before any queries run. This passes an envelope filter to the REST service so only features within the clip area are returned at all, without needing an expensive `SelectLayerByLocation` call on the online layer for every batch
3. **Retry with backoff** — transient timeouts are retried automatically with increasing wait times before the batch is marked as failed

---

## Performance Tips

- **Start with `BATCH_SIZE = 2000`** and monitor the first few batches. If they complete in under 30 seconds each, try raising to `5000` or `10000` to reduce the total batch count.
- **Always use a local clip layer.** The script is designed this way — using another online layer for `CLIP_LAYER` adds a REST round-trip to every single batch.
- **Don't use your ArcGIS Pro project's default GDB** as the output. ArcGIS Pro may hold a schema lock on it. Use a separate dedicated GDB.
- For a 30M feature layer at `BATCH_SIZE = 2000` you have ~15,000 batches. At roughly 5–15 seconds per batch, expect a runtime of **24–60 hours**. Raise the batch size as much as your service allows to bring this down.

---

## Output Structure

```
Processing.gdb/
├── clip_0_2000
├── clip_2000_4000
├── clip_4000_6000
├── ...
└── (after merge_chunks.py)
    └── TitleInfo_Clipped_Final
```

Empty chunks (OID ranges that fall entirely outside the clip boundary) are also saved as empty feature classes so the resume check can skip them on re-runs.

---

## Troubleshooting

**Error 000210 — Cannot create output**
- Confirm the folder containing `OUTPUT_GDB` exists (the folder, not the `.gdb`)
- Make sure `OUTPUT_GDB` is not your active ArcGIS Pro project database

**Timeout on the very first batch**
- Reduce `BATCH_SIZE` to `500`
- Check your AGOL connection and that the layer is accessible in the map

**Script looks frozen / no output appearing**
- Output is flushed immediately with `sys.stdout.flush()` — if nothing appears for 5+ minutes, check the **Geoprocessing History** pane in ArcGIS Pro where `arcpy.AddMessage` output is always visible
- A single clip batch against a REST service can legitimately take 30–60 seconds

**Max OID query fails at startup**
- This script uses a manually-set `MAX_OID` rather than querying the service, so this should not occur. If you see an OID-related error, confirm the layer is loaded and accessible in your map.

---

## Files

| File | Purpose |
|------|---------|
| `batch_clip.py` | Main script — run this first |
| `merge_chunks.py` | Merges all output batches into a single final feature class |
| `requirements.txt` | Environment and dependency notes |

---

## License

MIT — see [LICENSE](LICENSE)
