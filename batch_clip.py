"""
arcpy-batch-clip-agol | batch_clip.py
======================================
Clips a large ArcGIS Online (AGOL) hosted feature layer against a polygon
boundary, processing in OID-range batches to avoid REST service timeouts.

Designed for layers with millions of features (tested on 30M+) where a
standard Clip operation would exceed the server's request timeout. Each
batch is saved individually to a local geodatabase, so the process can be
safely interrupted and resumed without losing progress.

Usage
-----
1. Open ArcGIS Pro and load your online feature layer into the active map.
2. Save your clip boundary as a local shapefile or GDB feature class.
3. Edit the CONFIGURATION section below.
4. Run in the ArcGIS Pro Python window:
       exec(open(r"C:\\Path\\To\\batch_clip.py").read())

After completion, use merge_chunks.py to combine all batches into one layer.

See README.md for full documentation and troubleshooting.
"""

import arcpy
import os
import sys
import time
import datetime


# =============================================================================
# CONFIGURATION — only this section needs to be edited
# =============================================================================

# Name of the online layer exactly as it appears in your ArcGIS Pro map panel
INPUT_LAYER = "TitleInfo"

# Full local path to the clip boundary (shapefile or GDB feature class).
# Must be a local file — pointing this at another online layer adds latency
# to every single batch request.
CLIP_LAYER = r"C:\Users\YourName\Documents\Data\Monads.shp"

# Full path for the output geodatabase.
# The containing folder must already exist; the .gdb is created automatically.
OUTPUT_GDB = r"C:\Users\YourName\Documents\Data\Processing.gdb"

# Features to request per batch. Most hosted feature services cap at
# 1,000–2,000 records per request. Start here and raise to 5,000–10,000
# once you've confirmed the script is stable on your service.
BATCH_SIZE = 2000

# Upper bound for OIDs in the input layer. Safe to set higher than the
# actual maximum — empty OID ranges are handled automatically.
MAX_OID = 31_000_000

# How many times to retry a failed clip before moving to the next batch.
# Failed batches are not saved, so they will be retried on the next run.
MAX_RETRIES = 3

# Seconds to wait between retry attempts. Doubles after each failed attempt
# (20s → 40s → 80s) to give the REST service time to recover.
RETRY_WAIT = 20

# =============================================================================


def log(message: str) -> None:
    """Write a timestamped message to both the Python window and Geoprocessing pane."""
    line = f"[{datetime.datetime.now().strftime('%H:%M:%S')}] {message}"
    print(line)
    sys.stdout.flush()  # Forces immediate display — prevents the window looking frozen
    arcpy.AddMessage(line)


def setup_output_gdb(gdb_path: str) -> None:
    """Create the output geodatabase if it does not already exist."""
    if not arcpy.Exists(gdb_path):
        folder = os.path.dirname(gdb_path)
        name = os.path.basename(gdb_path)
        arcpy.management.CreateFileGDB(folder, name)
        log(f"Created output GDB: {gdb_path}")
    else:
        log(f"Output GDB found: {gdb_path}")


def set_spatial_filter(clip_layer: str) -> None:
    """
    Set arcpy.env.extent to the bounding box of the clip layer.

    This passes the envelope as a spatial filter on every REST query, so the
    service only returns features within the clip area. It replaces the more
    expensive SelectLayerByLocation approach, which sends a full spatial
    intersection query back to the server for every single batch.
    """
    extent = arcpy.Describe(clip_layer).extent
    arcpy.env.extent = extent
    log(
        f"Spatial pre-filter applied from clip layer extent — "
        f"X({extent.XMin:.2f} → {extent.XMax:.2f}), "
        f"Y({extent.YMin:.2f} → {extent.YMax:.2f})"
    )


def clip_with_retry(input_lyr: str, clip_lyr: str, output_fc: str) -> bool:
    """
    Run Clip with exponential-backoff retries.

    Returns True on success, False after all attempts are exhausted.
    Handles transient REST service timeouts without halting the whole run.
    """
    wait = RETRY_WAIT
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            arcpy.analysis.Clip(input_lyr, clip_lyr, output_fc)
            return True
        except Exception as e:
            error_summary = str(e).split("\n")[0]
            if attempt < MAX_RETRIES:
                log(f"    Attempt {attempt}/{MAX_RETRIES} failed: {error_summary}")
                log(f"    Retrying in {wait}s...")
                time.sleep(wait)
                wait *= 2
            else:
                log(f"    All {MAX_RETRIES} attempts failed. Last error: {error_summary}")
                return False


def format_eta(elapsed_min: float, batches_done: int, total_batches: int) -> str:
    """Return a formatted ETA string based on average time per completed batch."""
    if batches_done <= 0:
        return ""
    eta = (total_batches - batches_done) * (elapsed_min / batches_done)
    return f" | ETA ~{eta:.0f} min"


def main() -> None:
    arcpy.env.workspace = OUTPUT_GDB
    arcpy.env.overwriteOutput = True
    arcpy.env.addOutputsToMap = False  # Prevents ArcGIS Pro freezing when hundreds of layers are added

    log("=" * 65)
    log("ARCPY BATCH CLIP — AGOL LARGE LAYER PROCESSOR")
    log(f"  Input layer : {INPUT_LAYER}")
    log(f"  Clip layer  : {CLIP_LAYER}")
    log(f"  Output GDB  : {OUTPUT_GDB}")
    log(f"  Batch size  : {BATCH_SIZE:,} features/batch")
    log(f"  Max OID     : {MAX_OID:,}")
    log("=" * 65)

    setup_output_gdb(OUTPUT_GDB)

    # Hosted feature services don't always use 'OBJECTID' as the OID field name
    oid_field = arcpy.Describe(INPUT_LAYER).OIDFieldName
    log(f"OID field: {oid_field}")

    total_batches = (MAX_OID // BATCH_SIZE) + 1
    log(f"Estimated batches: ~{total_batches:,}")
    log("")

    set_spatial_filter(CLIP_LAYER)
    log("")

    current_min = 0
    batch_num = 0
    n_clipped = 0
    n_empty = 0
    n_skipped = 0
    n_failed = 0
    start_time = time.time()

    while current_min <= MAX_OID:
        current_max = current_min + BATCH_SIZE
        batch_num += 1

        chunk_name = f"clip_{current_min}_{current_max}"
        out_fc = os.path.join(OUTPUT_GDB, chunk_name)

        elapsed = (time.time() - start_time) / 60
        pct = current_min / MAX_OID * 100
        batches_done = n_clipped + n_empty + n_skipped + n_failed
        eta = format_eta(elapsed, batches_done, total_batches)

        log(f"\n[{batch_num}/{total_batches}] OID {current_min:,}–{current_max:,} | {pct:.1f}%{eta}")

        # Resume check — skip any batch already saved from a previous run
        if arcpy.Exists(out_fc):
            log("  Already complete — skipping.")
            n_skipped += 1
            current_min = current_max
            continue

        where_clause = f"{oid_field} > {current_min} AND {oid_field} <= {current_max}"
        temp_lyr = "_batch_clip_temp"

        try:
            if arcpy.Exists(temp_lyr):
                arcpy.management.Delete(temp_lyr)

            arcpy.management.MakeFeatureLayer(INPUT_LAYER, temp_lyr, where_clause)

            log("  Clipping...")
            success = clip_with_retry(temp_lyr, CLIP_LAYER, out_fc)

            if success:
                result_count = int(arcpy.management.GetCount(out_fc)[0])
                if result_count > 0:
                    log(f"  SUCCESS: {result_count:,} features saved as '{chunk_name}'")
                    n_clipped += 1
                else:
                    # OID range returned no features within the clip boundary.
                    # The empty FC is kept so the resume check skips it on re-run.
                    log("  Clip returned 0 features (no overlap with clip boundary).")
                    n_empty += 1
            else:
                log("  FAILED. Re-run the script to retry this batch.")
                n_failed += 1
                if arcpy.Exists(out_fc):
                    arcpy.management.Delete(out_fc)  # Remove partial output

        except arcpy.ExecuteError:
            log(f"  ArcPy error: {arcpy.GetMessages(2).strip()}")
            n_failed += 1
            if arcpy.Exists(out_fc):
                arcpy.management.Delete(out_fc)
        except Exception as e:
            log(f"  Unexpected error: {e}")
            n_failed += 1
            if arcpy.Exists(out_fc):
                arcpy.management.Delete(out_fc)
        finally:
            if arcpy.Exists(temp_lyr):
                arcpy.management.Delete(temp_lyr)

        current_min = current_max

    total_min = (time.time() - start_time) / 60
    log("\n" + "=" * 65)
    log(f"RUN COMPLETE in {total_min:.1f} minutes")
    log(f"  Clipped (with data) : {n_clipped:,} batches")
    log(f"  Empty (no overlap)  : {n_empty:,} batches")
    log(f"  Skipped (resumed)   : {n_skipped:,} batches")
    log(f"  Failed (need retry) : {n_failed:,} batches")
    log("=" * 65)
    if n_failed > 0:
        log(f"Re-run the script to automatically retry {n_failed} failed batch(es).")
    if n_clipped > 0:
        log("Run merge_chunks.py to combine all batches into a single final layer.")


if __name__ == "__main__":
    main()
